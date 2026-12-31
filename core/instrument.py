#!/usr/bin/env python3
"""AI-oriented offline instrument CLI. stdout is one JSON value; diagnostics use stderr."""
import argparse
import array
from jamlin_hash import sha256_file
import json
import math
import os
import pathlib
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import wave
import graph

ROOT = pathlib.Path(__file__).resolve().parent
NATIVE = ROOT / "build/instrument"
SAN = ROOT / "build/instrument_san"
SCHEMA_VERSION = "ai-instrument.score/0.8"
DEFAULT_ADSR = [5, 100, 700, 100]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(argv, **kwargs):
    return subprocess.run([str(x) for x in argv], check=True, text=True,
                          capture_output=True, **kwargs)


def build(sanitizer=False):
    run(["sh", ROOT / "build.sh"] + (["--san"] if sanitizer else []))


def describe():
    if not NATIVE.is_file():
        build()
    return json.loads(run([NATIVE, "--describe"]).stdout)


def integer(x, low, high, name):
    require(type(x) is int and low <= x <= high, f"{name}: expected integer {low}..{high}")
    return x


def keys(obj, required, allowed, name):
    require(isinstance(obj, dict), f"{name}: expected object")
    require(set(required) <= set(obj) <= set(allowed), f"{name}: unknown or missing fields")


def prepare(score, desc):
    """Validate authored music, then materialize an optional, reproducible take once."""
    if isinstance(score,dict) and "humanize" in score:
        require(score.get("schema")==SCHEMA_VERSION,"humanize needs score/0.8")
        _compile({k:v for k,v in score.items() if k!="humanize"},desc)
        import humanize
        score=humanize.apply(score)
    return score,_compile(score,desc)


def compile_score(score, desc):
    return prepare(score,desc)[1]


def _compile(score, desc):
    """Validate exact integer units; no silent clamping or ignored fields."""
    keys(score, ["schema", "sample_rate", "duration_frames", "tracks"],
         ["schema", "sample_rate", "duration_frames", "tracks", "graph"], "score")
    require(score["schema"] in (SCHEMA_VERSION,"ai-instrument.score/0.7","ai-instrument.score/0.6","ai-instrument.score/0.5","ai-instrument.score/0.4","ai-instrument.score/0.3"), "unsupported score schema")
    require(score["sample_rate"] == desc["sample_rate"], "unsupported sample rate")
    total = integer(score["duration_frames"], 1, desc["max_samples"], "duration_frames")
    tracks = score["tracks"]
    require(isinstance(tracks, list) and 0 <= len(tracks) <= desc["max_tracks"] and (tracks or "graph" in score), "track count outside native capacity")
    by_id = {x["id"]: x for x in desc["engines"]}
    lines = [f"L {total}"]
    pending = []
    expressions=[]
    used_ids = set()
    block = desc["block_frames"]
    ceil = lambda n: (n + block - 1) // block
    for i, t in enumerate(tracks):
        keys(t, ["id", "engine", "notes"], ["id", "engine", "notes", "patch", "adsr", "cutenv", "bend16", "bend_ms", "ftype", "asset", "matrix", "automation", "phonemes"], f"track {i}")
        label = t["id"]
        require(isinstance(label, str) and 0 < len(label) <= 128 and label not in used_ids, "invalid or duplicate track id")
        used_ids.add(label)
        require(isinstance(t["engine"], str) and t["engine"] in by_id, "unavailable engine")
        e = by_id[t["engine"]]
        patch = t.get("patch", [p["default"] for p in e["params"]])
        if isinstance(patch, dict):
            require(set(patch) <= {str(p["index"]) for p in e["params"]}, "patch keys must be integer indices encoded as strings")
            patch = [patch.get(str(p["index"]), p["default"]) for p in e["params"]]
        require(isinstance(patch, list) and len(patch) == 8, "patch: expected 8 raw parameters")
        patch = [integer(v, p["min"], p["max"], f"patch[{j}]") for j,(v,p) in enumerate(zip(patch,e["params"]))]
        adsr = t.get("adsr", DEFAULT_ADSR)
        require(isinstance(adsr, list) and len(adsr) == 4, "adsr: [attack_ms,decay_ms,sustain_permille,release_ms]")
        adsr = [integer(v, 0, m, f"adsr[{j}]") for j,(v,m) in enumerate(zip(adsr,[10000,10000,1000,10000]))]
        release = max(1,ceil(adsr[3]*desc["sample_rate"]//1000))
        fields = [i,e["native_index"],*adsr,integer(t.get("cutenv",0),-127,127,"cutenv"),
                  integer(t.get("bend16",0),-768,768,"bend16"),
                  integer(t.get("bend_ms",0),0,10000,"bend_ms"),
                  integer(t.get("ftype",0),0,2,"ftype"),*patch]
        lines.append("T "+" ".join(map(str,fields)))
        if t["engine"]=="asset":
            a=t.get("asset");keys(a,["path","type"],["path","type","root","preset","cycle_frames"],"asset")
            require(a["type"] in ("wav","sf2"),"asset type")
            require((patch[0]==4)==(a["type"]=="sf2"),"SF2 requires asset mode 4; WAV modes 0..3 and 5")
            path=pathlib.Path(a["path"]).resolve()
            require(path.is_file() and len(str(path))<370 and "\n" not in str(path) and "\r" not in str(path),"asset path not a local usable file")
            root=integer(a.get("root",60),0,127,"asset root");preset=integer(a.get("preset",0),0,65535,"SF2 preset")
            if patch[0]==5:require("cycle_frames" in a,"bank needs cycle_frames");preset=integer(a["cycle_frames"],16,8192,"cycle frames")
            else:require("cycle_frames" not in a,"cycle_frames only for bank")
            lines.append(f"A {i} {1 if a['type']=='wav' else 2} {root} {preset} {path}")
        else:require("asset" not in t,"asset supplied to nonasset engine")
        if "matrix" in t:
            require(t["engine"]=="creative" and patch[0]==22,"MATRIXFM mode required")
            m=t["matrix"];keys(m,["ratios_milli","waves","carriers_milli","routes_milli"],["ratios_milli","waves","carriers_milli","routes_milli"],"matrix")
            vals=[]
            for field,lo,hi,n in [("ratios_milli",1,16000,6),("waves",0,4,6),("carriers_milli",-1000,1000,6),("routes_milli",-8000,8000,36)]:
                a=m[field];require(isinstance(a,list) and len(a)==n,field+" length");vals.extend(integer(x,lo,hi,field) for x in a)
            lines.append("M "+str(i)+" "+" ".join(map(str,vals)))
        if t["engine"]=="fm6":require(patch[7]<=7,"FM6 user/bank slots not exposed; choose factory index 0..7")
        aut=t.get("automation",[])
        if "phonemes" in t:
            require(t["engine"]=="phoneme" and isinstance(t["phonemes"],list),"phonemes need phoneme engine and array")
            choices=e["params"][1]["choices"]
            for ph in t["phonemes"]:
                require(isinstance(ph,list) and len(ph)==2 and ph[1] in choices,"phoneme: [frame, symbol]")
                aut=[*aut,[ph[0],1,choices.index(ph[1])]]
        require(isinstance(aut,list) and len(aut)<=desc["max_events"],"automation count")
        for a in aut:
            require(isinstance(a,list) and len(a)==3,"automation: [frame,param_index,value]")
            frame=integer(a[0],0,total-1,"automation frame");k=integer(a[1],0 if t["engine"]=="phoneme" else 1,8,"automation param")
            require(ceil(frame)<ceil(total) and not (t["engine"]=="fm6" and k==7),"automation timing/mode")
            d=e["params"][k] if k!=8 else {"min":-768,"max":768};value=integer(a[2],d["min"],d["max"],"automation value")
            lines.append(f"U {i} {frame} {k} {value}")
        notes = t["notes"]
        require(isinstance(notes,list), "notes: expected array")
        for j,n in enumerate(notes):
            expr=None
            if isinstance(n,dict):
                keys(n,["at","length","pitch","velocity","expression"],["at","length","pitch","velocity","expression"],"expressive note")
                expr=n["expression"];n=[n["at"],n["length"],n["pitch"],n["velocity"]]
            require(isinstance(n,list) and len(n)==4, "note: [start_frame,duration_frames,midi_note,velocity]")
            st=integer(n[0],0,total-1,"start_frame")
            le=integer(n[1],1,total-st,"note duration")
            pitch=integer(n[2],0,127,"midi note")
            vel=integer(n[3],1,127,"velocity")
            on=ceil(st); off=max(on+1,ceil(st+le))
            require(off+release+1<ceil(total),"note/release extends past timeline")
            if expr is not None:
                require(isinstance(expr,list) and 1<=len(expr)<=desc["max_events"],"expression point count")
                prev=-1
                for epoint in expr:
                    require(isinstance(epoint,list) and len(epoint)==3,"expression [offset_frame,bend16,level_permille]")
                    frame=integer(epoint[0],0,le,"expression frame");integer(epoint[1],-768,768,"expression bend");integer(epoint[2],0,1000,"expression level")
                    require(ceil(frame)>prev and ceil(frame)<=off-on,"expression control-block order/timing");prev=ceil(frame)
                require(expr[0][0]==0,"expression must begin at frame zero")
            pending.append((st,le,i,pitch,vel,expr))
            require(len(pending)<=desc["max_events"], "event capacity exceeded")
    require(pending or (not tracks and "graph" in score), "no notes or audio-only graph")
    if "graph" in score:graph.validate_graph(score["graph"],used_ids,graph.fx_description()["effects"])
    # Sort by start only, maintaining caller's order at equal starts.
    ordered=sorted(pending,key=lambda n:n[0])
    lines.extend("N "+" ".join(map(str,n[:5])) for n in ordered)
    for j,n in enumerate(ordered):
        if n[5]:
            expressions.extend(f"X {j} "+" ".join(map(str,x)) for x in n[5])
    require(len(expressions)<=desc["max_events"],"expression event capacity")
    lines.extend(expressions)
    return "\n".join(lines)+"\n"


digest = sha256_file


def samples(path):
    with path.open("rb") as f:
        while data:=f.read(32768):
            a=array.array("i")
            a.frombytes(data)
            if sys.byteorder!="little": a.byteswap()
            yield a


def analyze(path):
    count=0; nonzero=0; peak=0; sumsq=0; total=0
    for a in samples(path):
        count+=len(a); nonzero+=sum(v!=0 for v in a)
        peak=max(peak,max(map(abs,a),default=0))
        sumsq+=sum(v*v for v in a); total+=sum(a)
    require(count>0, "empty raw stem")
    return {"sha256":digest(path),"frames":count,"nonzero_frames":nonzero,
            "peak_raw":peak,"rms_fs":math.sqrt(sumsq/count)/32768,"dc_fs":total/count/32768}


def wav_dry(paths, dest, fs):
    # Two passes; bounded memory. This is a MONO preview, not mixing/mastering.
    def summed():
        for blocks in zip(*(samples(p) for p in paths), strict=True):
            yield [sum(frame) for frame in zip(*blocks,strict=True)]
    peak=max((max(map(abs,a),default=0) for a in summed()),default=0)
    scale=min(1,32767*10**(-1/20)/peak) if peak else 1
    with wave.open(str(dest),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(fs)
        for a in summed():
            out=array.array("h",(round(v*scale) for v in a))
            if sys.byteorder!="little":out.byteswap()
            w.writeframesraw(out.tobytes())
    return {"file":dest.name,"channels":1,"sample_rate":fs,"scale_raw_to_pcm16":scale,"peak_raw_before":peak}


def render(score,out,preview=False,san=False,solo=None,metrics=True):
    desc=describe()
    original=score
    score,text=prepare(original,desc)
    out=pathlib.Path(out).resolve()
    require(not out.exists(),"output directory must not exist (no overwrite)")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".render-",dir=out.parent) as t:
        temp=pathlib.Path(t); data=temp/"result";data.mkdir()
        timeline=temp/"timeline.txt";timeline.write_text(text)
        cmd=[SAN if san else NATIVE,timeline,data]+([solo] if solo is not None else [])
        stats=json.loads(run(cmd,env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0") if san else None).stdout) if score["tracks"] else {"sample_rate":44100,"samples":score["duration_frames"],"tracks":0,"events":0,"seconds":0,"max_voices":0,"parts":[]}
        paths=sorted(data.glob("stem-*.raw"))
        expected=1 if solo is not None else len(score["tracks"])
        require(len(paths)==expected,"wrong stem count")
        require(all(p.stat().st_size==stats["samples"]*4 for p in paths),"wrong stem length")
        stats["audio_seconds"]=stats["samples"]/stats["sample_rate"]
        stats["realtime_factor"]=stats["audio_seconds"]/max(stats["seconds"],1e-9) if score["tracks"] else None
        stats["stems"]=[dict(file=p.name,track_id=score["tracks"][int(p.stem.split("-")[-1])]["id"],
                            **analyze(p)) for p in paths] if metrics else []
        if "graph" in score and solo is None:
            stats["graph"]=graph.run_graph(score["graph"],{score["tracks"][i]["id"]:p for i,p in enumerate(paths)},data,san)
            if any(n["op"] in ("sampler","performance","soundfont") for n in score["graph"]["nodes"]):
                import soundcheck
                stats["soundcheck"]=soundcheck.inspect(score)
            if preview:stats["preview"]=graph.stereo_wav(data/"master.raw",data/"preview.wav")
        elif preview:stats["dry_preview"]=wav_dry(paths,data/"preview.wav",stats["sample_rate"])
        if "humanize" in original:
            (data/"take.json").write_text(json.dumps(score,separators=(",",":"))+"\n")
            stats["take"]="take.json"
        (data/"score.json").write_text(json.dumps(original,separators=(",",":"))+"\n")
        (data/"report.json").write_text(json.dumps(stats,indent=2)+"\n")
        data.rename(out)
    return stats


def make_score(desc,ntracks,voices,seconds=1,held_seconds=0.55):
    fs=desc["sample_rate"]
    # Isolated held test notes; no existing musical material.
    tracks=[]
    for i in range(ntracks):
        e=desc["engines"][i%6]
        notes=[[0,round(fs*held_seconds),40+j,76] for j in range(voices)]
        tracks.append({"id":f"test-{i}","engine":e["id"],"adsr":[5,100,700,100],"notes":notes})
    return {"schema":SCHEMA_VERSION,"sample_rate":fs,"duration_frames":round(fs*seconds),"tracks":tracks}


def selftest():
    build(True); desc=describe()
    report={"schema":"ai-instrument.test/0.3","host":{"arch":platform.machine(),"os":platform.system(),
      "compiler":run([os.getenv("CC","cc"),"--version"]).stdout.splitlines()[0],"python":platform.python_version()},
      "native":desc,"checks":[],"load_tests":[]}
    def record(name,fn):
        try:
            result=fn();report["checks"].append({"id":name,"pass":True,"result":result})
        except Exception as e:
            detail=e.stderr if isinstance(e,subprocess.CalledProcessError) else str(e)
            report["checks"].append({"id":name,"pass":False,"error":detail[-3000:]})
    with tempfile.TemporaryDirectory() as temp:
        base=pathlib.Path(temp)
        copy=base/"instrument.stripped";shutil.copy2(NATIVE,copy)
        report["native_size_bytes"]={"unstripped":NATIVE.stat().st_size}
        if shutil.which("strip"):
            run(["strip",copy]);report["native_size_bytes"]["stripped"]=copy.stat().st_size
        if shutil.which("size"):
            report["native_sections"]=run(["size",NATIVE]).stdout
        score=make_score(desc,6,1)
        normal=render(score,base/"normal",True)
        record("all_six_nonzero_concurrent",lambda: (require(all(s["nonzero_frames"]>0 for s in normal["stems"]) and normal["six_engine_blocks"]>0,"missing audible signal or concurrency"),normal["six_engine_blocks"])[1])
        hashes=[s["sha256"] for s in normal["stems"]]
        def repeat():
            second=render(score,base/"second")
            require([s["sha256"] for s in second["stems"]]==hashes,"nondeterminism");return hashes
        record("determinism",repeat)
        def solo():
            for i in range(6):
                s=render(score,base/f"solo-{i}",solo=i)
                require(s["stems"][0]["sha256"]==hashes[i],f"track {i} differs")
            return 6
        record("track_isolation",solo)
        def parity():
            s=render(score,base/"san",san=True);require([p["sha256"] for p in s["stems"]]==hashes,"sanitized render differs");return 6
        record("sanitizer_parity",parity)
        def invalid():
            bad=make_score(desc,1,1);bad["tracks"][0]["patch"]=[999]*8
            try:compile_score(bad,desc)
            except ValueError:return True
            raise AssertionError("invalid patch accepted")
        record("invalid_patch_rejection",invalid)
        def overflow():
            bad=make_score(desc,1,17)
            try:render(bad,base/"overflow")
            except subprocess.CalledProcessError as e:
                require("voice capacity exceeded" in e.stderr,"unexpected failure");require(not (base/"overflow").exists(),"partial result committed");return True
            raise AssertionError("voice overflow accepted")
        record("voice_capacity_rejection",overflow)
        for n,v in [(1,1),(1,8),(4,8),(8,16),(16,16)]:
            try:
                # Native runtime is self-measured, including writes. Do not use Python analysis timing.
                s=render(make_score(desc,n,v),base/f"load-{n}-{v}",metrics=False)
                require(s["max_voices"]==n*v,"not all requested voices active")
                report["load_tests"].append({"tracks":n,"requested_voices":n*v,"max_active_voices":s["max_voices"],
                    "native_seconds":s["seconds"],"audio_seconds":s["audio_seconds"],
                    "realtime_factor":s["realtime_factor"],"native_reported_rss_kib":s["rss_kib"],"pass":True})
            except Exception as e:
                report["load_tests"].append({"tracks":n,"requested_voices":n*v,"pass":False,"error":str(e)})
        def sustained():
            runs=[]
            for i in range(3):
                dest=base/f"sustained-{i}"
                s=render(make_score(desc,16,16,seconds=6,held_seconds=5.5),dest,metrics=False)
                require(s["max_voices"]==256,"not all requested voices active")
                require(all(p["max_voices"]==16 for p in s["parts"]),"missing active voices")
                runs.append({"native_seconds":s["seconds"],"audio_seconds":s["audio_seconds"],
                             "realtime_factor":s["realtime_factor"],"native_reported_rss_kib":s["rss_kib"]})
                shutil.rmtree(dest)
            return {"tracks":16,"simultaneous_notes":256,"hold_seconds":5.5,
                    "timeline_seconds_requested":6,"runs":runs,
                    "median_realtime_factor":statistics.median(x["realtime_factor"] for x in runs)}
        record("sustained_max_load_three_runs",sustained)
        def stress_sanitizer():
            s=render(make_score(desc,16,16),base/"stress-san",san=True,metrics=False)
            require(s["max_voices"]==256,"not all voices active");return 256
        record("max_load_sanitizer",stress_sanitizer)
        with wave.open(str(base/"normal/preview.wav"),"rb") as w:
            record("preview_wav",lambda:({"frames":w.getnframes(),"sample_rate":w.getframerate(),"channels":w.getnchannels()} if w.getnframes()==normal["samples"] and w.getframerate()==desc["sample_rate"] else (_ for _ in ()).throw(ValueError("WAV mismatch"))))
    report["passed"]=all(x["pass"] for x in report["checks"]+report["load_tests"])
    report["limitations"]=["RSS reported by native process may reflect launcher high-water; not incremental DSP memory",
       "native timings include raw stem writes; excludes Python orchestration/analysis; one run per short load, three sustained max-load runs",
       "sanitizer uses ASan/UBSan with leak detection disabled; not exhaustive",
       "signal nonzero and integrity checks are not aesthetic or fidelity evaluation"]
    return report


def main():
    ap=argparse.ArgumentParser();sp=ap.add_subparsers(dest="cmd",required=True)
    sp.add_parser("describe");sp.add_parser("effects");sp.add_parser("studio");sp.add_parser("build");sp.add_parser("selftest");sp.add_parser("baseline-test");sp.add_parser("capabilities")
    sp.add_parser("take").add_argument("score",type=pathlib.Path)
    sp.add_parser("soundcheck").add_argument("score",type=pathlib.Path)
    v=sp.add_parser("validate");v.add_argument("score",type=pathlib.Path)
    r=sp.add_parser("render");r.add_argument("score",type=pathlib.Path);r.add_argument("output",type=pathlib.Path);r.add_argument("--preview",action="store_true")
    a=ap.parse_args()
    if a.cmd=="describe":output=describe()
    elif a.cmd=="effects":
        describe();output=graph.fx_description()
        import studio
        output["studio"]=studio.descriptor()
        output["optional_processors"]=["stretch_hq","nam"]
    elif a.cmd=="studio":
        import studio
        output=studio.descriptor()
    elif a.cmd=="build":build();output=describe()
    elif a.cmd=="capabilities":output=json.loads((ROOT/"capabilities.json").read_text())
    elif a.cmd=="baseline-test":output=selftest()
    elif a.cmd=="selftest":
        import test04,test05,test06,test07,test08,test09,test10
        sections={"regression":test04.test(),"extensions":test05.test(False),"advanced":test06.test(False),"acoustic":test07.test(False),"feel":test08.test(False),"sound_sources":test09.test(),"studio":test10.test()}
        output={"schema":"ai-instrument.test/0.10-combined","passed":all(v["passed"] for v in sections.values()),**sections,"pass_count":sum(v["pass_count"] for v in sections.values()),"check_count":sum(v["check_count"] for v in sections.values())}
    else:
        score=json.loads(a.score.read_text())
        if a.cmd=="take":output=prepare(score,describe())[0]
        elif a.cmd=="soundcheck":
            import soundcheck
            output=soundcheck.inspect(prepare(score,describe())[0])
        elif a.cmd=="validate":
            compile_score(score,describe());output={"valid":True,"scope":"schema/ranges/timeline; actual voice budget checked during render"}
        else:output=render(score,a.output,a.preview)
    print(json.dumps(output,separators=(",",":"),allow_nan=False))
    return 0 if a.cmd not in ("selftest","baseline-test") or output["passed"] else 1

if __name__=="__main__":
    try:sys.exit(main())
    except Exception as e:
        detail=e.stderr if isinstance(e,subprocess.CalledProcessError) else str(e)
        print(json.dumps({"error":type(e).__name__,"message":detail.strip()[-4000:]}),file=sys.stderr)
        sys.exit(1)
