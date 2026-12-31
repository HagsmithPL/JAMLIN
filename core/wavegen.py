"""Original single-cycle waveform generator; arbitrary harmonic amplitude and phase."""
import math, json, pathlib, array, sys, wave
def generate(recipe,output):
    if set(recipe)!={"frames","partials"}:raise ValueError("wave recipe requires frames and partials")
    n=recipe["frames"]
    if type(n) is not int or not 32<=n<=8192:raise ValueError("frames 32..8192")
    partials=recipe["partials"]
    if not isinstance(partials,list) or not 1<=len(partials)<=256:raise ValueError("partials 1..256")
    for p in partials:
        if not isinstance(p,list) or len(p)!=3 or type(p[0]) is not int or not 1<=p[0]<n//2 or not all(type(x) in (float,int) and math.isfinite(x) for x in p[1:]) or abs(p[1])>1 or abs(p[2])>100:raise ValueError("partial=[harmonic,amplitude,phase_turns]")
    samples=[sum(a*math.sin(2*math.pi*(h*i/n+phase)) for h,a,phase in partials) for i in range(n)]
    peak=max(map(abs,samples))
    if peak<=1e-12:raise ValueError("silent table")
    pcm=array.array("h",(round(x*.95/peak*32767) for x in samples))
    if sys.byteorder!="little":pcm.byteswap()
    with pathlib.Path(output).open("xb") as f:
        with wave.open(f,"wb") as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(44100);w.writeframes(pcm.tobytes())
    return {"frames":n,"channels":1,"partials":len(partials),"file":str(output),"purpose":"single-cycle wavetable asset, mode 3; user table is not mipmapped"}
if __name__=="__main__":
    try: print(json.dumps(generate(json.loads(pathlib.Path(sys.argv[1]).read_text()),sys.argv[2])))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
