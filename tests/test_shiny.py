import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import shiny


class Shiny(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.cache = Path(td.name)/"cache"

    @patch("shiny.urllib.request.build_opener")
    def test_plan(self,opener):
        chords = [[47,54,59,62,66],[47]]
        p = shiny.bank(chords,self.cache)
        self.assertEqual(p["roots"], [48,54,60,63,66])
        self.assertEqual(p["status"],"missing")
        self.assertEqual(p["bytes_needed"],17458824)
        self.assertNotIn("regions",p)
        self.assertEqual(shiny.bank(chords,self.cache,17458823,True)["status"],"over_budget")
        self.assertEqual(shiny.bank([[86]],self.cache,fetch=True)["status"],"outside_range")
        with self.assertRaises(ValueError):
            shiny.bank([[40]],self.cache,fetch="false")
        opener.assert_not_called()
        self.assertFalse(self.cache.exists())

    @patch("shiny.urllib.request.build_opener")
    def test_corrupt_cache_and_response(self,opener):
        f=self.cache/"Samples/electric/e2_vl1_rr1_2.wav"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"bad")
        self.assertEqual(shiny.bank([[40]],self.cache,fetch=True)["status"],"invalid_cache")
        opener.assert_not_called()
        self.assertEqual(f.read_bytes(),b"bad")
        f.unlink()
        r=opener.return_value.open.return_value.__enter__.return_value
        r.status=200
        r.headers={"Content-Length":"1054316"}
        r.geturl.return_value=shiny.RAW+f.name
        r.read.return_value=b"RIFF"+bytes(4)+b"WAVE"+bytes(1054316-12)
        self.assertEqual(shiny.bank([[40]],self.cache,fetch=True)["status"],"fetch_failed")
        self.assertFalse(f.exists())
        r.read.assert_called_once_with(1054316)
        with self.assertRaises(ValueError):
            shiny._Direct().redirect_request()

    @unittest.skipUnless(os.getenv("AI_BRAIN_SHINY_CACHE"),"optional E2/A2 cache")
    def test_cached(self):
        bank=shiny.bank([[40,45]],os.environ["AI_BRAIN_SHINY_CACHE"],0)
        self.assertEqual(bank["status"],"ready")
        self.assertEqual(len(bank["regions"]),12)
        self.assertEqual(sum(r.get("trigger")=="release" for r in bank["regions"]),4)
