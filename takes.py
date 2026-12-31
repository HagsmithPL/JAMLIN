"""Native instrument integration. Render only on request and delete temporary stems."""
import math, array, os, json, sys, shutil, subprocess, tempfile, wave
from pathlib import Path
from contextlib import contextmanager
import listen
HERE=Path(__file__).resolve().parent
# Only the operator can configure the engine. No executable paths in session files.
DEFAULT=HERE/"core"
if not DEFAULT.is_dir():DEFAULT=HERE.parent/"core"
ROOT=Path(os.getenv("AI_BRAIN_ENGINE",DEFAULT)).resolve()
def engine(build=False):
    if not (ROOT/"instrument.py").is_file():
        raise ValueError("Set AI_BRAIN_ENGINE to a trusted local JAMLIN Core 0.10 directory.")
    if str(ROOT) not in sys.path:sys.path.insert(1,str(ROOT))
    if build and not all(os.access(ROOT/"build"/f,os.X_OK) for f in ("instrument","fx")):
        if not shutil.which("sh"): raise ValueError("Native audio needs a POSIX shell and C compiler.")
        p=subprocess.run(["sh",str(ROOT/"build.sh")],capture_output=True,timeout=150)
        if p.returncode:raise ValueError(p.stderr.decode(errors="replace")[-600:])

@contextmanager
def nam_worker(scores,temp):
    key="AI_INSTRUMENT_NAM_RENDER"
    previous=os.getenv(key)
    use_lv2=(not previous and os.getenv("AI_BRAIN_NAM_LV2") and
              any(n.get("op")=="nam" for s in scores.values() for n in s["graph"]["nodes"]))
    if not use_lv2:
        yield
        return
    worker=HERE/"nam_lv2.py"
    if not os.access(worker,os.X_OK):
        # Zip extractors can drop the execute bit. Only mark our disposable copy executable.
        dest=Path(temp)/worker.name
        shutil.copyfile(worker,dest)
        dest.chmod(0o700)
        worker=dest
    os.environ[key]=str(worker)
    try:yield
    finally:
        if previous is None:os.environ.pop(key,None)
        else:os.environ[key]=previous

def mix_if_dry(score):
    if "graph" not in score:
        if not score["tracks"]: raise ValueError("No native tracks or graph")
        name="brain_mix"
        while name in {t["id"] for t in score["tracks"]}:name+="_"
        node=dict(id=name,op="mix",inputs=[dict(source=t["id"],gain_db=-12) for t in score["tracks"]])
        score["graph"]=dict(output=node["id"],nodes=[node])

def produce(score,q):
    """Level a single static mix by active stem levels. Preserve the same settings for both takes."""
    import instrument
    from graph import arr
    if len(score["graph"]["nodes"])!=1 or score["graph"]["nodes"][0]["op"]!="mix":
        raise ValueError("balance needs a simple mix or dry tracks. Omit balance to keep a custom graph.")
    targets={"kick":-14,"snare":-19,"hat":-26,"bass":-17,"chord":-23,"lead":-19,"arp":-24,"texture":-27}
    targets.update(q.get("targets",{}))
    by_id={v:k for k,v in q.get("roles",{}).items()}
    ids=[t["id"] for t in score["tracks"]]
    balance={}
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"dry"
        instrument.render({k:v for k,v in score.items() if k!="graph"},out,metrics=False)
        for i,key in enumerate(ids):
            role=by_id.get(key,key)
            rms=[];peak=0
            with (out/f"stem-{i:02d}.raw").open("rb") as f:
                while b:=f.read(2205*4):
                    x=arr(b);peak=max(peak,max(x),-min(x))
                    rms.append(math.sqrt(sum(z*z for z in x)/len(x))/32768)
            floor=max(1e-5,.06*max(rms))
            active=sorted(v for v in rms if v>floor)
            if not active:raise ValueError(f"silent native stem {key}. Check patch and note range.")
            level=20*math.log10(active[int(.72*(len(active)-1))])
            gain=max(-60,min(24,targets.get(role,-22)-level,20*math.log10(.80*32768/peak)))
            balance[key]=dict(active_db=round(level,2),gain_db=round(gain,2))
    nodes=score["graph"]["nodes"];mix=nodes[0]
    for inp in mix["inputs"]:inp["gain_db"]=balance[inp["source"]]["gain_db"]
    if q.get("space"):
        music=[i for i in mix["inputs"] if by_id.get(i["source"],i["source"]) in ("lead","arp","chord","texture")]
        if music:
            delay=max(12,min(650,60000/q["bpm"]))
            mix["inputs"]=[i for i in mix["inputs"] if i not in music]+[dict(source="brain_room")]
            nodes[:0]=[dict(id="brain_music",op="mix",inputs=music),
                dict(id="brain_tone",op="studio",source="brain_music",processor="equalizer",params=dict(b1_type=4,b1_hz=108,b2_type=1,b2_hz=312,b2_db=-1.2,b2_q=.9)),
                dict(id="brain_echo",op="studio",source="brain_tone",processor="mod_delay",params=dict(left_ms=delay*.75,right_ms=delay,feedback=.23,cross=.4,depth_ms=.8,low_hz=250,high_hz=4900,mix=.15)),
                dict(id="brain_room",op="studio",source="brain_echo",processor="space",params=dict(decay_s=1.72,pre_ms=23,damping_hz=5600,width=1.27,mix=.14))]
    nodes.append(dict(id="brain_ceiling",op="studio",source=mix["id"],processor="limit",params=dict(ceiling_db=-1.5,input_db=1.5)))
    score["graph"]["output"]="brain_ceiling"
    return balance

def pair_files(paths,folder):
    import meter,graph
    if len(paths)==1:
        name,src=next(iter(paths.items()))
        graph.stereo_wav(src,folder/(name+".wav"))
        return {"single":name,"check":listen.inspect(folder/(name+".wav"))}
    with tempfile.TemporaryDirectory() as td:
        out=Path(td)/"matched"
        report=meter.ab(paths['A'],paths['B'],out)
        stats={}
        for name in "AB":
            raw=out/(name.lower()+".raw")
            path=folder/(name+".wav")
            graph.stereo_wav(raw,path)
            measured=report["matched_"+name.lower()]
            check=listen.inspect(path)
            stats[name]=dict(lufs=measured["integrated_lufs"],dbtp=measured["true_peak_dbtp"],
                             issues=check["issues"],duration=check["duration_s"],hints=check["hints"],active_spread_db=check["active_spread_db"])
    stats["band_delta_B_minus_A_db"]=report["band_delta_b_minus_a_db"]
    stats["same_audio"]=paths["A"].stat().st_size==paths["B"].stat().st_size and identical(*[paths[k] for k in "AB"])
    stats["scope"]="Level-matched within peak headroom. Choose by ear. Mono loss and noise flags are prompts."
    return stats

def identical(a,b):
    with a.open("rb") as x,b.open("rb") as y:
        while frame:=x.read(65536):
            if frame!=y.read(len(frame)):return False
        return not y.read(1)

def audio(scores,folder):
    engine(True)
    import instrument
    renders={};backend=[]
    with tempfile.TemporaryDirectory() as d, nam_worker(scores,d):
        for k,s in scores.items():
            path=Path(d)/k
            result=instrument.render(s,path,metrics=False)
            renders[k]=path/"master.raw"
            for n in result["graph"]["nodes"]:
                if "model_sha256" in n:
                    executable=os.getenv("AI_INSTRUMENT_NAM_RENDER","")
                    backend.append({"take":k,"model_sha256":n["model_sha256"],"worker":Path(executable).name})
        result=pair_files(renders,folder)
    if backend:result["nam"]=backend
    return result

def ab_wav(a,b,folder):
    engine(True)
    import graph
    with tempfile.TemporaryDirectory() as td:
        paths={}
        for k,p in zip("AB",(a,b)):
            paths[k]=Path(td)/k
            with wave.open(str(p),"rb") as w,paths[k].open("xb") as dst:
                ch=w.getnchannels()
                if ch not in (1,2) or w.getframerate()!=44100 or w.getsampwidth()!=2:
                    raise ValueError("compare needs 44.1 kHz PCM16 mono or stereo WAV")
                left=w.getnframes()
                while left>0:
                    x=array.array("h",w.readframes(min(left,16384)))
                    if not x or len(x)%ch:raise ValueError("truncated WAV")
                    if sys.byteorder!="little":x.byteswap()
                    graph.write_arr(dst,array.array("i",x if ch==2 else (v for v in x for _ in range(2))))
                    left-=len(x)//ch
        return pair_files(paths,folder)
