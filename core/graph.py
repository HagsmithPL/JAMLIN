"""Offline declarative stereo graph; native DSP nodes; bounded chunk mixing."""
import array,json,math,pathlib,subprocess,sys,tempfile,shutil,wave,os
import control
ROOT=pathlib.Path(__file__).resolve().parent
FX=ROOT/"build/fx"
FS=44100
def require(ok,msg):
    if not ok:raise ValueError(msg)
def run_fx(args,san=False):
    binary=ROOT/"build/fx_san" if san else FX
    p=subprocess.run([str(binary),*map(str,args)],capture_output=True,text=True,env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0") if san else None)
    if p.returncode:raise ValueError(p.stderr.strip())
    return json.loads(p.stdout)
def fx_description():return run_fx(["--describe"])
def arr(data):
    a=array.array("i");a.frombytes(data)
    if sys.byteorder!="little":a.byteswap()
    return a
def write_arr(f,a):
    if sys.byteorder!="little":a.byteswap()
    f.write(a.tobytes())
def stereoize(src,dst):
    with open(src,"rb") as f,open(dst,"wb") as o:
        while b:=f.read(16384):
            a=arr(b);out=array.array("i")
            for x in a:out.extend((x,x))
            write_arr(o,out)
def mix(sources,dst):
    # Mix all streams through signed int32 Q15 headroom. Explicit truncation to
    # shorter input is never implicit: streams end in silence.
    files=[open(x[0],"rb") for x in sources]
    dynamic=any(len(x)>3 and x[3] for x in sources)
    ev=[(control.evaluator(x[3].get("gain_db_curve"),x[1]),control.evaluator(x[3].get("pan_curve"),x[2]),control.evaluator(x[3].get("level_curve"),1)) for x in sources] if dynamic else []
    frame=0
    gains=[(10**(x[1]/20)*math.sqrt(2)*math.cos((x[2]+1)*math.pi/4),
            10**(x[1]/20)*math.sqrt(2)*math.sin((x[2]+1)*math.pi/4)) for x in sources]
    try:
        with open(dst,"wb") as o:
            while True:
                blocks=[arr(f.read(32768)) for f in files];n=max(map(len,blocks),default=0)
                if not n:break
                require(n%2==0,"incomplete stereo frame")
                if dynamic:
                    out=array.array("i")
                    for j in range(n//2):
                        left=right=0
                        for b,(db,pan,level) in zip(blocks,ev):
                            if j*2>=len(b):continue
                            g=10**(db(frame+j)/20)*math.sqrt(2)*level(frame+j);a=(pan(frame+j)+1)*math.pi/4
                            left+=b[j*2]*g*math.cos(a);right+=b[j*2+1]*g*math.sin(a)
                        out.extend(max(-(1<<30),min((1<<30)-1,round(x))) for x in (left,right))
                    frame+=n//2
                else:out=array.array("i",(max(-(1<<30),min((1<<30)-1,round(sum(b[i]*g[i%2] for b,g in zip(blocks,gains) if i<len(b))))) for i in range(n)))
                write_arr(o,out)
    finally:
        for f in files:f.close()
def validate_graph(graph,track_ids,fx_specs):
    require(isinstance(graph,dict) and set(graph)=={"nodes","output"},"graph requires nodes and output")
    require(isinstance(graph["nodes"],list) and 1<=len(graph["nodes"])<=128,"graph node count")
    available=set(track_ids);specs={x["id"]:x for x in fx_specs}
    for node in graph["nodes"]:
        require(isinstance(node,dict) and isinstance(node.get("id"),str) and node["id"] not in available and node["id"],"invalid graph node id")
        op=node.get("op")
        if op=="mix":
            require(set(node)=={"id","op","inputs"} and isinstance(node["inputs"],list) and 1<=len(node["inputs"])<=64,"mix inputs")
            for inp in node["inputs"]:
                require(isinstance(inp,dict) and set(inp)<= {"source","gain_db","pan","gain_db_curve","pan_curve","level_curve"} and inp.get("source") in available,"mix source must precede node")
                for key,lo,hi in [("gain_db",-96,24),("pan",-1,1)]:
                    v=inp.get(key,0);require(type(v) in (float,int) and math.isfinite(v) and lo<=v<=hi,f"{key} range")
                for key,lo,hi in [("gain_db_curve",-96,24),("pan_curve",-1,1),("level_curve",0,2)]:
                    if key in inp:control.curve(inp[key],lo,hi)
        elif op=="effect":
            require(set(node)<={"id","op","source","effect","params","side","tempo","automation","targets","scale"} and node.get("source") in available and node.get("effect") in specs,"effect unknown/source must precede node")
            if "side" in node:require(node["side"] in available,"side input must precede node")
            if "tempo" in node:require(type(node["tempo"]) is int and 20<=node["tempo"]<=255,"tempo range")
            pars=node.get("params",[]);require(isinstance(pars,list) and len(pars)<=len(specs[node["effect"]]["params"]) and all(type(p) is int and 0<=p<=32767 for p in pars),"effect params raw range")
            if "automation" in node:
                aut=node["automation"];require(isinstance(aut,list) and len(aut)<=30000,"automation count")
                spec=specs[node["effect"]];n=len(spec["params"]);allowed=set(range(n))
                allowed={k for k in allowed if spec.get("automation_mask",0)&(1<<k)}
                prev={}
                for event in aut:
                    require(isinstance(event,list) and len(event)==3,"FX automation: [frame,index,value]")
                    frame,k,v=event
                    require(type(frame) is int and 0<=frame<44100*600 and type(k) is int and k in allowed and type(v) is int and 0<=v<=32767,"FX automation range")
                    require(frame>prev.get(k,-1),"FX automation lane frame order");prev[k]=frame
                    require(spec["source"]!="pendel" or k<len(pars),"Pendel automation requires explicit starting parameter")
            if "targets" in node:
                require(node["effect"] in ("tune","lpc"),"targets only for tune/LPC");control.curve(node["targets"],0,127)
                require(node["targets"][0][0]==0,"note targets must start at frame zero")
            if "scale" in node:
                require(node["effect"]=="tune" and type(node["scale"]) is int and 1<=node["scale"]<=4095,"tune scale bitmask")
        elif op=="nam":
            import nam_bridge
            nam_bridge.validate(node,available)
        elif op=="studio":
            import studio
            studio.validate(node,available)
        elif op in ("performance","strings","amp_model","sympathetic"):
            import performance
            performance.validate(node,available)
        elif op in ("audio","sampler","soundfont","warp","network","rubberband","stretch_hq","mastering"):
            import audio
            audio.validate_node(node,available)
        else:raise ValueError("unknown graph op")
        available.add(node["id"])
    require(graph["output"] in available,"graph output unavailable")
def run_graph(graph,tracks,dest,san=False):
    validate_graph(graph,tracks.keys(),fx_description()["effects"])
    with tempfile.TemporaryDirectory(prefix="graph-",dir=dest) as td:
        base=pathlib.Path(td);refs={};results=[]
        for i,(key,path) in enumerate(tracks.items()):
            fn=base/f"src-{i}.raw";stereoize(path,fn);refs[key]=fn
        for i,node in enumerate(graph["nodes"]):
            target=base/f"node-{i}.raw"
            if node["op"]=="mix":
                mix([(refs[x["source"]],x.get("gain_db",0),x.get("pan",0),{k:v for k,v in x.items() if k.endswith("_curve")}) for x in node["inputs"]],target)
                results.append({"id":node["id"],"frames":target.stat().st_size//8})
            elif node["op"]=="effect":
                cmd=[node["effect"],2,refs[node["source"]],target,*node.get("params",[])]
                if "side" in node:cmd+=["--side",refs[node["side"]]]
                if "tempo" in node:cmd+=["--tempo",node["tempo"]]
                if node.get("automation"):
                    au=base/f"auto-{i}.txt";au.write_text("".join(" ".join(map(str,x))+"\n" for x in node["automation"]));cmd+=["--automation",au]
                if "targets" in node:
                    tf=base/f"targets-{i}.txt";tf.write_text("".join(" ".join(map(str,x))+"\n" for x in node["targets"]));cmd+=["--targets",tf]
                if "scale" in node:cmd+=["--scale",node["scale"]]
                results.append({"id":node["id"],**run_fx(cmd,san)})
            elif node["op"]=="nam":
                import nam_bridge
                results.append({"id":node["id"],**nam_bridge.execute(node,refs,target,base,san)})
            elif node["op"]=="studio":
                import studio
                results.append({"id":node["id"],**studio.execute(node,refs,target,base,san)})
            elif node["op"] in ("performance","strings","amp_model","sympathetic"):
                import performance
                results.append({"id":node["id"],**performance.execute(node,refs,target,base,san)})
            else:
                import audio
                results.append({"id":node["id"],**audio.execute(node,refs,target,base,san)})
            refs[node["id"]]=target
        shutil.copyfile(refs[graph["output"]],dest/"master.raw")
    import meter
    return {"output":"master.raw","channels":2,"sample_rate":FS,"frames":(dest/"master.raw").stat().st_size//8,"nodes":results,"meter":meter.analyze(dest/"master.raw",2)}
def stereo_wav(raw,dest):
    peak=0
    with open(raw,"rb") as f:
        while b:=f.read(32768):peak=max(peak,max(map(abs,arr(b)),default=0))
    g=min(1,32767*10**(-1/20)/peak) if peak else 1
    with wave.open(str(dest),"wb") as w,open(raw,"rb") as f:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(FS)
        while b:=f.read(32768):
            a=array.array("h",(round(v*g) for v in arr(b)))
            if sys.byteorder!="little":a.byteswap()
            w.writeframesraw(a.tobytes())
    return {"file":dest.name,"gain":g,"channels":2}
