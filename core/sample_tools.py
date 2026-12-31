"""Bounded local PCM sample inspection, extraction, and original wavetable banks."""
import array,sys,math,statistics,wave,json,pathlib,io
def read(path):
    with wave.open(str(path),"rb") as w:
        n,ch,rate,width=w.getnframes(),w.getnchannels(),w.getframerate(),w.getsampwidth()
        if width!=2 or ch not in (1,2) or not 1000<=rate<=384000 or n*ch*2>64*1024*1024:raise ValueError("expected mono/stereo PCM16 WAV within 64 MiB")
        a=array.array("h");a.frombytes(w.readframes(n))
        if sys.byteorder!="little":a.byteswap()
    if len(a)!=n*ch or not n:raise ValueError("incomplete/empty WAV")
    return a,n,ch,rate
def pitch(a,rate):
    stride=max(1,round(rate/11025));x=a[::stride];fs=rate/stride
    m=round(fs/60);lo=max(2,round(fs/1000));n=min(len(x)-m,512)
    if n<128:return None,0
    x=x[:n+m];mean=sum(x)/len(x);x=[v-mean for v in x];aa=sum(v*v for v in x[:n])
    if aa<1:return None,0
    co=[0]*lo
    for j in range(lo,m+1):
        z=x[j:j+n];co.append(sum(u*v for u,v in zip(x,z))/math.sqrt(max(1,aa*sum(v*v for v in z))))
    best=max(co)
    if best<.72:return None,best
    k=next((k for k in range(lo+1,m) if co[k]>=best*.92 and co[k]>=co[k-1] and co[k]>=co[k+1]),co.index(best))
    d=0
    if lo<k<m:
        z=co[k-1]-2*co[k]+co[k+1]
        if abs(z)>1e-7:d=max(-.5,min(.5,.5*(co[k-1]-co[k+1])/z))
    return fs/(k+d),best
def analyze(path):
    a,n,ch,rate=read(path);step=max(1,rate//100);energies=[];onsets=[];prev=0
    for i in range(0,n,step):
        z=a[i*ch:min(n,i+step)*ch];r=math.sqrt(sum(x*x for x in z)/len(z))/32768
        energies.append(r)
        if r>max(.014,prev*2.5) and (not onsets or i-onsets[-1]>rate*.035):onsets.append(i)
        prev=.65*prev+.35*r
    hz=[];conf=[];span=round(rate*.075)
    for i in range(0,max(1,n-span+1),max(span, n//24)):
        mono=[sum(a[j:j+ch])/ch for j in range(i*ch,min(n,i+span)*ch,ch)];f,c=pitch(mono,rate)
        if f:hz.append(f);conf.append(c)
    f=statistics.median(hz) if hz else None;root=69+12*math.log2(f/440) if f else None
    # Potential loop candidates use same-polarity zero crossings around middle.
    loops=[]
    if f:
        start=n//3;period=rate/f
        def cross(i):
            lo=max(1,round(i-period/2));hi=min(n-1,round(i+period/2))
            a0=[j for j in range(lo,hi) if a[(j-1)*ch]<=0<a[j*ch]]
            return min(a0,key=lambda j:abs(j-i)) if a0 else None
        l=cross(start);r=cross(start+period*max(1,round(min(rate*.25,n/3)/period)))
        if l is not None and r is not None and r>l:loops=[[l,r]]
    return {"frames":n,"channels":ch,"rate":rate,"peak_fs":max(map(abs,a))/32768,"rms_fs":math.sqrt(sum(x*x for x in a)/len(a))/32768,"f0_hz":f,"midi_root":round(root) if root is not None else None,"pitch_confidence":statistics.median(conf) if conf else 0,"onset_frames":onsets[:256],"loop_candidates":loops,"loop_status":"candidate only; not guaranteed seamless"}
def write(path,a,ch,rate):
    a=array.array("h",a)
    if sys.byteorder!="little":a.byteswap()
    with pathlib.Path(path).open("xb") as o:
        with wave.open(o,"wb") as w:w.setnchannels(ch);w.setsampwidth(2);w.setframerate(rate);w.writeframes(a.tobytes())
def slice_wav(path,dest,start,end):
    a,n,ch,rate=read(path)
    if not 0<=start<end<=n:raise ValueError("slice range")
    write(dest,a[start*ch:end*ch],ch,rate);return {"frames":end-start,"rate":rate,"channels":ch}
def bank(recipe,dest):
    import wavegen,tempfile
    n=recipe["frames"];tables=recipe["tables"]
    if type(n) is not int or not 32<=n<=8192 or not 2<=len(tables)<=128:raise ValueError("bank size")
    data=array.array("h")
    with tempfile.TemporaryDirectory() as d:
        for i,partials in enumerate(tables):
            p=pathlib.Path(d)/f"{i}.wav";wavegen.generate({"frames":n,"partials":partials},p);data.extend(read(p)[0])
    write(dest,data,1,44100);return {"frames":len(data),"cycle_frames":n,"cycles":len(tables),"asset":{"path":str(pathlib.Path(dest).resolve()),"type":"wav","cycle_frames":n},"patch":{"0":5,"5":0}}
if __name__=="__main__":
    try:
        cmd=sys.argv[1]
        if cmd=="analyze":out=analyze(sys.argv[2])
        elif cmd=="slice":out=slice_wav(sys.argv[2],sys.argv[3],int(sys.argv[4]),int(sys.argv[5]))
        elif cmd=="bank":out=bank(json.loads(pathlib.Path(sys.argv[2]).read_text()),sys.argv[3])
        else:raise ValueError("sample_tools.py analyze WAV | slice WAV NEW_WAV START END | bank RECIPE NEW_WAV")
        print(json.dumps(out))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
