"""Explicit optional NAM Core renderer (MIT), no models or executable bundled.
Set AI_INSTRUMENT_NAM_RENDER to the trusted local tool built from NeuralAmpModelerCore.
Only mono amp models; output duplicated to stereo for graph use. FFmpeg needed for rate conversion/float WAV.
"""
import json,math,pathlib,os,tempfile,subprocess,shutil,array,wave
import audio,graph
from jamlin_hash import sha256_file
def validate(n,available):
    audio.fields(n,["id","op","source","model"],["id","op","source","model","model_rate","input_db","output_db","mix"])
    audio.need(n["source"] in available,"NAM source")
    audio.need(isinstance(n["model"],str) and n["model"].lower().endswith(".nam"),"local .nam model")
    audio.integer(n.get("model_rate",48000),8000,192000,"NAM sample rate")
    for k in ("input_db","output_db"):audio.num(n.get(k,0),-48,24,k)
    audio.num(n.get("mix",1),0,1,"mix")
def execute(n,refs,target,base,san=False):
    src=refs[n["source"]]
    if n.get("mix",1)==0:
        shutil.copyfile(src,target);return {"frames":target.stat().st_size//8,"backend":"NAM bypass","bypass":True}
    model=audio.local(n["model"])
    audio.need(0<model.stat().st_size<=64*1024*1024,"NAM model size")
    # Model code/runtime not accepted from scores; executable explicitly configured by operator.
    exe=os.environ.get("AI_INSTRUMENT_NAM_RENDER")
    audio.need(exe and pathlib.Path(exe).is_absolute() and pathlib.Path(exe).is_file(),"NAM optional: set AI_INSTRUMENT_NAM_RENDER to trusted local Core render executable")
    ff=shutil.which("ffmpeg");audio.need(ff,"NAM external rate/float WAV conversion needs FFmpeg")
    data=json.loads(model.read_text())
    rate=n.get("model_rate",data.get("sample_rate",48000))
    if type(rate) is float and math.isfinite(rate) and rate.is_integer():rate=int(rate)
    audio.integer(rate,8000,192000,"model rate")
    if data.get("sample_rate") is not None:audio.need(data["sample_rate"]==rate,"NAM model sample rate mismatch")
    inp=target.with_suffix(".di.wav");converted=target.with_suffix(".rate.wav");out=target.with_suffix(".nam.wav");wet=target.with_suffix(".nam.raw")
    # Q15 raw -> explicit mono PCM16 with input gain. No normalizer or auto-boost.
    gain=10**(n.get("input_db",0)/20)
    with open(src,"rb") as f,wave.open(str(inp),"wb") as w:
        w.setparams((1,2,44100,0,"NONE",""))
        while b:=f.read(32768):
            x=graph.arr(b);z=array.array("h",(round(max(-32768,min(32767,(x[i]+x[i+1])*.5*gain))) for i in range(0,len(x),2)))
            if __import__("sys").byteorder!="little":z.byteswap()
            w.writeframesraw(z.tobytes())
    def run(args):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=180);audio.need(p.returncode==0,p.stderr.decode(errors="replace")[-1000:])
    run([ff,"-v","error","-nostdin","-protocol_whitelist","file,pipe","-i",inp,"-ar",rate,"-ac",1,converted])
    run([exe,model,converted,out])
    # Preserve float headroom and explicitly duplicate mono rather than FFmpeg's -3 dB upmix.
    run([ff,"-v","error","-nostdin","-protocol_whitelist","file,pipe","-i",out,"-af","pan=stereo|c0=c0|c1=c0","-ar",44100,"-f","f32le",wet])
    audio.need(0<wet.stat().st_size<=44100*600*8 and wet.stat().st_size%8==0,"NAM rendered output bounds")
    m=n.get("mix",1);g=10**(n.get("output_db",0)/20);frames=0
    with open(src,"rb") as f,open(wet,"rb") as w,open(target,"wb") as o:
        while b:=f.read(32768):
            x=graph.arr(b);z=array.array("f");z.frombytes(w.read(len(b)))
            if __import__("sys").byteorder!="little":z.byteswap()
            audio.need(all(math.isfinite(v) for v in z),"nonfinite NAM output");frames+=len(x)//2
            graph.write_arr(o,array.array("i",(round(max(-2097152,min(2097152,v*(1-m)+(z[i]*32768 if i<len(z) else 0)*g*m))) for i,v in enumerate(x))))
    digest=sha256_file(model)
    return {"frames":frames,"backend":"external NAM Core","model_sha256":digest,"sample_rate":rate,"qualification":"Mono model, model/cab permission separate; independent IR convolution recommended when amp-only. Rate converter latency managed externally; no real-time I/O."}
