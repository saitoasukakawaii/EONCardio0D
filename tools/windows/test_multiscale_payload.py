"""Packaging integrity fixtures only; dummy executables are never run."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]

class PayloadTest(unittest.TestCase):
    def test_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"payload";app=root/"app";src.mkdir();app.mkdir()
            names=["eon-multiscale.exe","multiscale_graph.py","NOTICE.txt","native.dll"]
            def manifest():
                (src/"SHA256SUMS").write_text("".join(hashlib.sha256((src/n).read_bytes()).hexdigest()+"  "+n+"\n" for n in names))
            def stage(payload=src):
                return subprocess.run(["cmake","-DAPP="+str(app),"-DPAYLOAD="+str(payload) if payload else "-DPAYLOAD=",
                                       "-P",str(ROOT/"cmake/StageWindowsMultiscale.cmake")],capture_output=True,text=True)
            for name in names:(src/name).write_bytes(("fixture "+name).encode())
            manifest()
            result=stage();self.assertEqual(result.returncode,0,result.stderr)
            for n in names:self.assertEqual((app/"multiscale"/n).read_bytes(),(src/n).read_bytes())
            (src/"native.dll").write_bytes(b"tampered")
            self.assertNotEqual(stage().returncode,0)
            self.assertEqual((app/"multiscale/native.dll").read_bytes(),b"fixture native.dll")
            manifest()
            with (src/"SHA256SUMS").open("a") as f:f.write("0"*64+"  ../escape.dll\n")
            self.assertNotEqual(stage().returncode,0)
            manifest()
            self.assertEqual(stage().returncode,0)
            self.assertEqual(stage(None).returncode,0)
            self.assertFalse((app/"multiscale").exists())

if __name__=="__main__":unittest.main()
