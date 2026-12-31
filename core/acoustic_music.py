"""Deterministic performance planning, independent of any sampled instrument."""
import itertools,random
def fret_voicing(pitches,tuning=(40,45,50,55,59,64),max_fret=24,span=4):
    if not 1<=len(pitches)<=len(tuning)<=12:raise ValueError('voicing size')
    choices=[[(i,p-t) for i,t in enumerate(tuning) if 0<=p-t<=max_fret] for p in pitches]
    best=None;work=0
    def visit(v,used):
        nonlocal best,work
        work+=1
        if work>200000:raise ValueError('voicing search budget exceeded')
        stopped=[f for i,f in v if f];distance=max(stopped,default=0)-min(stopped,default=0)
        if distance>span or (best is not None and distance>best[0][0]):return
        if len(v)==len(choices):
            cost=(distance,sum(f for i,f in v),max(stopped,default=0),v)
            if best is None or cost<best[0]:best=(cost,v)
            return
        for i,f in choices[len(v)]:
            if i not in used:visit(v+((i,f),),used|{i})
    visit((),set())
    if best is None:raise ValueError('no physically feasible fret voicing')
    return sorted([{'string':i,'fret':f,'pitch':p} for p,(i,f) in zip(pitches,best[1])],key=lambda x:x['string'])
def strum(pitches,at,length,velocity,spacing=320,direction='down',seed=0,tuning=(40,45,50,55,59,64)):
    if direction not in ('up','down') or spacing<0:raise ValueError('strum direction/spacing')
    rng=random.Random(seed);v=fret_voicing(pitches,tuning);v=v if direction=='down' else v[::-1];out=[]
    for i,x in enumerate(v):
        delay=i*spacing+max(0,rng.randint(-30,30));delay=min(delay,length-1)
        out.append({'at':at+delay,'length':max(1,length-delay),'pitch':x['pitch'],'velocity':max(1,min(127,velocity+rng.randint(-7,7)-i)),'string':x['string']})
    return out
def drum_humanize(events,seed=0,jitter=190,min_gap=600):
    """GM kick=35/36 right foot, pedal hat=44 left foot; others use hands.
    Greedy two-hand scheduling, shared offsets per simultaneous beat."""
    rng=random.Random(seed);times={};busy={'RH':-min_gap,'LH':-min_gap,'RF':-min_gap,'LF':-min_gap};out=[]
    for at,pitch,vel in sorted(events,key=lambda x:(x[0],x[1])):
        if at not in times:times[at]=max(0,at+rng.randint(-jitter,jitter))
        now=times[at];options=['RF'] if pitch in (35,36) else ['LF'] if pitch==44 else ['RH','LH'] if pitch in (42,46,49,51,53) else ['LH','RH']
        limb=next((x for x in options if now-busy[x]>=min_gap),None)
        if limb is None:raise ValueError('physically impossible drum schedule')
        busy[limb]=now;out.append({'at':now,'length':1,'pitch':pitch,'velocity':max(1,min(127,vel+rng.randint(-5,5))),'limb':limb})
    return out
