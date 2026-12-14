"""Process-management tests only: fixtures do not qualify numerical kernels."""
import os
from pathlib import Path
import sys
import tempfile
from threading import BoundedSemaphore
import time
import unittest
from unittest.mock import patch
from multiscale_bridge import Jobs, PERIODIC_FILES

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
                    self.assertEqual(j.file(a,"manifest.json"),b"{}")
                    self.assertIn("manifest.json",j.get(a)["files"])
                    self.assertEqual(len(j.get(a)["summary"]["manifest_sha256"]),64)
                    b=j.submit({"version":2})["id"];j.cancel(b);self.assertEqual(terminal(b)["status"],"cancelled")
                    self.assertIsNone(j.file(b,"fields.csv"))
                    self.assertIsNone(j.file(b,"manifest.json"))
                finally:j.close()
    def test_periodic_result_contract(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name in PERIODIC_FILES:(p/name).write_text("fixture\n")
            meta={"converged":False,"cycles":1,"max_cycles":1,"stable_cycles":0,
                  "required_stable_cycles":2,"worst_scaled_error":None,"previous_available":False}
            (p/"periodic.json").write_text(json.dumps(meta))
            (p/"complete.json").write_text(json.dumps({"status":"completed","mode":"periodic","converged":False}))
            files,summary=Jobs.completed_files(p,True)
            self.assertEqual(files,PERIODIC_FILES);self.assertFalse(summary["converged"])
            meta.update(cycles=2,max_cycles=2,previous_available=True)
            (p/"periodic.json").write_text(json.dumps(meta))
            with self.assertRaises(RuntimeError):Jobs.completed_files(p,True)
            (p/"periodic_previous.csv").write_text("fixture\n")
            self.assertIn("periodic_previous.csv",Jobs.completed_files(p,True)[0])
            with self.assertRaises(RuntimeError):Jobs.completed_files(p,False)

    def test_verbose_native_console_is_bounded(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            j=Jobs(BoundedSemaphore(1))
            state={"root":Path(d),"cancel":threading.Event(),"progress":"running"}
            # Much larger than the test file budget; console is not a result.
            with patch("multiscale_bridge.MAX_OUTPUT",1024):
                j.process(state,[sys.executable,"-c","import sys; sys.stdout.write('x'*2000000+'\\nprogress 3/3\\n');sys.stdout.flush()"],time.monotonic()+10)
                self.assertEqual(state["progress"],"progress 3/3")
                self.assertFalse(list(Path(d).iterdir()))
            j.close()

if __name__=="__main__":unittest.main()
