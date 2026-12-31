import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless
import zipfile
import jamlin
import workspace


class Workspace(TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)

    @mock.patch('urllib.request.build_opener')
    def test_offline(self, opener):
        self.assertEqual(jamlin.run(['doctor'])['environment']['network'],'untested')
        self.assertTrue(jamlin.run(['resources','piano'])['matches'])
        plan=jamlin.run(['request','jester-v30-sm57','cabinet','offline','use local IR'])
        self.assertEqual(plan['asset']['bytes'],3116)
        opener.assert_not_called()

    @mock.patch('urllib.request.build_opener',side_effect=OSError)
    def test_unreachable(self, opener):
        self.assertEqual(list(workspace.network().values()),['unreachable']*4)

    def test_budget_and_wrong_asset(self):
        dest=str(self.root/'cab.wav')
        cmd=['acquire','jester-v30-sm57',dest]
        self.assertEqual(jamlin.run(cmd+['--budget','1'])['status'],'over_budget')
        with self.assertRaises(ValueError):jamlin.run(cmd)
        src=self.root/'wrong.wav'
        src.write_bytes(bytes(3116))
        with self.assertRaises(ValueError):jamlin.run(['import',cmd[1],str(src),dest])
        self.assertFalse(Path(dest).exists())

    def test_checkpoint(self):
        def fake(argv):
            folder=Path(argv[2])
            folder.mkdir()
            for name in ['A.wav','A.json']:(folder/name).write_bytes(b'test')
            return dict(audio={'A':{}},scores=['A'])
        dest=self.root/'out'
        cmd=['checkpoint',str(workspace.HERE/'examples/session.json'),str(dest)]
        run=jamlin.run
        with mock.patch('jamlin.run',side_effect=fake):
            self.assertEqual(run(cmd)['status'],'paused')
            self.assertEqual(run(cmd)['status'],'complete')
            self.assertEqual(run(cmd)['new'],0)
        (dest/'0000'/'private.txt').write_text('private')
        path=self.root/'test.zip'
        workspace.export(dest,path,False)
        with zipfile.ZipFile(path) as z:
            self.assertFalse(any(f.endswith(('.wav','.txt')) for f in z.namelist()))
        (dest/'0000'/'A.wav').write_bytes(b'changed')
        with self.assertRaises(ValueError):run(cmd)

    @skipUnless(os.getenv('AI_BRAIN_SHINY_CACHE'),'optional guitar cache')
    def test_local_guitar(self):
        import shiny
        folder=Path(os.environ['AI_BRAIN_SHINY_CACHE'])/'Samples/electric'
        plan=shiny.bank([[40]],self.root,links=True)
        self.assertEqual(len(plan['optional_files']),6)
        self.assertEqual(shiny.bank([[40]],self.root,local=folder)['status'],'ready')
