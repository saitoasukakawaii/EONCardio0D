"""Synthetic candidate reopen tests; never run archive executables."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from candidate import ROOT, EXECUTABLES, identity, reopen


class CandidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.archive=self.root/"candidate.zip"

    def make(self,extra=(),wrong=False):
        files={name:b"fixture" for name in EXECUTABLES}
        files["gui/server.py"]=b"not executed"
        files["build-environment.txt"]=b"fixture dependency receipt"
        inv={}
        for name,raw in files.items():
            p=self.root/"payload"
            p.write_bytes(raw)
            inv[name]=identity(p)
        if wrong:inv["gui/server.py"]["sha256"]="0"*64
        m={"schema":"eon-linux-candidate.v1","platform":"linux-x86_64-ubuntu-24.04",
           "redistribution":"not_reviewed_no_binary_publication","files":inv,
           "source_revisions":{k:"a"*40 for k in ("gui_cardio0d","coupling","coupled_cardio0d","coupled_cardio1d")}}
        with zipfile.ZipFile(self.archive,"w") as z:
            for name,raw in files.items():
                z.writestr(ROOT+"/"+name,raw)
            z.writestr(ROOT+"/candidate-manifest.json",json.dumps(m))
            for name,data in extra:z.writestr(name,data)

    def test_exact_candidate_and_modes(self):
        self.make()
        root,package,manifest_id,manifest=reopen(self.archive,self.root/"copy")
        self.assertEqual(package,identity(self.archive))
        self.assertEqual(manifest_id,identity(root/"candidate-manifest.json"))
        self.assertEqual((root/"gui/server.py").read_bytes(),b"not executed")
        self.assertEqual((root/"START.sh").stat().st_mode&0o777,0o755)
        self.assertEqual((root/"gui/server.py").stat().st_mode&0o777,0o644)

    def test_corruption_and_unknown_path(self):
        self.make(wrong=True)
        with self.assertRaises(ValueError):reopen(self.archive,self.root/"bad")
        self.make([("EONCardio0D/../escape",b"x")])
        with self.assertRaises(ValueError):reopen(self.archive,self.root/"unsafe")
        self.make([("EONCardio0D/extra",b"x")])
        with self.assertRaises(ValueError):reopen(self.archive,self.root/"extra")
        self.assertFalse((self.root/"escape").exists())


if __name__=="__main__":unittest.main()
