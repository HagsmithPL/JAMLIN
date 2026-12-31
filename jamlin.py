#!/usr/bin/env python3
"""JAMLIN 0.1.4. JSON in, editable takes and evidence out."""
import argparse, json, os, sys, shutil, tempfile, wave, subprocess, math
from fractions import Fraction
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from contextlib import contextmanager
import workspace,playroom
import arrange, fret, listen, rig, shiny, takes, vocal

VERSION="music-brain/0.1"
ROOT=takes.ROOT
def read(path):
    if path=="-":return json.load(sys.stdin)
    return json.loads(Path(path).read_text(encoding="utf-8"))

def dump(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False)

def write(path,data):
    with path.open("x",encoding="utf-8") as f:f.write(dump(data)+"\n")

@contextmanager
def fresh(dest):
    out=Path(dest).absolute()
    if out.exists() or out.is_symlink():raise ValueError("select a new output directory")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        work=Path(td)/"take";work.mkdir()
        yield work
        if out.exists():raise ValueError("output appeared during rendering")
        work.rename(out)

def doctor():
    have=(ROOT/"instrument.py").is_file()
    nam=os.getenv("AI_INSTRUMENT_NAM_RENDER","")
    lv=os.getenv("AI_BRAIN_NAM_LV2","")
    return dict(environment=workspace.limits(),project="JAMLIN",version="0.1.4",schema=VERSION,engine_source=have,native_built=have and all(os.access(ROOT/"build"/p,os.X_OK) for p in ("instrument","fx")),
        tools={k:bool(shutil.which(k)) for k in ("sh","cc","python3","ffmpeg","sfizz_render","c++","ffprobe","sox")},
        optional_imports={k:bool(find_spec(k)) for k in ("parselmouth","essentia","pedalboard","onnxruntime","mido","guitarpro","numpy","scipy","librosa","soundfile")},
        nam_worker_configured=bool(nam and os.access(nam,os.X_OK)),lv2_present=bool(lv and (Path(lv)/"neural_amp_modeler.so").is_file()),
        default_network=False,scope="Presence only. Test a short excerpt before committing to a session.",
        commands=["play","guitar","subset","vocal","listen","compare","review","remember","ideas","styles","doctor","resources","acquire","request","import","benchmark","checkpoint","evaluate","export","explore","jam","inspect","palette","mount","audition","reflect","render"])

def ideas(keys):
    path=ROOT/"optional/producer/moves.json"
    if not path.is_file():return {"moves":{},"reason":"optional 0.10 producer absent"}
    d=read(path);out={}
    for name in keys:
        for k in d["paths"].get(name,[name]):
            if k not in d["moves"]:raise ValueError("unknown idea "+k)
            when,action,control,test,source=d["moves"][k]
            out[k]=dict(when=when,try_move=action,control=control,listen_for=test,reference=d["sources"].get(source,source))
    return out

def recall(path,style):
    if not path or not Path(path).exists():return {}
    out={}
    with open(path,encoding="utf-8") as f:
        for line in f:
            item=json.loads(line)
            if item["style"]==style and item["move"] in (*arrange.MOVES,"bank"):
                if item["choice"]=="reset":out.pop(item["move"],None)
                else:out[item["move"]]={k:v for k,v in item.items() if k in ("choice","why","names")}
    return out

def remember(report,choice,why,path):
    d=read(report)
    if d.get("schema")!=VERSION or "experiment" not in d or d.get("scores")!=["A","B"]:
        raise ValueError("select a report with two alternatives")
    if not why.strip() or len(why)>400:raise ValueError("give a short listening note (1..400 characters)")
    if choice not in ("A","B","reset"):raise ValueError("expected A, B or reset")
    if d.get("task")=="guitar":
        names=d.get("bank_names",[])
        if not names or not all(names) or len(set(names))!=2:raise ValueError("compare two named banks first")
        note=dict(style="guitar/"+d["chain"],move="bank",names=names,choice=choice,why=why)
    elif d.get("task")=="play":
        note=dict(style=d["style"],move=d["experiment"]["move"],choice=choice,why=why)
    else:raise ValueError("expected a play or guitar report")
    prefix=""
    if Path(path).exists():
        recall(path,note["style"])
        with open(path,"rb") as f:
            if f.seek(0,2):
                f.seek(-1,2)
                if f.read(1)!=b"\n":prefix="\n"
    with open(path,"a",encoding="utf-8") as f:f.write(prefix+dump(note)+"\n")
    return note

def validate(s):
    # Static validation uses the distributed engine tables. No compiler or DSP invoked.
    if (ROOT/"native-description.json").is_file():
        takes.engine()
        import instrument,graph
        if s["tracks"]:
            instrument.prepare({k:v for k,v in s.items() if k!="graph"},read(ROOT/"native-description.json"))
        elif s.get("sample_rate")!=44100 or not 0<s.get("duration_frames",0)<=44100*600:
            raise ValueError("Invalid sample score timing")
        graph.validate_graph(s["graph"],{t["id"] for t in s["tracks"]},read(ROOT/"fx-description.json")["effects"])
    else:
        for t in s["tracks"]:
            for n in t["notes"]:
                a,d,p,v=arrange.unpack(n)
                if not (a>=0 and d>0 and a+d<=s["duration_frames"] and 0<=p<=127 and 1<=v<=127):
                    raise ValueError("invalid note")

def play(q,memory,render):
    if sum(k in q for k in ("score","recipe","beats"))!=1:raise ValueError("choose one score, recipe, or beats object")
    q=deepcopy(q)
    allowed={"score","recipe","beats","intent","protect","style","roles","move","bpm","meter","bars","pivot","balance","space","targets","focus","explore","respond","mount","exact_motif"}
    if set(q)-allowed:raise ValueError("unknown brief fields "+str(sorted(set(q)-allowed)))
    if "recipe" in q:
        if set(q)&{"meter","bpm","bars"}:raise ValueError("keep bpm, meter and sections inside recipe")
        takes.engine()
        import compose
        r=q["recipe"];g=playroom.compose_brief(q)
        s=g["score"];q.update(bpm=g["bpm"],meter=g["meter"],bars=len(g["harmony"]))
        q.setdefault("style",r.get("genre","house"))
        if "parts" in r:q.setdefault("roles",{z["role"]:z["id"] for z in r["parts"]})
        if q.get("respond") or q.get("exact_motif") or any(set(z)&{"develop","transition"} for z in r["sections"]):playroom.perform(g,q)
    elif "respond" in q or "exact_motif" in q:raise ValueError("respond needs recipe")
    elif "beats" in q:
        takes.engine()
        import music
        s=music.compile_beats(q["beats"]);q.update(bpm=q["beats"]["bpm"])
        q.setdefault("bars",math.ceil(Fraction(str(q["beats"]["beats"]))/q.get("meter",4)))
    else:
        s=read(q["score"]) if isinstance(q["score"],str) else q["score"]
    if s.get("sample_rate")!=44100 or not s.get("tracks"):raise ValueError("play needs 44.1 kHz native note tracks")
    for flag in ["balance","space","exact_motif"]:
        if flag in q and type(q[flag]) is not bool:raise ValueError(f"{flag} must be boolean")
    if not isinstance(q.get("intent",""),str):raise ValueError("intent must be text")
    if q.get("space") and not q.get("balance"):raise ValueError("space uses the balance pass")
    takes.mix_if_dry(s)
    validate(s)
    levels=None
    if q.get("balance"):
        if not render:raise ValueError("balance measures stems. Use --render or omit balance.")
        takes.engine(True)
        levels=takes.produce(s,q)
    style=q.get("style","session")
    if not isinstance(style,str) or not style:raise ValueError("style must be a name")
    b,report=arrange.choose(s,q,recall(memory,style))
    report.update(validation="native tables" if (ROOT/"native-description.json").is_file() else "basic note bounds only",style=style,bpm=q["bpm"],meter=q.get("meter",4),intent=q.get("intent",""),balance=levels)
    if levels:validate(s)
    if b:
        validate(b)
        move=report["experiment"]["move"]
        report["idea"]=ideas([arrange.MOVES[move][0]])
    if "recipe" in q:
        report["discover"]=["inspect SCORE --track ID","explore perform","mount SCORE TRACK OUT","reflect FOLDER"]
    if q.get("mount") or ("recipe" in q and any("voices" in z for z in r["sections"])):
        for score in (s,b):
            if score is None:continue
            if "humanize" in score:
                import humanize
                frozen=humanize.apply(score)
                if frozen is not score:score.clear();score.update(frozen)
            if "recipe" in q:playroom.voices(score,q)
            for key,spec in q.get("mount",{}).items():playroom.mount(score,key,spec)
            validate(score)
        if levels:report["balance_scope"]="Base synth levels. Recheck new timbres in context."
    return s,b,report

def guitar(q,memory=None):
    # Compare available banks on the same part, using structural evidence only.
    if any(k in q for k in ("banks","sfz")) and (ROOT/"sfz.py").is_file():takes.engine()
    candidates=q.get("banks")
    if candidates is None:candidates=[{k:q[k] for k in ("sfz","regions","shiny_cache") if k in q}]
    elif any(k in q for k in ("sfz","regions","shiny_cache")):raise ValueError("use banks or a single bank")
    if not isinstance(candidates,list) or not 1<=len(candidates)<=16:raise ValueError("give 1..16 candidate banks")
    named=[x.get("name","") for x in candidates]
    if any(not isinstance(n,str) for n in named) or len(set(n for n in named if n))!=sum(bool(n) for n in named):
        raise ValueError("bank names must be distinct strings")
    choices=[];checked=[]
    for i,bank in enumerate(candidates):
        name=bank.get("name",f"bank-{i+1}")
        detail={"name":name};checked.append(detail)
        query={k:v for k,v in q.items() if k not in ("sfz","regions","banks","shiny_cache")}
        if sum(k in bank for k in ("sfz","regions","shiny_cache"))>1:raise ValueError("one source per bank")
        if "shiny_cache" in bank:
            p=shiny.bank(q["chords"],bank["shiny_cache"],q.get("budget",25000000))
            zones=p.pop("regions",None);detail.update(p)
            if not zones:continue
            query["regions"]=zones
        elif "sfz" in bank:query["sfz"]=bank["sfz"]
        elif "regions" in bank:query["regions"]=bank["regions"]
        try:a,b,d=rig.pair(query)
        except (KeyError,ValueError,OSError,ImportError) as ex:
            detail["blocked"]=str(ex);continue
        detail.update(issues=d.get("A",{}).get("issues",[]),blocked=d["blocked"])
        if not (a or b):continue
        cover=d["A"]["coverage"]
        def count(key,n=2):return sum(row[key]<n for row in cover.values())
        rank=[int(not a),len(d["A"]["conflicts"]),count("velocity_sets"),count("release",1),count("min_rr"),
              sum(not x["recorded_strings"] for x in cover.values())]
        detail["gaps"]=rank
        choices.append((rank,i,a,b,d))
    if type(q.get("compare_banks",False)) is not bool:raise ValueError("compare_banks must be boolean")
    if q.get("compare_banks"):
        if len(candidates)!=2:raise ValueError("compare_banks needs exactly two explicit banks")
        if len(choices)!=2 or not all(c[2] for c in choices):
            return None,None,dict(status="plan_only",candidates=checked,reason="Both banks must cover the original voicing.")
        (_,_,a,_,ra),(_,_,b,_,rb)=choices
        if a["graph"]["nodes"][0]["notes"]!=b["graph"]["nodes"][0]["notes"]:
            raise ValueError("performance changed during bank comparison")
        return a,b,dict(status="paired",experiment="same performance and chain, change only the bank",
             chain=ra["chain"],bank_names=named,candidates=checked,A=ra["A"],B=rb["A"],ideas=ideas(["layers","touch"]))
    if not choices:
        return None,None,dict(status="plan_only",candidates=checked,playing=fret.plan(q),next="Supply a local bank or inspect the subset cost.")
    pref=recall(memory,"guitar/"+choices[0][-1]["chain"]).get("bank")
    favorite=None
    if pref and set(pref["names"])<=set(named):
        favorite=pref["names"][0 if pref["choice"]=="A" else 1]
    # Only bias a bank that can play the requested voicing.
    def order(row):
        gaps,i=row[:2]
        return (gaps[0],int(named[i]!=favorite),gaps[1:],i)
    _,i,a,b,d=min(choices,key=order)
    if favorite:d["listening_preference"]=dict(name=favorite,why=pref["why"],honored=named[i]==favorite)
    d.update(selected=checked[i]["name"],candidates=checked,
        gaps_order=["original_unavailable","string_conflicts","single_layer_or_gap","missing_releases","limited_alternates","unknown_strings"],
        ideas=ideas(["layers","cab"] if d["chain"]!="di" else ["layers","voicing"]))
    return a,b,d

def analyse(path,holds,pitch,rhythm):
    result=listen.inspect(path,holds)
    if pitch:
        import parselmouth as pm, statistics, math
        tr=pm.Sound(str(path)).to_pitch_ac(time_step=.01,pitch_floor=65,pitch_ceiling=1100)
        times=tr.xs();data=tr.selected_array["frequency"]
        result["praat"]=[]
        for a,b in (holds or [[0,result["duration_s"]]]):
            z=data[(times>=a)&(times<b)];v=z[z>0]
            result["praat"].append(dict(voiced=round(len(v)/max(len(z),1),3),
                median_midi=round(69+12*math.log2(statistics.median(v)/440),2) if len(v) else None))
    if rhythm:
        if result["duration_s"]<6:raise ValueError("use at least six seconds for rhythm estimates")
        import essentia.standard as es
        audio=es.MonoLoader(filename=str(path),sampleRate=44100)()
        bpm,beats,conf,_,_=es.RhythmExtractor2013(method="multifeature")(audio)
        key,scale,strength=es.KeyExtractor(sampleRate=44100)(audio)
        result["estimates"]=dict(bpm=round(bpm,2),beats=len(beats),confidence=round(conf,2),key=key,mode=scale,strength=round(strength,3))
    return result

def run(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    cmds=parser.add_subparsers(dest="cmd")
    cmds.add_parser("styles")
    cmds.add_parser("explore").add_argument("topic",nargs="?",choices=["recipe","perform","sounds","sessions"])
    p=cmds.add_parser("render")
    p.add_argument("score");p.add_argument("out")
    cmds.add_parser("reflect").add_argument("folder")
    cmds.add_parser("palette").add_argument("query")
    p=cmds.add_parser("inspect")
    p.add_argument("score");p.add_argument("--track");p.add_argument("--limit",type=int,default=6);p.add_argument("--offset",type=int,default=0)
    for name in ("jam","mount","audition"):
        p=cmds.add_parser(name)
        p.add_argument("file")
        if name!="jam":p.add_argument("track")
        p.add_argument("out")
        if name=="mount":
            p.add_argument("--bank");p.add_argument("--cache",default="cache/kawai")
            p.add_argument("--fetch",action="store_true");p.add_argument("--links",action="store_true")
            p.add_argument("--budget",type=int,default=25000000)
            p.add_argument("--render",action="store_true")
    p=cmds.add_parser("doctor")
    p.add_argument("--probe",action="store_true")
    p.add_argument("--network",action="store_true")
    p.add_argument("--schema",action="store_true")
    p.add_argument("--refresh",action="store_true")
    p=cmds.add_parser("export")
    p.add_argument("folder");p.add_argument("zip");p.add_argument("--audio",action="store_true")
    cmds.add_parser("benchmark").add_argument("out")
    cmds.add_parser("evaluate").add_argument("folder")
    cmds.add_parser("resources").add_argument("query",nargs="?",default="")
    p=cmds.add_parser("request")
    for field in ("id","why","blocked","alternative"):p.add_argument(field)
    for name in ("import","acquire"):
        p=cmds.add_parser(name)
        p.add_argument("id")
        if name=="import":p.add_argument("file")
        else:p.add_argument("--authorized",action="store_true")
        p.add_argument("dest")
        p.add_argument("--budget",type=int,default=25000000)
    p=cmds.add_parser("checkpoint")
    p.add_argument("batch");p.add_argument("out")
    p.add_argument("--limit",type=int,default=1)
    p.add_argument("--seconds",type=float,default=180)
    p=cmds.add_parser("ideas");p.add_argument("keys",nargs="+")
    for name in ("play","guitar"):
        p=cmds.add_parser(name);p.add_argument("brief");p.add_argument("out")
        p.add_argument("--render",action="store_true")
        p.add_argument("--memory")
    p=cmds.add_parser("subset");p.add_argument("brief");p.add_argument("cache");p.add_argument("--fetch",action="store_true")
    p.add_argument("--links",action="store_true")
    p.add_argument("--from-dir")
    p=cmds.add_parser("remember");p.add_argument("report");p.add_argument("choice",choices=["A","B","reset"]);p.add_argument("memory");p.add_argument("why")
    p=cmds.add_parser("vocal");p.add_argument("brief");p.add_argument("--midi")
    p=cmds.add_parser("review");p.add_argument("score");p.add_argument("bpm",type=float);p.add_argument("--meter",type=int,default=4)
    p=cmds.add_parser("listen");p.add_argument("wav");p.add_argument("--holds",type=json.loads);p.add_argument("--pitch",action="store_true");p.add_argument("--rhythm",action="store_true")
    p=cmds.add_parser("compare");p.add_argument("a");p.add_argument("b");p.add_argument("out")
    args=parser.parse_args(argv);cmd=args.cmd
    if cmd in (None,"doctor"):
        if getattr(args,"schema",False):return run(["explore","recipe"])
        info=doctor()
        if getattr(args,"probe",False):
            info["execution"],info["probe_cached"]=playroom.cached_probe(args.refresh)
        if getattr(args,"network",False):info["environment"]["network"]=workspace.network()
        return info
    if cmd=="export":return workspace.export(args.folder,args.zip,args.audio)
    if cmd=="explore":
        takes.engine()
        return playroom.explore(args.topic)
    if cmd=="render":
        score=read(args.score)
        takes.mix_if_dry(score)
        validate(score)
        with fresh(args.out) as dest:
            write(dest/"A.json",score)
            report=dict(scores=["A"],audio=takes.audio({"A":score},dest))
            write(dest/"report.json",report)
        return report
    if cmd=="reflect":return playroom.reflect(args.folder)
    if cmd=="palette":
        info=run(["resources",args.query])
        return dict(matches=info["matches"][:4],piano="mount SCORE TRACK OUT",local="--bank BANK.json",native=playroom.colors(ROOT,args.query),basis="Role and brightness of recorded test probes. Audition before choosing.")
    if cmd=="inspect":return playroom.details(read(args.score),args.track,args.limit,args.offset)
    if cmd=="jam":
        info=doctor()
        can_render=info["native_built"] or (info["tools"]["sh"] and shutil.which(os.getenv("CC","cc")))
        if not can_render:
            brief=read(args.file)
            if brief.get("balance"):raise ValueError("Balance requires native stems. Preserve the brief for a workspace with a compiler.")
            with fresh(args.out) as dest:
                a,b,plan=play(brief,None,False)
                plan["scores"]=[]
                for side,s in zip("AB",(a,b)):
                    if s:write(dest/(side+".json"),s);plan["scores"].append(side)
                write(dest/"report.json",plan)
            return dict(status="unrendered",reason="Native tools unavailable",scores=plan["scores"])
        result=run(["play",args.file,args.out,"--render"])
        return dict(out=args.out,takes=result["scores"],edit=result.get("experiment"),next=result.get("discover"),warning=result.get("warning"),
                    issues={k:result["audio"].get(k,result["audio"].get("check",{})).get("issues",[]) for k in result["scores"]})
    if cmd in ("mount","audition"):
        takes.engine()
        score=read(args.file)
        if "humanize" in score:
            import humanize
            score=humanize.apply(score)
        key=args.track
        track=playroom.find(score,key)
        takes.mix_if_dry(score)
        info={}
        if cmd=="mount":
            if not track:raise ValueError("Choose a native track")
            if Path(args.out).exists():raise ValueError("Choose a fresh output")
            if args.bank:
                if args.fetch:raise ValueError("Local banks cannot request downloads")
                spec=read(args.bank)
            else:
                spec,info=playroom.piano(track,args)
                if not spec:return info
            playroom.mount(score,key,spec)
        else:
            nodes=[] if track else [n for n in score["graph"]["nodes"] if n["op"]=="performance" and n["id"]==key]
            solo=[track] if track else []
            if not track and not nodes:
                mix=next((n for n in score["graph"]["nodes"] if n["op"]=="mix" and n["id"]==key),None)
                if mix:
                    solo=[playroom.find(score,x["source"]) for x in mix["inputs"]]
                    if all(solo):nodes=[mix]
                if not nodes:raise ValueError("Choose a native track, independent performance or native submix")
            score["tracks"]=solo
            score["graph"]=dict(nodes=nodes+[dict(id="solo_out",op="mix",inputs=[dict(source=key,gain_db=-10)])],output="solo_out")
        validate(score)
        with fresh(args.out) as dest:
            write(dest/"A.json",score)
            info.update(scores=["A"],track=key)
            if cmd=="audition" or args.render:info["audio"]=takes.audio({"A":score},dest)
            write(dest/"report.json",info)
        return info
    if cmd=="benchmark":return workspace.benchmark(args.out,ROOT,doctor()["native_built"])
    if cmd=="checkpoint":return workspace.checkpoint(args,run)
    if cmd in ("resources","acquire","request","import"):
        takes.engine()
        return workspace.resources(args)
    if cmd=="evaluate":
        base=Path(args.folder)
        report=read(base/"report.json")
        return dict(audio={k:listen.inspect(base/(k+".wav")) for k in report["scores"] if (base/(k+".wav")).is_file()},
                    edit=report.get("experiment"),warning=report.get("warning"),blocked=report.get("blocked"),
                    scope="Signal checks only. Ask which take serves the musical intent.")
    if cmd=="styles":
        takes.engine()
        import compose
        return dict(genres=list(compose.STYLE),moves=arrange.MOVES,custom="recipe.rhythms or score")
    if cmd=="ideas":return ideas(args.keys)
    if cmd=="listen":return analyse(args.wav,args.holds,args.pitch,args.rhythm)
    if cmd=="remember":return remember(args.report,args.choice,args.why,args.memory)
    if cmd=="review":
        s=read(args.score);q=vars(args)
        r=arrange.review(s,q)
        return dict(observations=r,moves=arrange.opportunities(s,q,r,{}))
    if cmd=="compare":
        with fresh(args.out) as dest:
            result=takes.ab_wav(args.a,args.b,dest);write(dest/"report.json",result)
        return result
    q=read(args.brief)
    if cmd=="subset":
        d=shiny.bank(q["chords"],args.cache,q.get("budget",25000000),args.fetch,links=args.links,local=args.from_dir)
        d["regions_ready"]=len(d.pop("regions",[]))
        return d
    if cmd=="vocal":
        r=vocal.plan(q)
        if args.midi:r["midi"]=vocal.write_midi(q,args.midi)
        if q.get("dry_wav"):
            r["dry_check"]=analyse(q["dry_wav"],q.get("holds",r["holds"]),False,False)
        r["ideas"]=ideas(["comp","tune"]);r["audio_generated"]=False
        return r
    with fresh(args.out) as dest:
        a,b,r=play(q,args.memory,args.render) if cmd=="play" else guitar(q,args.memory)
        r.update(schema=VERSION,task=cmd)
        scores={k:s for k,s in zip("AB",(a,b)) if s}
        for k,s in scores.items():
            if cmd=="guitar" and (ROOT/"fx-description.json").is_file():
                takes.engine()
                import graph
                graph.validate_graph(s["graph"],set(),read(ROOT/"fx-description.json")["effects"])
            write(dest/(k+".json"),s)
        r["scores"]=list(scores)
        if args.render and scores:r["audio"]=takes.audio(scores,dest)
        elif args.render:r["render_skipped"]="no usable bank or playable score"
        if cmd=="guitar" and "audio" in r:
            for side in ["A","B"]:
                check=r["audio"].get(side,r["audio"].get("check",{}))
                spread=check.get("active_spread_db")
                if side in scores and spread is not None and spread<4:
                    check["issues"].append("low_dynamic_contrast")
                    check["hints"].append("If a responsive clean guitar was intended, compare dry picking levels, lower amp input or try another capture.")
        if r.get("audio",{}).get("same_audio"):
            r["warning"]="No audible A/B difference in the raw render. Check routing, mute state and gain."
        write(dest/"report.json",r)
    return r

if __name__=="__main__":
    try:print(dump(run()))
    except (ValueError,OSError,KeyError,TypeError,IndexError,AttributeError,ImportError,ArithmeticError,subprocess.SubprocessError,wave.Error,EOFError) as e:
        print(dump(dict(error=str(e),type=type(e).__name__)),file=sys.stderr)
        sys.exit(1)
