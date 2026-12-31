"""Offline checks. Pass the 0.8 directory to run native integration as well."""
import array, json, math, random, subprocess, sys, tempfile, wave
from pathlib import Path
import producer as p
def test(engine=None):
    ok=[]
    def check(name,condition):
        if not condition:raise AssertionError(name)
        ok.append(name)
    def reject(name,fn):
        try:fn()
        except ValueError:ok.append(name);return
        raise AssertionError(name)
    k=p.read(p.HERE/'moves.json')
    check('move_schema',all(len(x)==5 and all(x) and x[-1] in k['sources'] for x in k['moves'].values()))
    check('paths_cover_moves',set(sum(k['paths'].values(),[]))==set(k['moves']))
    check('path_lookup',all(list(p.run(['get',key])['moves'])==row for key,row in k['paths'].items()))
    check('direct_lookup',all(list(p.run(['get',key])['moves'])==[key] for key in k['moves']))
    reject('unknown_move',lambda:p.run(['get','not-a-move']))
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);wav=d/'note.wav'
        def write(values,sr=44100):
            a=array.array('h',values)
            if sys.byteorder!='little':a.byteswap()
            with wave.open(str(wav),'wb') as w:w.setparams((1,2,sr,0,'NONE',''));w.writeframes(a.tobytes())
        for midi,sr in ((28,44100),(48,48000),(69,44100),(84,44100)):
            f=440*2**((midi-69)/12)
            write((round(13000*(math.sin(2*math.pi*f*j/sr)+.68*math.sin(4*math.pi*f*j/sr))) for j in range(round(sr*.72))),sr)
            for shift in (-12,0,12):
                result=p.pitch_check(wav,midi+shift)
                check(f'root_{midi}_declared_shift_{shift}',result.get('delta')==-shift and abs(result['hz']-f)/f<.015)
        write([0]*44100);check('silence_abstain',p.pitch_check(wav,60)['state']=='uncertain')
        rng=random.Random(10);write(rng.randint(-20000,20000) for i in range(33075))
        check('noise_abstain',p.pitch_check(wav,60)['state']=='uncertain')
        manifest=d/'manifest.json';manifest.write_text('[{"file":"../outside.wav","root":60}]')
        reject('nonlocal_manifest',lambda:p.bank_check(manifest))
        m=d/'map.json'
        m.write_text(json.dumps({"schema":"ai-instrument.demo/0.8","fields":["file","kind","sounding_root"],"rows":[["note.wav","bass",36],["no.wav","drums",38]]}))
        check("demo_map",p.run(["bank",str(m),"--assets",str(d)])["counts"]=={"uncertain":1})
        reject("nonlocal_assets",lambda:p.bank_check(manifest,d))
        m.write_text(json.dumps({"schema":"ai-instrument.demo/0.9","rows":[{"file":"note.wav","kind":"bass","root":36},{"file":"no.wav","kind":"drums","root":38}]}))
        check("demo09_map",p.run(["bank",str(m),"--assets",str(d)])["counts"]=={"uncertain":1})
        m.write_text(json.dumps({"schema":"ai-instrument.mpyre-bank/1","samples":[{"file":"note.wav","kind":"bass","root":36}]}))
        check("mpyre_map",p.run(["bank",str(m),"--assets",str(d)])["counts"]=={"uncertain":1})

        s={"schema":"ai-instrument.score/0.8","sample_rate":44100,"duration_frames":44100*9,"tracks":[
            {"id":"lead","engine":"analog","notes":[{"at":i*44100,"length":22050,"pitch":50,"velocity":85,"expression":[[0,0,950],[16000,2,830]]} for i in range(8)]}]}
        a=p.audit(s,120,4);check('loop_detected',['variation','lead'] in a['try'])
        check('bend_detected',['bend','lead'] in a['try'])
        edge=dict(s,tracks=[{"id":"edge","notes":[[0,10,60,100],[94499,20,60,90]]}])
        check('near_bar_end',p.audit(edge,112,2)['parts'][0]['bars_with_attacks']==1)
        edge['tracks'][0]['notes'][1][0]=94500
        check('exact_bar_start',p.audit(edge,112,2)['parts'][0]['bars_with_attacks']==2)
        report={'samples':[{'kind':'g','file':'n.wav','state':'review_octave','sounding_root_candidate':57,'hz':220},{'kind':'g','state':'uncertain'},{'kind':'p','state':'consistent','hz':440,'file':'a.wav','sounding_root_candidate':69}]}
        pick=p.choose(report,'g',60)['candidates']
        check('choose_verified_kind',len(pick)==1 and pick[0]['root']==57 and pick[0]['shift_st']==3 and pick[0]['optional_equal_temperament_tune_cents']==0)
        check('choose_abstains',not p.choose(report,'missing',60)['candidates'])
        b=p.trial(s,'lead','bend',120,2,2);check('bend_preserves_levels_and_source',b['tracks'][0]['notes'][2]['expression'][1]==[16000,0,830] and s['tracks'][0]['notes'][2]['expression'][1]==[16000,2,830])
        b=p.trial(s,'lead','space',120,2,2);check('rest_keeps_other_bars',[q['at']//44100 for q in b['tracks'][0]['notes']]==[0,1,6,7])
        reject('empty_trial',lambda:p.trial(s,'lead','space',120,1,4))
        reject('past_end',lambda:p.audit(s,120,6))
        meter={'sample_rate':44100,'channels':2,'frames':88200,'peak_dbfs':-1,'loudness_estimate_lufs':-15,'band_rms_dbfs':{'a':-20}}
        m=p.compare(meter,dict(meter,loudness_estimate_lufs=-18,peak_dbfs=-4,band_rms_dbfs={'a':-23}))
        check('level_only_change',m['trim_db_for_audition']==[-3,0] and m['matched_B_minus_A_db']['a']==0 and m['verdict']=='unrated')
        reject('window_mismatch',lambda:p.compare(meter,dict(meter,frames=4321)))
        reject('silent_comparison',lambda:p.compare(meter,dict(meter,loudness_estimate_lufs=None)))
        n=p.motion('mid','wob',140,4,.75);au=n['automation'];check('motion_cycle',au[12][0]==14175 and au[0][2]==au[12][2] and au[6][2]>au[0][2])
        check('motion_order',all(i[0]<j[0] for i,j in zip(au,au[1:])))
        reject('invalid_period',lambda:p.motion('mid','wob',140,4,0))
        if engine:
            cli=Path(engine).resolve()/'instrument.py'
            def invoke(*args):return json.loads(subprocess.check_output([sys.executable,str(cli),*args]))
            fx={r['id']:r for r in invoke('effects')['effects']}
            check('native_controls',all(key in fx for key in ('filter_models','pan','eq','convolve','reverb','tune','dynamics')) and fx['filter_models']['automation_mask']&1)
            f=d/'score.json';f.write_text(json.dumps(b));check('trial_valid',invoke('validate',str(f))['valid'])
            track={"id":"mid","engine":"creative","patch":{"0":10},"notes":[[0,74000,42,100]]}
            values=[]
            for name,node in [('fixed',dict(n,automation=[])),('moving',n)]:
                mix={'id':'out','op':'mix','inputs':[{'source':'wob','gain_db':-12}]}
                score=dict(s,duration_frames=88200,tracks=[track],graph={'nodes':[node,mix],'output':'out'})
                f.write_text(json.dumps(score));check(name+'_valid',invoke('validate',str(f))['valid'])
                r=invoke('render',str(f),str(d/name));check(name+'_signal',-100<r['graph']['meter']['peak_dbfs']<0)
                values.append((d/name/'master.raw').read_bytes())
            check('automation_changes_audio',values[0]!=values[1] and len(values[0])==len(values[1])==((88200+31)//32)*32*8)
    return {"count":len(ok),"passed":ok,"native_0.8":bool(engine)}
if __name__=='__main__':print(json.dumps(test(sys.argv[1] if len(sys.argv)>1 else None)))
