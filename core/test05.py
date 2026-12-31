"""New integration evidence; run alongside test04 and original baseline."""
import array,json,math,pathlib,random,tempfile,subprocess,sys,hashlib,statistics,wave,shutil
import instrument as ins,graph,voice,sample_tools,music,control,test04
ROOT=pathlib.Path(__file__).resolve().parent
FS=44100
def score(t,frames=44100):return {"schema":ins.SCHEMA_VERSION,"sample_rate":FS,"duration_frames":frames,"tracks":[t]}
def raw(path,a):test04.pcm(path,a)
def data(path,ch=1):return graph.arr(path.read_bytes())[::ch]
def hz(a,lo,hi):
    # Direct period correlation, evaluated at candidate integer frequency.
    x=a[::4];n=len(x);return max(range(lo,hi+1),key=lambda f:sum(x[i]*math.sin(2*math.pi*f*i*4/FS) for i in range(n))**2+sum(x[i]*math.cos(2*math.pi*f*i*4/FS) for i in range(n))**2)
def test(build=True):
    if build:ins.build(True)
    result={"schema":"ai-instrument.test/0.5","checks":[],"host":"x86_64 Linux offline; ASan/UBSan where noted"}
    def record(id,fn):
        try:r=fn();d={"id":id,"pass":True,"result":r}
        except Exception as e:d={"id":id,"pass":False,"error":getattr(e,"stderr",None) or repr(e)}
        result["checks"].append(d);print(id,d["pass"],file=sys.stderr,flush=True)
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td)
        sine=[round(11000*math.sin(2*math.pi*220*i/FS)) for i in range(FS)]
        src=p/"sine.raw";raw(src,sine);stereo=p/"stereo.raw";raw(stereo,[v for i,x in enumerate(sine) for v in (x,round(x*.8+1500*math.sin(2*math.pi*4200*i/FS)))])
        target=p/"notes.txt";target.write_text("0 60\n22050 67\n")
        def pitch_targets():
            a=p/"tuned.raw";b=p/"tuned-san.raw";args=["tune",1,src,a,0,32767,0,32767,"--targets",target]
            graph.run_fx(args);args[3]=b;graph.run_fx(args,True)
            x=data(a);h=[hz(x[5000:18000],245,280),hz(x[26500:40000],375,410)]
            assert abs(h[0]-261.63)<2 and abs(h[1]-392)<2,h
            delta=max(abs(u-v) for u,v in zip(x,data(b)));assert delta<=8,delta
            return {"target_midi":[60,67],"estimated_hz":h,"sanitizer_max_delta":delta}
        record("vocal.pitch_targets",pitch_targets)
        def bypass():
            rng=random.Random(53);a=[rng.randrange(-11000,11001) for _ in range(22050)]
            s=p/"unvoiced.raw";o=p/"unvoiced-out.raw";raw(s,a);graph.run_fx(["tune",1,s,o,0,32767,0,32767],True)
            assert s.read_bytes()==o.read_bytes();return {"identical_frames":len(a)}
        record("vocal.unvoiced_bypass",bypass)
        def quantized():
            a=p/"quantized-in.raw";b=p/"quantized-out.raw";raw(a,[round(10000*math.sin(2*math.pi*238*i/FS)) for i in range(22050)])
            graph.run_fx(["tune",1,a,b,0,32767,0,32767,"--scale",1<<9],True)
            h=hz(data(b)[5000:18000],205,245);assert abs(h-220)<=2,h
            return h
        record("vocal.scale_mask",quantized)
        def formant():
            a=p/"formant.raw";graph.run_fx(["formant",2,stereo,a,31000,14000,32767,32767],True)
            assert a.read_bytes()!=stereo.read_bytes();h=hz(data(a,2)[5000:18000],205,235);assert h==220,h;return h
        record("vocal.formant_keeps_f0",formant)
        def phonemes():
            notes=[];phones=[];dur=3840
            for i,s in enumerate(voice.PHONES):notes.append([i*dur,dur-512,60,90]);phones.append([i*dur,s])
            t={"id":"ph","engine":"phoneme","notes":notes,"phonemes":phones,"adsr":[1,10,1000,3]}
            sc=score(t,(len(notes)+1)*dur);r=ins.render(sc,p/"ph");s=ins.render(sc,p/"ph-san",san=True)
            assert r["stems"][0]["sha256"]==s["stems"][0]["sha256"]
            a=data(p/"ph/stem-00.raw");features=[]
            for i,sym in enumerate(voice.PHONES):
                x=a[i*dur+(128 if sym in voice.STOPS else 1000):i*dur+(1000 if sym in voice.STOPS else 2800)];rms=math.sqrt(sum(v*v for v in x)/len(x));zcr=sum((a<0)!=(b<0) for a,b in zip(x,x[1:]))/(len(x)-1)
                features.append({"phone":sym,"rms_raw":rms,"zero_crossing_rate":zcr})
            assert all(f["rms_raw"]>5 for f in features[:-1]),features
            assert features[-1]["rms_raw"]==0,features[-1]
            return features
        record("vocal.all_phonemes",phonemes)
        def bend():
            t={"id":"bend","engine":"phoneme","notes":[[0,39000,57,100]],"automation":[[22048,8,192]],"adsr":[1,10,1000,10]}
            ins.render(score(t),p/"bend",san=True);a=data(p/"bend/stem-00.raw");h=[hz(a[5000:18000],205,235),hz(a[27000:38000],425,455)]
            assert h==[220,440],h;return h
        record("vocal.pitch_bend",bend)
        def bank():
            path=p/"bank.wav";r=sample_tools.bank({"frames":256,"tables":[[[1,1,0]],[[1,.1,0],[5,1,0]]]},path)
            t={"id":"bank","engine":"asset","patch":{"0":5,"5":0},"asset":r["asset"],"notes":[[0,39000,57,95]],"automation":[[22048,5,127]],"adsr":[1,10,1000,10]}
            ins.render(score(t),p/"bank-render",san=True);a=data(p/"bank-render/stem-00.raw")
            z=[sum((u<0)!=(v<0) for u,v in zip(x,x[1:])) for x in (a[5000:18000],a[26000:39000])]
            assert z[1]>z[0]*3,z;return {"cycles":2,"zero_crossings":z}
        record("sound.wavetable_bank_scan",bank)
        def samples():
            s=p/"fixture.wav";sample_tools.write(s,sine,1,FS);a=sample_tools.analyze(s);assert abs(a["f0_hz"]-220)<2,a
            assert a["midi_root"]==57 and a["loop_candidates"];o=p/"slice.wav";r=sample_tools.slice_wav(s,o,100,1000);assert r["frames"]==900
            # Pitch-bend a looping WAV sample (MIDI root from analysis).
            t={"id":"sample","engine":"asset","asset":{"path":str(s),"type":"wav","root":57},"patch":{"3":2},"notes":[[0,39000,57,100]],"automation":[[22048,8,192]],"adsr":[1,10,1000,10]}
            ins.render(score(t),p/"samplebend",san=True);x=data(p/"samplebend/stem-00.raw");h=hz(x[27000:38000],425,455);assert h==440,h
            return {"analysis":a,"slice_frames":900,"live_pitch_hz":h}
        record("sample.local_analysis_and_pitch",samples)
        def all_fx_auto():
            report=[];errors=[];ir=p/"ir.raw";raw(ir,[16384 if i==0 else 5000 if i==100 else 0 for i in range(512) for c in range(2)])
            for e in graph.fx_description()["effects"]:
                mask=e["automation_mask"];key=e["id"]
                if not mask:continue
                pars=[18000]*len(e["params"]);pars[-1]=26000
                if key=="tune":pars=[0,32767,0,32767]
                if key=="dynamics":pars=[1000,29000,0,32767]
                if key=="deess":pars=[0,0,32767,32767]
                if key=="gate":pars=[30000,32767,20000,32767]
                if key=="delay":pars=[5000,20000,0]
                if key=="utility":pars=[1000,1000,0,32767]
                # Select explicit wet lane for original FX, meaningful first lane for Pendel.
                k=3 if e["source"]!="pendel" and mask&8 else next(i for i in range(len(pars)) if mask&(1<<i))
                a=p/f"fx-{key}-a.raw";b=p/f"fx-{key}-b.raw";auto=p/f"fx-{key}-a.txt"
                auto.write_text(f"0 {k} {pars[k]}\n11025 {k} 0\n33075 {k} 32767\n")
                opt=["--side",ir] if key=="convolve" else ["--side",stereo] if key=="vocoder" else []
                if key=="tune":opt+=["--targets",target]
                graph.run_fx([key,2,stereo,a,*pars,*opt]);graph.run_fx([key,2,stereo,b,*pars,*opt,"--automation",auto],True)
                if a.read_bytes()==b.read_bytes():errors.append(key)
                report.append({"id":key,"automated_index":k})
            assert not errors,errors
            return report
        record("fx.automation_all_supported_nodes",all_fx_auto)
        def composition():
            # All notes here are original simple test material, not a reference song.
            t=voice.track([[0,11025,60,95,["S","A","M","A"]],[15000,11025,64,95,["Y","E","A"]]])
            s=score(t);s["tracks"].append({"id":"bass","engine":"creative","patch":{"0":9},"notes":[[0,6000,36,100],[11025,6000,43,100]]})
            s["graph"]={"nodes":[{"id":"high","op":"effect","source":"vocal","effect":"tune","targets":[[0,67],[15000,71]],"params":[0,32767,1000,32767]},{"id":"shape","op":"effect","source":"high","effect":"formant","automation":[[0,0,16000],[16000,0,26000]],"params":[16000,12000,24000,32767]},{"id":"delay","op":"effect","source":"vocal","effect":"delay","params":[5000,15000,26000],"automation":[[0,1,5000],[12000,1,29000]],"tempo":128},{"id":"mix","op":"mix","inputs":[{"source":"vocal","gain_db":-8},{"source":"shape","gain_db":-12,"pan":.5,"level_curve":[[0,0],[10000,1]]},{"source":"delay","gain_db":-16,"pan_curve":[[0,-.5],[33000,.5]]},{"source":"bass","gain_db":-10}]},{"id":"master","op":"effect","source":"mix","effect":"limiter","params":[28000,0,16000,32767]}],"output":"master"}
            r=ins.render(s,p/"song",True,san=True);assert r["graph"]["meter"]["frames"]>0 if "frames" in r["graph"]["meter"] else r["graph"]["frames"]>0;return {"nodes":len(r["graph"]["nodes"]),"frames":r["graph"]["frames"],"meter":r["graph"]["meter"]}
        record("graph.unified_vocal_harmony_fx",composition)
        def theory():
            assert music.chord(60,"minor7",1)==[63,67,70,72]
            assert music.scale(60,"major",60,72)==[60,62,64,65,67,69,71,72]
            q=music.compile_beats({"bpm":120,"beats":4,"swing":"1/3","tracks":[{"id":"a","engine":"analog","beat_notes":[["1/2","1/4",60,90],[1,"1/2",64,90]]}]})
            ins.compile_score(q,ins.describe());assert q["tracks"][0]["notes"][0][0]==14700
            # Ensure actual patch recipe indices and IDs validate descriptor bounds.
            desc={e["id"]:e for e in ins.describe()["engines"]};checked=0
            effects={x["id"] for x in graph.fx_description()["effects"]}
            for role,recipes in music.knowledge()["roles"].items():
                for rec in recipes:
                    eng=desc[rec["engine"]]
                    for k,v in rec.get("patch",{}).items():d=eng["params"][int(k)];assert d["min"]<=v<=d["max"],(role,rec,k,v)
                    checked+=1
            for g in music.knowledge()["genre_priors"]:assert set(g["processing"])<=effects
            return {"recipes":checked,"genre_priors":len(music.knowledge()["genre_priors"])}
        record("knowledge.symbolic_and_descriptor_validation",theory)
        if shutil.which("ffmpeg"):
            def tts():
                a=p/"speech.wav";r=voice.speech("A tiny instrument with a big voice.",a);assert r["frames"]>1000;return r
            record("voice.optional_flite",tts)
        else:result["optional_flite"]="not installed"
        def invalid():
            e={"id":"fx","op":"effect","effect":"stretch","source":"a","automation":[[0,0,1]]}
            try:graph.validate_graph({"nodes":[e],"output":"fx"},["a"],graph.fx_description()["effects"])
            except ValueError:return True
            raise AssertionError("unsupported automation accepted")
        record("control.invalid_automation_rejected",invalid)
    result["pass_count"]=sum(x["pass"] for x in result["checks"]);result["check_count"]=len(result["checks"]);result["passed"]=result["pass_count"]==result["check_count"]
    return result
if __name__=="__main__":
    r=test();print(json.dumps(r,indent=2));sys.exit(0 if r["passed"] else 1)
