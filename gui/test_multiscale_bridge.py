"""Process-management tests only: fixtures do not qualify numerical kernels."""
import os
from pathlib import Path
import sys
import tempfile
from threading import BoundedSemaphore
import time
import unittest
from unittest.mock import patch
from multiscale_bridge import Jobs

class BridgeTests(unittest.TestCase):
    def test_unavailable(self):
        with patch.dict(os.environ,{"EON_MULTISCALE_COMPILER":"","EON_MULTISCALE_EXE":""}):
            j=Jobs(BoundedSemaphore(1))
            try:
                self.assertFalse(j.available)
                with self.assertRaises(RuntimeError):j.submit({"version":2})
            finally:j.close()
    @unittest.skipIf(os.name=="nt","Unix executable script fixture")
    def test_completed_and_cancelled(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);compiler=p/"compile.py";runner=p/"runner"
            compiler.write_text("import pathlib,sys\npathlib.Path(sys.argv[-1]).write_text('{}')\n")
            runner.write_text("#!"+sys.executable+"\nimport pathlib,sys,time\np=pathlib.Path(sys.argv[2]);p.mkdir();print('progress 1/1',flush=True)\ntime.sleep(.5)\nfor f in ['interfaces.csv','fields.csv','lumped.csv','ledger.csv','exchanges.csv']: (p/f).write_text('fixture\\n')\n(p/'complete.json').write_text('{\"status\":\"completed\"}')\n")
            runner.chmod(0o700)
            with patch.dict(os.environ,{"EON_MULTISCALE_COMPILER":str(compiler),"EON_MULTISCALE_EXE":str(runner),"EON_MULTISCALE_PYTHON":sys.executable}):
                j=Jobs(BoundedSemaphore(1))
                def terminal(i):
                    deadline=time.monotonic()+8
                    while time.monotonic()<deadline:
                        r=j.get(i)
                        if r["status"] in ("completed","failed","cancelled"):return r
                        time.sleep(.05)
                    self.fail("job did not terminate")
                try:
                    a=j.submit({"version":2})["id"];self.assertEqual(terminal(a)["status"],"completed")
                    self.assertIsNotNone(j.file(a,"ledger.csv"));self.assertIsNone(j.file(a,"../graph.json"))
                    b=j.submit({"version":2})["id"];j.cancel(b);self.assertEqual(terminal(b)["status"],"cancelled")
                    self.assertIsNone(j.file(b,"fields.csv"))
                finally:j.close()
if __name__=="__main__":unittest.main()
