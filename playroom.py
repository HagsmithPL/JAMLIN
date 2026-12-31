"""Optional performance controls for JAMLIN. Existing briefs retain their sound."""
from copy import deepcopy
from pathlib import Path
from collections import defaultdict
import json
import re
import math
import arrange

HERE=Path(__file__).parent
read=lambda p:json.loads(Path(p).read_bytes())


def explore(topic):
    import compose,music
    groups={
        'recipe':dict(seed=12,genre='synthwave',bpm=96,meter=4,root=50,mode='dorian',
           degrees=[0,3,4,0],chords=[[50,53,57],[55,59,62]],
           sections=[dict(name='opening',bars=4,energy=.7,roles=['lead','bass'],variant=0)],
           parts=[dict(id='lead',role='lead',engine='analog',patch={'0':1},adsr=[5,120,680,180],gain_db=-14,pan=0,octave=0,density=1)],
           rhythms={'kick':[0,2]},motif=[[0,.5,0,88],[1,.25,2,76]],part_seeds={'lead':3},
           humanize={'amount':.3,'seed':7},swing=.05,tail_seconds=2),
        'perform':dict(brief=['recipe | beats | score','protect','focus','move','balance','space','targets','intent','respond','mount'],
           motif='beat, duration in beats, scale degree from zero, velocity. First lead attack follows chord. Density can omit notes.',
           respond=['bass','hat','arp','chord'],section=['develop: invert | fragment | reverse','transition: pickup | fill | breath','voices: track ID -> engine, patch, adsr, velocity, ramp'],
           example='examples/bloom.json',roles=sorted(compose.ROLES),moves=list(arrange.MOVES)),
        'sounds':dict(engines=[e['id'] for e in read(Path(compose.__file__).with_name('native-description.json'))['engines']],
           scales=list(music.knowledge()['scales']),genres=list(compose.STYLE),samples='palette piano or resources QUERY',guitar='subset / guitar',voice='vocal / listen'),
        'sessions':dict(start='jam examples/bloom.json runs/demo',edit='inspect runs/demo/A.json --track lead_base',solo='audition runs/demo/A.json lead runs/solo',
           piano='mount runs/demo/A.json lead_base runs/piano',check='reflect runs/demo',batch='checkpoint examples/session.json runs/set --limit 2')}
    groups['perform']['brief'].append('exact_motif: true keeps every written degree in active lead bars')
    if topic:return groups[topic]
    return dict(topics=list(groups),quick=groups['sessions'],fields=list(groups['recipe']),example='examples/bloom.json')


def details(score, track=None, limit=6, offset=0):
    if not 0<=limit<=30000 or offset<0:raise ValueError('note window')
    nodes=score.get('graph',{}).get('nodes',[])
    rows={}
    for t in score['tracks']+[n for n in nodes if n['op']=='performance']:
        if track and t['id']!=track:continue
        notes=t['notes']
        row={k:t[k] for k in ('patch','adsr','automation','sfz') if k in t}
        row.update(engine=t.get('engine','performance'),count=len(notes),notes=notes[offset:offset+limit])
        if 'regions' in t:row['regions']=len(t['regions'])
        rows[t['id']]=row
    if track and not rows:raise ValueError('No such note track. Inspect without --track for IDs.')
    return dict(units='frame, duration frames, MIDI pitch, velocity',rate=score['sample_rate'],tracks=rows,
                graph=[[n['id'],n.get('processor',n.get('effect',n['op']))] for n in nodes])


def arc(s,recipe):
    frame=0
    for section in recipe['sections']:
        start=frame
        frame+=section['bars']*s['meter']*60*44100/s['bpm']
        yield round(start),round(frame),section


def compose_brief(q):
    import compose
    recipe=deepcopy(q['recipe'])
    for section in recipe.get('sections',[]):
        for k in ('voices','transition','develop'):section.pop(k,None)
    g=compose.generate(recipe)
    q['recipe'].setdefault('sections',g['sections'])
    return g


def perform(g,q):
    """Answer actual lead attacks. Skip locked roles and empty section parts."""
    roles={p['role']:p['id'] for p in q['recipe'].get('parts',[])}
    tracks={t['id']:t for t in g['score']['tracks']}
    beat=44100*60/g['bpm']
    unit=beat*g['meter']
    locked=set(q.get('protect',[]))
    responses=q.get('respond',[])
    if not isinstance(responses,list) or set(responses)-{'bass','hat','arp','chord'}:raise ValueError('respond roles')
    def part(role):return tracks.get(roles.get(role,role))
    def editable(role):return part(role) and part(role)['id'] not in locked
    if q.get('exact_motif') and not editable('lead'):raise ValueError('exact_motif needs an active unlocked lead')
    for start,end,sec in arc(g,q['recipe']):
        def notes(role):
            return [n for n in part(role)['notes'] if start<=n[0]<end] if part(role) else []
        if q.get('exact_motif') and editable('lead') and 'lead' in sec.get('roles',['lead']) and sec.get('energy',.8)>0:
            import music
            r=q['recipe']
            if not r.get('motif'):raise ValueError('Supply motif for exact_motif')
            scale=music.knowledge()['scales'][r.get('mode','natural_minor')]
            first=round(start/unit)
            track=part('lead')
            track['notes']=[n for n in track['notes'] if not start<=n[0]<end]
            for b in range(first,first+sec['bars']):
                for at,d,deg,v in r['motif']:
                    pitch=60+r.get('root',48)%12+scale[deg%len(scale)]+12*(deg//len(scale))
                    frame=round(b*unit+at*beat)
                    track['notes'].append([frame,min(round(d*beat),round((b+1)*unit)-frame),pitch,v])
            track['notes'].sort()
        lead=notes('lead')
        dev=sec.get('develop')
        if dev and dev not in ('invert','reverse','fragment'):raise ValueError('develop')
        if dev and editable('lead'):
            groups=defaultdict(list)
            for n in lead:groups[arrange.bar(n[0],unit)].append(n)
            for group in groups.values():
                pitches=[n[2] for n in group]
                if dev=='fragment':
                    for n in group[(len(group)+1)//2:]:part('lead')['notes'].remove(n)
                elif dev=='reverse':
                    for n,p in zip(group,reversed(pitches)):n[2]=p
                else:
                    import music
                    r=q['recipe']
                    scale=music.scale(r.get('root',48),r.get('mode','natural_minor'),48,88)
                    for n in group:n[2]=min(scale,key=lambda p:abs(p-(2*pitches[0]-n[2])))
        bybar=defaultdict(list)
        for n in notes('lead'):bybar[arrange.bar(n[0],unit)].append(n)
        for role in responses:
            if not editable(role):continue
            grouped=defaultdict(list)
            for n in notes(role):grouped[arrange.bar(n[0],unit)].append(n)
            for bar,ns in grouped.items():
                if not bybar[bar]:continue
                call=bybar[bar]
                if role=='chord':
                    top=max(ns,key=lambda n:n[2])
                    if abs(top[2]-call[0][2])<4:top[2]-=12
                    continue
                if role=='hat':
                    for n in ns:
                        if any(abs(c[0]-n[0])<beat*.08 for c in call):n[3]=min(127,n[3]+16)
                    continue
                # Replace a final subdivision with an answer in a lead rest.
                gaps=[(b-a,a) for a,b in zip([n[0]+n[1] for n in call],[n[0] for n in call[1:]]+[round((bar+1)*unit)])]
                gap,t=max(gaps)
                if gap<beat*.34:continue
                t+=round(.08*beat)
                if any(n[0]<=t<n[0]+n[1] or t<n[0]<t+.23*beat for n in ns):continue
                pool=g['harmony'][bar]['voicing']
                pitch=min(pool,key=lambda p:abs(p-call[-1][2]))
                if role=='bass':pitch=36+pitch%12
                part(role)['notes'].append([t,round(.22*beat),pitch,73])
        transition=sec.get('transition')
        if transition=='fill' and editable('snare') and notes('snare'):
            for i in range(3):
                t=end-round((3-i)*beat/4)
                if not any(abs(n[0]-t)<beat*.1 for n in notes('snare')):
                    part('snare')['notes'].append([t,round(.1*beat),38,66+12*i])
        elif transition=='pickup' and editable('lead') and notes('lead'):
            future=[n for n in part('lead')['notes'] if n[0]>=end]
            if future:
                t=end-round(.25*beat)
                if not any(n[0]+n[1]>t for n in notes('lead')):
                    part('lead')['notes'].append([t,round(.2*beat),min(127,future[0][2]+2),64])
        elif transition=='breath':
            for role in ('hat','arp','lead'):
                if editable(role):
                    for n in notes(role):
                        if n[0]>=end-beat*.5:n[3]=max(1,n[3]//3)
        elif transition not in (None,'pickup','fill'):raise ValueError('transition')
    for t in tracks.values():t['notes'].sort(key=lambda n:n[0])


def voices(score,q):
    """Split changed timbres into independent stems and rejoin before the original mix."""
    sections=list(arc(q,q['recipe']))
    ids={t['id'] for t in score['tracks']}
    if any(set(sec.get('voices',{}))-ids for _,_,sec in sections):raise ValueError('Unknown voice track ID')
    for t in list(score['tracks']):
        key=t['id']
        chunks=[]
        for i,(start,end,sec) in enumerate(sections):
            v=sec.get('voices',{}).get(key)
            if v is None:continue
            if key in q.get('protect',[]):raise ValueError('Voice change on protected track')
            if set(v)-{'engine','patch','adsr','velocity','ramp'}:raise ValueError('voice field')
            ns=[n for n in t['notes'] if start<=n[0]<end]
            if not ns:continue
            lo,hi=v.get('velocity',[1,1])
            if not 0<lo<=2 or not 0<hi<=2:raise ValueError('velocity multipliers')
            for n in ns:
                n[3]=max(1,min(127,round(n[3]*(lo+(hi-lo)*(n[0]-start)/(end-start)))))
            if not set(v)-{'velocity'}:continue
            if key in q.get('mount',{}):raise ValueError('Choose either section synth or mounted bank for a track')
            new={**t,'id':key+'_s'+str(i),'notes':ns}
            if 'engine' in v:new.pop('patch',None)
            new.update({k:v[k] for k in ('engine','patch','adsr') if k in v})
            if 'ramp' in v:
                param,a,b=v['ramp']
                new['automation']=[[start+round((end-start-1)*j/16),param,round(a+(b-a)*j/16)] for j in range(17)]
            chunks.append(new)
            t['notes']=[n for n in t['notes'] if not start<=n[0]<end]
        if chunks:
            if t['notes']:
                t['id']=key+'_base'
                chunks.append(t)
            score['tracks'].remove(t)
            score['tracks'].extend(chunks)
            score['graph']['nodes'].insert(0,dict(id=key,op='mix',inputs=[dict(source=x['id']) for x in chunks]))


def kind(name):
    if re.search(r'(^|[ /_.-])(rel|releases?|keyup|keyoff|noise)([ /_.-]|$)',name,re.I):return 'release/noise'
    return 'sustain' if re.search(r'sus|long',name,re.I) else 'attack candidate'


def ranked(index,query):
    rows=index.search('grand piano' if query.lower() in ('soft piano','felt piano','warm piano') else query,limit=20000)
    for row in rows:row['type']=kind(row['path'])
    return sorted(rows,key=lambda r:({'sustain':0,'attack candidate':1,'release/noise':2}[r['type']], 'v1_' not in r['path']))[:8]


def piano(track,args):
    """Build a demand-sized velocity map from the pinned Kawai player recordings."""
    import sample_sources as bank
    roots=defaultdict(dict)
    for name,size in bank.index()['vcsl']['entries']:
        m=re.search(r'/GPiano_sus_([A-G]#?)(-?\d)_v([1-4])_rr1_Player.wav$',name)
        if m:
            key,octave,layer=m.groups()
            root=24+12*int(octave)+'C C# D D# E F F# G G# A A# B'.split().index(key)
            roots[root][int(layer)]=(name,size)
    need={}
    for note in track['notes']:
        _,_,pitch,vel=arrange.unpack(note)
        root=min(roots,key=lambda k:(abs(k-pitch),k))
        layer=1+(vel-1)//32
        if abs(root-pitch)>2 or layer not in roots[root]:raise ValueError(f'Missing piano coverage at {pitch}/{vel}')
        need.setdefault((root,layer),set()).add(pitch)
    folder=Path(args.cache)
    assets=[]
    for (root,layer),keys in sorted(need.items()):
        name,size=roots[root][layer]
        path=folder/Path(name).name
        if path.is_symlink():raise ValueError('Linked sample')
        if path.exists():
            with path.open('rb') as f:header=f.read(12)
            if path.stat().st_size!=size or header[:4]!=b'RIFF' or header[8:]!=b'WAVE':raise ValueError(f'Invalid cache file {path}')
        assets.append((path,name,size,dict(path=str(path),root=root,key=[min(keys),max(keys)],velocity=[32*layer-31,min(127,32*layer)],gain_db=9,veltrack=.35,release=9500)))
    missing=[x for x in assets if not x[0].exists()]
    cost=sum(x[2] for x in missing)
    info=dict(files=len(assets),missing=len(missing),bytes_needed=cost,provider='VCSL Kawai Player',verification='catalog size and audio signature only')
    if args.links:info['links']=[bank.resolve('vcsl',x[1]) for x in missing]
    if cost>args.budget or (missing and not args.fetch):
        return None,dict(info,status='over_budget' if cost>args.budget else 'needs_files',next='Use --links for offline files or --fetch after permission. Cache folder: '+str(folder))
    for path,name,size,_ in missing:
        bank.fetch('vcsl',name,path,True,args.budget)
    return dict(regions=[x[3] for x in assets]),dict(info,status='ready',downloaded=cost,bytes_needed=0,missing=0)


def find(score,key):
    return next((t for t in score['tracks'] if t['id']==key),None)


def mount(score,key,spec):
    track=find(score,key)
    if not track:raise ValueError('Choose an existing native track ID')
    if not isinstance(spec,dict):raise ValueError('Bank object required')
    if 'path' in spec:
        if set(spec)!={'path','root'} or kind(spec['path'])=='release/noise':raise ValueError('Supply a playable WAV path and MIDI root. Map releases separately.')
        root=spec['root']
        spec={'regions':[dict(path=spec['path'],root=root,key=[max(0,root-3),min(127,root+3)],release=6000)]}
    if set(spec)=={'regions'}:
        if not any(r.get('trigger','attack')=='attack' for r in spec['regions']):raise ValueError('No attack regions')
        for r in spec['regions']:
            if 'path' not in r or not Path(r['path']).is_file():raise ValueError('Missing region file')
    elif set(spec)!={'sfz'}:raise ValueError('Expected sfz, regions or path and root')
    node=dict(id=key,op='performance',frames=score['duration_frames'],notes=track['notes'],strict=True,**spec)
    score['tracks'].remove(track)
    score['graph']['nodes'].insert(0,node)


def reflect(folder):
    folder=Path(folder)
    report=read(folder/'report.json')
    result=dict(intent=report.get('intent'),takes={},edit=report.get('experiment'))
    if not report.get('bpm'):
        result['scope']='No session tempo. Returning track counts without guessing bar positions.'
        for side in report['scores']:
            score=read(folder/(side+'.json'))
            result['takes'][side]={k:v['count'] for k,v in details(score,limit=0)['tracks'].items()}
        return result
    for side in report['scores']:
        score=read(folder/(side+'.json'))
        unit=44100*60/report.get('bpm',120)*report.get('meter',4)
        bars=report.get('before',{}).get('bars') or math.ceil(score['duration_frames']/unit)
        groups=[set() for _ in range(bars)]
        for t in score['tracks']+[n for n in score['graph']['nodes'] if n['op']=='performance']:
            for n in t['notes']:
                groups[min(bars-1,arrange.bar(arrange.unpack(n)[0],unit))].add(t['id'])
        changes=[(i+1,sorted(v)) for i,v in enumerate(groups) if not i or v!=groups[i-1]]
        active=[len(g) for g in groups]
        peak=active.index(max(active))+1
        result['takes'][side]=dict(entrances=changes,first_peak_bar=peak,opening_peak_final=[active[0],max(active),active[-1]],largest_lineup_change=max([len(a^b) for a,b in zip(groups,groups[1:])] or [0]),
            technical=report.get('audio',{}).get(side,{}).get('issues',[]))
    result['listen_for']='Compare the first peak and return at matched level. Does the entrance serve the intent, or would a pickup or longer decay help?'
    result['scope']='Lineups count written attacks. Sustained tails, feeling and performance quality require listening.'
    return result


def colors(root,query):
    words=set(query.lower().split())
    records=read(root/'timbre-catalog.json')['records']
    roles=words.intersection(x['role'] for x in records)
    if not roles and words.intersection({'piano','guitar','keys','strings'}):roles={'acoustic','pluck'}
    if not roles and words.intersection({'drums','drum','hat','kick'}):roles={'percussion'}
    candidates=[x for x in records if (not roles or x['role'] in roles) and x['nonzero_frames']]
    bright=bool(words.intersection({'bright','sharp','glassy'}))
    candidates.sort(key=lambda x:x['centroid_hz'],reverse=bright)
    return [{k:x[k] for k in ('role','engine','patch','note')} for x in candidates[:3]]


def cached_probe(refresh):
    """Cache successful local compiler checks briefly. Never cache network decisions."""
    import workspace,os,shutil,time,sys,tempfile
    def signature(name):
        path=shutil.which(name)
        if not path:return None
        st=Path(path).stat()
        return [path,st.st_mtime_ns,st.st_size]
    fingerprint=[sys.version,os.getcwd(),signature('cc'),signature('c++')]
    folder=Path('cache')
    file=folder/'execution.json'
    if not refresh and file.is_file() and not file.is_symlink() and 0<=time.time()-file.stat().st_mtime<1800:
        try:
            record=read(file)
            if record['key']==fingerprint:return record['result'],True
        except (ValueError,OSError,TypeError,KeyError):pass
    result=workspace.probe()
    if result.get('c99')=='passed' and not folder.is_symlink():
        try:
            folder.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as td:
                tmp=Path(td)/'probe'
                tmp.write_text(json.dumps(dict(key=fingerprint,result=result)))
                tmp.replace(file)
        except OSError:pass
    return result,False
