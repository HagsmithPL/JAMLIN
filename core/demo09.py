"""Voltage Run — original electronic rock performance. Explicit isolated asset acquisition."""
import argparse,concurrent.futures,json,math,pathlib,random,time,hashlib
import instrument,sample_sources,external_sounds,mpyre_pack
ROOT=pathlib.Path(__file__).resolve().parent
BPM=128;FS=44100;BEAT=FS*60/BPM;BARS=20
FRAMES=math.ceil((BARS*4+4)*BEAT/32)*32
def bank(directory,fetch=False):
    d=pathlib.Path(directory).resolve()
    data=json.loads((ROOT/'demo09-map.json').read_text())['rows']
    def get(r):
        p=d/r['file']
        if not p.exists() and fetch:sample_sources.fetch(r['provider'],r['path'],p,authorized=True)
        if external_sounds.digest(p)!=r['sha256']:raise ValueError('sample hash mismatch: '+p.name)
        return dict(r,path=str(p))
    d.mkdir(parents=True,exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:rows=list(ex.map(get,data))
    for id,file in [('mpyre-pack','soundpack.bin'),('jester-v30-sm57','jester-v30-sm57.wav'),('jester-dv77-sm57','jester-dv77-sm57.wav')]:
        p=d/file
        if fetch:external_sounds.fetch(id,p,True)
        elif external_sounds.digest(p)!=external_sounds.catalog()['assets'][id]['sha256']:raise ValueError('external asset mismatch '+file)
    mdir=d/'mpyre-decoded'
    if not mdir.exists():mpyre_pack.extract(d/'soundpack.bin',mdir)
    m=json.loads((mdir/'manifest.json').read_text())
    if m['pack_sha256']!=external_sounds.digest(d/'soundpack.bin'):raise ValueError('decoded pack identity mismatch')
    for r in m['samples']:
        if external_sounds.digest(mdir/r['file'])!=r['sha256']:raise ValueError('decoded asset hash mismatch')
        if r['kind']=='palm':rows.append(dict(r,path=str(mdir/r['file']),kind='guitar',articulation='palm',layer='single',rr=1,gain_db=3))
    return rows,d
def regions(rows,kind,right=False):
    out=[]
    for r in rows:
        if r['kind']!=kind:continue
        p=r['root'];art=r['articulation'];layer=r['layer'];rr=r['rr']
        group=[a for a in rows if a['kind']==kind and a['articulation']==art]
        if kind=='drums':key=[p,p];layernames=sorted({int(a['layer']) for a in group if a['root']==p});ln=layernames.index(int(layer))
        else:
            roots=sorted({a['root'] for a in group});i=roots.index(p)
            key=r.get('key',[0 if not i else math.floor((roots[i-1]+p)/2)+1,127 if i==len(roots)-1 else math.floor((roots[i+1]+p)/2)])
            layernames=['mf','f'] if kind=='guitar' and art=='open' else ['p','f'] if kind=='bass' else ['single'];ln=layernames.index(layer)
        bounds=([1,127] if len(layernames)==1 else ([1,82] if ln==0 else [83,127]) if len(layernames)==2 else ([1,59] if ln==0 else [60,98] if ln==1 else [99,127]))
        replicas=sum(a['root']==p and a['layer']==layer for a in group)
        row=dict(path=r['path'],root=p,key=key,velocity=bounds,articulation=art,gain_db=r['gain_db'],start=r.get('start',0),tune_cents=r.get('tune_cents',0),decoder='ffmpeg' if r['path'].endswith('.flac') else 'pcm',attack=16,release=2800 if kind=='guitar' else 1750,veltrack=.8)
        if replicas>1:row['rr']=[f'{art}-{p}-{layer}',replicas+1-rr if right else rr,replicas]
        if kind=='drums':
            row.update(one_shot=True,release=0,veltrack=.65,pan={42:-.20,46:-.2,49:.25,51:.22,47:.13,45:-.12}.get(p,0))
            if p in (42,46):row.update(group='hat',off_by='hat',choke_frames=550)
        if art=='palm':row.update(release=1600,veltrack=.68)
        out.append(row)
    return out
def score(assets,amount=.62):
    rows,folder=assets
    rng=random.Random(961);dr=[];left=[];right=[];bass=[];kick=[];hook=[];pad=[];pulse=[];sub=[];lift=[]
    def frame(beat):return round(beat*BEAT)
    def add(notes,b,t,p,d,v,art=None,offset=0,expr=None):
        q=dict(at=max(0,frame(b*4+t)+offset),length=frame(d),pitch=p,velocity=v)
        if art:q['articulation']=art
        if expr:q['expression']=[[round(q['length']*x),y,z,0] for x,y,z in expr]
        notes.append(q)
    def synth(notes,b,t,p,d,v):notes.append([frame(b*4+t),frame(d),p,v])
    riff=[40,43,45,48,40,43,48,50]
    changes=[40,40,43,45,40,48,43,50,40,48,43,50,45,48,40,50,40,48,43,50]
    for b,root in enumerate(changes):
        # Intro builds tension, verse locks the low riff, break opens room, last drop adds a second voice.
        full=4<=b<=11 or b>=16;breakdown=12<=b<=15
        if not breakdown:
            rhythm=[(0,.34,'open',101),(.75,.13,'palm',77),(1,.14,'palm',92),(1.5,.18,'palm',73),(2,.47,'open',112),(2.75,.15,'palm',89),(3,.17,'palm',72),(3.5,.28,'open',95)]
            if b<4:rhythm=[(0,.38,'open',96),(.75,.15,'palm',76),(1.5,.18,'palm',90),(2,.52,'open',105),(3.25,.20,'palm',78)]
            if b%4==3:rhythm=[(0,.52,'open',109),(1,.18,'palm',79),(1.5,.23,'palm',91),(2,.53,'open',116),(3,.24,'open',91)]
            if b==19:rhythm=[(0,.62,'open',115),(1,.20,'palm',83),(1.5,.25,'palm',92),(2,.72,'open',116)]
            for t,d,a,v in rhythm:
                p=root
                # Within a riff, a muted root and a higher pickup alternate.
                if a=='palm' and t==1.5:p=root+2 if root in (40,43,45) else root
                add(left,b,t,p,d,v,a)
                if full or b>=2:
                    # Distinct right-hand take: occasionally leave the offbeat free.
                    if t!=.75 or b%2:
                        add(right,b,t,p,d*.95,max(1,min(127,v+rng.randint(-9,7)-(21 if t==3.5 and a=='open' else 0))),a,offset=225+(rng.randint(-91,170) if t else 0))
                if a=='open':
                    add(left,b,t,p+7,d*.97,v-8,'open',offset=102)
                    if full or b>=2:add(right,b,t,p+7,d*.90,v-6-(16 if t==3.5 else 0),'open',offset=360)
                    if full and t in (0,2):add(left,b,t,p+12,d*.89,v-12,'open',offset=191);add(right,b,t,p+12,d*.88,v-8,'open',offset=464)
        else:
            for t,p,v in [(0,root+12,73),(.75,root+19,92),(1.5,root+12,67),(2,root+24,92),(2.75,root+19,75),(3.5,root+12,86)]:
                add(left,b,t,p,.36,v,'open')
        if b>=2:
            pattern=[(0,.68,0,108),(.75,.16,0,77),(1,.33,0,96),(1.5,.27,7,79),(2,.57,0,110),(2.75,.15,0,81),(3,.42,0,103),(3.5,.27,7,76)]
            if breakdown:pattern=[(0,1.1,0,76),(1.5,.30,7,90),(2,1.22,0,96),(3.5,.26,12,78)]
            if b==19:pattern=pattern[:5]
            for t,d,iv,v in pattern:add(bass,b,t,root-12+iv,d,v)
            for t in (0,1,2,3):
                if full or b in (2,3,14,15):
                    add(dr,b,t,36,.12,115 if t in (0,2) else 91)
                    synth(kick,b,t,35,.24,111 if t in (0,2) else 98)
            if b>=2:
                for t in (1,3):
                    if b==19 and t==3:continue
                    add(dr,b,t,38,.11,113 if t==3 else 103,offset=180 if t==3 else 240)
                if not breakdown:
                    for t in (.5,1.5,2.5,3.5):add(dr,b,t,42 if t!=3.5 or b%2==0 else 46,.1,98 if t==.5 or t==2.5 else 68)
                    for t in (.25,1.25,2.25):add(dr,b,t,42,.09,53)
                    if b%4==3:add(dr,b,2.75,38,.10,53);add(dr,b,3.25,45,.09,91);add(dr,b,3.5,47,.09,104)
                elif b in (14,15):
                    for t in (0,.5,1,1.5,2,2.5,3,3.5):add(dr,b,t,42,.1,58 if t%1 else 86)
                if b in (4,8,12,16):add(dr,b,0,49,.14,104)
        if full or b in (1,2,3,12,13,14,15):
            # Minor power harmony + one color note. Synth takes spacious mid/high register.
            third=3 if root in (40,45) else 4
            for p in [root+24,root+24+third,root+31]:
                synth(pad,b,0,p,3.65,60 if full else 73)
            if full:
                for t in (.5,1.5,2.5,3.5):synth(sub,b,t,root-12,.38,95)
            if breakdown:
                for t,d,p in [(0,.24,root+24),(.75,.17,root+31),(1.5,.25,root+36),(2.25,.2,root+31),(3,.31,root+24)]:synth(pulse,b,t,p,d,79)
        # A deliberately short, recognizable original hook, with a distinct reply and a later variation.
        if 4<=b<=11 or 16<=b<=19:
            phrases=[
             [(0.5,76,.34),(1.0,79,.30),(1.5,83,.72),(2.75,81,.22),(3.25,79,.42)],
             [(0,76,.62),(.75,79,.2),(1.25,84,.70),(2.5,83,.36),(3,79,.65)],
             [(0.5,74,.36),(1,79,.34),(1.5,81,.68),(2.75,83,.22),(3.25,81,.39)],
             [(0,78,.83),(1.25,81,.27),(1.75,86,.59),(2.75,84,.22),(3,81,.62)]]
            phrase=phrases[b%4]
            if b==7 or b==11:phrase=phrase[:3]+[(2.75,83,.30),(3.25,78,.45)]
            if b==19:phrase=[(0,78,.48),(.75,81,.23),(1.25,83,.26),(1.75,86,.25),(2.25,88,1.1)]
            for t,p,d in phrase:
                synth(hook,b,t,p,d,107 if d>=.5 else 91)
                if b>=16:synth(pulse,b,t,p-12,max(.1,d*.82),85)
        if b in (3,11,15,19):
            synth(lift,b,2,68,1.93,67)
    add(left,20,0,40,1.4,111,'open');add(left,20,0,47,1.4,105,'open',offset=130);add(right,20,0,40,1.3,106,'open',offset=300);add(right,20,0,47,1.3,101,'open',offset=440)
    add(bass,20,0,28,1.4,110);add(dr,20,0,36,.12,119);add(dr,20,0,49,.1,112);synth(kick,20,0,35,.23,112)
    for notes in (dr,left,right,bass):notes.sort(key=lambda a:a['at'])
    def tr(id,eng,patch,notes,adsr):return dict(id=id,engine=eng,patch=patch,notes=notes,adsr=adsr)
    tracks=[tr('ekick','creative',[28,65,52,42,22,95,0,78],kick,[0,200,105,18]),
      tr('hook','trio',[0,0,12,7,0,99,18,64],hook,[5,100,760,85]),
      tr('pad','analog',[0,24,68,0,74,15,0,70],pad,[86,300,740,210]),
      tr('pulse','creative',[0,57,46,43,19,96,0,67],pulse,[3,90,220,95]),
      tr('sub','analog',[3,0,10,0,91,0,0,30],sub,[7,65,870,110]),
      tr('lift','noise',[0,77,72,14,64,0,0,0],lift,[690,70,750,80])]
    def perf(id,notes,kind,rev=False):return dict(id=id,op='performance',frames=FRAMES,notes=notes,regions=regions(rows,kind,rev))
    def amp(id,src,drive,bass=0):
        return dict(id=id,op='amp_model',source=src,drive=drive,stages=2 if not bass else 1,bias=.024,sag=.13,bass_clean=bass,hp_hz=102 if not bass else 30,lp_hz=11000 if not bass else 4400,tone=.1,gain=.44 if not bass else .53,mix=1)
    def effect(id,src,key,params,**kw):return dict(id=id,op='effect',source=src,effect=key,params=params,**kw)
    def eq(id,src,hz,db,q=.9):return effect(id,src,'eq',[round(math.log(hz/25,700)*32767),round((db+12)/24*32767),round((q-.2)/11.8*32767),32767])
    def mix(id,*args):return dict(id=id,op='mix',inputs=[dict(source=src,gain_db=db,pan=p) for src,db,p in args])
    n=[perf('kit',dr,'drums'),eq('drums','kit',310,-2.5),
       perf('bass',bass,'bass'),amp('bassdi','bass',3.5,.65),eq('bassout','bassdi',110,2),
       perf('guitarL',left,'guitar'),perf('guitarR',right,'guitar',True),
       amp('ampL','guitarL',8),amp('ampR','guitarR',9),
       dict(id='irL',op='audio',path=str(folder/'jester-v30-sm57.wav')),
       dict(id='irR',op='audio',path=str(folder/'jester-dv77-sm57.wav')),
       mix('irLg',('irL',-16,0)),mix('irRg',('irR',-17,0)),
       effect('cabL','ampL','convolve',[0,0,0,32767],side='irLg'),
       effect('cabR','ampR','convolve',[0,0,0,32767],side='irRg'),
       eq('gL','cabL',320,-2.6),eq('gR','cabR',370,-2.3),
       effect('hookwide','hook','stereo_delay',[12000,9000,12000,4500]),
       effect('padwide','pad','chorus',[6500,9500,9000,14500]),
       effect('pulseverb','pulse','spaceverb',[3500,18500,12500,10500]),
       mix('roomin',('drums',-16,0),('gL',-19,-.65),('gR',-19,.65),('hookwide',-14,0)),
       effect('room','roomin','spaceverb',[2600,17500,8500,32767]),
       mix('band',('drums',-6,0),('ekick',-7,0),('bassout',-7,0),('gL',-11,-.82),('gR',-11,.82),('hookwide',-9.5,0),('padwide',-20,0),('pulseverb',-10,.12),('sub',-23,0),('lift',-17,0),('room',-3,0)),
       dict(id='master',op='mastering',source='band',target_lufs=-13.5,peak_db=-1.6)]
    feel={'amount':amount,'seed':909,'timing_ms':5,'velocity':5,'parts':{'bass':{'group':'band','gate':.025},'kit':{'group':'band'},'ekick':{'amount':0},'guitarL':{'group':'guitarL','timing_ms':4,'gate':.04},'guitarR':{'group':'guitarR','offset_ms':4,'gate':.04},'hook':{'amount':0},'sub':{'amount':0},'pad':{'amount':0},'pulse':{'amount':0},'lift':{'amount':0}}}
    return dict(schema='ai-instrument.score/0.8',sample_rate=FS,duration_frames=FRAMES,tracks=tracks,graph=dict(nodes=n,output='master'),humanize=feel)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('assets');p.add_argument('output');p.add_argument('--fetch',action='store_true');p.add_argument('--amount',type=float,default=.62);a=p.parse_args()
    print(json.dumps(instrument.render(score(bank(a.assets,a.fetch),a.amount),a.output,True),separators=(',',':')))
