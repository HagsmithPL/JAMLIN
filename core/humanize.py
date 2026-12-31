"""Optional note transform for validated 0.8 scores. No assets, I/O or global RNG."""
from bisect import bisect_left
from collections import defaultdict
from copy import deepcopy
from hashlib import blake2s

FS=44100
def need(ok,why):
    if not ok:raise ValueError("humanize: "+why)

def controls(c,part=False):
    limits={"amount":(0,1),"timing_ms":(0,40),"velocity":(0,30),"gate":(0,.3)}
    if part:limits["offset_ms"]=(-50,50)
    need(isinstance(c,dict) and set(c)<=set(limits)|({"group"} if part else {"seed","parts"}),"unknown option or malformed object")
    for k,(lo,hi) in limits.items():
        v=c.get(k,0)
        need(type(v) in (int,float) and lo<=v<=hi and (k!="velocity" or type(v) is int),k)
    need(isinstance(c.get("group","band"),str) and c.get("group","band").strip(),"group")
    need(type(c.get("seed",0)) is int,"seed")

def noise(*key):
    # Stable per event. Inserting a note does not advance any other part's RNG.
    b=blake2s(repr(key).encode(),digest_size=4).digest()
    return int.from_bytes(b,"little")/2147483647.5-1

def delay(seed,group,t):
    # Nearby onsets share a smooth quarter-second drift and a smaller local impulse.
    k,w=divmod(t,FS//4);w/=FS//4
    return .6*((1-w)*noise(seed,group,k,"drift")+w*noise(seed,group,k+1,"drift"))+.4*noise(seed,group,t,"hit")

def block(t):return (t+31)//32

def apply(score):
    """Return a detached plain score. Preserve controllers, pitches, IDs and expression knots."""
    out=deepcopy(score)
    if "humanize" not in out:return out
    need(out.get("schema")=="ai-instrument.score/0.8" and out.get("sample_rate")==FS,"0.8 score at 44100 Hz required")
    c=out.pop("humanize")
    if type(c) in (int,float):c={"amount":c}
    controls(c)
    items=out["tracks"]+[n for n in out.get("graph",{}).get("nodes",[]) if n.get("op") in ("performance","strings","sampler","soundfont")]
    parts=c.get("parts",{});master=c.get("amount",.5);seed=c.get("seed",0)
    need(isinstance(parts,dict) and set(parts)<={p["id"] for p in items},"parts must name note sources")
    for settings in parts.values():controls(settings,True)
    groups=defaultdict(list)
    for part in items:
        local=parts.get(part["id"],{});amount=master*local.get("amount",1)
        if not amount or not part["notes"]:continue
        spec={**c,**local}
        key=(local.get("group","band"),amount*spec.get("timing_ms",7),amount*local.get("offset_ms",0))
        groups[key].append((part,amount*spec.get("velocity",6),amount*spec.get("gate",0)))
    for (group,jitter,offset),members in groups.items():
        _play(members,seed,group,jitter,offset,out["duration_frames"])
    return out

def _play(members,seed,group,jitter,offset,total):
    # Preserve native block phase for expression endpoints. Pure graph groups stay sample-accurate.
    step=32 if any("engine" in p for p,_,_ in members) else 1
    rows=[];keys=defaultdict(list);upper={};links=defaultdict(list)
    for p,vel,gate in members:
        native="engine" in p;op=p.get("op");frames=p.get("frames",total)
        if native:
            release=max(1,block(p.get("adsr",[5,100,700,100])[3]*FS//1000))
            frames=32*(block(total)-release-2)
        p["notes"]=[n.copy() for n in p["notes"]]
        sparse=op=="performance" and "regions" in p and any("velocity" in r or "xf_in" in r or "xf_out" in r for r in p["regions"])
        for n in p["notes"]:
            if isinstance(n,list):t,d,pitch,v=n;ex=[];string=None
            else:
                t,d,pitch,v=(n[k] for k in ("at","length","pitch","velocity"))
                ex=n.get("expression",[]);string=n.get("string")
            key=(p["id"],pitch) if string is None else (p["id"],"string",string)
            keys[key].append(t)
            v2=max(1,min(127,v+round(vel*(.65*noise(seed,group,t,"accent")+.35*noise(seed,group,t,pitch,"touch")))))
            if sparse and v2!=v:
                from performance import fade_weight
                art=n.get("articulation","default") if isinstance(n,dict) else "default"
                if not any(r.get("trigger","attack")=="attack" and r.get("articulation","default")==art
                           and r.get("key",[0,127])[0]<=pitch<=r.get("key",[0,127])[1]
                           and r.get("velocity",[1,127])[0]<=v2<=r.get("velocity",[1,127])[1]
                           and fade_weight(r,v2)>0 for r in p["regions"]):v2=v
            attack=1;end=frames
            if op=="soundfont":end-=p.get("release",0)
            if op=="sampler":
                def matched(value):
                    return [r for r in p["regions"] if r.get("key",[0,127])[0]<=pitch<=r.get("key",[0,127])[1]
                            and r.get("velocity",[1,127])[0]<=value<=r.get("velocity",[1,127])[1]]
                zones=matched(v2)
                if not zones or any(t+d+r.get("release",0)>frames for r in zones):
                    v2=v;zones=matched(v)
                end-=max([0]+[r.get("release",0) for r in zones])
            if ex:
                last=ex[-1][0];attack=max(attack,last)
                if native and block(last)>1:attack=max(attack,32*(block(t)+block(last)-1)+1-t)
            need(attack<=d and t+d<=end,"original note exceeds gate or release limits")
            slack=end-t-max(d,32 if native else 1)
            need(slack>=0,"native release margin")
            upper[t]=min(upper.get(t,slack//step),slack//step)
            rows.append((n,t,d,v2,gate,key,attack,end))
    # A constraint t -> u allows shift(t) <= shift(u) + gap. Backwards and
    # forwards passes preserve order, chords and detached notes even at dense boundaries.
    times=sorted(upper)
    for t,u in zip(times,times[1:]):links[t].append((u,(u-t-1)//step))
    for lane in keys.values():lane.sort()
    nexts=[]
    for _,t,d,_,_,key,_,_ in rows:
        lane=keys[key];i=bisect_left(lane,t+d);u=lane[i] if i<len(lane) else None
        nexts.append(u)
        if u is not None:links[t].append((u,(u-t-d)//step))
    for t in reversed(times):
        for u,gap in links[t]:upper[t]=min(upper[t],upper[u]+gap)
    shifts={};lower={t:-(t//step) for t in times}
    for t in times:
        q=round((offset+jitter*delay(seed,group,t))*FS/(1000*step))
        q=max(lower[t],min(q,upper[t]));shifts[t]=q*step
        for u,gap in links[t]:lower[u]=max(lower[u],q-gap)
    for (n,t,d,v,gate,key,attack,end),u in zip(rows,nexts):
        at=t+shifts[t]
        if u is not None:end=min(end,u+shifts[u])
        length=max(attack,min(end-at,round(d*(1+gate*noise(seed,group,t,"gate")))))
        if isinstance(n,list):n[0],n[1],n[3]=at,length,v
        else:n.update(at=at,length=length,velocity=v)
