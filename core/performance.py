"""Shared on-demand sampler performance planner; independent of source bank.
Frames at 44.1 kHz unless native_offsets=true. Never acquires samples."""
import pathlib,math,subprocess,json,collections,copy,wave,shutil
import audio,graph
FS=audio.FS;MAX=audio.MAX
need=audio.need;integer=audio.integer;num=audio.num;fields=audio.fields
ARTS=("pick","hammer","pull","slide","mute","harmonic")
def token(x):
    need(isinstance(x,str) and 0<len(x)<=80 and all(c.isalnum() or c in "_-:." for c in x),"invalid articulation/group label");return x
def nparse(x):
    if isinstance(x,list):x=dict(zip(("at","length","pitch","velocity"),x)) if len(x)==4 else {}
    need(isinstance(x,dict),"performance note")
    extra={k:v for k,v in x.items() if k in ("articulation","id","string")}
    q,ex=audio.note({k:v for k,v in x.items() if k not in extra});q={**q,**extra}
    for k in ("articulation","id"):
        if k in q:token(q[k])
    if "string" in q:integer(q["string"],0,11,"string")
    return q,ex
def lane(p,length):
    need(isinstance(p,list) and 1<=len(p)<=4096,"pedal/automation point count");last=-1
    for v in p:
        need(isinstance(v,list) and len(v)==2,"pedal [frame,value]");last=integer(v[0],last+1,length,"pedal time");num(v[1],0,1,"pedal value")
    need(p[0][0]==0,"pedal lane begins at zero")
def held(p,t):
    import bisect
    i=bisect.bisect_right(p,[t,2])-1
    return p[max(0,i)][1]
def pedals(n,qs):
    """Compute actual damper release and half pedal at physical or delayed key-off.
    Sostenuto captures only notes held at acquisition; all controllers step-held."""
    p=n.get("pedals",{});length=n["frames"];sus=p.get("sustain",[[0,0]]);sost=p.get("sostenuto",[[0,0]])
    changes=sorted(set([t for t,_ in sus]+[t for t,_ in sost]+[length]));out=[]
    rises=[t for t,v in sost if v>=.5 and (t==0 or held(sost,t-1)<.5)]
    for q,ex in qs:
        at=q["at"];off=at+q["length"];capture=any(at<=t<off and all(v>=.5 for k,v in sost if t<k<=off) and held(sost,off)>=.5 for t in rises)
        # Sustain may hold a note, but a later sostenuto press does not capture an already released key.
        for t in [off]+[i for i in changes if i>off]:
            if capture and held(sost,t)<.5:capture=False
            if t==length or (held(sus,t)<.5 and not capture):break
        out.append((t,held(sus,t),held(p.get("soft",[[0,0]]),at)))
    return out
def rvalidate(r,available):
    extra={"path","decoder","articulation","rr","trigger","group","off_by","choke_frames","one_shot","xf_in","xf_out","native_offsets","veltrack","keytrack"}
    need(isinstance(r,dict) and ("path" in r)^("source" in r),"region needs exactly one path/source")
    if "path" in r:
        need(isinstance(r["path"],str) and r["path"] and "\x00" not in r["path"],"local path")
        need(r.get("decoder","pcm") in ("pcm","ffmpeg"),"region decoder")
    base={k:v for k,v in r.items() if k not in extra};base["source"]=r.get("source","__local")
    if "loop" in base and isinstance(base["loop"],list) and len(base["loop"])==4 and base["loop"][2]=="held":
        need(not r.get("reverse",False),"reverse held loop unsupported")
        base["loop"]=[*base["loop"][:2],"forward",base["loop"][3]]
    audio.check_region(base,set(available)|{"__local"})
    if "source" in r:need(r["source"] in available,"region source must precede node")
    if "articulation" in r:token(r["articulation"])
    need(r.get("trigger","attack") in ("attack","release","key_release"),"region trigger")
    for k in ("group","off_by"):
        if k in r:token(r[k])
    if "rr" in r:
        rr=r["rr"];need(isinstance(rr,list) and len(rr)==3,"rr [group,index,count]");token(rr[0]);integer(rr[2],1,100,"rr count");integer(rr[1],1,rr[2],"rr index")
    for k in ("xf_in","xf_out"):
        if k in r:audio.pair(r[k],1,127,k)
    for k in ("one_shot","native_offsets"):
        if k in r:need(type(r[k]) is bool,k+" boolean")
    if r.get("native_offsets"):need("path" in r,"native offsets require local path")
    if r.get("one_shot"):need("loop" not in r,"one-shot may not loop")
    integer(r.get("choke_frames",128),0,FS,"choke fade")
    num(r.get("veltrack",1),0,2,"velocity tracking");num(r.get("keytrack",1),0,2,"pitch tracking")
def validate(n,available):
    op=n["op"]
    if op=="performance":
        fields(n,["id","op","frames","notes"],["id","op","frames","notes","regions","sfz","pedals","strict"])
        need(("regions" in n)^("sfz" in n),"give regions or local SFZ")
        length=integer(n["frames"],1,MAX,"performance frames")
        need(isinstance(n["notes"],list) and 1<=len(n["notes"])<=30000,"performance note count")
        ids=set();points=0
        for x in n["notes"]:
            q,ex=nparse(x);points+=len(ex);need(points<=300000,"performance expression budget");need(q["at"]+q["length"]<=length,"performance note beyond output")
            if "id" in q:need(q["id"] not in ids,"duplicate note ID");ids.add(q["id"])
        if "regions" in n:
            need(isinstance(n["regions"],list) and 1<=len(n["regions"])<=4096,"region count")
            for r in n["regions"]:rvalidate(r,available)
        else:audio.local(n["sfz"])
        p=n.get("pedals",{});need(isinstance(p,dict) and set(p)<={"sustain","sostenuto","soft"},"pedal names")
        for v in p.values():lane(v,length)
        if "strict" in n:need(type(n["strict"]) is bool,"strict boolean")
    elif op=="strings":
        fields(n,["id","op","frames","tuning","notes"],["id","op","frames","tuning","notes","excitation","max_fret"])
        length=integer(n["frames"],1,MAX,"strings frames");tu=n["tuning"];need(isinstance(tu,list) and 1<=len(tu)<=12,"string tuning")
        for t in tu:integer(t,24,84,"open pitch")
        fret=integer(n.get("max_fret",24),1,36,"max fret");need(isinstance(n["notes"],list) and 1<=len(n["notes"])<=30000,"string notes")
        points=0
        for q in n["notes"]:
            fields(q,["at","length","pitch","velocity","string"],["at","length","pitch","velocity","string","articulation","decay","position","pan","glide","expression"])
            at=integer(q["at"],0,length-1,"string note at");integer(q["length"],1,length-at,"string note duration");p=integer(q["pitch"],24,100,"string pitch");st=integer(q["string"],0,len(tu)-1,"string index")
            need(0<=p-tu[st]<=fret,"unplayable fret");integer(q["velocity"],1,127,"velocity");need(q.get("articulation","pick") in ARTS,"string articulation");num(q.get("decay",2),.05,15,"decay seconds");num(q.get("position",.23),.02,.98,"pick position");num(q.get("pan",0),-1,1,"pan");integer(q.get("glide",2205),0,FS*2,"glide frames")
            _,ex=audio.note({k:v for k,v in q.items() if k in ("at","length","pitch","velocity","expression")});points+=len(ex);need(points<=300000,"string expression budget");need(all(-12<=x[1]<=12 for x in ex),"strings bend range")
        if "excitation" in n:need(n["excitation"] in available,"excitation must precede")
    elif op=="amp_model":
        fields(n,["id","op","source"],["id","op","source","oversample","stages","drive","bias","sag","bass_clean","hp_hz","lp_hz","tone","gain","mix"])
        need(n["source"] in available,"amp source");need(type(n.get("oversample",4)) is int and n.get("oversample",4) in (1,2,4),"oversample 1,2,4")
        integer(n.get("stages",2),1,4,"amp stages")
        for k,lo,hi,d in AMP:num(n.get(k,d),lo,hi,k)
    elif op=="sympathetic":
        fields(n,["id","op","source","pitches"],["id","op","source","pitches","pedal","wet","closed_decay","open_decay"])
        need(n["source"] in available,"sympathetic source");need(isinstance(n["pitches"],list) and 1<=len(n["pitches"])<=88,"resonance pitches")
        for x in n["pitches"]:num(x,24,108,"resonance pitch")
        for k,lo,hi,d in (("wet",0,1,.3),("closed_decay",.03,2,.1),("open_decay",.05,15,3.5)):num(n.get(k,d),lo,hi,k)
        need(n.get("open_decay",3.5)>=n.get("closed_decay",.1),"opened decay < closed")
        lane(n.get("pedal",[[0,1]]),MAX)
    else:raise ValueError("unknown performance operation")
AMP=[("drive",1,40,5),("bias",-.8,.8,.05),("sag",0,1,.3),("bass_clean",0,1,0),("hp_hz",10,1500,80),("lp_hz",500,18000,6500),("tone",-1,1,0),("gain",0,4,.8),("mix",0,1,1)]
def fade_weight(r,v):
    out=1.
    if "xf_in" in r:
        a,b=r["xf_in"];out*=float(v>=a) if a==b else min(1,max(0,(v-a)/(b-a)))
    if "xf_out" in r:
        a,b=r["xf_out"];out*=float(v<=b) if a==b else min(1,max(0,(b-v)/(b-a)))
    return out
def source_rate(path,decoder):
    try:
        with wave.open(str(path),"rb") as w:return w.getframerate()
    except (wave.Error,EOFError):
        need(decoder=="ffmpeg" and shutil.which("ffprobe"),"native offset needs ffprobe")
        p=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-select_streams","a:0","-show_entries","stream=sample_rate","-of","json",str(path)],capture_output=True,text=True,timeout=20)
        need(p.returncode==0,"source sample rate unavailable");return int(json.loads(p.stdout)["streams"][0]["sample_rate"])
def schedule(n,regions,refs,base,san=False):
    """Select active zones before decoding. Bounded event list. Render disjoint
    path groups, then sum, so large banks need not load all regions."""
    length=n["frames"];qs=sorted([nparse(x) for x in n["notes"]],key=lambda x:x[0]["at"]);pp=pedals(n,qs);events=[];pointcount=0;bytes_decoded=0;counter=collections.Counter();selected=set();decoded={};rates={}
    for j,((q,ex),(off,half,soft)) in enumerate(zip(qs,pp)):
        p,v=q["pitch"],q["velocity"];art=q.get("articulation","default")
        matches=[(i,r) for i,r in enumerate(regions) if r.get("articulation","default")==art and r.get("key",[0,127])[0]<=p<=r.get("key",[0,127])[1] and r.get("velocity",[1,127])[0]<=v<=r.get("velocity",[1,127])[1] and fade_weight(r,v)>0]
        # All layers in one RR group see one shared per-note position.
        rr_groups={r["rr"][0]:r["rr"][2] for _,r in matches if "rr" in r};chosen={}
        for g,count in rr_groups.items():
            counts={r["rr"][2] for _,r in matches if r.get("rr",[None])[0]==g};need(len(counts)==1,"round-robin count mismatch")
            # Counters per articulation and rounded key; attack/release layers follow same position.
            k=(g,art,round(p));chosen[g]=counter[k]%count+1;counter[k]+=1
        attack_count=0
        for i,r in matches:
            if "rr" in r and r["rr"][1]!=chosen[r["rr"][0]]:continue
            trigger=r.get("trigger","attack");at=q["at"] if trigger=="attack" else off if trigger=="release" else q["at"]+q["length"]
            if trigger=="attack":attack_count+=1
            if at>=length:continue
            # No unused paths opened. Local data only.
            if "path" in r:
                path=audio.local(r["path"]);decoder=r.get("decoder","pcm");key=(str(path),decoder)
                if key not in decoded:
                    need(len(decoded)<512,"decoded source count");dst=base/f"perf-assets-{len(decoded)}-{id(n)}.raw";audio.decode(path,dst,decoder,san);decoded[key]=dst;bytes_decoded+=dst.stat().st_size;need(bytes_decoded<=512*1024*1024,"decoded bank scratch budget")
                    if r.get("native_offsets"):rates[key]=source_rate(path,decoder)
                src=decoded[key]
                if r.get("native_offsets") and key not in rates:rates[key]=source_rate(path,decoder)
                ratio=FS/rates[key] if r.get("native_offsets") else 1
            else:src=refs[r["source"]];ratio=1
            frames=src.stat().st_size//8;start=round(r.get("start",0)*ratio);end=round(r["end"]*ratio) if "end" in r else frames
            need(0<=start<end<=frames,"performance sample bounds")
            if "loop" in r:
                ls,le,mode,xf=r["loop"];ls,le,xf=round(ls*ratio),round(le*ratio),round(xf*ratio);mode={"forward":1,"pingpong":2,"held":3}[mode]
            else:ls,le,mode,xf=start,end,0,0
            need(start<=ls<le<=end and xf<=(le-ls)//2,"performance loop bounds")
            step=r.get("rate",FS)/FS*2**(((p-r.get("root",60))*r.get("keytrack",1)+r.get("tune_cents",0)/100)/12)
            gain=(10**(r.get("gain_db",0)/20)*(v/127)**r.get("veltrack",1))*fade_weight(r,v)*(1-.35*soft)
            need(1/1024<=step<=128 and 0<=gain<=16,"performance speed/gain")
            dur=max(1,off-at) if trigger=="attack" else max(1,min(length-at,math.ceil((end-start)/step)))
            rel=round(r.get("release",0)*(1+3*half)) if trigger=="attack" else 0
            if r.get("one_shot"):dur=max(1,math.ceil((end-start)/step));rel=0
            dur=min(dur,length-at);rel=min(rel,length-at-dur)
            expr=copy.deepcopy(ex) if trigger=="attack" else [[0,0,1,0]]
            # Expression knots beyond playable duration are irrelevant.
            expr=[x for x in expr if x[0]<=dur+rel]
            if not expr:expr=[[0,0,1,0]]
            for _,bend,_,_ in expr:need(1/1024<=step*2**(bend/12)<=128,"performance expression speed")
            row=[0,at,dur,start,end,mode,int(r.get("reverse",False)),ls,le,xf,step,gain,r.get("pan",0),min(r.get("attack",0),dur),rel,len(expr)]
            pointcount+=len(expr);need(pointcount<=1000000,"layer expression budget")
            events.append({"path":src,"row":row,"expression":expr,"group":r.get("group"),"off_by":r.get("off_by"),"choke":r.get("choke_frames",128),"note":j,"trigger":trigger,"region":i})
            selected.add(i);need(len(events)<=30000,"performance event count")
        if n.get("strict",True):need(attack_count>0,f"no attack matched pitch {p}, articulation {art}")
    need(events,"no selected events")
    # Exclusive groups can choke existing voices, never other simultaneous layers
    # of the same note. Apply a fade beginning at the incoming event timestamp.
    events.sort(key=lambda e:(e["row"][1],e["note"],e["region"]));active=collections.defaultdict(list);choked=0
    for e in events:
        at=e["row"][1]
        if e["off_by"]:
            g=e["off_by"];valid=[]
            for u in active[g]:
                row=u["row"];end=row[1]+row[2]+row[14]
                if end<=at:continue
                if u["note"]==e["note"] or row[1]==at:valid.append(u);continue
                age=at-row[1];fade=min(e["choke"],end-at,length-at)
                # Preserve the original attack/release envelope before the choke.
                # Add a second multiplicative expression ramp without modifying
                # prior playback (including a voice already in its release).
                original=u["expression"]
                def value(t):
                    import bisect
                    i=max(0,bisect.bisect_right([z[0] for z in original],t)-1)
                    a=original[i]
                    if i+1==len(original):return [t,*a[1:]]
                    b=original[i+1];f=(t-a[0])/(b[0]-a[0]);return [t,*[x+(y-x)*f for x,y in zip(a[1:],b[1:])]]
                last=age+fade;start=max(0,age-1) if not fade else age
                knots=sorted(set([z[0] for z in original if z[0]<last]+[start,last]))
                revised=[]
                for t in knots:
                    z=value(t);z[2]*=1 if t<age else (max(0,1-(t-age)/fade) if fade else 0);revised.append(z)
                need(len(revised)<=4096,"choke expression limit")
                u["expression"]=revised;row[15]=len(revised);choked+=1
            active[g]=valid
        if e["group"]:active[e["group"]].append(e)
    return events,{"selected_regions":len(selected),"decoded_paths":len(decoded),"layers":len(events),"release_events":sum(e["trigger"]!="attack" for e in events),"choked":choked,"pedal_extended":sum(t>q["at"]+q["length"] for (q,_),(t,_,_) in zip(qs,pp))}
def render_events(events,target,base,length,san):
    groups=[];paths=[];current=[];mem=0
    # Group by source path to avoid loading each source twice in a batch.
    by=collections.defaultdict(list)
    for e in events:by[e["path"]].append(e)
    for p,es in by.items():
        size=p.stat().st_size;need(size<=128*1024*1024,"performance source exceeds native budget")
        if current and (len(paths)>=64 or mem+size>128*1024*1024):groups.append((paths,current));paths=[];current=[];mem=0
        paths.append(p);mem+=size;current.extend(es)
    if current:groups.append((paths,current))
    outs=[]
    for j,(paths,evs) in enumerate(groups):
        cfg=base/f"perf-{id(events)}-{j}.txt";dst=target if len(groups)==1 else base/f"perf-{id(events)}-{j}.raw"
        with cfg.open("w") as f:
            f.write(f"{length} {len(evs)}\n")
            for e in evs:
                row=e["row"][:];row[0]=paths.index(e["path"]);f.write(" ".join(map(str,row))+"\n");f.writelines(" ".join(map(str,z))+"\n" for z in e["expression"])
        stat=graph.run_fx(["--sample",dst,cfg,*paths],san);outs.append(dst)
    if len(groups)>1:graph.mix([(p,0,0,{}) for p in outs],target);import meter;stat=meter.analyze(target,2)
    return {**stat,"batches":len(groups)}
def execute(n,refs,target,base,san=False):
    op=n["op"];cfg=target.with_suffix(".cfg")
    if op=="performance":
        if "sfz" in n:
            import sfz
            reg=sfz.load(n["sfz"])["regions"]
        else:reg=n["regions"]
        for r in reg:rvalidate(r,refs)
        events,stat=schedule(n,reg,refs,base,san);return {**render_events(events,target,base,n["frames"],san),**stat}
    if op=="strings":
        notes=sorted(n["notes"],key=lambda q:q["at"]);lines=[f'{n["frames"]} {len(notes)} {len(n["tuning"])}\n']
        for q in notes:
            ex=q.get("expression",[[0,0,1,0]])
            lines.append(" ".join(map(str,[q["at"],q["length"],q["string"],q["pitch"],ARTS.index(q.get("articulation","pick")),q.get("decay",2),q.get("position",.23),q["velocity"]/127,q.get("pan",0),q.get("glide",2205),len(ex)]))+"\n")
            lines.extend(" ".join(map(str,z))+"\n" for z in ex)
        cfg.write_text("".join(lines));args=["--strings",target,cfg]+([refs[n["excitation"]]] if "excitation" in n else [])
        return {**graph.run_fx(args,san),"string_notes":len(notes),"strings":len(n["tuning"])}
    if op=="amp_model":
        cfg.write_text(" ".join(map(str,[n.get("oversample",4),n.get("stages",2),*[n.get(k,d) for k,_,_,d in AMP]]))+"\n")
        return graph.run_fx(["--amp-model",refs[n["source"]],target,cfg],san)
    if op=="sympathetic":
        src=refs[n["source"]];frames=src.stat().st_size//8;p=n.get("pedal",[[0,1]])
        need(p[-1][0]<frames,"pedal beyond resonance input")
        cfg.write_text(" ".join(map(str,[len(n["pitches"]),len(p),n.get("wet",.3),n.get("closed_decay",.1),n.get("open_decay",3.5),*n["pitches"]]))+"\n"+"".join(f"{t} {v}\n" for t,v in p))
        return graph.run_fx(["--sympathetic",src,target,cfg],san)
    raise ValueError("unknown performance op")
