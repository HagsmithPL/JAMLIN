"""Local production assistant for ai-instrument 0.8. Run without arguments for JSON help."""
import argparse, bisect, collections, copy, json, math, pathlib, statistics, sys, wave
P=pathlib.Path
HERE=P(__file__).resolve().parent
def read(f):
    with open(f,encoding="utf-8") as h:return json.load(h)
def need(ok,why):
    if not ok:raise ValueError(why)
def pitch_check(path,root):
    """Check local PCM instrument notes near a proposed key, allowing octave ambiguity."""
    need(12<=root<=108,"root must be sounding MIDI 12..108")
    with wave.open(str(path),"rb") as w:
        fs=w.getframerate();nc=w.getnchannels();width=w.getsampwidth()
        need(8000<=fs<=192000 and nc in (1,2) and width in (1,2,3,4),"expected mono/stereo PCM WAV")
        raw=w.readframes(round(.85*fs))
    need(len(raw)%(width*nc)==0,"truncated WAV")
    step=max(1,fs//18000);rate=fs/step
    def val(i):
        if width==1:return raw[i]-128
        return int.from_bytes(raw[i:i+width],"little",signed=True)
    # Box average for low-cost decimation. Keep mid channel to reject silent side data.
    samples=[sum(val(i+j*width) for j in range(nc)) for i in range(0,len(raw),nc*width)]
    x=[sum(samples[i:i+step])/(nc*step*(1<<(width*8-1))) for i in range(0,len(samples)-step+1,step)]
    peak=max(map(abs,x),default=0)
    out={"file":P(path).name,"declared":root,"state":"uncertain"}
    if peak<1e-5:return out
    onset=next(i for i,v in enumerate(x) if abs(v)>.05*peak)
    out["onset_5pct_ms"]=round(1000*onset/rate,1)
    votes=[];scores=[]
    for t in (.075,.245,.425):
        start=onset+int(rate*t);n=int(rate*.13);a=x[start:start+n+int(rate*.065)]
        if len(a)<n+round(rate*.01):continue
        mu=sum(a)/len(a);a=[v-mu for v in a];z=a[:n];power=sum(v*v for v in z)
        if power<n*peak**2*.00001:continue
        def corr(k):
            y=a[k:k+n];return sum(i*j for i,j in zip(z,y))/math.sqrt(max(1e-24,power*sum(v*v for v in y)))
        opts=[]
        for d in (-12,0,12):
            period=rate/(440*2**((root+d-69)/12))
            if period<4 or period*1.05+n>len(a):continue
            ks=range(math.floor(.96*period),math.ceil(1.04*period)+1)
            quality,k=max((corr(k),k) for k in ks)
            l,m,r=corr(k-1),quality,corr(k+1)
            frac=min(.5,max(-.5,(r-l)/max(1e-12,2*(2*m-l-r))))
            f=rate/(k+frac);err=1200*math.log2(f*period/rate)
            if abs(err)<72:opts.append((d,quality,f))
        if not opts:continue
        best=max(o[1] for o in opts)
        # Subharmonic periods often score equally well. Prefer the shortest good period.
        good=[o for o in opts if o[1]>=max(.80,best-.06)]
        if good:
            d,c,f=max(good);votes.append(d);scores.append((d,c,f))
    if not votes:return out
    delta,count=collections.Counter(votes).most_common(1)[0]
    if count<2 or count!=len(votes):return out
    hz=statistics.median(e[2] for e in scores)
    out.update(state="review_octave" if delta else "consistent",delta=delta,hz=round(hz,2),windows=count,
               sounding_root_candidate=root+delta,correlation_min=round(min(e[1] for e in scores),3))
    return out

def bank_check(manifest,assets=None):
    """Manifest is a list of {id, kind, root, file?}. Only adjacent local files."""
    src=P(manifest).resolve();entries=read(src);out=[]
    base=P(assets).resolve() if assets else src.parent
    if isinstance(entries,dict) and entries.get("schema")=="ai-instrument.demo/0.8":
        fields=entries["fields"]
        need(len(entries["rows"])<=512,"bank map too large")
        entries=[dict(file=r[fields.index("file")],kind=r[fields.index("kind")],root=r[fields.index("sounding_root")]) for r in entries["rows"]]
    if isinstance(entries,dict) and entries.get("schema")=="ai-instrument.demo/0.9":
        entries=entries["rows"]
    if isinstance(entries,dict) and entries.get("schema")=="ai-instrument.mpyre-bank/1":
        entries=entries["samples"]
    need(isinstance(entries,list) and len(entries)<=512,"manifest needs <=512 entries")
    for e in entries:
        if e.get("kind") in ("drums","unpitched"):continue
        name=e["file"] if "file" in e else e["id"]+".wav"
        file=(base/name).resolve()
        need(file.parent==base and name==file.name,"use adjacent WAV basenames")
        try:r=pitch_check(file,e["root"])
        except (wave.Error,EOFError,OSError,ValueError) as exc:r={"file":name,"state":"unreadable","reason":str(exc)}
        out.append(dict(r,kind=e.get("kind","note")))
    return {"check":"root","scope":"Isolated sustained PCM notes. Octave hypotheses only. Confirm tuning and intentional transposition before editing.","counts":dict(collections.Counter(e["state"] for e in out)),"samples":out}

def choose(bank,kind,midi):
    """Rank only isolated notes from one intended instrument. Propose, never remap."""
    need(0<=midi<=127,"invalid target MIDI")
    rows=[]
    for r in bank["samples"]:
        if r.get("kind")!=kind or r.get("state") not in ("consistent","review_octave"):continue
        root=r["sounding_root_candidate"];shift=midi-root
        cents=round(100*(root-69)-1200*math.log2(r["hz"]/440),1)
        rows.append({"file":r["file"],"root":root,"shift_st":shift,"optional_equal_temperament_tune_cents":cents})
    rows.sort(key=lambda r:(abs(r["shift_st"]),abs(r["optional_equal_temperament_tune_cents"])))
    return {"midi":midi,"kind":kind,"candidates":rows[:3],"review":"Confirm intended octave, dynamics and articulation. Test without detuning first. Do not flatten expressive tuning. Use a closer source for large shifts."}

def note(x):
    if isinstance(x,list):return dict(zip(("at","length","pitch","velocity"),x))
    return x

def audit(s,bpm,bars,beats=4):
    """Read score structure only. Does not follow paths or need any sample bank."""
    need(s["sample_rate"]==44100 and 20<=bpm<=400 and 1<=bars<=2048 and 1<=beats<=32,"check tempo, meter, bars and sample rate")
    bar=44100*60*beats/bpm;end=round(bar*bars)
    need(end<=s["duration_frames"]+1,"window exceeds score")
    boundaries=[round(i*bar) for i in range(bars+1)]
    nodes=s.get("tracks",[])+s.get("graph",{}).get("nodes",[])
    rows=[];bybar={};flags=[]
    for tr in nodes:
        if "notes" not in tr:continue
        name=tr["id"];on=[note(x) for x in tr["notes"] if note(x)["at"]<end]
        if not on:continue
        bins=[[] for _ in range(bars)];bend=[];nvar=0
        for q in on:
            b=bisect.bisect_right(boundaries,q["at"])-1
            pos=(q["at"]-boundaries[b])/bar
            # Fingerprint onsets to nearest 1/48 of a beat. No quantization of the score.
            slot=min(beats*48-1,round(pos*beats*48));bins[b].append((slot,q["pitch"]))
            ex=q.get("expression",[])
            if ex and any(k[1] for k in ex):
                bend.append(tuple((round(k[0]/q["length"],2),k[1]) for k in ex))
        bybar[name]=[set(p for _,p in x) for x in bins]
        patterns=[tuple(sorted(t for t,p in x)) for x in bins if x]
        dominant=collections.Counter(patterns).most_common(1)[0][1]
        info={"id":name,"events":len(on),"bars_with_attacks":len(patterns),"distinct_onset_patterns":len(set(patterns)),"most_common_bars":dominant}
        if dominant>=4 and dominant>=.75*len(patterns):flags.append(["variation",name])
        if bend:
            nvar=collections.Counter(bend).most_common(1)[0][1];info["same_bend_contour_notes"]=nvar
            if nvar>=8 and nvar>=.8*len(on):flags.append(["bend",name])
        regions=[r for r in tr.get("regions",[]) if r.get("trigger","attack")=="attack"]
        if regions:
            info["velocity_ranges"]=len(set(tuple(r.get("velocity",[1,127])) for r in regions))
            if all(r.get("velocity",[1,127])==[1,127] and not ("xf_in" in r or "xf_out" in r) for r in regions):
                info["velocity_switching"]=False;flags.append(["layers",name])
            if len(on)*len(regions)<=3000000:
                distances=[]
                for q in on:
                    p=q["pitch"];v=q["velocity"];art=q.get("articulation","default")
                    options=[abs(p-r.get("root",60)) for r in regions if r.get("articulation","default")==art and r.get("key",[0,127])[0]<=p<=r.get("key",[0,127])[1] and r.get("velocity",[1,127])[0]<=v<=r.get("velocity",[1,127])[1] and r.get("keytrack",1)==1]
                    if options:distances.append(min(options))
                if distances:
                    info["nearest_declared_root_max_st"]=max(distances)
                    info["over_3st"]=sum(d>3 for d in distances)
                    if info["over_3st"]:flags.append(["stretch",name])
        rows.append(info)
    if len(rows)>=3 and bars>=4 and all(z["bars_with_attacks"]==bars for z in rows):flags.append(["space","ensemble"])
    pairs=[]
    for i,u in enumerate(bybar):
        for v in list(bybar)[:i]:
            dup=sum(a==b and len(a)>=3 for a,b in zip(bybar[u],bybar[v]))
            if dup>=min(4,bars) and dup>=.75*bars:pairs.append([v,u,dup]);flags.append(["voicing",[v,u]])
    return {"scope":"Attack grid from bar 1, constant tempo, quarter-note beats. Role, pitch intent, timbre and audible masking require review. Root distances are nominal, before tuning and expression.","bpm":bpm,"bars":bars,"beats":beats,"parts":rows,"same_pitch_sets_by_bar":pairs,"try":flags}

def compare(a,b):
    """Use 0.8 meter summaries. Output audition trims without touching either source."""
    def data(d):
        m=d.get("graph",d);m=m.get("meter",m)
        need(m.get("loudness_estimate_lufs") is not None,"silent or too short for loudness estimate")
        return m
    a,b=map(data,(a,b))
    need(a["sample_rate"]==b["sample_rate"] and a["frames"]==b["frames"] and a["channels"]==b["channels"],"compare equivalent windows and layouts")
    la,lb=a["loudness_estimate_lufs"],b["loudness_estimate_lufs"]
    target=min(la,lb,la-a["peak_dbfs"]-1,lb-b["peak_dbfs"]-1)
    out={"trim_db_for_audition":[round(target-la,3),round(target-lb,3)],"approx_lufs":round(target,2),"verdict":"unrated","check":"reference"}
    if a.get("band_rms_dbfs") and b.get("band_rms_dbfs"):
        out["matched_B_minus_A_db"]={k:round(b["band_rms_dbfs"][k]-v+la-lb,2) for k,v in a["band_rms_dbfs"].items() if k in b["band_rms_dbfs"]}
    out["correlations"]=[a.get("correlation"),b.get("correlation")]
    return out

def trial(s,part,move,bpm,start,count,beats=4):
    """Produce a new A/B candidate for a contiguous range of bars, using note-on scope."""
    need(20<=bpm<=400 and start>=1 and count>=1 and 1<=beats<=32,"invalid bar range")
    v=copy.deepcopy(s);bar=44100*60*beats/bpm;lo,hi=round((start-1)*bar),round((start-1+count)*bar)
    need(hi<=v["duration_frames"]+1 and v["sample_rate"]==44100,"invalid score window")
    parts=[t for t in v.get("tracks",[])+v.get("graph",{}).get("nodes",[]) if t["id"]==part and "notes" in t]
    need(len(parts)==1,"need one note-bearing part");t=parts[0];new=[]
    for event in t["notes"]:
        q=note(event)
        if lo<=q["at"]<hi:
            if move=="space":continue
            if move=="bend":
                for point in q.get("expression",[]):point[1]=0
            else:raise ValueError("unknown trial")
        new.append(event)
    t["notes"]=new
    need(new and v!=s,"no change or would remove entire part")
    return v

def motion(source,name,bpm,beats,period):
    """Tempo-relative lowpass automation for the existing native filter."""
    need(source!=name and source and name,"use distinct source and result IDs")
    need(20<=bpm<=400 and .125<=beats<=4000 and .0625<=period<=32,"tempo, length or cycle out of range")
    length=round(beats*60*44100/bpm);cycle=60*44100*period/bpm
    need(length<=44100*600 and length*12/cycle<29998,"split long automation into sections")
    def value(at):
        # Illustrative 200..3100 Hz sweep using 0.8 FILTER cutoff = 40 + 11000*p*p.
        hz=200+1450*(1-math.cos(2*math.pi*at/cycle))
        return round(32767*math.sqrt((hz-40)/11000))
    times={round(i*cycle/12) for i in range(math.ceil(length*12/cycle))}|{length-1}
    return {"op":"effect","id":name,"source":source,"effect":"filter_models",
            "params":[value(0),0,3900,32767],"automation":[[t,0,value(t)] for t in sorted(times) if t<length]}

def lookup(data,keys):
    items=data["moves"]
    if len(keys)==1 and keys[0] in data["paths"]:keys=data["paths"][keys[0]]
    need(all(k in items for k in keys),"unknown selection, run without arguments for index")
    return {"columns":data["columns"],"moves":{k:items[k] for k in keys},"sources":{i:data["sources"][i] for i in sorted(set(row[-1] for k,row in items.items() if k in keys))},"decision":data["decision"]}

def run(argv=None):
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="cmd")
    a=sub.add_parser("get");a.add_argument("keys",nargs="+")
    a=sub.add_parser("root");a.add_argument("wav");a.add_argument("midi",type=float)
    a=sub.add_parser("bank");a.add_argument("manifest");a.add_argument("--assets")
    a=sub.add_parser("motion");a.add_argument("source");a.add_argument("id");a.add_argument("bpm",type=float);a.add_argument("beats",type=float);a.add_argument("period",type=float)
    a=sub.add_parser("choose");a.add_argument("report");a.add_argument("kind");a.add_argument("target",type=int)
    a=sub.add_parser("compare");a.add_argument("a");a.add_argument("b")
    for name in ("audit","trial"):
        a=sub.add_parser(name);a.add_argument("score");a.add_argument("bpm",type=float)
        if name=="trial":
            a.add_argument("part");a.add_argument("move",choices=["space","bend"]);a.add_argument("start",type=int)
        a.add_argument("bars",type=int);a.add_argument("--beats",type=int,default=4)
    a=p.parse_args(argv)
    if a.cmd=="motion":return motion(a.source,a.id,a.bpm,a.beats,a.period)
    if a.cmd=="audit":return audit(read(a.score),a.bpm,a.bars,a.beats)
    if a.cmd=="trial":return trial(read(a.score),a.part,a.move,a.bpm,a.start,a.bars,a.beats)
    if a.cmd=="choose":return choose(read(a.report),a.kind,a.target)
    if a.cmd=="compare":return compare(read(a.a),read(a.b))
    if a.cmd=="root":return pitch_check(a.wav,a.midi)
    if a.cmd=="bank":return bank_check(a.manifest,a.assets)
    data=read(HERE/"moves.json")
    if a.cmd=="get":return lookup(data,a.keys)
    return dict(data["use"],moves=list(data["moves"]),paths=list(data["paths"]))
if __name__=="__main__":
    try:print(json.dumps(run(),ensure_ascii=False,separators=(",",":"),allow_nan=False))
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,EOFError,wave.Error,OverflowError) as e:
        print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(2)
