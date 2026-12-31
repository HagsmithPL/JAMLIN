"""0.10 independent synthetic and original-symbolic validation."""
import array,math,json,pathlib,sys,tempfile,subprocess,statistics,struct,copy,wave,shutil
import studio,graph,meter,compose,instrument,midi_io,control,transcribe
FS=44100
def raw(p,fn,n=FS):
    a=array.array("i")
    for i in range(n):
        v=fn(i);v=v if isinstance(v,tuple) else (v,v);a.extend(round(x*32768) for x in v)
    with p.open("wb") as f:graph.write_arr(f,a)
    return p
def read(p,c=0):return [v/32768 for v in graph.arr(p.read_bytes())[c::2]]
def rms(v):return math.sqrt(sum(x*x for x in v)/len(v))
def tone(v,f):return 2*abs(sum(x*complex(math.cos(-2*math.pi*f*i/FS),math.sin(-2*math.pi*f*i/FS)) for i,x in enumerate(v)))/len(v)
def near(x,y,eps):assert abs(x-y)<=eps,(x,y,eps)
def test():
    checks=[]
    def ck(id,fn):
        try:e=fn();checks.append({"id":"studio."+id,"pass":True,"evidence":e})
        except Exception as e:checks.append({"id":"studio."+id,"pass":False,"error":repr(e)})
        print(checks[-1]["id"],checks[-1]["pass"],file=sys.stderr,flush=True)
    with tempfile.TemporaryDirectory() as d:
        base=pathlib.Path(d);seq=0
        sin=lambda i,f=1000,a=.3:a*math.sin(2*math.pi*i*f/FS)
        src=raw(base/"tone.raw",lambda i:sin(i),FS*4);short=raw(base/"short.raw",lambda i:sin(i),FS//2)
        impulse=raw(base/"impulse.raw",lambda i: .7 if i==0 else 0,FS*2)
        side=raw(base/"side.raw",lambda i:sin(i,3600,.5),FS//2)
        def fx(proc,params=None,x=short,aut=None,side=None,side2=None,san=True):
            nonlocal seq
            seq+=1;out=base/f"o{seq}.raw";n={"id":"test","op":"studio","source":"src","processor":proc,"params":params or {}}
            refs={"src":x}
            if aut:n["automation"]=aut
            if side:n["side"]="side";refs["side"]=side
            if side2:n["side2"]="side2";refs["side2"]=side2
            studio.validate(n,refs.keys());r=studio.execute(n,refs,out,base,san)
            assert out.stat().st_size==x.stat().st_size,(proc,r)
            return out,r
        def met():
            m=meter.analyze(src,2);near(m["integrated_lufs"],20*math.log10(.3),.12);assert m["shortterm_lufs"] is not None and m["lra_lu"] is not None
            # Compare to independent FFmpeg ebur128 if installed (no music).
            if shutil.which("ffmpeg"):
                p=subprocess.run(["ffmpeg","-hide_banner","-nostdin","-f","s32le","-ar","44100","-ac","2","-i",str(src),"-af","volume=65536,ebur128=peak=true","-f","null","-"],capture_output=True,text=True)
                # Q15 raw interpreted as s32 then multiplied by 65536.
                import re
                z=re.findall(r"I:\s*(-?[0-9.]+) LUFS",p.stderr);assert z;near(m["integrated_lufs"],float(z[-1]),.15)
            return m
        ck("r128_known_stereo_tone",met)
        def silence():
            q=raw(base/"silence.raw",lambda i:0,FS*4);m=meter.analyze(q,2);assert m["integrated_lufs"] is None and m["true_peak_dbtp"]<=-200;return m["qualified"]
        ck("meter_silence",silence)
        def compare():
            q=raw(base/"quiet.raw",lambda i:sin(i,1000,.15),FS*4);r=meter.ab(src,q,base/"ab")
            near(r["b_gain_db_to_match_a"],6.0206,.03);near(r["matched_a"]["integrated_lufs"],r["matched_b"]["integrated_lufs"],.01);return r["b_gain_db_to_match_a"]
        ck("level_matched_AB",compare)
        def compressor():
            o,_=fx("compress",{"threshold_db":-20,"ratio":4,"knee_db":0,"attack_ms":2,"release_ms":100,"detector":0,"side_hp_hz":0},src);ratio=rms(read(o)[-FS:])/rms(read(src)[-FS:]);expect=10**(-(.75*(20*math.log10(.3)+20))/20);near(ratio,expect,.04);return {"gain":ratio,"expected":expect}
        ck("compress_static_curve",compressor)
        def sidechain():
            a,_=fx("compress",{"threshold_db":-24,"ratio":8,"attack_ms":1,"detector":0,"side_hp_hz":0},side=side)
            b,_=fx("compress",{"threshold_db":-24,"ratio":8,"attack_ms":1,"detector":0,"side_hp_hz":0})
            assert rms(read(a)[-10000:])<rms(read(b)[-10000:])*.8;return "external side chain causes extra reduction"
        ck("compress_sidechain",sidechain)
        def gate():
            a,_=fx("compress",{"mode":1,"threshold_db":-5,"ratio":10,"attack_ms":1,"release_ms":20,"side_hp_hz":0,"detector":0})
            assert rms(read(a)[-10000:])<rms(read(short)[-10000:])*.1;return "downward expansion"
        ck("expander_gate",gate)
        def limiting():
            x=raw(base/"intersample.raw",lambda i:.91*math.sin(math.pi*i/2+math.pi/4),FS)
            a,_=fx("limit",{"ceiling_db":-3,"input_db":6},x)
            m=meter.analyze(a,2);assert m["true_peak_dbtp"]<=-2.999;assert m["peak_dbfs"]>-12;return m["true_peak_dbtp"]
        ck("true_peak_ceiling",limiting)
        def eq():
            o,_=fx("equalizer",{"b1_type":1,"b1_hz":1000,"b1_q":1,"b1_db":6},src);a=tone(read(o)[-FS:],1000);near(a/.3,10**(.3),.025);return a
        ck("eq_bell_response",eq)
        def eqms():
            o,_=fx("equalizer",{"b1_type":1,"b1_channel":4,"b1_hz":1000,"b1_db":-12},src);assert max(abs(a-b) for a,b in zip(read(o),read(src)))<2/32768;return "center-only signal unaffected by side EQ"
        ck("EQ_mid_side",eqms)
        def dyn_eq():
            params={"b1_type":1,"b1_hz":1000,"b1_db":0,"b1_dynamic_db":-12,"b1_threshold_db":-35,"b1_attack_ms":2}
            o,_=fx("equalizer",params,src);assert rms(read(o)[-FS:])<.5*rms(read(src)[-FS:]);return "dynamic notch"
        ck("dynamic_EQ",dyn_eq)
        def eqauto():
            o,_=fx("equalizer",{"b1_type":1,"b1_hz":1000},src,{"b1_db":[[0,0],[FS*2,12]]});a=read(o);near(tone(a[-FS:],1000)/.3,10**.6,.05);return "named dB automation"
        ck("EQ_automation",eqauto)
        def multi():
            inp=raw(base/"triple.raw",lambda i:sin(i,90,.1)+sin(i,900,.1)+sin(i,7000,.1),FS*2)
            o,_=fx("multiband",{k+"_ratio":1 for k in ("low","mid","high")},inp);a=read(o)[-FS:]
            gains=[tone(a,f)/.1 for f in (90,900,7000)]
            assert all(abs(g-1)<.025 for g in gains),gains;return gains
        ck("phase_coherent_multiband",multi)
        def multi2():
            inp=raw(base/"bass.raw",lambda i:sin(i,90,.3)+sin(i,7000,.08),FS*2)
            o,_=fx("multiband",{"low_threshold_db":-30,"low_ratio":8,"mid_ratio":1,"high_ratio":1},inp);a=read(o)[-FS:]
            assert tone(a,90)<.15 and tone(a,7000)>.065;return [tone(a,90),tone(a,7000)]
        ck("band_independent_compression",multi2)
        def color():
            o,_=fx("color",{"drive_db":18,"oversample":4,"tone_hz":20000},short)
            a=read(o);assert rms(a)>rms(read(short))*1.5;assert tone(a[-10000:],3000)>.01;return {"rms":rms(a)}
        ck("oversampled_color",color)
        def alias():
            x=raw(base/"high.raw",lambda i:sin(i,10000,.7),FS)
            a,_=fx("color",{"drive_db":16,"oversample":1,"tone_hz":20000},x)
            b,_=fx("color",{"drive_db":16,"oversample":4,"tone_hz":20000},x)
            # 3rd harmonic alias at 14100 Hz; exact test frequency over one second minus 0.1s.
            a=read(a)[4410:-4410];b=read(b)[4410:-4410];aa=tone(a,14100);bb=tone(b,14100);assert bb<aa*.75,(aa,bb);return [aa,bb]
        ck("alias_reduction",alias)
        def wet():
            for p in studio.S:
                if p=="impulse_morph":continue
                o,_=fx(p,{"mix":0},short,side=side if p=="vocoder" else None)
                assert o.read_bytes()==short.read_bytes(),p
            return len(studio.S)-1
        ck("all_exact_static_bypasses",wet)
        def delayed():
            o,_=fx("mod_delay",{"left_ms":50,"right_ms":75,"depth_ms":0,"feedback":0,"low_hz":0,"high_hz":20000},impulse);aa=read(o);bb=read(o,1)
            assert max(range(4000),key=lambda i:abs(aa[i]))==2205;assert abs(max(range(4000),key=lambda i:abs(bb[i]))-3308)<=1;return "separate time-aligned stereo taps"
        ck("stereo_delay_time",delayed)
        def space():
            o,_=fx("space",{"decay_s":1.2},impulse);a=read(o);b=read(o,1)
            assert rms(a[2000:20000])>1e-5 and rms(a[60000:])<rms(a[3000:20000]);assert a!=b;return {"early":rms(a[3000:20000]),"late":rms(a[60000:])}
        ck("FDN_decay_and_stereo",space)
        def grain():
            o,_=fx("grains",{"position_ms":0,"scatter_ms":0,"pitch_st":12,"density_hz":50,"size_ms":80},src)
            a=read(o)[-FS:];assert tone(a,2000)>tone(a,1000)*2;return [tone(a,1000),tone(a,2000)]
        ck("granular_pitch",grain)
        def spectrum():
            o,_=fx("spectrum",{"freeze":0,"morph":1},short,side=side)
            a=read(o)[6000:-4000];assert rms(a)>1e-5;assert o.read_bytes()!=short.read_bytes();return "STFT side spectral morph"
        ck("spectral_morph",spectrum)
        def shift():
            o,_=fx("shift",{"hz":300},src);a=read(o)[-FS:];assert max(tone(a,1300),tone(a,700))>.25 and tone(a,1000)<.01;return [tone(a,1300),tone(a,700)]
        ck("single_sideband_shift",shift)
        def spatial():
            x=raw(base/"anti.raw",lambda i:(sin(i,50),-sin(i,50)),FS);o,_=fx("stereo",{"width":1,"mono_below_hz":200},x);assert rms(read(o)[10000:])<.11*rms(read(x)[10000:]);return "bass mono control"
        ck("stereo_mono_bass",spatial)
        def other():
            for proc,params in [("tape",{}),("transients",{"attack_db":10}),("grains",{"freeze":1,"anchor":.2,"reverse":1}),("spectrum",{"freeze":1,"phase_scatter":.3})]:
                o,_=fx(proc,params,short);assert rms(read(o))>1e-5 and o.read_bytes()!=short.read_bytes(),proc
            return "tape, transient, reverse/frozen grain, spectral freeze"
        ck("creative_processors",other)
        def ir():
            ir1=raw(base/"ir1.raw",lambda i:1 if not i else 0,128);ir2=raw(base/"ir2.raw",lambda i:.5 if not i else 0,128)
            o,_=fx("impulse_morph",{"morph":.5},short,side=ir1,side2=ir2);near(rms(read(o))/rms(read(short)),.75,.002);return "two aligned IR responses"
        ck("dynamic_IR",ir)
        def mod():
            pts=control.envelope(short,20,2000,step=441,threshold_db=-50,ceiling_db=0);assert all(20<=v<=2000 for _,v in pts);assert len(pts)==50
            o,_=fx("equalizer",{"b1_type":1,"b1_db":6},short,{"b1_hz":pts});assert o.stat().st_size==short.stat().st_size;return len(pts)
        ck("audio_reactive_automation",mod)
        def donated():
            o,_=fx("air_drive",{"intensity":1,"input_db":9,"output_db":-4},short);assert o.read_bytes()!=short.read_bytes()
            q,_=fx("air_clip",{},short);assert q.read_bytes()==short.read_bytes(),"unclipped aligned bypass expected"
            q,_=fx("air_clip",{"input_db":18},short);assert max(map(abs,read(q)))<=.956
            return "Airwindows native PurestDrive / ClipOnly2 with compensated single-sample delay"
        ck("airwindows_donor_adaptations",donated)
        def voc():
            carrier=raw(base/"carrier.raw",lambda i:sin(i,1000,.3)+sin(i,3600,.3),FS)
            mod=raw(base/"mod.raw",lambda i:sin(i,3600,.4),FS)
            q,_=fx("vocoder",{"unvoiced":0},carrier,side=mod);a=read(q)[FS//2:]
            assert tone(a,3600)>tone(a,1000)*4 and rms(a)>1e-4
            return [tone(a,1000),tone(a,3600)]
        ck("filterbank_vocoder",voc)
        def reson():
            q,_=fx("resonance",{"decay_s":1.0,"r1_hz":440,"r1_db":12,**{f"r{i}_db":-60 for i in range(2,7)}},impulse)
            a=read(q)[1000:20000];assert tone(a,440)>tone(a,500)*4 and rms(a)>1e-6
            return "tuned modal ringdown"
        ck("resonance_bank",reson)
        def invalid():
            for n in [{"processor":"color","params":{"oversample":3}},{"processor":"multiband","params":{"low_hz":1000,"high_hz":300}},{"processor":"equalizer","automation":{"b1_type":[[0,1]]}},{"processor":"limit","params":{"ceiling_db":2}}]:
                try:studio.validate({"id":"x","op":"studio","source":"a",**n},{"a"})
                except ValueError:continue
                raise AssertionError(n)
            return "out-of-range, static automation and bad topology rejected"
        ck("named_ranges",invalid)
        def comp():
            for genre in compose.STYLE:
                r={"genre":genre,"seed":88,"sections":[{"bars":2,"energy":1}]};a=compose.generate(r);b=compose.generate(r);assert a==b;instrument.compile_score(a["score"],instrument.describe())
            r={"genre":"custom","rhythms":{"kick":[0,1.5,3,4]},"meter":5,"seed":3,"sections":[{"bars":2,"energy":.9}]}
            a=compose.generate(r);b=compose.generate({**r,"part_seeds":{"bass":4}});assert a["score"]["tracks"]!=b["score"]["tracks"];assert [t for t in a["score"]["tracks"] if t["id"]!="bass"]==[t for t in b["score"]["tracks"] if t["id"]!="bass"]
            return len(compose.STYLE)
        ck("composition_styles_custom_meter_reroll",comp)
        def midi():
            s=compose.generate({"seed":99,"genre":"synthwave","bpm":120,"sections":[{"bars":2,"energy":1}]})["score"]
            p=base/"score.mid";midi_io.write(s,p,120);r=midi_io.read(p);assert len(r["notes"])==sum(len(t["notes"]) for t in s["tracks"]);assert r["tempo_map"]==[[0,500000]]
            instrument.compile_score(midi_io.score(r),instrument.describe());return len(r["notes"])
        ck("MIDI_roundtrip",midi)
        def tempo():
            # Hand-built data with a 120 -> 60 BPM change after one quarter.
            meta=b'\x00\xff\x51\x03\x07\xa1\x20'+midi_io.vlq(480)+b'\xff\x51\x03\x0f\x42\x40\x00\xff\x2f\x00'
            note=b'\x00\x90\x45\x64'+midi_io.vlq(960)+b'\x80\x45\x00\x00\xff\x2f\x00'
            q=base/"tempo.mid";q.write_bytes(b'MThd'+struct.pack(">IHHH",6,1,2,480)+b'MTrk'+struct.pack(">I",len(meta))+meta+b'MTrk'+struct.pack(">I",len(note))+note)
            r=midi_io.read(q);assert r["notes"][0]["length"]==66150;return r["tempo_map"]
        ck("MIDI_tempo_map",tempo)
        def transcription():
            f=base/"mono.wav"
            with wave.open(str(f),"wb") as w:
                w.setparams((1,2,FS,0,"NONE",""));v=[round(9000*math.sin(2*math.pi*(440 if i<FS//2 else 523.251)*i/FS)) for i in range(FS)];w.writeframes(struct.pack("<"+"h"*len(v),*v))
            r=transcribe.mono(f);p=[n["pitch"] for n in r["notes"]];assert 69 in p and 72 in p,p;return p
        ck("local_monophonic_transcription",transcription)
        def stretch():
            exe=pathlib.Path(__file__).parent/"build/stretch"
            if not exe.exists():subprocess.run(["sh","./build-stretch.sh"],cwd=exe.parent.parent,check=True,capture_output=True)
            x=raw(base/"stretchin.raw",lambda i:sin(i,440,.25)+sin(i,660,.1),FS*2);o=base/"stretchout.raw"
            p=subprocess.run([str(exe),str(x),str(o),".8","7","0","0"],check=True,capture_output=True,text=True)
            assert o.stat().st_size//8==110250
            a=read(o)[22050:66150];f=440*2**(7/12);f2=660*2**(7/12);a1=max(tone(a,f+q) for q in range(-5,6));a2=max(tone(a,f2+q) for q in range(-5,6));assert a1>.08 and a2>.025 and a1>tone(a,440)*4,(a1,a2)
            return json.loads(p.stdout)
        ck("Signalsmith_polyphonic_pitch_duration",stretch)
        def optional_backends():
            import nam_bridge,os
            model=base/"test.nam";model.write_text('{"sample_rate":48000}')
            dest=base/"nam.raw";n={"id":"nam","op":"nam","source":"x","model":str(model)}
            nam_bridge.validate(n,{"x"})
            prior=os.environ.pop("AI_INSTRUMENT_NAM_RENDER",None)
            try:
                try:nam_bridge.execute(n,{"x":short},dest,base)
                except ValueError as e:assert "AI_INSTRUMENT_NAM_RENDER" in str(e)
                else:raise AssertionError("implicit NAM execution")
            finally:
                if prior is not None:os.environ["AI_INSTRUMENT_NAM_RENDER"]=prior
            assert not dest.exists()
            return "NAM absence is explicit and creates no partial output; actual inference conditional on external tool/model. Basic Pitch remains optional."
        ck("optional_backend_no_implicit_download",optional_backends)
        def nam_wiring():
            # Test-only renderer implements file protocol, not neural inference.
            # Uses authorized generated PCM fixture, no code or model downloaded.
            if not shutil.which("ffmpeg"):return "FFmpeg unavailable; only missing-backend validation exercised"
            import nam_bridge,os
            model=base/"stub.nam";model.write_text('{"sample_rate":48000.0}')
            exe=base/"render-stub";exe.write_text("#!"+sys.executable+"\nimport wave,sys,struct,array\nwith wave.open(sys.argv[2],'rb') as w: rate=w.getframerate();v=array.array('h',w.readframes(w.getnframes()))\nx=array.array('f',(i/32768 for i in v)).tobytes();header=b'RIFF'+struct.pack('<I',36+len(x))+b'WAVEfmt '+struct.pack('<IHHIIHH',16,3,1,rate,rate*4,4,32)+b'data'+struct.pack('<I',len(x));open(sys.argv[3],'wb').write(header+x)\n");exe.chmod(0o700)
            old=os.environ.get("AI_INSTRUMENT_NAM_RENDER");os.environ["AI_INSTRUMENT_NAM_RENDER"]=str(exe)
            try:
                out=base/"nam-protocol.raw";n={"model":str(model),"source":"x","mix":1};r=nam_bridge.execute(n,{"x":short},out,base)
                assert out.stat().st_size==short.stat().st_size and .8<rms(read(out))/rms(read(short))<1.2
            finally:
                if old is None:os.environ.pop("AI_INSTRUMENT_NAM_RENDER",None)
                else:os.environ["AI_INSTRUMENT_NAM_RENDER"]=old
            return "External CLI WAV/rate/file protocol with test double; not real NAM inference"
        ck("NAM_adapter_file_protocol",nam_wiring)
        def graph_render():
            s=compose.generate({"seed":11,"genre":"house","sections":[{"bars":1,"energy":.7}]})["score"]
            g=s["graph"];g["nodes"]+=[{"id":"eq","op":"studio","source":"sum","processor":"equalizer","params":{"b1_type":1,"b1_hz":300,"b1_db":-2}},{"id":"lim","op":"studio","source":"eq","processor":"limit","params":{"ceiling_db":-1}}];g["output"]="lim"
            r=instrument.render(s,base/"render",True,san=True);assert r["graph"]["meter"]["true_peak_dbtp"]<=-.999 and r["graph"]["frames"]>0
            return r["graph"]["meter"]["integrated_lufs"]
        ck("end_to_end_graph",graph_render)
    return {"schema":"ai-instrument.test/0.10","passed":all(c["pass"] for c in checks),"checks":checks,"pass_count":sum(c["pass"] for c in checks),"check_count":len(checks)}
if __name__=="__main__":
    r=test();print(json.dumps(r,indent=2,allow_nan=False));sys.exit(not r["passed"])
