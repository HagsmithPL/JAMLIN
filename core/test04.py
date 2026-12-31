#!/usr/bin/env python3
"""Structured autonomous integration tests for all exposed native engines/modes/effects.
Synthetic test signals and original single-note exercises only."""
import pathlib,subprocess,json,tempfile,math,array,sys,wave,struct,hashlib,shutil,os
import instrument as ins, graph
R=pathlib.Path(__file__).resolve().parent
def pcm(path,vals):
    a=array.array("i",vals)
    if sys.byteorder!="little":a.byteswap()
    path.write_bytes(a.tobytes())
def make_fixture(p):
    # Two sine-like original test samples with distinct harmonics for velocity zones.
    n=8192
    vals=[int(15000*math.sin(2*math.pi*220*i/44100))*(1 if i<5000 else 0) for i in range(n)]
    with wave.open(str(p/"sample.wav"),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(44100);f.writeframes(struct.pack("<"+"h"*len(vals),*vals))
    def ck(k,b):return k+struct.pack("<I",len(b))+b+(b"\0" if len(b)%2 else b"")
    def label(s):return s.encode().ljust(20,b"\0")
    def ph(name,program,bank,bag):return label(name)+struct.pack("<HHHIII",program,bank,bag,0,0,0)
    def sh(name,st,en,ls,le,root):return label(name)+struct.pack("<IIIIIBbHH",st,en,ls,le,44100,root,0,0,1)
    def gen(op,val):return struct.pack("<HH",op,val)
    vals2=[int(10000*math.sin(2*math.pi*440*i/44100)) for i in range(n)]
    samples=struct.pack("<"+"h"*(len(vals)+len(vals2)+46),*(vals+vals2+[0]*46))
    # Preset->one instrument; two nonoverlap velocity zones (0-63,64-127).
    sdta=ck(b"LIST",b"sdta"+ck(b"smpl",samples))
    pdta=ck(b"LIST",b"pdta"+b"".join([
        ck(b"phdr",ph("Test",0,0,0)+ph("EOP",0,0,1)),
        ck(b"pbag",struct.pack("<HHHH",0,0,1,0)),ck(b"pgen",gen(41,0)),
        ck(b"inst",label("Instrument")+struct.pack("<H",0)+label("EOI")+struct.pack("<H",2)),
        ck(b"ibag",struct.pack("<HHHHHH",0,0,3,0,6,0)),
        ck(b"igen",gen(44,63<<8)+gen(54,1)+gen(53,0)+gen(44,(127<<8)|64)+gen(54,1)+gen(53,1)),
        ck(b"shdr",sh("Low",0,n,512,4096,60)+sh("High",n,2*n,n+512,n+4096,60)+sh("EOS",2*n,2*n,2*n,2*n,60))
    ]))
    (p/"fixture.sf2").write_bytes(ck(b"RIFF",b"sfbk"+sdta+pdta))
def test():
    ins.build(True);desc=ins.describe();fx=graph.fx_description();out={"schema":"ai-instrument.test/0.4","checks":[],"native_description":desc,"fx_description":fx}
    def record(key,fn):
        try:result=fn();out["checks"].append({"id":key,"pass":True,"result":result})
        except Exception as e:out["checks"].append({"id":key,"pass":False,"error":getattr(e,"stderr",None) or str(e)})
        # incremental durable evidence in workspace
        (R/"test-progress.json").write_text(json.dumps(out,indent=2))
        print(key,out["checks"][-1]["pass"],file=sys.stderr,flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        p=pathlib.Path(tmp);make_fixture(p)
        def s(engine,patch=None,asset=None,matrix=None,note=60,vel=100):
            t={"id":"test","engine":engine,"notes":[[0,11025,note,vel]],"adsr":[5,80,700,100]}
            if patch is not None:t["patch"]=patch
            if asset:t["asset"]=asset
            if matrix:t["matrix"]=matrix
            return {"schema":ins.SCHEMA_VERSION,"sample_rate":44100,"duration_frames":44100,"tracks":[t]}
        def render_case(key,score,nonzero=True):
            r=ins.render(score,p/(key+"-normal"))
            q=ins.render(score,p/(key+"-san"),san=True)
            a=r["stems"][0];b=q["stems"][0]
            if nonzero:assert a["nonzero_frames"]>0,key+" silence"
            # Float host variations permissible at tiny precision; report rather than mask.
            same=a["sha256"]==b["sha256"]
            if not same:
                aa=ins.array.array("i");bb=ins.array.array("i");aa.frombytes((p/(key+"-normal")/"stem-00.raw").read_bytes());bb.frombytes((p/(key+"-san")/"stem-00.raw").read_bytes())
                delta=max(abs(x-y) for x,y in zip(aa,bb));assert delta<=5,("parity",delta)
            else:delta=0
            return {"peak_raw":a["peak_raw"],"nonzero":a["nonzero_frames"],"hash":a["sha256"],"sanitizer_parity_max_raw_delta":delta}
        for e in desc["engines"][:11]:
            record("engine."+e["id"],lambda e=e:render_case("engine-"+e["id"],s(e["id"],note=36 if e["id"]=="drum" else 60)))
        cr=next(x for x in desc["engines"] if x["id"]=="creative")
        for i,name in enumerate(cr["params"][0]["choices"]):
            key=f"creative.{i:02d}.{name}"
            record(key,lambda i=i,key=key:render_case(key,s("creative",{"0":i})))
        for mode in range(4):
            key=f"asset.wav.{mode}";asset={"path":str(p/"sample.wav"),"type":"wav","root":60}
            record(key,lambda mode=mode,key=key,asset=asset:render_case(key,s("asset",{"0":mode,"3":2},asset)))
        for vel in [30,110]:
            key=f"asset.sf2.{vel}"
            record(key,lambda key=key,vel=vel:render_case(key,s("asset",{"0":4}, {"path":str(p/"fixture.sf2"),"type":"sf2","preset":0},vel=vel)))
        record("matrix.custom",lambda:render_case("matrix.custom",s("creative",{"0":22},matrix={"ratios_milli":[1000,2000,3000,4000,5000,6000],"waves":[0,1,2,0,0,0],"carriers_milli":[1000,300,0,0,0,0],"routes_milli":[400 if i in (1,8,14) else 0 for i in range(36)]})))
        for x in [1,2,3]:
            record(f"phys.mode.{x}",lambda x=x:render_case(f"phys.mode.{x}",s("phys",{"0":x})))
        # All 32 six-op algorithms, on a chosen nonzero patch; run both builds.
        for alg in range(1,33):
            record(f"fm6.alg.{alg}",lambda alg=alg:render_case(f"fm6.alg.{alg}",s("fm6",{"0":alg})))
        # all kit lanes, eight distinct generated percussion notes.
        for note in [36,38,39,42,46,45,37,56]:
            record(f"drum.note.{note}",lambda note=note:render_case(f"drum.note.{note}",s("drum",note=note)))
        # Synthesizer inputs for effects are original sine + deterministic impulses.
        n=22050
        src=p/"input.raw";side=p/"side.raw";ir=p/"ir.raw"
        vals=[int(9500*math.sin(2*math.pi*220*i/44100)+2500*math.sin(2*math.pi*1313*i/44100)) if i<16000 else 0 for i in range(n)]
        pcm(src,[v for x in vals for v in (x,int(x*.8))])
        pcm(side,[int(12000*math.sin(2*math.pi*(300 if i<10000 else 900)*i/44100)) for i in range(n) for c in range(2)])
        pcm(ir,[v for i in range(1500) for v in ((16384 if i in (0,600) else 0), (16384 if i in (0,800) else 0))])
        for e in fx["effects"]:
            def effect(e=e):
                key=e["id"];a=p/(key+".raw");b=p/(key+"-san.raw");par=[20000]*len(e["params"])
                if key=="delay":par=[5000,20000,0]
                if key=="dynamics":par=[1000,29000,0,32767]
                if key=="deess":par=[0,0,32767,32767]
                if key=="gate":par=[32767,32767,10000,32767]
                optional=["--side",ir if key=="convolve" else side] if key in ("convolve","vocoder","dynamics") else []
                r=graph.run_fx([key,2,src,a,*par,*optional]);q=graph.run_fx([key,2,src,b,*par,*optional],True)
                assert r["nonzero_samples"]>0,"silent"
                assert a.stat().st_size==r["frames"]*8,"frames"
                ha=hashlib.sha256(a.read_bytes()).hexdigest();hb=hashlib.sha256(b.read_bytes()).hexdigest()
                delta=0
                if ha!=hb:
                    aa=graph.arr(a.read_bytes());bb=graph.arr(b.read_bytes());delta=max(abs(x-y) for x,y in zip(aa,bb));assert delta<=8,("parity",delta)
                assert a.read_bytes()!=src.read_bytes(), "effect unchanged on fixture"
                return {**r,"changed":a.read_bytes()!=src.read_bytes(),"sanitizer_parity_max_raw_delta":delta,"sha256":ha}
            record("fx."+e["id"],effect)
        def graph_check():
            score=s("analog");score["tracks"].append({"id":"key","engine":"fm6","notes":[[0,11025,48,100]]})
            score["graph"]={"nodes":[{"id":"fxbus","op":"effect","source":"test","effect":"room","params":[]},{"id":"side","op":"effect","source":"key","effect":"dynamics","params":[15000,25000,0,32767],"side":"test"},{"id":"mix","op":"mix","inputs":[{"source":"test","gain_db":-6,"pan":-.5},{"source":"fxbus","gain_db":-8},{"source":"side","pan":.5}]},{"id":"master","op":"effect","source":"mix","effect":"master","params":[16000,16000,28000,32767]}],"output":"master"}
            a=ins.render(score,p/"graph",True);b=ins.render(score,p/"graph-san",True,san=True)
            assert a["graph"]["frames"]==b["graph"]["frames"];assert (p/"graph"/"master.raw").read_bytes()==(p/"graph-san"/"master.raw").read_bytes()
            return a["graph"]
        record("graph.parallel_sidechain_stereo",graph_check)
        def tempo():
            a=p/"tempo-short.raw";b=p/"tempo-long.raw"
            x=graph.run_fx(["delay",2,src,a,1000,16000,32767,"--tempo",120],True)
            y=graph.run_fx(["delay",2,src,b,1000,16000,32767,"--tempo",240],True)
            assert x["nonzero_samples"] and y["nonzero_samples"] and a.read_bytes()!=b.read_bytes()
            return {"bpm":[120,240]}
        record("fx.delay.tempo",tempo)
        def freeze():
            a=p/"freeze.raw";x=graph.run_fx(["spectral",2,src,a,0,20000,20000,32767],True)
            assert x["nonzero_samples"] and a.read_bytes()!=src.read_bytes()
            return x
        record("fx.spectral.freeze",freeze)
        def metering():
            import meter
            x=meter.analyze(src,2);assert x["loudness_estimate_lufs"] is not None and x["correlation"]>.99
            return x
        record("analysis.meter",metering)
        def allengines():
            score={"schema":ins.SCHEMA_VERSION,"sample_rate":44100,"duration_frames":88200,"tracks":[]}
            for i,e in enumerate(desc["engines"]):
                t={"id":e["id"],"engine":e["id"],"notes":[[0,22050,36 if e["id"]=="drum" else 60,100]]}
                if e["id"]=="asset":t["asset"]={"path":str(p/"sample.wav"),"type":"wav"}
                score["tracks"].append(t)
            r=ins.render(score,p/"ensemble")
            assert all(x["nonzero_frames"] for x in r["stems"])
            diffs=[]
            for j in range(len(score["tracks"])):
                solo=ins.render(score,p/f"solo-{j}",solo=j)
                if solo["stems"][0]["sha256"]!=r["stems"][j]["sha256"]:diffs.append(j)
            assert not diffs,diffs
            return {"tracks":r["tracks"],"max_voices":r["max_voices"],"seconds":r["seconds"],"realtime_factor":r["realtime_factor"],"isolation":len(score["tracks"])}
        record("native.all_engine_isolation",allengines)
        def stress():
            score={"schema":ins.SCHEMA_VERSION,"sample_rate":44100,"duration_frames":132300,"tracks":[]}
            for j,e in enumerate(desc["engines"]):
                t={"id":e["id"],"engine":e["id"],"notes":[[0,88200,36+k,80] for k in range(16)],"adsr":[5,80,700,100]}
                if e["id"]=="asset":t["asset"]={"path":str(p/"sample.wav"),"type":"wav"};t["patch"]={"3":2}
                score["tracks"].append(t)
            a=ins.render(score,p/"stress-normal",metrics=False);b=ins.render(score,p/"stress-san",san=True,metrics=False)
            assert a["max_voices"]>=len(score["tracks"])*16-1
            return {"tracks":a["tracks"],"peak_active":a["max_voices"],"hold_seconds":2,"native_seconds":a["seconds"],"realtime_factor":a["realtime_factor"],"sanitizer_max_voices":b["max_voices"]}
        record("native.multi_engine_stress",stress)
        def wg():
            import wavegen
            f=p/"wave-table.wav";wavegen.generate({"frames":512,"partials":[[1,0.7,0],[3,0.25,.2],[5,.15,0]]},f)
            return render_case("wavegen",s("asset",{"0":3}, {"type":"wav","path":str(f)}))
        record("wavegen.user_table",wg)
        def baseline():
            score={"schema":ins.SCHEMA_VERSION,"sample_rate":44100,"duration_frames":44100,"tracks":[{"id":"test","engine":"analog","patch":{"0":3,"4":127},"notes":[[0,22050,69,80]]}]}
            r=ins.render(score,p/"baseline")
            assert r["stems"][0]["sha256"]=="157b045023031657bd4253d2468a6e1d0c4c82acb86eeae8f3a10322dce47f73"
            return r["stems"][0]["sha256"]
        record("baseline.0.3_regression",baseline)
        def automation():
            score=s("analog",{"4":100});a=ins.render(score,p/"auto-before")
            score["tracks"][0]["automation"]=[[2048,4,10],[8192,4,110]]
            b=ins.render(score,p/"auto-after");c=ins.render(score,p/"auto-san",san=True)
            assert a["stems"][0]["sha256"]!=b["stems"][0]["sha256"]==c["stems"][0]["sha256"]
            return {"base":a["stems"][0]["sha256"],"automated":b["stems"][0]["sha256"]}
        record("parameter.automation",automation)

        # Test invalid asset and invalid parameter rejection before native output commits.
        def bad():
            try:ins.render(s("asset",asset={"path":str(p/"missing.wav"),"type":"wav"}),p/"invalid")
            except ValueError:assert not (p/"invalid").exists();return True
            raise AssertionError("missing asset accepted")
        record("invalid_asset",bad)
        for name in ["instrument","fx"]:
            exe=R/"build"/name;stripped=p/(name+"-stripped");shutil.copy(exe,stripped);subprocess.run(["strip",str(stripped)],check=True);out.setdefault("binary_size_bytes",{})[name]={"unstripped":exe.stat().st_size,"stripped":stripped.stat().st_size}
    out["passed"]=all(x["pass"] for x in out["checks"]);out["pass_count"]=sum(x["pass"] for x in out["checks"]);out["check_count"]=len(out["checks"])
    return out
if __name__=="__main__":
    r=test();print(json.dumps(r,indent=2));sys.exit(0 if r["passed"] else 1)
