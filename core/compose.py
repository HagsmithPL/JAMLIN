"""Optional deterministic original composition primitives. No stored songs or grade gate."""
import json,math,random,sys,hashlib,collections,itertools,pathlib
import music
FS=44100
# Grid positions in beats, original broad genre idioms; exact rhythm can be replaced.
STYLE={
 "house":(124,[0,1,2,3],[1,3],[.5,1.5,2.5,3.5],[.5,1.5,2.5,3.5]),
 "techno":(138,[0,1,2,3],[1,3],[i/4 for i in range(16)],[0,.75,1.5,2,2.75,3.5]),
 "trance":(138,[0,1,2,3],[1,3],[.5,1.5,2.5,3.5],[i/2+.25 for i in range(8)]),
 "hard_dance":(155,[0,1,2,3],[1,3],[.5,1.5,2.5,3.5],[.5,1.5,2.5,3.5]),
 "drum_and_bass":(174,[0,2.5],[1,3],[i/2 for i in range(8)],[0,1.75,2.5]),
 "dubstep":(140,[0,1.5],[2],[i/2 for i in range(8)],[0,.75,1.5,2.5,3.25]),
 "hyperpop":(152,[0,1.5,2.75],[1,3],[i/4 for i in range(16)],[0,.75,2,2.75]),
 "synthwave":(104,[0,2],[1,3],[i/2 for i in range(8)],[i/2 for i in range(8)]),
 "hip_hop_trap":(142,[0,1.75,2.75],[2],[i/2 for i in range(8)],[0,1.75,2.75]),
 "rock_metal":(146,[0,.5,2,2.75],[1,3],[i/2 for i in range(8)],[0,.5,1,1.5,2,2.75,3,3.5]),
 "latin":(106,[0,1.5,2.5],[.75,2,3.5],[0,.5,1.5,2,2.5,3.5],[0,1.5,2.5,3.5]),
 "pop":(112,[0,2,2.5],[1,3],[i/2 for i in range(8)],[0,1.5,2,3.5]),
 "eurodance":(142,[0,1,2,3],[1,3],[.5,1.5,2.5,3.5],[.5,1.5,2.5,3.5]),
 "garage":(132,[0,1.75,2.5],[1,3],[.5,1.25,2.5,3.25],[0,.75,1.5,3]),
 "breakbeat":(133,[0,1.5,2.75],[1,3],[i/2 for i in range(8)],[0,.75,2,3.5]),
 "future_bass":(150,[0,1.5,2.75],[2],[.5,1.5,2.5,3.5],[0,1.5,2.75]),
 "reggaeton":(96,[0,1.5,2,3.5],[.75,2.75],[i/2 for i in range(8)],[0,1.5,2,3.5]),
 "afrobeat":(112,[0,1.5,2.75],[1,3.5],[0,.5,1.25,2,2.75,3.5],[0,1.25,2.5,3.5]),
 "funk":(106,[0,.75,2,2.75],[1,3],[i/4 for i in range(16)],[0,.5,1.25,2,2.75,3.5]),
 "punk":(176,[0,2,2.5],[1,3],[i/2 for i in range(8)],[0,1,2,3]),
 "metal":(172,[0,.25,.5,.75,2,2.25,2.5,2.75,3.5],[1,3],[i/2 for i in range(8)],[0,.25,.5,1.5,2,2.5,3.25]),
 "kpop":(120,[0,1.5,2,3.25],[1,3],[i/2 for i in range(8)],[0,.75,2,3.25]),
 "jazz":(112,[0,2],[1,3],[0,.67,1,1.67,2,2.67,3,3.67],[0,1,2,3]),
 "ambient":(72,[],[],[],[0,2]),
 "orchestral":(90,[0],[],[],[0,2]),
 "experimental":(118,[0,1.25,2.75],[1.5,3.25],[.25,.75,1.5,2.5,3.75],[0,1.25,2.75]),
}
ROLES={"kick","snare","hat","bass","chord","lead","arp","texture"}
def rng(seed,*parts):
    d=hashlib.sha256(json.dumps([seed,*parts],sort_keys=True,separators=(",",":")).encode()).digest()
    return random.Random(int.from_bytes(d[:8],"little"))
def voicelead(pcs,previous,low=48,high=76):
    """Choose close inversions with preserved chord classes, no compulsory harmony rule."""
    if not pcs or len(pcs)>6 or not 0<=low<high<=127:raise ValueError("voicing bounds")
    candidates=[[n for n in range(low,high+1) if n%12==p%12] for p in pcs]
    if any(not v for v in candidates):raise ValueError("no voicing")
    if math.prod(map(len,candidates))>100000:raise ValueError("voicing search too large")
    target=sorted(previous) or [low+7+4*i for i in range(len(pcs))]
    def cost(v):
        v=sorted(v)
        return sum(abs(n-target[min(i,len(target)-1)]) for i,n in enumerate(v))+.18*(v[-1]-v[0])+sum(6 for a,b in zip(v,v[1:]) if b-a<3)
    return sorted(min(itertools.product(*candidates),key=cost))
def motif(seed,n,scale_len):
    r=rng(seed,"motif");return [[i*.5,.35,r.randrange(scale_len),r.randrange(72,101)] for i in range(n) if i==0 or r.random()<.76]
def generate(recipe):
    if set(recipe)-{"seed","genre","bpm","meter","root","mode","degrees","chords","sections","parts","motif","rhythms","humanize","swing","part_seeds","tail_seconds"}:raise ValueError("unknown composition field")
    genre=recipe.get("genre","house");style=STYLE.get(genre)
    if style is None:
        if "rhythms" not in recipe:raise ValueError("custom genre needs rhythms")
        style=STYLE["pop"]
    seed=recipe.get("seed",1);bpm=recipe.get("bpm",style[0]);meter=recipe.get("meter",4);root=recipe.get("root",48);mode=recipe.get("mode","natural_minor")
    if type(meter)is not int or not 2<=meter<=12 or type(root)is not int or not 24<=root<=72 or not isinstance(bpm,(int,float)) or not 20<=bpm<=255:raise ValueError("composition meter/root/tempo")
    iv=music.knowledge()["scales"][mode];rh=dict(zip(("kick","snare","hat","bass"),style[1:]))
    rh={k:[round(t*meter/4,6) for t in v] for k,v in rh.items()}
    for k,v in recipe.get("rhythms",{}).items():
        if k not in ROLES or not isinstance(v,list) or len(v)>96 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<meter for x in v):raise ValueError("rhythm")
        rh[k]=v
    sections=recipe.get("sections",[{"bars":4,"energy":.3,"roles":["chord","texture"]},{"bars":4,"energy":.65},{"bars":8,"energy":1},{"bars":4,"energy":.45}])
    if not isinstance(sections,list) or not 1<=len(sections)<=64:raise ValueError("sections")
    plan=[];bars=0
    for s in sections:
        if set(s)-{"bars","energy","roles","variant","name"} or type(s.get("bars")) is not int or not 1<=s["bars"]<=64 or not 0<=s.get("energy",.8)<=1 or not set(s.get("roles",ROLES))<=ROLES:raise ValueError("section")
        plan.extend([s]*s["bars"]);bars+=s["bars"]
    if bars*meter*60/bpm+recipe.get("tail_seconds",2)>298:raise ValueError("length")
    deg=recipe.get("degrees",[0,5,2,6] if len(iv)>=7 else [0,2,3,1])
    if not isinstance(deg,list) or not 1<=len(deg)<=64 or any(type(x)is not int or not 0<=x<len(iv) for x in deg):raise ValueError("degrees")
    supplied=recipe.get("chords")
    if supplied is not None and (not isinstance(supplied,list) or not 1<=len(supplied)<=64 or any(not isinstance(x,list) or not 1<=len(x)<=6 or any(type(p)is not int or not 0<=p<=127 for p in x) for x in supplied)):raise ValueError("chords")
    motif0=recipe.get("motif",motif(seed,8,len(iv)))
    if not isinstance(motif0,list) or len(motif0)>64 or any(not isinstance(x,list) or len(x)!=4 or not 0<=x[0]<meter or not 0<x[1]<=meter or type(x[2]) is not int or not -48<=x[2]<=48 or type(x[3]) is not int or not 1<=x[3]<=127 for x in motif0):
        # Default phrase scales to odd meters.
        if "motif" in recipe:raise ValueError("motif [beat,duration,scale degree,velocity]")
        motif0=[[a*meter/4,d*meter/4,p,v] for a,d,p,v in motif0]
    desc=json.loads((pathlib.Path(__file__).parent/"native-description.json").read_text())
    engines={x["id"]:x for x in desc["engines"]}
    parts=recipe.get("parts",[
        {"id":"kick","role":"kick","engine":"creative","patch":{"0":28},"adsr":[0,140,0,50],"gain_db":-8},
        {"id":"snare","role":"snare","engine":"drum","gain_db":-12},
        {"id":"hat","role":"hat","engine":"creative","patch":{"0":29},"adsr":[0,45,0,30],"gain_db":-20},
        {"id":"bass","role":"bass","engine":"analog","patch":{"0":6},"adsr":[3,100,730,80],"gain_db":-11},
        {"id":"chord","role":"chord","engine":"super","patch":{"0":5},"adsr":[30,250,600,350],"gain_db":-19},
        {"id":"lead","role":"lead","engine":"fm6","adsr":[5,100,550,140],"gain_db":-16},
        {"id":"arp","role":"arp","engine":"phase","adsr":[3,90,400,60],"gain_db":-19},
    ])
    if not isinstance(parts,list) or not 1<=len(parts)<=16:raise ValueError("parts")
    tracks=[];mix=[];harmony=[]
    for b in range(bars):
        d=deg[b%len(deg)];pcs=supplied[b%len(supplied)] if supplied else [root+iv[(d+i)%len(iv)]+12*((d+i)//len(iv)) for i in (0,2,4)]
        prev=harmony[-1]["voicing"] if harmony else []
        harmony.append({"bar":b,"pcs":[n%12 for n in pcs],"root":pcs[0]%12,"voicing":voicelead(list(dict.fromkeys(pcs)),prev,48,76)})
    for part in parts:
        if set(part)-{"id","role","engine","patch","adsr","gain_db","pan","octave","density"} or part.get("role") not in ROLES or part.get("engine") not in engines or not isinstance(part.get("id"),str):raise ValueError("part")
        role=part["role"];pn=part["id"];r=rng(seed,pn,recipe.get("part_seeds",{}).get(pn,0));notes=[];density=part.get("density",1)
        if not 0<=density<=1:raise ValueError("density")
        def add(b,t,length,p,v):
            if not 0<=t<meter:return
            length=min(length,meter-t)
            if length<=0:return
            v=max(1,min(127,round(v)))
            p+=12*part.get("octave",0)
            if not 0<=p<=127:raise ValueError("part pitch range")
            notes.append([round(b*meter+t,7),round(length,7),p,v])
        for b,s in enumerate(plan):
            e=s.get("energy",.8)
            if role not in s.get("roles",ROLES) or e<=0:continue
            hm=harmony[b];pcs=hm["voicing"];base=36+(hm["root"]-36)%12
            if role in ("kick","snare","hat","bass"):
                for j,t in enumerate(rh[role]):
                    if (j and r.random()>density*(.45+.55*e)) or (not j and density==0):continue
                    if role=="kick":p=36;dur=.16;v=100+e*16
                    elif role=="snare":p=38;dur=.14;v=91+e*15
                    elif role=="hat":p=42;dur=.08;v=56+e*22+(-8 if j%2 else 4)
                    else:
                        p=base+(0 if j%4!=3 else (7 if genre=="rock_metal" else 12));dur=min(.35,meter-t);v=78+e*21
                    add(b,t,dur,p,v+r.randint(-4,4))
            elif role in ("chord","texture"):
                for p in pcs:add(b,0,meter*.83 if role=="chord" else meter*.95,p+(12 if role=="texture" else 0),53+e*25)
            elif role=="arp":
                if e>=.45:
                    for j,t in enumerate(rh.get("arp",[i*.5 for i in range(meter*2)])):
                        if r.random()<density*e:add(b,t,.22,pcs[(j+b)%len(pcs)]+12,62+e*28)
            elif role=="lead":
                if e>=.5:
                    var=s.get("variant",0)
                    for j,(t,d,p,v) in enumerate(motif0):
                        if r.random()>density*(.65+.35*e):continue
                        if j==0:note=pcs[0]+12
                        else:
                            q=(p+(1 if var and j%3==2 else 0));note=60+(root%12)+iv[q%len(iv)]+12*(q//len(iv))
                            while note>84:note-=12
                            while note<60:note+=12
                        add(b,t,d,note,v*(.8+.2*e))
        if notes:
            track={k:part[k] for k in ("id","engine","patch","adsr") if k in part};track["beat_notes"]=notes;tracks.append(track);mix.append({"source":pn,"gain_db":part.get("gain_db",-15),"pan":part.get("pan",0)})
    if not tracks:raise ValueError("empty generated arrangement")
    intent={"bpm":bpm,"beats":bars*meter,"tracks":tracks,"graph":{"nodes":[{"id":"sum","op":"mix","inputs":mix}],"output":"sum"},"tail_seconds":recipe.get("tail_seconds",2),"swing":recipe.get("swing",0)}
    if "humanize" in recipe:intent["humanize"]=recipe["humanize"]
    score=music.compile_beats(intent)
    return {"score":score,"bpm":bpm,"meter":meter,"harmony":harmony,"motif":motif0,"seed":seed,"sections":sections}
def reflect(score,bpm=120,meter=4):
    """Describe musical structure, not prescribe corrections or rate art."""
    by=[];bars=collections.defaultdict(list);pcs=collections.Counter()
    barframes=music.frame(meter,bpm)
    for t in score["tracks"]:
        notes=[(n["at"],n["length"],n["pitch"],n["velocity"]) if isinstance(n,dict) else n for n in t["notes"]]
        if not notes:continue
        pitches=[n[2] for n in notes];v=[n[3] for n in notes];starts=collections.Counter(n[0]//barframes for n in notes)
        for n in notes:
            if t["engine"]!="drum" and not (t["engine"]=="creative" and isinstance(t.get("patch"),dict) and t["patch"].get("0") in (28,29)):
                pcs[n[2]%12]+=n[1];bars[n[0]//barframes].append(n[2]%12)
        by.append({"id":t["id"],"notes":len(notes),"range":[min(pitches),max(pitches)],"velocity_range":[min(v),max(v)],"notes_by_bar":dict(starts)})
    keys=[]
    for mode,iv in music.knowledge()["scales"].items():
        if mode not in ("major","natural_minor","dorian","mixolydian","phrygian","lydian"):continue
        for r in range(12):
            keys.append([sum(pcs[(r+k)%12] for k in iv)/max(1,sum(pcs.values())),r,mode])
    chords={}
    qualities=music.knowledge()["chords"]
    for k,notes in bars.items():
        present=set(notes);matches=[]
        for root in range(12):
            for q,intervals in qualities.items():
                shape={(root+n)%12 for n in intervals}
                score=len(shape&present)/max(1,len(shape|present))
                matches.append([round(score,4),root,q])
        chords[k]=sorted(matches,reverse=True)[:3]
    return {"possible_chords_by_bar":chords,"parts":by,"pitch_class_duration":dict(pcs),"possible_keys":sorted(keys,reverse=True)[:5],"bar_pitch_classes":{k:sorted(set(v)) for k,v in bars.items()},"qualification":"Structural evidence only; ambiguous key and intentional repetitions are valid. No automatic repair."}
if __name__=="__main__":
    try:
        cmd=sys.argv[1]
        if cmd=="genres":out={"styles":list(STYLE),"custom":"rhythms, chord progression, motif, parts, sections and meter override any style"}
        elif cmd in ("generate","score"):out=generate(json.loads(pathlib.Path(sys.argv[2]).read_text()));out=out["score"] if cmd=="score" else out
        elif cmd=="reflect":out=reflect(json.loads(pathlib.Path(sys.argv[2]).read_text()),float(sys.argv[3]) if len(sys.argv)>3 else 120)
        else:raise ValueError("compose.py genres | generate RECIPE | score RECIPE | reflect SCORE [BPM]")
        print(json.dumps(out,separators=(",",":"),allow_nan=False))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
