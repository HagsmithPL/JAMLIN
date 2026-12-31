import json
from pathlib import Path
import tempfile
import unittest
import wave

import rig


class RigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.zones = []
        for pitch,tag in [(47,2),(54,4),(59,5),(62,5),(66,6)]:
            for bounds in ([(1,127)] if pitch==66 else [(1,92),(93,127)]):
                path = self.path / f"note{pitch}-{bounds[0]}.wav"
                with wave.open(str(path),"wb") as f:
                    f.setparams((1,2,44100,0,"NONE",""))
                    f.writeframes(b"\x00\x02"*100)
                self.zones.append(dict(path=str(path),key=[pitch,pitch],root=pitch,
                                       recorded_string=tag,velocity=bounds))
        self.cab = self.zones[0]["path"]
        self.q = dict(chords=[[47,54,59,62,66]]*2,regions=self.zones)

    def test_pair(self):
        snapshot = json.dumps(self.q)
        a,b,r = rig.pair(dict(self.q,cab=self.cab))
        self.assertEqual(json.dumps(self.q),snapshot)
        self.assertEqual(r["status"],"paired")
        self.assertEqual(r["cleared"],["recorded_string_conflict","single_velocity_layer"])
        self.assertEqual(a["duration_frames"],b["duration_frames"])
        self.assertEqual(a["graph"]["nodes"][1:],b["graph"]["nodes"][1:])
        nodes = a["graph"]["nodes"]
        self.assertEqual([n["op"] for n in nodes],["performance","mix","amp_model","audio","mix","effect"])
        self.assertEqual(nodes[1]["inputs"][0]["gain_db"],-12)
        self.assertNotIn("recorded_string",nodes[0]["regions"][0])
        self.assertEqual(len(nodes[0]["notes"]),10)
        self.assertEqual(len(b["graph"]["nodes"][0]["notes"]),6)

    def test_dry_and_unchanged(self):
        a,b,r = rig.pair(dict(self.q,chords=[[47,54,62]]))
        self.assertEqual(r["status"],"only_a")
        self.assertIsNone(b)
        self.assertEqual(a["graph"]["output"],"input")
        self.assertEqual(r["blocked"]["B"],"no_thinner_candidate")

    def test_model_routing_only(self):
        model = self.path / "dummy.nam"
        model.write_text("{}")
        q = dict(self.q,model=str(model),amp_cab=True)
        a,b,r = rig.pair(q)
        self.assertEqual(r["chain"],"nam_full")
        self.assertEqual(a["graph"]["nodes"][-1]["op"],"nam")
        with self.assertRaises(ValueError):
            rig.pair(dict(q,cab=self.cab))
        model.unlink()
        self.assertEqual(rig.pair(q)[2]["status"],"unrenderable")

    def test_bad_assets(self):
        for q in [dict(self.q,cab=str(self.path/"missing.wav")),dict(chords=[[52]]),
                  dict(self.q,chords=[[64]]),dict(self.q,chords=[[15]])]:
            a,b,r = rig.pair(q)
            self.assertEqual((a,b,r["status"]),(None,None,"unrenderable"))
            self.assertIn("A",r["blocked"])
        with self.assertRaises(ValueError):
            rig.pair(dict(self.q,model=""))
