from pathlib import Path
import tempfile,unittest,os,json,copy,math
from unittest.mock import patch
import brain,arrange

def session(**kw):
    return dict(recipe=dict(genre="pop",rhythms={"bass":[0,1,2,3]},sections=[dict(bars=4,energy=1)]),**kw)

class Session(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.p=Path(self.temp.name)

    def test_all_edits(self):
        for key in arrange.MOVES:
            with self.subTest(key=key):
                q=session(move=key,protect=["kick"])
                snapshot=copy.deepcopy(q)
                a,b,r=brain.play(q,None,False)
                self.assertEqual(snapshot,q)
                self.assertEqual(key,r["experiment"]["move"])
                self.assertNotEqual(a,b)
                self.assertEqual(a["tracks"][0],b["tracks"][0])
                self.assertEqual(a["duration_frames"],b["duration_frames"])
                self.assertNotIn("kick",r["experiment"]["changed_tracks"])

    def test_style_coverage(self):
        brain.takes.engine()
        import compose
        seen=set()
        for genre in compose.STYLE:
            q=session()
            q["recipe"]["genre"]=genre
            a,b,r=brain.play(q,None,False)
            self.assertTrue(b)
            seen.add(r["experiment"]["move"])
        self.assertGreaterEqual(len(seen),4)

    def test_feedback(self):
        q=session(focus="dialogue")
        inp=self.p/'session.json';dest=self.p/'new';log=self.p/'prefs.jsonl'
        brain.write(inp,q)
        r=brain.run(["play",str(inp),str(dest)])
        self.assertEqual(r["experiment"]["move"],"answer")
        with self.assertRaises(ValueError):brain.run(["play",str(inp),str(dest)])
        report=dest/'report.json'
        brain.remember(report,"A","The old hook leads better.",log)
        self.assertNotEqual(brain.play(q,log,False)[2]["experiment"]["move"],"answer")
        self.assertEqual(brain.recall(log,"funk"),{})
        log.write_bytes(log.read_bytes().rstrip())
        brain.remember(report,"B","The reply works.",log)
        self.assertEqual(brain.play(q,log,False)[2]["experiment"]["move"],"answer")
        self.assertEqual(len(log.read_bytes().splitlines()),2)
        self.assertEqual(brain.read(report),r)

    def test_protect_and_noop(self):
        q=session(protect=["lead","bass","arp","hat","chord","snare","kick"])
        self.assertIsNone(brain.play(q,None,False)[1])
        self.assertIsNone(brain.play(session(move="turn",protect=["lead"]),None,False)[1])

    def test_sustain_and_invalid(self):
        q={"beats":{"beats":8,"bpm":120,"tracks":[{"engine":"analog","id":"brain_mix","beat_notes":[[0,8,60,90]]}]}}
        a,b,r=brain.play(q,None,False)
        self.assertEqual(r["before"]["bars"],2)
        self.assertEqual(r["before"]["attacks"],[1,0])
        self.assertEqual(len(r["before"]["changes"]),1)
        self.assertIsNone(b)
        self.assertNotEqual(a["graph"]["output"],"brain_mix")
        for p,v in [(128,90),(60,0)]:
            q["beats"]["tracks"][0]["beat_notes"]=[[0,8,p,v]]
            self.assertRaises(ValueError,brain.play,q,None,False)

    def test_worker_isolation(self):
        import takes
        self.assertFalse((self.p/"nam_lv2.py").exists())
        src=self.p/"src";src.mkdir()
        (src/"nam_lv2.py").write_text("# test worker")
        with patch.object(takes,"HERE",src),patch.dict(os.environ,{"AI_BRAIN_NAM_LV2":str(self.p)}):
            os.environ.pop("AI_INSTRUMENT_NAM_RENDER",None)
            with takes.nam_worker({"A":{"graph":{"nodes":[]}}},self.p):
                self.assertNotIn("AI_INSTRUMENT_NAM_RENDER",os.environ)
            with takes.nam_worker({"B":{"graph":{"nodes":[{"op":"nam"}]}}},self.p):
                self.assertTrue(os.access(os.environ["AI_INSTRUMENT_NAM_RENDER"],os.X_OK))
            self.assertNotIn("AI_INSTRUMENT_NAM_RENDER",os.environ)

    def test_unrouted(self):
        a,_,_=brain.play(session(),None,False)
        a["graph"]["output"]="bass"
        q=dict(score=a,bpm=112,move="answer")
        self.assertIsNone(brain.play(q,None,False)[1])

    def test_bank_ranking_and_exact_comparison(self):
        from test_rig import RigTests
        x=RigTests();x.setUp()
        try:
            healthy=[dict(v,recorded_string=str(v["root"])) for v in x.zones]
            sparse=[dict(v,velocity=[1,127]) for v in x.zones if v["velocity"][0]==1]
            q=dict(chords=x.q["chords"],banks=[dict(name="sparse",regions=sparse),dict(name="more",regions=healthy)])
            a,b,r=brain.guitar(q)
            self.assertEqual("more",r["selected"])
            a,b,r=brain.guitar(dict(q,compare_banks=True))
            self.assertEqual(a["graph"]["nodes"][0]["notes"],b["graph"]["nodes"][0]["notes"])
            self.assertNotEqual(a["graph"]["nodes"][0]["regions"],b["graph"]["nodes"][0]["regions"])
            report=self.p/"ab.json";log=self.p/"banks.jsonl"
            brain.write(report,dict(r,task="guitar",schema=brain.VERSION,scores=["A","B"]))
            brain.remember(report,"A","Wanted a brittle tone",log)
            self.assertEqual(brain.guitar(q,log)[2]["selected"],"sparse")
            rev=dict(q,banks=q["banks"][::-1])
            self.assertEqual(brain.guitar(rev,log)[2]["selected"],"sparse")
            q["banks"][0]["regions"]=[]
            self.assertEqual(brain.guitar(q,log)[2]["selected"],"more")
            a,b,r=brain.guitar(dict(q,compare_banks=True))
            self.assertIsNone(a);self.assertIsNone(b)
        finally:x.doCleanups()

    def test_no_external_calls(self):
        with patch("shiny.urllib.request.build_opener") as opener,patch("subprocess.run") as process:
            brain.play(session(),None,False)
            a,b,d=brain.guitar(dict(chords=[[47,54,59,62,66]],shiny_cache=str(self.p)))
            self.assertEqual(d["status"],"plan_only")
            self.assertEqual(d["candidates"][0]["bytes_needed"],17458824)
            opener.assert_not_called();process.assert_not_called()

    @unittest.skipUnless(os.environ.get("BRAIN_NATIVE_TEST"),"set BRAIN_NATIVE_TEST=1 for native render")
    def test_native_and_compare(self):
        brief=self.p/"demo.json"
        brain.write(brief,dict(recipe=dict(genre="garage",bpm=140,sections=[dict(bars=2,energy=1)]),balance=True,space=True,move="answer"))
        f=self.p/"mix"
        r=brain.run(["play",str(brief),str(f),"--render"])
        self.assertFalse(r["audio"]["same_audio"])
        self.assertLess(abs(r["audio"]["A"]["lufs"]-r["audio"]["B"]["lufs"]),.05)
        self.assertTrue(all(r["audio"][k]["dbtp"]<-.95 for k in "AB"))
        paired=brain.run(["compare",str(f/"A.wav"),str(f/"B.wav"),str(self.p/"paired")])
        self.assertFalse(paired["same_audio"])
        self.assertEqual({p.name for p in f.iterdir()},{"A.wav","B.wav","A.json","B.json","report.json"})
