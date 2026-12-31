"""0.6 feature proofs: actual local audio, sample zones, independent expression,
time maps, feedback, spectral and mastering behavior. No borrowed audio."""
import json,math,pathlib,tempfile,sys,wave,array,shutil,subprocess,struct,statistics
import instrument as ins,graph,audio,generators,test04,test05,sample_tools,meter,timbre_catalog
FS=44100
def raw(path,vals):test04.pcm(path,vals)
def data(path):return graph.arr(path.read_bytes())
def score(nodes,out,frames=44100,tracks=None):return {"schema":ins.SCHEMA_VERSION,"sample_rate":FS,"duration_frames":frames,"tracks":tracks or [],"graph":{"nodes":nodes,"output":out}}
def energy(v):return math.sqrt(sum(x*x for x in v)/max(1,len(v)))
def tone(v,lo,hi):return test05.hz(v,lo,hi)
def spectral_peak(v,hz):
    return abs(sum(x*complex(math.cos(2*math.pi*hz*i/FS),-math.sin(2*math.pi*hz*i/FS)) for i,x in enumerate(v)))
def test(build=False):
    if build:ins.build(True)
    out={"schema":"ai-instrument.test/0.6","checks":[]}
    def rec(id,fn):
        try:r={"id":id,"pass":True,"result":fn()}
        except Exception as e:r={"id":id,"pass":False,"error":getattr(e,"stderr",None) or repr(e)}
        out["checks"].append(r);print(id,r["pass"],file=sys.stderr,flush=True)
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td);n=22050
        src=p/"stereo.wav";sample_tools.write(src,[v for i in range(n) for v in (round(10500*math.sin(2*math.pi*220*i/FS)),round(8500*math.sin(2*math.pi*330*i/FS)))],2,FS)
        sraw=p/"stereo.raw";audio.decode(src,sraw)
        def pcm_formats():
            evidence=[]
            for width in (1,2,3,4):
                f=p/f"pcm{width}.wav";rate=48000
                with wave.open(str(f),"wb") as w:
                    w.setnchannels(1);w.setsampwidth(width);w.setframerate(rate)
                    values=[round(.6*math.sin(2*math.pi*440*i/rate)*((1<<(8*width-1))-1)) for i in range(12000)]
                    w.writeframes(bytes(v+128 for v in values) if width==1 else b"".join(v.to_bytes(width,"little",signed=True) for v in values))
                dest=p/f"pcm{width}.raw";r=audio.decode(f,dest,san=True);a=data(dest);h=tone(a[::2][1000:9000],430,450)
                assert r["frames"]==11025 and a[::2]==a[1::2] and h==440,(width,h);evidence.append({"pcm_bits":width*8,"frames":r["frames"],"hz":h})
            return evidence
        rec("audio.pcm_all_widths_rate_conversion",pcm_formats)
        def imported_stereo():
            r=ins.render(score([{"id":"a","op":"audio","path":str(src)}],"a"),p/"audio-only",True,san=True);a=data(p/"audio-only/master.raw")
            assert a==data(sraw) and r["graph"]["frames"]==n and r["tracks"]==0
            return {"frames":n,"channels":2,"bit_exact":True}
        rec("audio.stereo_audio_only_graph",imported_stereo)
        def layers():
            # Two simultaneous layers with differing tuning and pan, plus zones.
            base={"id":"a","op":"audio","path":str(src)}
            reg=[{"source":"a","root":60,"key":[48,72],"velocity":[1,95],"pan":-1,"gain_db":-6},
                 {"source":"a","root":60,"key":[48,72],"velocity":[60,127],"pan":1,"tune_cents":1200,"gain_db":-6}]
            node={"id":"s","op":"sampler","frames":44000,"regions":reg,"notes":[[0,10000,60,40],[12000,10000,60,80],[24000,10000,60,120]]}
            sc=score([base,node],"s",44000);r=ins.render(sc,p/"layers",san=True);a=data(p/"layers/master.raw");l=a[::2];rr=a[1::2]
            e=[(energy(l[k+100:k+2500]),energy(rr[k+100:k+2500])) for k in (0,12000,24000)]
            assert e[0][0]>100 and e[0][1]<1 and e[1][0]>100 and e[1][1]>100 and e[2][0]<1 and e[2][1]>100,e
            h=tone(rr[12500:20000],640,680);assert h==660,h
            assert r["graph"]["nodes"][-1]["layers"]==4
            return {"layers":4,"left_right_rms":e,"high_layer_hz":h}
        rec("sampler.stereo_velocity_key_layers",layers)
        def reverse_loop():
            # Exact unpitched playback reversed, pingpong loops, forward crossfade.
            base={"id":"a","op":"audio","path":str(src)}
            def run(name,region,note):
                node={"id":"s","op":"sampler","frames":25000,"regions":[{"source":"a","root":60,**region}],"notes":[note]};ins.render(score([base,node],"s",25000),p/name,san=True);return data(p/name/"master.raw")
            v=run("rev",{"start":100,"end":1100,"reverse":True},[0,1000,60,127]);orig=data(sraw)
            assert v[:2000]==array.array("i",(x for i in range(1099,99,-1) for x in orig[i*2:i*2+2]))
            r=run("ping",{"loop":[100,1090,"pingpong",0]},[0,20000,60,127]);assert energy(r[30000:38000])>100
            f0=run("loop0",{"loop":[100,3000,"forward",0]},[0,20000,60,127]);f1=run("loop1",{"loop":[100,3000,"forward",80]},[0,20000,60,127]);assert f0!=f1 and energy(f1[30000:38000])>100
            # Fade, independent note-level pitch, duration and pan.
            exp={"at":0,"length":16000,"pitch":60,"velocity":127,"expression":[[0,0,1,0],[8000,0,1,0],[8001,12,1,0],[14000,12,1,0],[16000,12,0,0]]}
            a=run("expr",{"loop":[100,20145,"forward",100],"attack":64,"release":500},exp)
            h=[tone(a[::2][1000:7000],210,230),tone(a[::2][9000:14000],430,450)]
            assert h==[220,440],h;assert max(map(abs,a[2*16500:]))==0
            return {"reversed_frames":1000,"loop_modes":2,"expression_hz":h}
        rec("sampler.reverse_crossfade_pingpong_expression",reverse_loop)
        def sf2():
            test04.make_fixture(p);file=p/"fixture.sf2";b=file.read_bytes()
            # two original test zones now overlap (both full velocity range)
            b=b.replace(struct.pack("<HH",44,63<<8),struct.pack("<HH",44,127<<8),1)
            b=b.replace(struct.pack("<HH",44,(127<<8)|64),struct.pack("<HH",44,127<<8),1);file.write_bytes(b)
            node={"id":"sf","op":"soundfont","path":str(file),"frames":22050,"notes":[[0,16000,60,100]],"attack":64,"release":1000}
            r=ins.render(score([node],"sf",22050),p/"sf2",san=True);z=r["graph"]["nodes"][0];a=data(p/"sf2/master.raw")
            assert z["zones"]==2 and z["layers"]==2 and energy(a[10000:25000])>100,z
            return z
        rec("sampler.soundfont_overlapping_zones",sf2)
        def warp():
            base={"id":"a","op":"audio","path":str(src)}
            # variable rate 2 sections, independent octave transpose.
            node={"id":"w","op":"warp","source":"a","frames":33075,"map":[[0,0],[11025,4000],[33075,n]],"pitch":[[0,12]],"formant":.5}
            r=ins.render(score([base,node],"w"),p/"warp",san=True);a=data(p/"warp/master.raw")
            h=[tone(a[::2][3000:16000],428,452),tone(a[1::2][14000:27000],648,672)]
            assert r["graph"]["frames"]==33075 and h==[440,660],h
            return {"frames":33075,"ratio":1.5,"left_right_hz":h}
        rec("audio.variable_time_polyphonic_pitch",warp)
        def native_expr():
            # Track contains two different overlapping voice curves; one voice remains fixed.
            t={"id":"a","engine":"creative","patch":{"0":1,"1":127,"2":127},"adsr":[0,0,1000,5],"notes":[
                [0,30000,57,100],
                {"at":0,"length":30000,"pitch":64,"velocity":100,"expression":[[0,0,1000],[12000,0,1000],[13000,192,1000],[24000,192,1000],[28000,192,0]]}]}
            r=ins.render({"schema":ins.SCHEMA_VERSION,"sample_rate":FS,"duration_frames":33000,"tracks":[t]},p/"native-expr",san=True)
            v=data(p/"native-expr/stem-00.raw");early=v[2000:10000];late=v[15000:23000]
            assert spectral_peak(early,330)>spectral_peak(early,660)*2 and spectral_peak(late,660)>spectral_peak(late,330)*2
            assert spectral_peak(late,220)>spectral_peak(late,330)*2
            return {"simultaneous_voices":r["max_voices"],"fixed_hz":220,"bent_from_hz":330,"bent_to_hz":660}
        rec("control.independent_native_voice_expression",native_expr)
        def network():
            impulse=p/"imp.wav";sample_tools.write(impulse,[10000]+[0]*999,1,FS)
            base={"id":"a","op":"audio","path":str(impulse)};node={"id":"n","op":"network","inputs":["a"],"frames":400,"modules":[["source",0,1],["sum",0,0]],"edges":[[0,1,0,1],[1,1,40,.5]],"output":1}
            ins.render(score([base,node],"n",400),p/"network",san=True);a=data(p/"network/master.raw")[::2]
            assert [a[i] for i in (0,40,80,120)]==[10000,5000,2500,1250],list(a[:121])
            node["edges"][-1]=[1,1,0,.5]
            try:ins.compile_score(score([base,node],"n",400),ins.describe())
            except ValueError:return {"echo_samples":[a[i] for i in (0,40,80,120)],"zero_delay_cycle_rejected":True}
            raise AssertionError("zero delay cycle accepted")
        rec("graph.causal_feedback_cycles",network)
        def crossover():
            paths=[]
            for j in (0,1,2):
                a=p/f"band{j}.raw";graph.run_fx(["crossover",2,sraw,a,10000,16000,[0,16000,32767][j],32767],True);paths.append(data(a))
            z=data(sraw);e=max(abs(sum(x)-y) for x,y in zip(zip(*paths),z));assert e<=2,e
            return {"bands":3,"reconstruction_max_q15_error":e}
        rec("fx.complementary_crossover",crossover)
        def filters():
            hashes=[]
            for j in range(8):
                f=p/f"f{j}.raw";graph.run_fx(["filter24",2,sraw,f,13000,24000,round((j+.35)/8*32767),32767],True);hashes.append(f.read_bytes())
            assert len(set(hashes))==8
            return {"distinct_modes":8}
        rec("fx.filter24_all_modes",filters)
        def verbs():
            a=p/"impulse.raw";raw(a,[v for i in range(16000) for v in (19000 if i==0 else 0,0)])
            fingerprints=[]
            for j in range(4):
                f=p/f"v{j}.raw";graph.run_fx(["spaceverb",2,a,f,round((j+.3)/4*32767),24500,22000,32767],True)
                b=data(f);e=energy(b[4000:]);assert e>.1;fingerprints.append((f.read_bytes(),e))
            assert len(set(x[0] for x in fingerprints))==4
            return {"modes":4,"tail_rms":[x[1] for x in fingerprints]}
        rec("fx.diffusion_plate_spring_shimmer_modes",verbs)
        def lpc():
            # Synthetic formant-vowel source from native phoneme, then pitch-directed LPC.
            t={"id":"v","engine":"phoneme","notes":[[0,20000,60,100]],"phonemes":[[0,"A"],[11000,"E"]]}
            s={"schema":ins.SCHEMA_VERSION,"sample_rate":FS,"duration_frames":30000,"tracks":[t]}
            s["graph"]={"nodes":[{"id":"lpc","op":"effect","source":"v","effect":"lpc","params":[12000,0,20000,32767],"targets":[[0,57],[12000,69]]}],"output":"lpc"}
            r=ins.render(s,p/"lpc",san=True)
            a=data(p/"lpc/master.raw")[::2];h=[sample_tools.pitch(a[3000:9000],FS)[0],sample_tools.pitch(a[14000:19000],FS)[0]]
            assert h[0] and h[1] and abs(h[0]-220)<5 and abs(h[1]-440)<7,h
            return {"target_hz":[220,440],"measured_hz":h}
        rec("voice.lpc_note_controlled_resynthesis",lpc)
        def procedural():
            a=p/"byte.wav";generators.generate({"expression":"(t * ((t >> 5) | (t >> 8))) ^ (t >> 3)","frames":8000,"rate":8000,"mode":"byte"},a)
            x=sample_tools.read(a)[0];assert x[0]==-32767 and len(set(x))>50
            b=p/"float.wav";generators.generate({"expression":"0.6 * sin(2*pi*440*t/sr)","frames":8000,"rate":8000,"mode":"float"},b);h=sample_tools.analyze(b)["f0_hz"];assert h and abs(h-440)<5,h
            try:generators.expression("open('x')")
            except ValueError:return {"byte_values":len(set(x)),"float_hz":h,"arbitrary_calls_rejected":True}
            raise AssertionError("unexpected function accepted")
        rec("sound.bounded_programmable_byte_floatbeat",procedural)
        def spectral_bank():
            src=p/"table.wav";sample_tools.bank({"frames":256,"tables":[[[1,1,0]],[[1,.7,0],[5,.3,0]]]},src)
            dest=p/"new-table.wav";r=generators.spectral_bank({"path":str(src),"cycle_frames":256,"harmonic_shift":2,"max_harmonic":4,"normalize":True},dest)
            a=sample_tools.read(dest)[0];sp=timbre_catalog.fft(a[:256]);peak=max(range(1,128),key=lambda j:abs(sp[j]));assert peak==3,peak
            t={"id":"bank","engine":"asset","asset":r["asset"],"patch":{"0":5},"notes":[[0,9000,69,100]],"automation":[[0,5,0],[4000,5,127]]}
            r2=ins.render({"schema":ins.SCHEMA_VERSION,"sample_rate":FS,"duration_frames":14000,"tracks":[t]},p/"table",san=True);assert r2["stems"][0]["nonzero_frames"]>100
            return {"shifted_harmonic":peak,"cycles":r["cycles"]}
        rec("sound.spectral_bank_edit_and_play",spectral_bank)
        def spatial():
            f=p/"binaural.raw";graph.run_fx(["binaural",2,sraw,f,32767,32767,32767,32767],True);a=data(f)
            assert energy(a[1::2])>energy(a[::2])*1.2
            packed=p/"six.wav";r=audio.pack({"channels":[{"path":str(f),"channel":i%2} for i in range(6)],"bits":24},packed)
            with wave.open(str(packed),"rb") as w:assert w.getnchannels()==6 and w.getsampwidth()==3 and w.getnframes()==n
            return {"stereo_itd_ild":True,"packed_channels":r["channels"],"bits":24}
        rec("fx.binaural_and_surround_channel_pack",spatial)
        def mastering():
            f=p/"master.raw";d=audio.mastering(sraw,f,-15,-1,True);assert d["peak_fs"]<=.9 and d["output_meter"]["loudness_estimate_lufs"] is not None
            measured=d["output_meter"]["loudness_estimate_lufs"];assert abs(measured+15)<2,measured
            a=p/"loud.raw";raw(a,[round(60000*math.sin(2*math.pi*997*i/FS)) for i in range(10000) for c in range(2)])
            b=p/"limited.raw";r=graph.run_fx(["true_limit",2,a,b,24000,0,17000,32767],True);assert r["peak_fs"]<=.05+.94*24000/32767+.002
            return {"target_lufs":-15,"measured_estimate":measured,"limited_peak_fs":r["peak_fs"]}
        rec("fx.mastering_loudness_and_peak_control",mastering)
        if shutil.which("ffmpeg"):
            def optional():
                mp3=p/"original.mp3";subprocess.run(["ffmpeg","-v","error","-i",str(src),str(mp3)],check=True)
                dest=p/"decoded.raw";r=audio.decode(mp3,dest,"ffmpeg",True);assert r["frames"]>=n-200
                w=p/"rb.raw";r=audio.rubberband(sraw,w,2/3,12,False);a=data(w);h=tone(a[::2][3000:min(20000,len(a)//2-2000)],425,455)
                assert abs(h-440)<=3 and abs(r["frames"]-33075)<5000,(h,r)
                # Original register stream: SN76489 channel 0 at three pitches.
                cmds=bytearray()
                for hz0 in (220,330,440):
                    d=round(3579545/(32*hz0));cmds.extend([0x50,0x80|(d&15),0x50,(d>>4)&63,0x50,0x90,0x61,0x6a,0x1a])
                cmds.extend([0x50,0x9f,0x66]);header=bytearray(64);header[:4]=b"Vgm ";struct.pack_into("<I",header,4,len(header)+len(cmds)-4);struct.pack_into("<I",header,8,0x150);struct.pack_into("<I",header,12,3579545);struct.pack_into("<I",header,24,20286);struct.pack_into("<I",header,52,12)
                vgm=p/"original.vgm";vgm.write_bytes(header+cmds);chip=p/"chip.raw";cr=audio.decode(vgm,chip,"chip",True,20000)
                assert cr["frames"]>1000 and energy(data(chip))>10
                return {"mp3_input":True,"librubberband_hz":h,"actual_frames":r["frames"],"original_vgm_decoded_frames":cr["frames"]}
            rec("audio.optional_codec_rubberband",optional)
        def analysis():
            mono=p/"mono-analysis.wav";sample_tools.write(mono,[round(12000*math.sin(2*math.pi*220*i/FS)) for i in range(22050)],1,FS)
            r=audio.inspect(mono);z=[p["f0_hz"] for p in r["pitch_map"] if p["f0_hz"]]
            assert z and abs(statistics.median(z)-220)<2 and r["sample_analysis"]["midi_root"]==57
            return {"pitch_frames":len(z),"median_hz":statistics.median(z),"fingerprints":len(r["spectral_fingerprint"])}
        rec("audio.analysis_pitch_map_and_fingerprint",analysis)
        def morph():
            side=p/"morph-side.raw";raw(side,[round(10000*math.sin(2*math.pi*880*i/FS)) for i in range(n) for c in range(2)])
            dst=p/"morph.raw";graph.run_fx(["spectral_morph",2,sraw,dst,32767,16384,32767,32767,"--side",side],True)
            a=data(dst)[::2];h=tone(a[3000:18000],865,895);assert abs(h-880)<=2,h
            return {"source_hz":220,"side_hz":880,"morph_hz":h}
        rec("fx.spectral_morph_external_modulator",morph)
        def invalid():
            # malformed graph/source and out-of-bounds time map must fail, no output committed.
            sc=score([{"id":"a","op":"audio","path":str(src)},{"id":"w","op":"warp","source":"a","frames":n,"map":[[0,0],[n,n+1]]}],"w")
            try:ins.render(sc,p/"rejected",san=True)
            except ValueError:assert not (p/"rejected").exists();return True
            raise AssertionError("map accepted beyond input")
        rec("audio.out_of_bounds_rejected_atomically",invalid)
    out["pass_count"]=sum(x["pass"] for x in out["checks"]);out["check_count"]=len(out["checks"]);out["passed"]=out["pass_count"]==out["check_count"]
    return out
if __name__=="__main__":
    x=test();print(json.dumps(x,indent=2));sys.exit(not x["passed"])
