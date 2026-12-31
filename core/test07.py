"""Executable acoustic extension tests; only generated fixtures, no network."""
import pathlib,tempfile,wave,array,math,json,sys,copy
import instrument as ins,graph,performance as p,sfz,acoustic_music as am,sample_sources as ss,test06
FS=44100
def wav(f,vals):
    with wave.open(str(f),'wb') as w:w.setparams((1,2,FS,0,'NONE',''));w.writeframes(array.array('h',vals).tobytes())
def test(build=False):
    if build:ins.build(True)
    checks=[]
    def check(id,fn):
        try:checks.append({'id':id,'pass':True,'evidence':fn()})
        except Exception as e:checks.append({'id':id,'pass':False,'error':str(e) or type(e).__name__})
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);count=0;a=root/'a.wav';b=root/'b.wav';c=root/'c.wav'
        wav(a,[4000]*18000);wav(b,[8000]*18000);wav(c,[round(5000*math.sin(2*math.pi*440*i/FS)) for i in range(12000)])
        def render(nodes,out,frames=20000):
            nonlocal count
            count+=1;dest=root/f'render-{count}';r=ins.render(test06.score(nodes,out,frames),dest,san=True);return r['graph']['nodes'],graph.arr((dest/'master.raw').read_bytes())[::2]
        def perf(notes,regions,**kw):return dict(id='p',op='performance',frames=20000,notes=notes,regions=regions,**kw)
        def region(f,**kw):return dict(path=str(f),**kw)
        def avg(a,start,end):return sum(abs(v) for v in a[start:end])/max(1,end-start)
        def rr():
            n=perf([[0,1000,60,127],[2000,1000,60,127],[4000,1000,60,127],{'at':6000,'length':1000,'pitch':60,'velocity':127,'articulation':'muted'}],
             [region(a,rr=['g',1,2]),region(b,rr=['g',2,2]),region(c,articulation='muted'),region(root/'unused.wav',key=[0,5])])
            stats,v=render([n],'p');e=[round(avg(v,i+200,i+800)) for i in (0,2000,4000,6000)]
            assert e[:3]==[4000,8000,4000],e
            assert stats[0]['decoded_paths']==3 and stats[0]['layers']==4
            return {'amplitudes':e,'decoded_paths':3,'unused_missing':True}
        check('acoustic.round_robin_articulation_lazy',rr)
        def velocity():
            n=perf([[0,900,60,20],[1500,900,60,70],[3000,900,60,120]],
            [region(a,xf_out=[40,100],veltrack=0),region(b,xf_in=[40,100],veltrack=0)])
            s,v=render([n],'p');e=[round(avg(v,i+100,i+800)) for i in (0,1500,3000)];assert e==[4000,6000,8000],e;return e
        check('acoustic.velocity_crossfade',velocity)
        def ped():
            n=perf([[100,1000,60,127],[3000,1000,60,127]], [region(a,release=100),region(b,trigger='release',gain_db=-6),region(c,trigger='key_release',gain_db=-6)],
               pedals={'sustain':[[0,1],[2200,0]],'sostenuto':[[0,0],[600,1],[6000,0]],'soft':[[0,0],[2000,1]]})
            s,v=render([n],'p');assert s[0]['pedal_extended']==1 and s[0]['release_events']==4,s
            assert avg(v,4500,5500)>3000 and avg(v,7000,8000)>1000
            q=[p.nparse(x) for x in n['notes']];assert p.pedals(n,q)[0][0]==6000 and p.pedals(n,q)[1][0]==4000
            return {'pedal_offs':p.pedals(n,q),'release_events':s[0]['release_events']}
        check('acoustic.sustain_sostenuto_soft_release',ped)
        def choke():
            n=perf([[0,100,46,127],[2500,100,42,127]],
                   [region(a,key=[46,46],root=46,one_shot=True,group='hat'),region(b,key=[42,42],root=42,one_shot=True,off_by='hat',choke_frames=100)])
            s,v=render([n],'p');assert s[0]['choked']==1 and avg(v,2600,3000)==8000 and avg(v,2400,2490)==4000
            return {'choked':1,'old_tail_removed':True}
        check('acoustic.drum_choke',choke)
        def loop():
            f=root/'loop.wav';wav(f,[1000]*1000+[5000]*1000+[10000]*2000)
            n=perf([[0,5000,60,127]],[region(f,loop=[1000,2000,'held',0],release=2500)])
            s,v=render([n],'p');a=avg(v,3000,4500);b=avg(v,6000,6500);assert a>4000 and b>4000 and avg(v,8000,9000)==0,(a,b)
            return {'sustain_rms':a,'tail_rms':b}
        check('acoustic.held_loop_tail',loop)
        def sfz_test():
            f=root/'bank.sfz';inc=root/'zone.inc';inc.write_text('<group> key=C4 ampeg_release=0.02\n<region> sample=a.wav seq_length=2 seq_position=1\n<region> sample=b.wav seq_length=2 seq_position=2\n<region> key=C5 sample=not present.wav')
            f.write_text('#include "zone.inc"\n');q=sfz.load(f);assert len(q['regions'])==3 and q['regions'][0]['root']==60
            n=dict(id='p',op='performance',frames=20000,notes=[[0,500,60,127],[1000,500,60,127]],sfz=str(f));s,v=render([n],'p');assert s[0]['decoded_paths']==2
            for bad in ('<region> sample=../outside.wav','<region> sample=a.wav cutoff=200'):
                f.write_text(bad)
                try:sfz.load(f)
                except ValueError:continue
                raise AssertionError('invalid SFZ accepted')
            return {'regions':3,'decoded':2,'unsafe_and_unsupported_rejected':True}
        check('acoustic.sfz_subset_lazy',sfz_test)
        def strings():
            n={'id':'s','op':'strings','frames':20000,'tuning':[40,45,50,55,59,64],'notes':[dict(at=0,length=6000,pitch=57,velocity=110,string=1,decay=3),dict(at=6000,length=6000,pitch=60,velocity=100,string=1,articulation='hammer',decay=3),dict(at=12000,length=6000,pitch=60,velocity=105,string=1,articulation='harmonic',decay=3)]}
            s,v=render([n],'s');h=[test06.tone(v[1000:5500],215,230),test06.tone(v[7000:11000],252,270),test06.tone(v[13000:17500],510,540)]
            assert all(abs(x-y)<=8 for x,y in zip(h,[220,262,523])),h
            assert min(avg(v,1000,5000),avg(v,7000,11000),avg(v,13000,17000))>10
            return {'pitches_hz':h,'string_notes':3}
        check('acoustic.physical_string_transition_harmonic',strings)
        def amp():
            a=root/'amp.wav';wav(a,[round(17000*math.sin(2*math.pi*7500*i/FS)) for i in range(16000)])
            base={'id':'src','op':'audio','path':str(a)}
            def run(os):return render([base,dict(id='a',op='amp_model',source='src',oversample=os,drive=18,stages=3,lp_hz=16000)],'a',16000)[1]
            one,four=run(1),run(4)
            # fifth harmonic aliases to 6600 Hz at 1x; compare relative to fundamental.
            def alias(v):return test06.spectral_peak(v[1000:10000],6600)/max(1,test06.spectral_peak(v[1000:10000],7500))
            x,y=alias(one),alias(four);assert y<x*.8,(x,y);return {'alias_ratio_1x':x,'alias_ratio_4x':y}
        check('acoustic.amp_oversample_alias_reduction',amp)
        def resonance():
            f=root/'res.wav';wav(f,[round(15000*math.sin(2*math.pi*440*i/FS)) if i<3000 else 0 for i in range(20000)])
            base={'id':'x','op':'audio','path':str(f)}
            def run(v):return render([base,{'id':'r','op':'sympathetic','source':'x','pitches':[69],'wet':1,'closed_decay':.05,'open_decay':3,'pedal':[[0,v]]}],'r')[1]
            opened,closed=run(1),run(0);x=avg(opened,10000,15000);y=avg(closed,10000,15000);assert x>max(5,10*y),(x,y)
            return {'open_tail':x,'closed_tail':y}
        check('acoustic.piano_resonance_pedal',resonance)
        def positions():
            a=am.fret_voicing([48,55,60,64]);assert len(set(x['string'] for x in a))==4
            b=am.strum([48,55,60,64],0,10000,90);assert all(b[i]['at']<b[i+1]['at'] for i in range(3))
            d=am.drum_humanize([(0,36,100),(0,42,90),(0,38,100)]);assert len(set(x['limb'] for x in d))==3
            try:am.drum_humanize([(0,42,100),(0,38,100),(0,49,100)])
            except ValueError:pass
            else:raise AssertionError('three hands accepted')
            return {'fret_voicing':a,'limbs':[x['limb'] for x in d]}
        check('acoustic.fret_and_drum_constraints',positions)
        def half_pedal():
            n=perf([[0,1000,60,127]],[region(a,release=1000)],pedals={'sustain':[[0,.4]]})
            _,v=render([n],'p');assert avg(v,2200,2600)>100 and avg(v,3300,3500)==0
            return {'release_extension':2200}
        check('acoustic.half_pedal',half_pedal)
        def multi_mic():
            n=perf([[0,1000,60,127],[2000,1000,60,127]],
               [region(a,rr=['mic',1,2],pan=-1),region(b,rr=['mic',2,2],pan=-1),region(b,rr=['mic',1,2],pan=1),region(a,rr=['mic',2,2],pan=1)])
            stat,v=render([n],'p');e=[round(avg(v,i+100,i+800)) for i in (0,2000)];assert stat[0]['layers']==4 and 1.9<e[1]/e[0]<2.1,e
            return {'layers':4,'left_mic_amplitude':e}
        check('acoustic.synchronized_mic_round_robin',multi_mic)
        def batching():
            r=[];notes=[]
            for i in range(65):
                f=root/f'bank-{i}.wav';wav(f,[500+i]*200);r.append(region(f,key=[i,i],root=i));notes.append([i*250,100,i,127])
            n=perf(notes,r);s,v=render([n],'p');assert s[0]['batches']==2 and s[0]['decoded_paths']==65 and avg(v,16010,16080)>500,s
            return {'batches':2,'decoded':65}
        check('acoustic.multi_batch_bank',batching)
        def bad():
            n=perf([[0,1000,60,127]],[region(a,articulation='other')])
            try:render([n],'p')
            except ValueError:pass
            else:raise AssertionError('unmapped articulation accepted')
            n={'id':'s','op':'strings','frames':20000,'tuning':[64],'notes':[{'at':0,'length':4000,'pitch':40,'velocity':100,'string':0}]}
            try:render([n],'s')
            except ValueError:pass
            else:raise AssertionError('unplayable string accepted')
            return {'rejected_bad_articulation_and_fret':True}
        check('acoustic.invalid_performance_atomic',bad)
        def catalog():
            d=ss.index();r=ss.search('grand piano sustains','vcsl');assert len(d)==5 and r and ss.resolve('vcsl',r[0]['path'])['url'].startswith('https://raw.githubusercontent.com/')
            try:ss.fetch('vcsl',r[0]['path'],root/'never.wav')
            except ValueError:pass
            else:raise AssertionError('fetch without authorization')
            return {'providers':len(d),'entries':sum(len(v['entries']) for v in d.values()),'fetch_requires_authorization':True}
        check('acoustic.catalog_offline_authorization',catalog)
    return {'schema':'ai-instrument.test/0.7','checks':checks,'check_count':len(checks),'pass_count':sum(c['pass'] for c in checks),'passed':all(c['pass'] for c in checks)}
if __name__=='__main__':
    r=test('--build' in sys.argv);print(json.dumps(r,indent=2));sys.exit(0 if r['passed'] else 1)
