import json
import tempfile
import unittest
from pathlib import Path

import vocal


def line():
    return dict(bpm=120, source='singing', range=[48, 72],
                syllables=[[0, .5, 59, 'in'], [.5, 1.5, 66, '声'], [3, 1, 74, 'air']])


class VocalTest(unittest.TestCase):
    def test_time_and_range(self):
        part = line()
        report = vocal.plan(part)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report['suggested_shift'], -2)
        self.assertEqual(report['issues'], ['high_hold', 'outside_range'])
        self.assertEqual(report['holds'], [[.35, .88], [1.6, 1.88]])
        self.assertEqual([t['phrase'] for t in report['timing']], [1, 1, 2])
        self.assertEqual(report['timing'][1]['attack'], 'legato')
        self.assertEqual(report['notes'][-1][2], 74)
        self.assertEqual(part, line())

    def test_risks(self):
        part = line()
        part.update(source='TTS', range=[60, 68])
        report = vocal.plan(part)
        self.assertIsNone(report['suggested_shift'])
        self.assertIn('span_too_wide', report['issues'])
        self.assertIn('speech_as_singing', report['issues'])
        report = vocal.plan({'syllables': [[0, .15, 60, 'da'], [.15, 18, 57, 'da']]})
        self.assertIn('long_phrase', report['issues'])
        self.assertIn('short_syllable', report['issues'])
        self.assertIn('range_unknown', report['issues'])

    def test_invalid(self):
        for bad in ([], [[0, 0, 59, 'a']], [[0, 1, True, 'b']], [[.5, 1, 63, ' ']],
                    [[0, .8, 60, 'a'], [.5, 1, 61, 'b']], [[0, .00001, 59, 'a']]):
            self.assertRaises(ValueError, vocal.plan, {'syllables': bad})
        for bad in ({'bpm': 0}, {'bpm': float('inf')}, {'range': [74, 71]}):
            self.assertRaises(ValueError, vocal.plan, line() | bad)

    def test_smf(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'part.mid'
            result = vocal.write_midi(line(), path)
            self.assertEqual(result['syllables'], 3)
            data = path.read_bytes()
            self.assertTrue(data.startswith(b'MThd'))
            self.assertEqual(int.from_bytes(data[18:22], 'big'), len(data)-22)
            self.assertIn(b'\xff\x05\x03' + '声'.encode(), data)
            self.assertEqual(data[-4:], b'\x00\xff\x2f\x00')
            self.assertRaises(FileExistsError, vocal.write_midi, line(), path)
            self.assertEqual(data, path.read_bytes())
