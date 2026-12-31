import json
import unittest

from fret import plan


def bank():
    # Synthetic metadata modeling the high clean regression, no sound assets.
    for p,s in [(47,2),(54,4),(59,5),(62,5),(66,6)]:
        for lo,hi in ([(1,127)] if p==66 else [(1,92),(93,127)]):
            for n in range(1,5):
                yield {"path":f"{p}_s{s}_{lo}_{n}.wav","velocity":[lo,hi],
                       "key":[p,p],"rr":[f"{p}-{lo}",n,4]}


class FretTests(unittest.TestCase):
    def test_doubled_string_and_velocity(self):
        chord = [47,54,59,62,66]
        orig = {"chords":[chord],"regions":list(bank())}
        frozen = json.dumps(orig)
        out = plan(orig)
        self.assertEqual(json.dumps(orig),frozen)
        self.assertEqual(out["positions"],[[None,2,4,4,3,2]])
        self.assertEqual(out["conflicts"][0]["recorded"],{"5":[59,62]})
        self.assertEqual(out["coverage"]["66"]["velocity_sets"],1)
        self.assertEqual(out["coverage"]["66"]["min_rr"],4)
        self.assertEqual(out["coverage"]["62"]["velocity_sets"],2)
        self.assertIn("no_recorded_release",out["issues"])
        self.assertIn("single_velocity_layer",out["issues"])
        alt = out["alternatives"][0]["pitches"]
        self.assertEqual(alt,[47,54,62])
        self.assertEqual(plan(dict(orig,chords=[alt]))["issues"],["no_recorded_release"])

    def test_stroke_order(self):
        out = plan({"chords":[[40,47,52,55,59,64]]*2,"beats_per_chord":.125,"bpm":240})
        self.assertEqual(out["issues"],["bank_unchecked"])
        self.assertEqual(out["strings"],[0,1,2,3,4,5,5,4,3,2,1,0])
        self.assertEqual(len(out["notes"]),12)
        for i,(t,d,p,v) in enumerate(out["notes"]):
            self.assertGreater(d,0)
            self.assertLess(t+d,(i//6+1)*.125)
            if i:
                self.assertGreater(t,out["notes"][i-1][0])

    def test_missing_coverage(self):
        r = {"source":"same","key":[66,66],"velocity":[1,102],"xf_out":[90,102]}
        o = plan({"chords":[[66],[66],[66]],"regions":[r,dict(r,trigger="release")]})
        self.assertIn("uncovered_attack",o["issues"])
        self.assertIn("repeated_without_round_robin",o["issues"])
        self.assertIn("recorded_string_unknown",o["issues"])
        self.assertFalse(o["conflicts"])
        self.assertTrue(o["coverage"]["66"]["release"])
        self.assertIn("uncovered_attack",plan({"chords":[[66]],"regions":[]})["issues"])

    def test_duplicate_assets_and_rr_hole(self):
        r = [{"source":"same","velocity":[lo,hi],"rr":["rr",i,3]}
             for i in (1,2) for lo,hi in [(1,92),(93,127)]]
        o = plan({"chords":[[60],[60]],"regions":r})
        self.assertEqual(o["coverage"]["60"]["velocity_sets"],1)
        self.assertEqual(o["coverage"]["60"]["min_rr"],1)
        self.assertIn("incomplete_round_robin",o["issues"])

    def test_impossible_grips(self):
        o = plan({"chords":[[38],[38,39],[39]],"tuning":[38]})
        self.assertEqual(o["positions"],[[0],[],[1]])
        self.assertIn("no_standard_shape",o["issues"])
        self.assertEqual(o["notes"][-1][0],4)
        for bad in [{"tuning":[64,59]},{"chords":[[]]},{"beats_per_chord":0},{"bpm":float("nan")}]:
            with self.assertRaises(ValueError):
                plan(dict({"chords":[[60]]},**bad))
