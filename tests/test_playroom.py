from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import json
import wave
import jamlin
import playroom

run=jamlin.run
BASE=Path(jamlin.__file__).parent
DEMO=str(BASE/'examples/bloom.json')


class Playroom(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def test_discovery(self):
        self.assertEqual(run(['doctor','--schema']),run(['explore','recipe']))
        self.assertIn('motif',run(['explore'])['fields'])
        self.assertIn('lead',run(['explore','perform'])['roles'])
        self.assertIn('analog',run(['explore','sounds'])['engines'])

    def test_piano_ranking(self):
        self.assertEqual(playroom.kind('Piano_Rel_A2.wav'),'release/noise')
        self.assertTrue(run(['palette','warm pad'])['native'])
        self.assertEqual(run(['resources','grand piano'])['matches'][0]['type'],'sustain')

    def test_sections(self):
        q=jamlin.read(DEMO)
        a,b,r=jamlin.play(q,None,False)
        self.assertEqual(playroom.find(a,'bass'),playroom.find(b,'bass'))
        t=playroom.find(a,'lead_base')
        self.assertEqual([n[2] for n in t['notes'][:4]],[62,65,69,67])
        self.assertEqual(playroom.find(a,'lead_s1')['engine'],'analog')
        self.assertEqual(len(playroom.find(a,'lead_s1')['automation']),17)
        self.assertEqual(playroom.details(a,'lead_base',2,1)['tracks']['lead_base']['notes'],t['notes'][1:3])
        q['protect'].append('lead')
        with self.assertRaises(ValueError):jamlin.play(q,None,False)

    def test_response(self):
        q=jamlin.read(DEMO)
        a=jamlin.play(q,None,False)[0]
        q.pop('respond')
        original=jamlin.play(q,None,False)[0]
        self.assertNotEqual(playroom.find(a,'hat'),playroom.find(original,'hat'))

    def test_reflection(self):
        dest=str(self.folder/'plan')
        run(['play',DEMO,dest])
        result=run(['reflect',dest])
        self.assertEqual([x[0] for x in result['takes']['A']['entrances']],[1,3,5])

    def test_mount_local(self):
        wav=self.folder/'note.wav'
        with wave.open(str(wav),'wb') as w:
            w.setparams((1,2,44100,0,'NONE',''))
            w.writeframes(bytes(8820))
        q={'beats':{'bpm':110,'beats':4,'tracks':[{'id':'lead','engine':'analog','beat_notes':[[0,1,72,60]]}]},
           'mount':{'lead':{'path':str(wav),'root':72}}}
        a=jamlin.play(q,None,False)[0]
        self.assertEqual(a['tracks'],[])
        self.assertEqual(a['graph']['nodes'][0]['notes'][0][2],72)
        q['mount']['lead']['path']='release_A2.wav'
        with self.assertRaises(ValueError):jamlin.play(q,None,False)

    @mock.patch('urllib.request.build_opener')
    def test_piano_budget(self,opener):
        args=type('Args',(),dict(cache=str(self.folder),links=True,budget=0,fetch=True))
        bank,info=playroom.piano(dict(notes=[[0,4000,72,55],[4000,4000,73,56]]),args)
        self.assertIsNone(bank)
        self.assertEqual(info['status'],'over_budget')
        self.assertEqual(info['files'],1)
        self.assertIn('sus_C4_v2',info['links'][0]['path'])
        opener.assert_not_called()

    @mock.patch('jamlin.doctor',return_value={'native_built':False,'tools':{'sh':False}})
    def test_no_compiler(self,doctor):
        result=run(['jam',DEMO,str(self.folder/'sketch')])
        self.assertEqual(result['status'],'unrendered')
        self.assertFalse((self.folder/'sketch/A.wav').exists())
