import json
import math
import random
import struct
import tempfile
import unittest
import wave
from pathlib import Path

import listen


class ListenTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / "probe.wav"
        self.rate = 16000
        self.tone = [round(13000 * math.sin(2*math.pi*440*t/self.rate))
                     for t in range(self.rate)]
        rng = random.Random(4)
        self.noise = [rng.randint(-900, 900) for _ in range(self.rate)]

    def wav(self, x, ch=1, width=2):
        with wave.open(str(self.path), "wb") as w:
            w.setparams((ch, width, self.rate, 0, "NONE", ""))
            w.writeframes(struct.pack(f"<{len(x)}h", *x))
        return self.path

    def test_silence_and_rail(self):
        report = listen.inspect(self.wav([0]*self.rate))
        self.assertEqual(report["issues"], ["silence"])
        json.dumps(report, allow_nan=False)
        report = listen.inspect(self.wav([32767, -32768]*8))
        self.assertEqual(report["issues"], ["sample_rails"])
        self.assertEqual(report["rail_samples"], 16)

    def test_stereo(self):
        for sign in (-1, 1):
            x = [v for t in self.tone for v in (t, sign*t)]
            report = listen.inspect(self.wav(x, 2), [[.1, .9]])
            self.assertEqual(report["issues"], ["mono_cancellation"] if sign < 0 else [])

    def test_gap(self):
        hiss = self.tone[:8000] + self.noise[8000:]
        report = listen.inspect(self.wav(hiss))
        self.assertEqual(report["issues"], ["gap_hiss_risk"])
        self.assertEqual(report["bright_gaps"]["at_s"], .50)
        x = self.tone[:8000] + [t//16 for t in self.tone[8000:]]
        self.assertEqual(listen.inspect(self.wav(x))["issues"], [])

    def test_dropout(self):
        x = self.tone[:6400] + [0]*1600 + self.tone[8000:]
        self.assertEqual(listen.inspect(self.wav(x))["issues"], [])
        report = listen.inspect(self.path, [[.1, .9]])
        self.assertEqual(report["issues"], ["hold_dropout"])
        self.assertEqual(report["holds"][0]["dropouts"]["longest_s"], .1)

    def test_periodicity(self):
        report = listen.inspect(self.wav(self.noise), [[.1, .9]])
        self.assertIn("hold_aperiodic", report["issues"])
        self.assertEqual(listen.inspect(self.wav(self.tone), [[.1, .9]])["issues"], [])

    def test_amplitude_dips(self):
        x = self.tone.copy()
        for i in (3200, 9600):
            x[i:i+640] = [t//2 for t in x[i:i+640]]
        report = listen.inspect(self.wav(x), [[0, 1]])
        self.assertEqual(report["issues"], ["hold_flutter"])
        self.assertEqual(report["holds"][0]["first_dips_s"], [.2, .6])

    def test_invalid(self):
        self.wav(self.tone)
        for hold in ([-.1, .9], [0, 1.1], [0, .02], [.7, .2], [math.nan, 1], "x", [True, 1]):
            self.assertRaises(ValueError, listen.inspect, self.path, [hold])
        self.assertRaises(ValueError, listen.inspect, self.wav(self.tone, width=1))
        self.wav(self.tone)
        self.path.write_bytes(self.path.read_bytes()[:-200])
        self.assertRaises(ValueError, listen.inspect, self.path)
