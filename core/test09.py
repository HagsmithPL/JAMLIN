"""Independent synthetic fixtures for the sound-source advisory and FSMP import."""
import copy,json,struct,array,pathlib,tempfile,zlib
import soundcheck,mpyre_pack,external_sounds
def test():
    checks=[]
    def check(id,fn):
        try:e=fn();checks.append(dict(id='sources.'+id,pass_=True,evidence=e))
        except Exception as e:checks.append(dict(id='sources.'+id,pass_=False,error=str(e)))
    def score(regions,notes=None,chain=True):
        n={'id':'g','op':'performance','regions':regions,'notes':notes or [[0,100,60,40],[100,100,60,100],[200,100,60,40],[300,100,60,100]]}
        graph=[n]
        if chain:graph+=[{'id':'a','op':'amp_model','source':'g'}]
        return {'tracks':[],'graph':{'nodes':graph,'output':'a' if chain else 'g'}}
    def report(s):return soundcheck.inspect(s)['parts'][0]
    def single():
        s=score([{'path':'sample.wav','root':60}]);a=copy.deepcopy(s);r=report(s)
        assert r['velocity_layer_pairs']==0 and r['played_velocity_switch_pairs']==0
        assert 'amp_path_without_downstream_convolution_candidate' in r['hints'] and 'repeated_notes_without_explicit_round_robin' in r['hints'] and s==a
        return r['hints']
    check('flags_single_layer_no_cab',single)
    def multi():
        s=score([{'path':'p.wav','root':60,'velocity':[1,72]},{'path':'f.wav','root':60,'velocity':[73,127]}])
        r=report(s);assert r['velocity_layer_pairs']==r['played_velocity_switch_pairs']==1
        return r['played_velocity_switch_pairs']
    check('distinct_velocity_recording',multi)
    def tricks():
        s=score([{'path':'same.wav','root':60,'velocity':[1,72]},{'path':'same.wav','gain_db':5,'root':60,'velocity':[73,127]}])
        assert report(s)['velocity_layer_pairs']==0
        s=score([{'path':'a.wav','root':60,'rr':['rr',1,2]},{'path':'b.wav','root':60,'rr':['rr',2,2]}])
        r=report(s);assert r['velocity_layer_pairs']==0 and r['round_robin_pairs']==1
        return 'gain changes and round robin do not masquerade as velocity layers'
    check('no_false_layers',tricks)
    def cab():
        s=score([{'path':'s.wav','root':60}]);g=s['graph'];g['nodes'] += [{'id':'ir','op':'audio','path':'cab.wav'},{'id':'c','op':'effect','source':'a','effect':'convolve','side':'ir'}]
        assert report(s)['amp_to_convolution_candidates']=={'a':[]}
        g['output']='c';assert report(s)['amp_to_convolution_candidates']=={'a':['c']}
        return 'reachable downstream convolution only'
    check('cab_route',cab)
    def missing():
        s=score([{'path':'a.wav','root':60,'key':[59,61]}],[[0,100,63,60]])
        assert report(s)['unmatched_velocity_cases']==1
        return 'explicit missing case'
    check('zone_warning',missing)
    def pcm():
        b=mpyre_pack.decode(bytes([0x11,0x99]),4,False);assert struct.unpack('<4h',b)==(1,2,1,0)
        assert mpyre_pack.decode(bytes([0x77]*8),16,True)!=mpyre_pack.decode(bytes([0x77]*8),16,False)
        return 'low nibble first and de-emphasis'
    check('ima_decode',pcm)
    def fixture():
        data=bytes([0x17,0x9a,0x33,0x11])*12
        head=struct.pack('<4sHBB8s4I',b'FSMP',1,1,0,b'TEST',len(data),zlib.crc32(data),0,0)
        zone=struct.pack('<5I2h4B',0,len(data)*2,40,95,32768,60*16,0,0,0,127,129)
        slot=(head+zone).ljust(512,b'\x00')+data
        return slot.ljust(81920,b'\x00')*4
    def pack():
        b=fixture();r=mpyre_pack.parse(b)
        assert len(r)==4 and all(x['frames']==96 and x['source_rate']==22050 and len(x['data'])==192 for x in r)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'pack.bin';p.write_bytes(b);m=mpyre_pack.extract(p,pathlib.Path(d)/'decoded')
            assert all(external_sounds.digest(pathlib.Path(d)/'decoded'/x['file'])==x['sha256'] for x in m['samples'])
        return 'four slots, independent PCM WAV export and digest'
    check('slot_export',pack)
    def reject():
        b=bytearray(fixture());b[512]^=1
        for x in [b,b[:-1],fixture()[:81920]]:
            try:mpyre_pack.parse(x)
            except ValueError:pass
            else:raise AssertionError('invalid data accepted')
        try:external_sounds.fetch('mpyre-pack','ignored',False)
        except ValueError:return 'bad size, CRC or missing authorization rejected'
        raise AssertionError('implicit fetch')
    check('invalid_pack_and_fetch',reject)
    def rendered():
        import wave, math, instrument
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d);f=p/'note.wav'
            with wave.open(str(f),'wb') as w:
                w.setparams((1,2,44100,0,'NONE',''));w.writeframes(b''.join(struct.pack('<h',round(3000*math.sin(2*math.pi*440*j/44100))) for j in range(3000)))
            s={"schema":"ai-instrument.score/0.8","sample_rate":44100,"duration_frames":12000,"tracks":[],"graph":{"nodes":[{"id":"note","op":"performance","frames":12000,"notes":[[0,2000,69,60],[4000,2000,69,105]],"regions":[{"path":str(f),"root":69}]}],"output":"note"}}
            r=instrument.render(s,p/'out')
            assert r['soundcheck']==soundcheck.inspect(s) and r['graph']['meter']['peak_dbfs']>-80
            return 'advice included and sparse bank still plays'
    check('advice_render_nonblocking',rendered)
    for c in checks:c['pass']=c.pop('pass_')
    return dict(schema='ai-instrument.test/0.9',checks=checks,check_count=len(checks),pass_count=sum(x['pass'] for x in checks),passed=all(x['pass'] for x in checks))
if __name__=='__main__':
    r=test();print(json.dumps(r,indent=2));raise SystemExit(not r['passed'])
