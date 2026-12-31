"""Contextual, reversible edits of JAMLIN Core scores. All times in frames internally."""
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib, json

FS=44100
MOVES={
    "answer":("answer","Leave the opening call intact. Give its last notes to a second sound."),
    "turn":("variation","Change the end of the returning phrase. Land on a nearby chord tone."),
    "lift":("arc","Expose the first entrance, then bring the supporting parts back together."),
    "pocket":("groove","Lean the backbeat behind the kick and give offbeats a common push."),
    "duck":("duck","Make room for the attack of the kick with a brief sidechain dip in the bass."),
    "space":("space","Leave a short opening before a section boundary."),
}
def unpack(n):
    return [n[k] for k in ("at","length","pitch","velocity")] if isinstance(n,dict) else n

def bar(at,unit):
    return int((at+.5)//unit)

def routed(score):
    if "graph" not in score:return {t["id"] for t in score["tracks"]}
    g=score["graph"]; audible={g["output"]}
    for node in reversed(g["nodes"]):
        if node["id"] not in audible:continue
        if "source" in node:audible.add(node["source"])
        for x in node.get("inputs",[]):
            audible.add(x.get("source") if isinstance(x,dict) else x)
    return audible

def where(score,q):
    bpm=q["bpm"]; meter=q.get("meter",4)
    if not (20<=bpm<=400 and 1<=meter<=16):raise ValueError("check bpm and beats per bar")
    unit=FS*60*meter/bpm
    audible=routed(score)
    tracks={t["id"]:t for t in score["tracks"] if t["notes"] and t["id"] in audible}
    names={k:k for k in ("lead","arp","chord","bass","kick","hat","snare","texture")}
    names.update(q.get("roles",{}))
    roles={r:t for r,t in names.items() if t in tracks}
    last=max((bar(sum(unpack(n)[:2])-1,unit) for t in tracks.values() for n in t["notes"]),default=0)
    bars=q.get("bars",last+1)
    if type(bars)!=int or not 1<=bars<=2048:raise ValueError("bars outside 1..2048")
    return unit,bars,tracks,roles

def review(score,q):
    unit,bars,tracks,roles=where(score,q)
    counts=[0]*bars
    plays=defaultdict(set)
    rhythms=defaultdict(lambda:defaultdict(list))
    for k,t in tracks.items():
        for n in t["notes"]:
            at,ln,p,v=unpack(n);j=bar(at,unit)
            if 0<=j<bars:
                counts[j]+=1
                for sounding in range(j,min(bars,bar(at+ln-1,unit)+1)):plays[sounding].add(k)
                rhythms[k][j].append((round((at/unit-j)*64),p))
    lead=roles.get("lead")
    drum_times=[unpack(n)[0]/unit*q.get("meter",4) for k in ("snare","hat") if k in roles for n in tracks[roles[k]]["notes"]]
    grid=sum(abs(t*4-round(t*4))<.015 for t in drum_times)
    contours=Counter()
    for row in rhythms.get(lead,{}).values():
        if len(row)>1:
            notes=sorted(row)
            contours[tuple(x[1]-notes[0][1] for x in notes)]+=1
    
    patterns=Counter(tuple(sorted(x[0] for x in v)) for v in rhythms.get(lead,{}).values())
    hits=lambda role:{(b,s) for b,ns in rhythms.get(roles.get(role),{}).items() for s,p in ns}
    k,b=hits("kick"),hits("bass")
    parts=[sorted(plays[j]) for j in range(bars)]
    identical=sum(l==r for l,r in zip(parts,parts[1:]))
    observations={"bars":bars,"attacks":counts,"changes":[[j+1,x] for j,x in enumerate(parts) if j==0 or x!=parts[j-1]],
      "same_lineup_transitions":identical,"most_repeated_lead_rhythm_bars":max(patterns.values(),default=0),
      "bass_on_kick":[len(b&k),len(b)],
      "same_lead_contour_bars":max(contours.values(),default=0),"grid_drum_hits":[grid,len(drum_times)]}
    return observations

def opportunities(score,q,data,memory):
    unit,bars,ts,r=where(score,q)
    locked=set(q.get("protect",[]))
    if locked-{t["id"] for t in score["tracks"]}:raise ValueError("protect must name native track IDs")
    writable={role for role,name in r.items() if name not in locked}
    moves={}
    changes=data["same_lineup_transitions"]
    repeats=data["most_repeated_lead_rhythm_bars"]
    contour=data["same_lead_contour_bars"]
    hits,total=data["grid_drum_hits"]
    together,bass=data["bass_on_kick"]
    if "lead" in writable and bars>1:
        if "arp" in writable and r["arp"]!=r["lead"]:
            moves["answer"]=1+3*(repeats>=2)+1*(repeats>=bars*.7)
        moves["turn"]=2+3*(contour>1)
    if bars>=2 and writable&{"arp","hat","chord","texture","bass"}:
        moves["lift"]=1+4*(changes>=.7*(bars-1))
    if writable&{"hat","snare"}:moves["pocket"]=1+3*(hits>=.9*total)
    if "bass" in writable and "kick" in r and together and "graph" in score:
        moves["duck"]=1+4*(together>=.45*bass)
    if ts.keys()-locked and bars>1:moves["space"]=1+3*(sum(data["attacks"])/bars>=20)
    # Use explicit goals when supplied. A free text intent is for the playing agent.
    focus={"melody":"turn","dialogue":"answer","contrast":"lift","groove":"pocket",
           "low_end":"duck","transition":"space"}
    goal=q.get("focus","auto")
    if goal!="auto" and goal not in focus:raise ValueError("focus must be auto or "+", ".join(focus))
    style=q.get("style","")
    familiar={"garage":"pocket","funk":"pocket","hip_hop_trap":"pocket","house":"duck",
        "trance":"lift","drum_and_bass":"space","dubstep":"answer","hyperpop":"answer",
        "kpop":"turn","synthwave":"turn","metal":"space","reggaeton":"pocket","techno":"duck"}
    for key in moves:
        moves[key]+=1.25*(familiar.get(style)==key)+20*(focus.get(goal)==key)
        # Deterministic variation among near ties. The host can request any move explicitly.
        seed=q.get("explore",q.get("recipe",{}).get("seed",0))
        h=hashlib.sha256(json.dumps([seed,key,data["attacks"],style]).encode()).digest()
        moves[key]+=1.65*h[0]/255
    # Latest explicit choice in this project and style is a tie-breaker or veto.
    for key in list(moves):
        preference=memory.get(key,{}).get("choice")
        if preference=="A":moves.pop(key)
        elif preference=="B":moves[key]+=6
    return sorted(moves,key=moves.get,reverse=True)

def trial(score,q,move):
    if move not in MOVES:raise ValueError("unknown move "+str(move))
    s=deepcopy(score);u,bars,t,r=where(s,q)
    locked=set(q.get("protect",[]))
    if type(q.get("pivot",1)) is not int:raise ValueError("pivot must be an integer bar")
    pivot=q.get("pivot",bars//2+1)-1
    if not 0<=pivot<bars:raise ValueError("pivot is a one-based bar")
    def ready(role):
        return role in r and r[role] not in locked
    def group(role):
        g=defaultdict(list)
        if role in r:
            for n in t[r[role]]["notes"]:
                g[bar(unpack(n)[0],u)].append(n)
        for rows in g.values():rows.sort(key=lambda n:unpack(n)[0])
        return g
    changed=set();edits=0
    if move in ("answer","turn") and ready("lead"):
        lead=group("lead");chord=group("chord")
        if move=="answer" and (not ready("arp") or r["arp"]==r["lead"]):return
        for j,rows in lead.items():
            if j%2!=1 or len(rows)<2 or j>=bars:continue
            if move=="answer":
                take=rows[max(1,len(rows)//2):]
                a=t[r["arp"]];src=t[r["lead"]]
                # Keep notes with per-engine expression on the original instrument.
                if any(not isinstance(x,list) for x in take):continue
                release=a.get("adsr",[5,100,700,100])[3]
                if any(n[0]+n[1]+round(release*FS/1000)+128>=s["duration_frames"] for n in take):continue
                first=take[0][0]
                keep=[x for x in a["notes"] if not first<=unpack(x)[0]<round((j+1)*u)]
                for n in take:
                    src["notes"].remove(n);keep.append(n)
                a["notes"]=sorted(keep,key=lambda n:unpack(n)[0])
                changed.update([a["id"],src["id"]]);edits+=len(take)
            else:
                n=rows[-1];at,ln,p,v=unpack(n)
                pcs={unpack(x)[2]%12 for x in chord[j]} or {unpack(rows[0])[2]%12}
                opts=[m for m in range(max(0,p-7),min(127,p+7)+1) if m!=p and m%12 in pcs]
                if opts:
                    goal=p+(3 if j%4==1 else -3)
                    n["pitch" if isinstance(n,dict) else 2]=min(opts,key=lambda m:abs(m-goal))
                    edits+=1;changed.add(r["lead"])
    elif move in ("lift","space"):
        for key,tr in t.items():
            if key in locked or pivot==0:continue
            old=tr["notes"]
            if move=="lift":
                if key not in {r.get(x) for x in ["arp","hat","texture","bass","chord"]}:continue
                until=pivot if key in [r.get("arp"),r.get("hat")] else max(1,pivot//2)
                new=[n for n in old if bar(unpack(n)[0],u)>=until]
            else:
                # Suppress attacks only. Long sustains and effect tails are left intact.
                new=[n for n in old if not round((pivot-.25)*u)<=unpack(n)[0]<round(pivot*u)]
            if new and len(new)<len(old):
                tr["notes"]=new;changed.add(key);edits+=len(old)-len(new)
    elif move=="pocket":
        for role in ("snare","hat"):
            if not ready(role):continue
            tr=t[r[role]]
            for n in tr["notes"]:
                at,ln,p,v=unpack(n)
                beat=at/u*q.get("meter",4)
                delay=.012 if role=="snare" else (-.006 if abs(beat%1-.5)<.08 else 0)
                release=tr.get("adsr",[5,100,700,100])[3]
                latest=s["duration_frames"]-ln-round(FS*release/1000)-128
                new=max(0,min(max(at,latest),at+round(delay*FS)))
                if isinstance(n,dict):
                    new=at+round((new-at)/32)*32
                    if new<0 or new>latest:continue
                if new!=at:
                    n["at" if isinstance(n,dict) else 0]=new;edits+=1;changed.add(r[role])
            tr["notes"].sort(key=lambda n:unpack(n)[0])
    elif move=="duck" and ready("bass") and "kick" in r and "graph" in s:
        g=s["graph"];old=r["bass"];new="brain_duck"
        if new in t or any(n["id"]==new for n in g["nodes"]):return
        # Insert on direct mix inputs only. Existing sidechains remain untouched.
        audible=routed(s)
        for node in g["nodes"]:
            if node["op"]=="mix" and node["id"] in audible:
                for inp in node["inputs"]:
                    if inp["source"]==old:
                        inp["source"]=new;edits+=1;changed.add(old)
        if edits:g["nodes"].insert(0,dict(id=new,op="studio",source=old,side=r["kick"],processor="compress",
            params=dict(threshold_db=-24,ratio=3,attack_ms=2,release_ms=round(15000/q["bpm"],2),mix=.65)))
    if edits and s!=score:
        return s,dict(move=move,question=MOVES[move][1],changed_tracks=sorted(changed),edits=edits)

def choose(score,q,memory):
    report=review(score,q)
    auto=opportunities(score,q,report,memory)
    choices=[q["move"]] if q.get("move","auto")!="auto" else auto
    for move in choices:
        result=trial(score,q,move)
        if result:
            b,why=result
            why["focus"]=q.get("focus","auto")
            why["evidence"]={
                "answer":["repeated_rhythm_bars",report["most_repeated_lead_rhythm_bars"]],
                "turn":["repeated_contour_bars",report["same_lead_contour_bars"]],
                "lift":["same_lineup_transitions",report["same_lineup_transitions"]],
                "duck":["bass_on_kick",report["bass_on_kick"]],
                "pocket":["grid_drum_hits",report["grid_drum_hits"]],
                "space":["attacks_before_boundary",report["attacks"][max(0,q.get("pivot",report["bars"]//2+1)-2)]]
            }[move]
            return b,dict(before=report,after=review(b,q),experiment=why,options=auto,feedback=memory)
    return None,dict(before=report,options=auto,feedback=memory,reason="No applicable change. Keep A or select another move, pivot or role.")
