"""Explicit local asset decoding, stereo sample zones, time maps and graph networks.
No acquisition, bundled codecs, weights, or network dependency."""
import pathlib,math,array,wave,sys,subprocess,shutil,tempfile,json,os
import graph,control
from jamlin_hash import sha256_file
FS=44100;MAX=FS*600
def need(x,m):graph.require(x,m)
def integer(x,lo,hi,n):need(type(x) is int and lo<=x<=hi,n);return x
def num(x,lo,hi,n):need(type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi,n);return x
def fields(x,req,allow):need(isinstance(x,dict) and set(req)<=set(x)<=set(allow),"invalid audio operation fields")
def local(path):
    need(isinstance(path,str) and path and "\x00" not in path,"local asset path")
    p=pathlib.Path(path).resolve();need(p.is_file(),"asset must be an existing local file");return p
def pair(x,lo,hi,name):
    need(isinstance(x,list) and len(x)==2,name);a=integer(x[0],lo,hi,name);b=integer(x[1],a,hi,name);return a,b
def decode(path,dest,decoder="pcm",san=False,frames=None,track=0):
    """PCM WAV 8/16/24/32-bit, mono/stereo; optional external FFmpeg for other audio."""
    path=local(str(path));dest=pathlib.Path(dest);need(not dest.exists(),"decoded output already exists")
    with tempfile.TemporaryDirectory() as td:
        raw=pathlib.Path(td)/"decoded.raw";rate=FS;ch=2
        if decoder=="pcm":
            with wave.open(str(path),"rb") as w:
                ch,rate,width,n=w.getnchannels(),w.getframerate(),w.getsampwidth(),w.getnframes()
                need(ch in (1,2) and width in (1,2,3,4) and 1000<=rate<=384000 and 0<n<=MAX and n/rate<=600 and n*ch*width<=128*1024*1024,"PCM input bounds")
                with raw.open("wb") as out:
                    remaining=n
                    while remaining:
                        k=min(remaining,4096);b=w.readframes(k);need(len(b)==k*ch*width,"truncated PCM")
                        if width==1:a=array.array("i",((v-128)<<8 for v in b))
                        elif width==2:
                            z=array.array("h");z.frombytes(b)
                            if sys.byteorder!="little":z.byteswap()
                            a=array.array("i",z)
                        else:a=array.array("i",(int.from_bytes(b[i:i+width],"little",signed=True)>>(8*(width-2)) for i in range(0,len(b),width)))
                        if ch==1:a=array.array("i",(v for x in a for v in (x,x)))
                        graph.write_arr(out,a);remaining-=k
        elif decoder in ("ffmpeg","chip"):
            exe=shutil.which("ffmpeg");need(exe,"optional FFmpeg not installed")
            # Only local data, never URL/playlist network protocols, explicit first audio stream.
            tmp=pathlib.Path(td)/"ffmpeg.raw"
            cmd=[exe,"-hide_banner","-loglevel","error","-nostdin","-protocol_whitelist","file,pipe"]
            if decoder=="chip":
                integer(frames,1,MAX,"chip render duration");integer(track,0,65535,"chip track")
                cmd+=["-f","libgme","-track_index",str(track),"-sample_rate",str(FS)]
            cmd+=["-i",str(path),"-map","0:a:0","-vn","-sn","-dn","-t",str(frames/FS if decoder=="chip" else 600.1),"-ac","2","-ar",str(FS),"-f","s32le",str(tmp)]
            p=subprocess.run(cmd,capture_output=True,timeout=180);need(p.returncode==0 and tmp.is_file(),"external decoder failed: "+p.stderr.decode(errors="replace")[-500:])
            need(0<tmp.stat().st_size<=MAX*8 and tmp.stat().st_size%8==0,"decoded length exceeds 600s or invalid")
            with tmp.open("rb") as inp,raw.open("wb") as out:
                while b:=inp.read(32768):graph.write_arr(out,array.array("i",(v>>16 for v in graph.arr(b))))
        else:raise ValueError("decoder must be pcm, ffmpeg or chip")
        if rate!=FS:graph.run_fx(["--resample",raw,dest,2,rate],san)
        else:shutil.copyfile(raw,dest)
    digest=sha256_file(dest)
    return {"frames":dest.stat().st_size//8,"channels":2,"sample_rate":FS,"decoder":decoder,"sha256":digest}
def note(n):
    if isinstance(n,list):
        need(len(n)==4,"sample note [at,length,midi,velocity]");n=dict(zip(("at","length","pitch","velocity"),n))
    fields(n,["at","length","pitch","velocity"],["at","length","pitch","velocity","expression"])
    integer(n["at"],0,MAX-1,"note at");integer(n["length"],1,MAX-n["at"],"note length");num(n["pitch"],0,127,"note pitch");integer(n["velocity"],1,127,"note velocity")
    ex=n.get("expression",[[0,0,1,0]]);need(isinstance(ex,list) and 1<=len(ex)<=4096,"expression count")
    prev=-1
    for p in ex:
        need(isinstance(p,list) and len(p)==4,"expression [offset,bend semitones,level,pan]");integer(p[0],prev+1,n["length"],"expression frame");num(p[1],-48,48,"bend");num(p[2],0,4,"level");num(p[3],-1,1,"pan");prev=p[0]
    need(ex[0][0]==0,"expression must start at zero");return n,ex
def check_region(r,available):
    fields(r,["source"],["source","key","velocity","root","start","end","loop","reverse","gain_db","pan","tune_cents","rate","attack","release"])
    need(r["source"] in available,"sample region source must precede node")
    pair(r.get("key",[0,127]),0,127,"key zone");pair(r.get("velocity",[1,127]),1,127,"velocity zone");num(r.get("root",60),0,127,"root")
    st=integer(r.get("start",0),0,MAX-1,"sample start")
    if "end" in r:integer(r["end"],st+1,MAX,"sample end")
    if "loop" in r:
        l=r["loop"];need(isinstance(l,list) and len(l)==4 and l[2] in ("forward","pingpong"),"loop [start,end,mode,crossfade]")
        a=integer(l[0],st,MAX-1,"loop start");b=integer(l[1],a+1,r.get("end",MAX),"loop end");integer(l[3],0,(b-a)//2 if l[2]=="forward" else 0,"loop crossfade")
    need(type(r.get("reverse",False)) is bool,"reverse boolean");num(r.get("gain_db",0),-96,24,"region gain");num(r.get("pan",0),-1,1,"region pan");num(r.get("tune_cents",0),-4800,4800,"tuning");integer(r.get("rate",FS),1000,384000,"source rate")
    for k in ("attack","release"):integer(r.get(k,0),0,FS*10,k)
def validate_node(n,available):
    op=n["op"]
    if op=="audio":
        fields(n,["id","op","path"],["id","op","path","decoder","frames","track"]);local(n["path"]);need(n.get("decoder","pcm") in ("pcm","ffmpeg","chip"),"decoder")
        if n.get("decoder")=="chip":integer(n.get("frames"),1,MAX,"chip render duration");integer(n.get("track",0),0,65535,"chip track")
        else:need("frames" not in n and "track" not in n,"duration/track only for chip source")
    elif op in ("sampler","soundfont"):
        allowed=["id","op","notes","frames","regions"] if op=="sampler" else ["id","op","notes","frames","path","preset","attack","release"]
        fields(n,["id","op","notes","frames",("regions" if op=="sampler" else "path")],allowed);length=integer(n["frames"],1,MAX,"sampler duration")
        need(isinstance(n["notes"],list) and 1<=len(n["notes"])<=30000,"sampler notes")
        for x in n["notes"]:
            q,_=note(x);need(q["at"]+q["length"]<=length,"note outside sampler duration")
        if op=="sampler":
            need(isinstance(n["regions"],list) and 1<=len(n["regions"])<=64,"region count")
            for r in n["regions"]:check_region(r,available)
        else:
            local(n["path"]);integer(n.get("preset",0),0,65535,"preset")
            for k in ("attack","release"):integer(n.get(k,0),0,FS*10,k)
    elif op=="warp":
        fields(n,["id","op","source","frames"],["id","op","source","frames","map","pitch","formant"])
        need(n["source"] in available,"warp source");length=integer(n["frames"],1,MAX,"warp duration");num(n.get("formant",0),0,1,"formant preservation")
        if "map" in n:
            p=n["map"];need(isinstance(p,list) and 2<=len(p)<=4096,"warp map count");last=-1;inp=0
            for z in p:
                need(isinstance(z,list) and len(z)==2,"map row");last=integer(z[0],last+1,length,"map frame");inp=num(z[1],inp,MAX,"map input")
            need(p[0][0]==0 and last==length,"map must cover output")
        if "pitch" in n:control.curve(n["pitch"],-36,36);need(len(n["pitch"])<=4096 and n["pitch"][0][0]==0 and n["pitch"][-1][0]<=length,"pitch curve range")
    elif op=="rubberband":
        fields(n,["id","op","source","tempo","pitch"],["id","op","source","tempo","pitch","formant"])
        need(n["source"] in available,"RubberBand source");num(n["tempo"],.125,8,"tempo");num(n["pitch"],-36,36,"pitch");need(type(n.get("formant",True)) is bool,"formant")
    elif op=="stretch_hq":
        fields(n,["id","op","source","tempo","pitch"],["id","op","source","tempo","pitch","formant","formant_semitones"])
        need(n["source"] in available,"stretch source");num(n["tempo"],.125,8,"tempo");num(n["pitch"],-36,36,"pitch");num(n.get("formant_semitones",0),-24,24,"formant");need(type(n.get("formant",True)) is bool,"formant")
    elif op=="mastering":
        fields(n,["id","op","source","target_lufs","peak_db"],["id","op","source","target_lufs","peak_db"])
        need(n["source"] in available,"mastering source");num(n["target_lufs"],-36,-6,"target loudness");num(n["peak_db"],-20,-.1,"peak ceiling")
    elif op=="network":
        fields(n,["id","op","inputs","frames","modules","edges","output"],["id","op","inputs","frames","modules","edges","output"])
        need(isinstance(n["inputs"],list) and 1<=len(n["inputs"])<=32 and all(x in available for x in n["inputs"]),"network inputs");integer(n["frames"],1,MAX,"network duration")
        need(isinstance(n["modules"],list) and 1<=len(n["modules"])<=64,"network module count")
        for m in n["modules"]:
            need(isinstance(m,list) and len(m)==3 and m[0] in ("source","gain","lowpass","saturate","highpass","sum"),"module [type,input index,parameter]")
            integer(m[1],0,len(n["inputs"])-1,"module input");num(m[2],-16,16,"module parameter")
        need(isinstance(n["edges"],list) and 1<=len(n["edges"])<=256,"network edges");integer(n["output"],0,len(n["modules"])-1,"network output")
        mem=0
        for e in n["edges"]:
            need(isinstance(e,list) and len(e)==4,"edge [from,to,delay_frames,gain]")
            a=integer(e[0],0,len(n["modules"])-1,"from");b=integer(e[1],0,len(n["modules"])-1,"to");d=integer(e[2],0,FS*5,"delay");num(e[3],-4,4,"edge gain");need(d or a<b,"instantaneous cycle");mem+=d*8
        need(mem<=128*1024*1024,"delay budget")
    else:raise ValueError("unknown audio operation")
def sample_plan(n,refs,cfg,san=False):
    paths=[];events=[];length=n["frames"]
    for r in n["regions"]:
        path=refs[r["source"]];idx=paths.index(path) if path in paths else len(paths)
        if idx==len(paths):paths.append(path)
        frames=path.stat().st_size//8;lo,hi=r.get("key",[0,127]);vl,vh=r.get("velocity",[1,127]);start=r.get("start",0);end=r.get("end",frames)
        need(0<=start<end<=frames,"region outside decoded source")
        ls,le,m,xf=r.get("loop",[start,end,"forward",0]);mode={"forward":1,"pingpong":2}[m] if "loop" in r else 0;need(start<=ls<le<=end,"loop outside region")
        for x in n["notes"]:
            q,ex=note(x);p,v=q["pitch"],q["velocity"]
            if not lo<=p<=hi or not vl<=v<=vh:continue
            at,dur=q["at"],q["length"];rel=r.get("release",0);need(at+dur+rel<=length,"sample release past output")
            step=r.get("rate",FS)/FS*2**((p-r.get("root",60)+r.get("tune_cents",0)/100)/12)
            gain=10**(r.get("gain_db",0)/20)*v/127;need(gain<=16 and 1/1024<=step<=128,"sample pitch or gain out of native range")
            for _,st,_,_ in ex:need(1/1024<=step*2**(st/12)<=128,"sample expression pitch out of range")
            row=[idx,at,dur,start,end,mode,int(r.get("reverse",False)),ls,le,xf,step,gain,r.get("pan",0),min(r.get("attack",0),dur),rel,len(ex)]
            events.append((row,ex))
            need(len(events)<=30000,"layered event capacity")
    need(events,"no sample notes matched regions")
    with cfg.open("w") as f:
        f.write(f"{length} {len(events)}\n")
        for row,ex in events:
            f.write(" ".join(map(str,row))+"\n")
            for z in ex:f.write(" ".join(map(str,z))+"\n")
    return paths,len(events)
def rubberband(src,dest,tempo,pitch,formant=True):
    """Optional external higher-quality constant time/pitch transform. No fallback."""
    num(tempo,.125,8,"tempo");num(pitch,-36,36,"pitch semitones");need(type(formant) is bool,"formant boolean")
    exe=shutil.which("ffmpeg");need(exe,"optional FFmpeg/libRubberBand unavailable")
    src=pathlib.Path(src);dest=pathlib.Path(dest)
    need(src.stat().st_size%8==0 and 0<src.stat().st_size//8<=MAX and src.stat().st_size//8/tempo<=MAX,"warp length")
    with tempfile.TemporaryDirectory() as td:
        a=pathlib.Path(td)/"input.f32";b=pathlib.Path(td)/"output.f32"
        with src.open("rb") as f,a.open("wb") as o:
            while chunk:=f.read(32768):
                x=array.array("f",(v/32768 for v in graph.arr(chunk)))
                if sys.byteorder!="little":x.byteswap()
                o.write(x.tobytes())
        af=f"rubberband=tempo={tempo:.9g}:pitch={2**(pitch/12):.9g}:formant={'preserved' if formant else 'shifted'}:pitchq=quality:channels=together"
        p=subprocess.run([exe,"-v","error","-nostdin","-f","f32le","-ar",str(FS),"-ac","2","-i",str(a),"-af",af,"-f","f32le",str(b)],capture_output=True,timeout=180)
        need(p.returncode==0 and b.exists(),"RubberBand failed: "+p.stderr.decode(errors="replace")[-500:])
        need(0<b.stat().st_size<=MAX*8 and b.stat().st_size%8==0,"RubberBand output bounds")
        with b.open("rb") as f,dest.open("wb") as o:
            while chunk:=f.read(32768):
                x=array.array("f");x.frombytes(chunk)
                if sys.byteorder!="little":x.byteswap()
                need(all(math.isfinite(v) for v in x),"nonfinite resample result")
                graph.write_arr(o,array.array("i",(round(max(-64,min(64,v))*32768) for v in x)))
    return {"frames":dest.stat().st_size//8,"sample_rate":FS,"channels":2,"backend":"ffmpeg/librubberband","desired_frames":round(src.stat().st_size/8/tempo),"duration_policy":"actual external output frames, no silent truncate"}
def mastering(src,dest,target,ceiling,san=False):
    import meter
    a=meter.analyze(src,2);lu=a["loudness_estimate_lufs"];need(lu is not None,"mastering needs measurable non-silent audio of at least 400ms")
    g=max(-24,min(24,target-lu))
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td)/"gain.raw"
        with open(src,"rb") as f,p.open("wb") as o:
            while b:=f.read(32768):graph.write_arr(o,array.array("i",(round(max(-16,min(16,v/32768*10**(g/20)))*32768) for v in graph.arr(b))))
        import studio
        r=studio.execute({"id":"master","op":"studio","source":"source","processor":"limit","params":{"ceiling_db":ceiling,"lookahead_ms":5,"release_ms":100}},{"source":p},dest,pathlib.Path(td),san)
    return {**r,"input_lufs_estimate":lu,"gain_db":g,"target_lufs":target,"peak_target_db":ceiling,"output_meter":meter.analyze(dest,2)}
def pack(recipe,dest):
    """Select ordered channels from local stereo raw renders, PCM multichannel WAV.
    Channel order is caller-defined (e.g. L,R,C,LFE,Ls,Rs); no inferred speaker mask."""
    channels=recipe["channels"];bits=recipe.get("bits",16);need(isinstance(channels,list) and 1<=len(channels)<=8 and bits in (16,24,32),"channel pack")
    files=[]
    try:
        for ch in channels:
            fields(ch,["path","channel"],["path","channel"]);p=local(ch["path"]);need(0<p.stat().st_size<=MAX*8 and p.stat().st_size%8==0,"raw input bounds")
            files.append((p.open("rb"),integer(ch["channel"],0,1,"raw channel")))
        with pathlib.Path(dest).open("xb") as f:
            with wave.open(f,"wb") as w:
                w.setnchannels(len(files));w.setsampwidth(bits//8);w.setframerate(FS);frames=0
                while True:
                    blocks=[graph.arr(f.read(32768))[c::2] for f,c in files];n=max(map(len,blocks))
                    if not n:break
                    data=bytearray()
                    for j in range(n):
                        for b in blocks:
                            v=(b[j] if j<len(b) else 0)<<(bits-16)
                            data.extend(max(-(1<<(bits-1)),min((1<<(bits-1))-1,v)).to_bytes(bits//8,"little",signed=True))
                    w.writeframesraw(data);frames+=n
        return {"frames":frames,"channels":len(files),"bits":bits,"channel_order":channels,"speaker_mask":"not encoded; ordered PCM"}
    finally:
        for f,_ in files:f.close()
def execute(n,refs,target,base,san=False):
    op=n["op"];cfg=target.with_suffix(".txt")
    if op=="audio":return decode(n["path"],target,n.get("decoder","pcm"),san,n.get("frames"),n.get("track",0))
    if op=="warp":
        src=refs[n["source"]];length=n["frames"];ip=src.stat().st_size//8;mp=n.get("map",[[0,0],[length,ip]]);p=n.get("pitch",[[0,0]])
        need(mp[-1][1]<=ip,"map outside source")
        cfg.write_text(f"{length} {len(mp)} {len(p)} {n.get('formant',0)}\n"+"".join(f"{x} {y}\n" for x,y in [*mp,*p]))
        return graph.run_fx(["--warp",src,target,2,cfg],san)
    if op=="soundfont":
        # Existing licensed SF2 parser; export common 16-bit sample data and zones.
        exe=graph.ROOT/"build"/("instrument_san" if san else "instrument")
        pcm=target.with_suffix(".sfraw");p=subprocess.run([str(exe),"--sf2-export",str(local(n["path"])),str(n.get("preset",0)),str(pcm)],capture_output=True,text=True,timeout=120,env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0") if san else None)
        need(p.returncode==0,p.stderr);info=json.loads(p.stdout);need(info["zones"],"empty SF2 preset")
        name="__sf2_pcm";rr=dict(refs);rr[name]=pcm
        regions=[{"source":name,**z,"attack":n.get("attack",0),"release":n.get("release",0)} for z in info["zones"]]
        q={**n,"regions":regions};paths,count=sample_plan(q,rr,cfg,san);return {**graph.run_fx(["--sample",target,cfg,*paths],san),"layers":count,"zones":len(regions)}
    if op=="sampler":
        paths,count=sample_plan(n,refs,cfg,san);return {**graph.run_fx(["--sample",target,cfg,*paths],san),"layers":count}
    if op=="rubberband":return rubberband(refs[n["source"]],target,n["tempo"],n["pitch"],n.get("formant",True))
    if op=="stretch_hq":
        if n["tempo"]==1 and n["pitch"]==0 and n.get("formant_semitones",0)==0:
            shutil.copyfile(refs[n["source"]],target);return {"frames":target.stat().st_size//8,"backend":"Signalsmith bypass","bypass":True}
        exe=graph.ROOT/"build/stretch"
        if not exe.is_file():
            r=subprocess.run(["sh",str(graph.ROOT/"build-stretch.sh")],capture_output=True,text=True,timeout=120);need(r.returncode==0,"optional C++ backend build: "+r.stderr[-1000:])
        r=subprocess.run([str(exe),str(refs[n["source"]]),str(target),str(n["tempo"]),str(n["pitch"]),str(int(n.get("formant",False))),str(n.get("formant_semitones",0))],capture_output=True,text=True,timeout=180)
        need(r.returncode==0,"Signalsmith: "+r.stderr[-1000:]);return json.loads(r.stdout)
    if op=="mastering":return mastering(refs[n["source"]],target,n["target_lufs"],n["peak_db"],san)
    if op=="network":
        kinds=["source","gain","lowpass","saturate","highpass","sum"]
        cfg.write_text(f"{n['frames']} {len(n['modules'])} {len(n['edges'])} {n['output']}\n"+"".join(f"{kinds.index(k)} {i} {p}\n" for k,i,p in n["modules"])+"".join(" ".join(map(str,e))+"\n" for e in n["edges"]))
        return graph.run_fx(["--network",target,cfg,*[refs[i] for i in n["inputs"]]],san)
    raise ValueError("unknown audio node")
def inspect(path,decoder="pcm"):
    """Analyze any supported local decoded source; bounded pitch trajectory,
    onset/loop candidates and per-channel spectral fingerprint."""
    import sample_tools,timbre_catalog,meter
    with tempfile.TemporaryDirectory() as td:
        base=pathlib.Path(td);raw=base/"in.raw";wav=base/"in.wav";info=decode(path,raw,decoder)
        # For extremely long input use streaming meter and a capped inspection segment.
        take=base/"segment.raw"
        with raw.open("rb") as f,take.open("wb") as o:o.write(f.read(min(raw.stat().st_size,FS*8*90)))
        export(take,wav);a,n,ch,rate=sample_tools.read(wav);result=sample_tools.analyze(wav)
        points=[];window=round(FS*.075);hop=max(2048,n//512)
        for at in range(0,max(1,n-window+1),hop):
            z=[(a[j]+a[j+1])*.5 for j in range(2*at,min(2*n,2*(at+window)),2)]
            hz,conf=sample_tools.pitch(z,FS);points.append({"frame":at,"f0_hz":hz,"confidence":conf,"midi":69+12*math.log2(hz/440) if hz else None})
        return {**info,"analysis_frames":n,"sample_analysis":result,"pitch_map":points,"meter":meter.analyze(raw,2),"spectral_fingerprint":[timbre_catalog.fingerprint(a[c::2]) for c in (0,1)]}
def export(raw,dest,bits=16):
    need(bits in (16,24,32),"export bit depth");dest=pathlib.Path(dest);width=bits//8
    with dest.open("xb") as out:
        with wave.open(out,"wb") as w,open(raw,"rb") as f:
            w.setnchannels(2);w.setsampwidth(width);w.setframerate(FS)
            while b:=f.read(32768):
                a=graph.arr(b);z=bytearray()
                for v in a:z.extend(max(-(1<<(bits-1)),min((1<<(bits-1))-1,v<<(bits-16))).to_bytes(width,"little",signed=True))
                w.writeframesraw(z)
    return {"frames":pathlib.Path(raw).stat().st_size//8,"bits":bits,"channels":2,"sample_rate":FS}
if __name__=="__main__":
    try:
        if sys.argv[1]=="decode":r=decode(sys.argv[2],sys.argv[3],sys.argv[4] if len(sys.argv)>4 else "pcm",frames=int(sys.argv[5]) if len(sys.argv)>5 else None,track=int(sys.argv[6]) if len(sys.argv)>6 else 0)
        elif sys.argv[1]=="export":r=export(sys.argv[2],sys.argv[3],int(sys.argv[4]) if len(sys.argv)>4 else 16)
        elif sys.argv[1]=="inspect":r=inspect(sys.argv[2],sys.argv[3] if len(sys.argv)>3 else "pcm")
        elif sys.argv[1]=="pack":r=pack(json.loads(pathlib.Path(sys.argv[2]).read_text()),sys.argv[3])
        else:raise ValueError("audio.py decode LOCAL_AUDIO NEW_RAW [pcm|ffmpeg] | export RAW NEW_WAV [16|24|32]")
        print(json.dumps(r))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
