"""Named-unit native processors. Optional DAG nodes; no automatic mastering."""
import json,math,pathlib,subprocess,sys
import control
R=pathlib.Path(__file__).parent
# [default,min,max,automatable]; discrete/static parameters are integer or fixed.
def p(d,l,h,a=1):return [d,l,h,a]
def d(d,l,h):return p(d,l,h,0)
def mix():return {"mix":p(1,0,1)}
def dyn():return dict(threshold_db=p(-18,-80,12),ratio=p(4,1,40),knee_db=p(6,0,24),attack_ms=p(10,.05,500),release_ms=p(120,1,3000),makeup_db=p(0,-24,24),range_db=p(60,0,80))
S={
"compress":{**dyn(),"detector":d(1,0,1),"rms_ms":p(15,.1,200),"link":p(1,0,1),"side_hp_hz":p(60,0,12000),"lookahead_ms":p(0,0,40),"mode":d(0,0,2),**mix()},
"limit":{"ceiling_db":p(-1,-20,0),"input_db":p(0,-24,24),"lookahead_ms":d(5,1,40),"release_ms":p(100,5,1000),**mix()},
"equalizer":{**mix()},
"multiband":{"low_hz":d(180,30,2000),"high_hz":d(2500,200,15000),**mix()},
"color":{"drive_db":p(6,-24,36),"bias":p(0,-.8,.8),"shape":d(0,0,3),"oversample":d(2,1,4),"output_db":p(0,-36,24),"tone_hz":p(18000,100,20000),**mix()},
"tape":{"drive_db":p(6,-12,30),"bias":p(0,-.5,.5),"head_bump_db":p(1,-6,12),"head_hz":p(70,30,200),"loss_hz":p(11000,1000,20000),"wow_ms":p(.3,0,5),"flutter_ms":p(.05,0,1),"rate_hz":p(.5,.05,5),"output_db":p(0,-24,24),**mix()},
"mod_delay":{"left_ms":p(230,1,1900),"right_ms":p(345,1,1900),"feedback":p(.35,-.95,.95),"cross":p(.4,0,1),"rate_hz":p(.3,.01,20),"depth_ms":p(2,0,80),"low_hz":p(70,0,2000),"high_hz":p(8000,300,20000),"drive_db":p(0,0,18),**mix()},
"space":{"size":d(1,.25,3),"decay_s":p(1.8,.1,20),"damping_hz":p(5000,300,18000),"pre_ms":p(15,0,200),"early":p(.25,0,1),"diffusion":p(.8,0,1),"mod_hz":p(.3,.05,3),"mod_ms":p(.3,0,2),"width":p(1,0,2),**mix()},
"grains":{"size_ms":d(80,5,800),"density_hz":d(35,1,100),"position_ms":p(120,0,10000),"pitch_st":p(0,-36,36),"spread_st":p(0,0,24),"scatter_ms":p(30,0,1000),"reverse":p(0,0,1),"freeze":p(0,0,1),"anchor":p(.5,0,1),"pan_spread":p(.5,0,1),"seed":d(1,0,2147483647),**mix()},
"spectrum":{"freeze":p(0,0,1),"anchor":p(.3,0,1),"morph":p(0,0,1),"blur":p(0,0,1),"tilt_db":p(0,-12,12),"phase_scatter":p(0,0,1),"low_hz":p(0,0,18000),"high_hz":p(22050,20,22050),"fft_size":d(2048,256,4096),**mix()},
"shift":{"hz":p(200,-8000,8000),"ring":p(0,0,1),"spread_hz":p(0,-100,100),**mix()},
"stereo":{"width":p(1,0,2),"balance":p(0,-1,1),"mono_below_hz":p(120,0,2000),"crossfeed":p(0,0,.5),"delay_ms":p(0,-20,20),**mix()},
"transients":{"attack_db":p(3,-24,24),"sustain_db":p(0,-24,24),"fast_ms":p(4,.1,30),"slow_ms":p(80,10,500),"link":p(1,0,1),**mix()},
"impulse_morph":{"morph":p(.5,0,1),**mix()},
"air_drive":{"intensity":p(.5,0,1),"input_db":p(0,-24,12),"output_db":p(0,-24,24),**mix()},
"air_clip":{"input_db":p(0,-24,24),"output_db":p(0,-24,0),**mix()},
"vocoder":{"bands":d(24,8,32),"low_hz":d(110,50,500),"high_hz":d(11000,2000,18000),"formant_st":p(0,-18,18),"attack_ms":p(6,.2,100),"release_ms":p(80,2,800),"band_q":p(6,.5,12),"unvoiced":p(.1,0,1),"output_db":p(0,-24,24),**mix()},
"resonance":{"decay_s":p(.6,.02,8),"damp_hz":p(6000,200,18000),"spread":p(.25,0,1),"drive_db":p(0,-18,18),**mix()},
}
# EQ band type: 0 disabled, 1 bell, 2 low shelf, 3 high shelf, 4 HP,
# 5 LP, 6 notch, 7 allpass. Channel: 0 both 1 left 2 right 3 mid 4 side.
for i in range(1,9):
    S["equalizer"].update({f"b{i}_{k}":v for k,v in {"type":d(0,0,7),"channel":d(0,0,4),"hz":p(1000,20,20000),"q":p(.707,.1,18),"db":p(0,-24,24),"dynamic_db":p(0,-24,24),"threshold_db":p(-20,-80,12),"attack_ms":p(8,.1,500),"release_ms":p(90,1,2000)}.items()})
for b in ("low","mid","high"):
    S["multiband"].update({b+"_"+k:v for k,v in dyn().items()})
# Six independently tuned resonant modes, Hz, dB gain, and optional motion.
for i in range(1,7):
    S["resonance"].update({f"r{i}_hz":p(110*2**((i-1)/5),20,12000),f"r{i}_db":p(-9 if i<4 else -60,-60,12)})
DISCRETE={"detector","mode","shape","oversample","seed","fft_size","bands"}
def enum_fields(k):return k in DISCRETE or k.endswith("_type") or k.endswith("_channel")
def need(x,m):
    if not x:raise ValueError(m)
def validate(n,available):
    need(n.get("processor") in S,"unknown studio processor")
    proc=n["processor"];spec=S[proc]
    need(set(n)<={"id","op","source","processor","params","automation","side","side2"} and n.get("source") in available,"studio fields/source")
    if "side" in n:need(n["side"] in available and proc in ("compress","equalizer","spectrum","impulse_morph","vocoder"),"unsupported side input")
    if "side2" in n:need(n["side2"] in available and proc=="impulse_morph","unsupported side2")
    if proc=="impulse_morph":need("side" in n and "side2" in n,"two impulse inputs required")
    if proc=="vocoder":need("side" in n,"vocoder requires modulator side input")
    params=n.get("params",{});auto=n.get("automation",{})
    need(isinstance(params,dict) and set(params)<=set(spec) and isinstance(auto,dict) and set(auto)<=set(spec),"studio parameter name")
    for k,v in params.items():
        _,lo,hi,_=spec[k]
        need(type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi and (not enum_fields(k) or type(v) is int),f"studio {k} range")
    for k,pts in auto.items():
        _,lo,hi,a=spec[k];need(a,"static parameter: "+k);control.curve(pts,lo,hi)
    need(sum(map(len,auto.values()))<=30000,"studio automation budget")
    if proc=="multiband":need(params.get("low_hz",180)<params.get("high_hz",2500)*.8,"crossover order")
    if proc=="color":need(params.get("oversample",2) in (1,2,4),"oversample 1/2/4")
    if proc=="spectrum":need(params.get("fft_size",2048) in (256,512,1024,2048,4096),"fft power of two")
def descriptor():
    return {"schema":"ai-instrument.studio/0.10","parameter_format":["default","min","max","automatable"],"processors":S,"donor_processors":{"air_drive":"Airwindows PurestDrive MIT adaptation","air_clip":"Airwindows ClipOnly2 MIT adaptation"},"units":"Hz, ms, s, dB, semitones, normalized where marked","enums":{"equalizer.type":{"0":"off","1":"bell","2":"low shelf","3":"high shelf","4":"HP","5":"LP","6":"notch","7":"allpass"},"equalizer.channel":{"0":"both","1":"left","2":"right","3":"mid","4":"side"},"compress.detector":{"0":"peak","1":"RMS"},"compress.mode":{"0":"compress","1":"downward expand/gate","2":"upward compress"},"color.shape":{"0":"tanh","1":"soft sign","2":"sine","3":"hard clip"}},"limits":"Offline stereo, fixed input duration, explicit source tail. All native studio nodes aligned to source timeline except intentional delays. Mix=0 exact graph bypass if static. No certified true-peak compliance claim; limiter at full wet static ceiling only. IRs local authorized. No mandatory presets."}
def header(path):
    lines=['/* Generated from studio.py. */','#define ST_MAX 80','typedef struct {const char *name;int n;double p[ST_MAX][4];} StudioSpec;','static const StudioSpec studio_specs[]={']
    for name,v in S.items():
        if name=="impulse_morph":continue
        lines.append('{"'+name+'",'+str(len(v))+',{'+','.join('{'+','.join(map(str,x))+'}' for x in v.values())+'}},')
    lines+=['};']
    for n,v in S.items():
        for j,k in enumerate(v):lines.append(f'#define ST_{n.upper()}_{k.upper()} {j}')
    pathlib.Path(path).write_text('\n'.join(lines)+'\n')
def execute(n,refs,target,base,san=False):
    import graph,shutil
    proc=n["processor"]
    params=n.get("params",{});auto=n.get("automation",{})
    if params.get("mix",1)==0 and "mix" not in auto:
        shutil.copyfile(refs[n["source"]],target);return {"frames":target.stat().st_size//8,"bypass":True,"processor":proc}
    if proc=="impulse_morph":
        # Phase/time coherent two-IR convolution, then linear automated morph and dry/wet.
        # Native convolution is zero-latency aligned and preserves the source duration.
        a=target.with_suffix(".a.raw");b=target.with_suffix(".b.raw")
        graph.run_fx(["convolve",2,refs[n["source"]],a,0,0,0,32767,"--side",refs[n["side"]]],san)
        graph.run_fx(["convolve",2,refs[n["source"]],b,0,0,0,32767,"--side",refs[n["side2"]]],san)
        ma=control.evaluator(auto.get("morph"),params.get("morph",.5));wet=control.evaluator(auto.get("mix"),params.get("mix",1))
        import array
        frame=0
        with open(a,"rb") as fa,open(b,"rb") as fb,open(refs[n["source"]],"rb") as dry,open(target,"wb") as out:
            while x:=fa.read(32768):
                aa=graph.arr(x);bb=graph.arr(fb.read(len(x)));dd=graph.arr(dry.read(len(x)));v=array.array("i")
                for j in range(0,len(aa),2):
                    m=ma(frame);w=wet(frame);frame+=1
                    for c in (0,1):v.append(round(max(-2097152,min(2097152,(aa[j+c]*(1-m)+bb[j+c]*m)*w+dd[j+c]*(1-w)))))
                graph.write_arr(out,v)
        a.unlink();b.unlink();return {"frames":frame,"processor":proc}
    config=target.with_suffix(".params");keys=list(S[proc]);rows=[]
    for k,v in params.items():rows.append(f"P {keys.index(k)} {v:.17g}")
    for k,pts in auto.items():
        for t,v in pts:rows.append(f"A {keys.index(k)} {t} {v:.17g}")
    config.write_text("\n".join(rows)+"\n")
    args=["--studio",proc,2,refs[n["source"]],target,config]
    if "side" in n:args.append(refs[n["side"]])
    return {"processor":proc,**graph.run_fx(args,san)}
if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="header":header(sys.argv[2])
    else:print(json.dumps(descriptor(),separators=(",",":")))
