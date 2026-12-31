"""Bounded original procedural sample generation and spectral-table editing."""
import ast,math,operator,json,sys,array,pathlib,cmath
import sample_tools,timbre_catalog
def expression(text):
    if not isinstance(text,str) or len(text)>256:raise ValueError("expression length")
    tree=ast.parse(text,mode="eval");nodes=list(ast.walk(tree))
    if len(nodes)>64:raise ValueError("expression complexity")
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:lambda a,b:a/b if b else 0,ast.FloorDiv:lambda a,b:a//b if b else 0,ast.Mod:lambda a,b:a%b if b else 0}
    bit={ast.BitAnd:operator.and_,ast.BitOr:operator.or_,ast.BitXor:operator.xor,ast.LShift:lambda a,b:a<<(b&31),ast.RShift:lambda a,b:a>>(b&31)}
    funcs={"sin":math.sin,"cos":math.cos,"tanh":math.tanh,"abs":abs,"floor":math.floor,"min":min,"max":max}
    def bounded(x):
        if isinstance(x,int):return x&0xffffffff
        if not math.isfinite(x):return 0.
        return max(-1e9,min(1e9,x))
    def compile_node(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float) and math.isfinite(n.value) and abs(n.value)<1e9:return lambda t,sr:n.value
        if isinstance(n,ast.Name) and n.id in ("t","sr","pi"):return {"t":lambda t,sr:t,"sr":lambda t,sr:sr,"pi":lambda t,sr:math.pi}[n.id]
        if isinstance(n,ast.BinOp) and type(n.op) in (ops.keys()|bit.keys()):
            l=compile_node(n.left);r=compile_node(n.right);o=type(n.op)
            if o in bit:return lambda t,sr:bit[o](int(l(t,sr))&0xffffffff,int(r(t,sr))&0xffffffff)&0xffffffff
            return lambda t,sr:bounded(ops[o](l(t,sr),r(t,sr)))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd,ast.Invert)):
            x=compile_node(n.operand)
            if isinstance(n.op,ast.Invert):return lambda t,sr:(~int(x(t,sr)))&0xffffffff
            return (lambda t,sr:-x(t,sr)) if isinstance(n.op,ast.USub) else x
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in funcs and not n.keywords:
            fn=funcs[n.func.id];args=[compile_node(x) for x in n.args];count=2 if n.func.id in ("min","max") else 1
            if len(args)!=count:raise ValueError("arity")
            return lambda t,sr:bounded(fn(*(f(t,sr) for f in args)))
        raise ValueError("unsupported expression syntax (no names except t/sr/pi, math and bounded operators)")
    return compile_node(tree.body)
def generate(recipe,dest):
    if set(recipe)!={"expression","frames","rate","mode"}:raise ValueError("generator recipe fields")
    frames,rate,mode=recipe["frames"],recipe["rate"],recipe["mode"]
    if type(frames) is not int or type(rate) is not int or not 1000<=rate<=48000 or not 1<=frames<=min(rate*60,2000000) or mode not in ("byte","float"):raise ValueError("generator bounds")
    fn=expression(recipe["expression"]);a=array.array("h")
    for t in range(frames):
        x=fn(t,rate)
        y=(int(x)&255)/127.5-1 if mode=="byte" else max(-1,min(1,x))
        a.append(round(y*32767))
    sample_tools.write(dest,a,1,rate);return {"frames":frames,"rate":rate,"mode":mode}
def spectral_bank(recipe,dest):
    """Transform authorized equal-cycle PCM mono or stereo into a new bank.
    Spectral shift in integer harmonic bins; magnitude tilt/limit, phase rotation.
    Every cycle shares the requested size and retains independent magnitudes."""
    if set(recipe)-{"path","cycle_frames","tilt_db_oct","harmonic_shift","max_harmonic","phase_turns","invert","normalize"}:raise ValueError("spectral bank fields")
    a,n,ch,sr=sample_tools.read(recipe["path"]);size=recipe["cycle_frames"]
    if type(size) is not int or not 32<=size<=8192 or size&(size-1) or n%size or not 2<=n//size<=128:raise ValueError("cycles must be equal power-of-two frames")
    tilt=recipe.get("tilt_db_oct",0);shift=recipe.get("harmonic_shift",0);maxh=recipe.get("max_harmonic",size//2-1);turn=recipe.get("phase_turns",0)
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (tilt,turn)) or not -24<=tilt<=24 or not -size//2<shift<size//2 or type(shift) is not int or type(maxh) is not int or not 1<=maxh<size//2 or abs(turn)>10:raise ValueError("spectral parameters")
    out=[]
    for start in range(0,n,size):
        x=[sum(a[(start+j)*ch:(start+j+1)*ch])/ch for j in range(size)];sp=timbre_catalog.fft(x);z=[0j]*size
        for h in range(1,size//2):
            j=h+shift
            if not 1<=j<=maxh:continue
            v=sp[h]*10**(tilt*math.log2(h)/20)*cmath.exp(2j*math.pi*turn*h)*(-1 if recipe.get("invert",False) else 1);z[j]+=v;z[-j]=z[j].conjugate()
        vals=[q.conjugate().real/size for q in timbre_catalog.fft([v.conjugate() for v in z])];out.extend(vals)
    peak=max(map(abs,out));g=min(1,32767/max(1,peak))
    if recipe.get("normalize",False):g=.95*32767/max(1,peak)
    sample_tools.write(dest,[round(v*g) for v in out],1,44100)
    return {"cycles":n//size,"cycle_frames":size,"asset":{"path":str(pathlib.Path(dest).resolve()),"type":"wav","cycle_frames":size},"patch":{"0":5}}
if __name__=="__main__":
    try:
        recipe=json.loads(pathlib.Path(sys.argv[2]).read_text());fn={"formula":generate,"spectral-bank":spectral_bank}[sys.argv[1]]
        print(json.dumps(fn(recipe,sys.argv[3])))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
