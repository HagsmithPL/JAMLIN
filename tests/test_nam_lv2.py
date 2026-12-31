"""Optional smoke tests. Provide AI_BRAIN_NAM_LV2 and AI_BRAIN_NAM_TEST_MODEL."""
import array
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave


@unittest.skipUnless(os.getenv("AI_BRAIN_NAM_TEST_MODEL") and os.getenv("AI_BRAIN_NAM_LV2"),
                     "optional local NAM plugin and model required")
class WorkerTest(unittest.TestCase):
    def test_inference(self):
        model = Path(os.environ["AI_BRAIN_NAM_TEST_MODEL"])
        rate = int(json.loads(model.read_bytes()).get("sample_rate",48000))
        worker = Path(__file__).resolve().parent
        if not (worker/"nam_lv2.py").is_file():
            worker = worker.parent
        worker = worker/"nam_lv2.py"
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"dry.wav"
            n = int(rate/5)+7
            signal = array.array("h",(int(3000*math.sin(i*2*math.pi*193/rate)) for i in range(n)))
            with wave.open(str(src),"wb") as f:
                f.setparams((1,2,rate,n,"NONE","NONE"))
                f.writeframes(signal.tobytes())
            out = Path(d)/"wet.wav"
            cmd = [sys.executable,str(worker),str(model),str(src),str(out)]
            result = subprocess.run(cmd,capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["frames"],n)
            self.assertGreater(report["rms_difference"],1e-6)
            self.assertGreater(report["peak"],1e-6)
            self.assertEqual(out.stat().st_size,58+4*n)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=30).returncode,0)


if __name__=="__main__":
    unittest.main()
