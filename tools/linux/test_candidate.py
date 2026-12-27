"""Synthetic candidate reopen tests; never run archive executables."""
import json
import os
from pathlib import Path
import stat
import tempfile
import subprocess
import unittest
import zipfile

from candidate import ROOT, REQUIRED, GUI_MODULES, EXECUTABLES, identity, reopen, stage


class CandidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.archive=self.root/"candidate.zip"

    def make(self,extra=(),wrong=False,missing=None,mode_overrides=None,creator=3):
        files={name:b"fixture" for name in REQUIRED}
        files["gui/server.py"]=b"not executed"
        files["build-environment.txt"]=b"fixture dependency receipt"
        if missing:del files[missing]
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
            for name,raw in {**files,"candidate-manifest.json":json.dumps(m)}.items():
                item=zipfile.ZipInfo(ROOT+"/"+name)
                item.create_system=creator
                mode=(mode_overrides or {}).get(name,0o755 if name in EXECUTABLES else 0o644)
                item.external_attr=(stat.S_IFREG|mode)<<16
                z.writestr(item,raw)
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


    def test_required_files(self):
        self.make(missing="gui/static/suite_inverse.js")
        with self.assertRaisesRegex(ValueError,"manifest identity"):
            reopen(self.archive,self.root/"missing")

    def test_archive_permissions_are_required_not_repaired(self):
        cases=[(name,0o644) for name in sorted(EXECUTABLES)]
        cases.extend([("gui/server.py",0o755),("START.sh",0o4755),
                      ("candidate-manifest.json",0o600)])
        for index,(name,mode) in enumerate(cases):
            with self.subTest(name=name,mode=oct(mode)):
                self.make(mode_overrides={name:mode})
                destination=self.root/("bad-mode-"+str(index))
                with self.assertRaisesRegex(ValueError,"Unix permissions"):
                    reopen(self.archive,destination)
                self.assertFalse((destination/ROOT).exists())
        self.make(creator=0)
        with self.assertRaisesRegex(ValueError,"Unix permissions"):
            reopen(self.archive,self.root/"non-unix")

    def test_stage_tracked_only_and_roundtrip(self):
        source=self.root/"source";coupling=self.root/"coupling"
        zero=self.root/"zero";one=self.root/"one"
        for root in (source,coupling,zero,one):root.mkdir()
        def put(root,relative,data=b"fixture"):
            p=root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
            return p
        for name in GUI_MODULES:put(source,"gui/"+name)
        for name in REQUIRED:
            if name.startswith("gui/static/"):put(source,name)
        for name in ("examples/verified/a.yaml","validation/lechuga/cases/ph.yaml",
                     "validation/literature-refresh/periodic-boundaries/rcr.yaml",
                     "validation/literature-refresh/periodic-boundaries/vessel.yaml",
                     "validation/literature-refresh/ozturk2022/transfer/loop.yaml",
                     "validation/literature-refresh/cabg2025/compact/level_75.json",
                     "validation/mynard/a.yaml","validation/replay/arteries/native/a.yaml",
                     "validation/replay/ks2006b/a.yaml","validation/replay/sharma-sinus/fig2a.csv",
                     "validation/replay/inverse/tonini.yaml","experimental/transient-api/cases/cvsim21.json",
                     "experimental/transient-api/cases/rc.yaml","experimental/transient-api/cases/bound_feedback.yaml"):
            put(source,name)
        put(coupling,"tools/multiscale_graph.py")
        for root in (source,coupling,zero,one):
            subprocess.run(["git","init","-q",str(root)],check=True)
            subprocess.run(["git","-C",str(root),"add","."],check=True)
            subprocess.run(["git","-C",str(root),"-c","user.name=fixture","-c","user.email=fixture@example.invalid","commit","-q","--allow-empty","-m","fixture"],check=True)
        put(source,"examples/private-local.json",b"never package this")
        put(source,"gui/static/untracked.js",b"never package this either")
        bins=[put(self.root,n) for n in ("legacy","transient","runner","environment","plotter","license")]
        actual=stage(source,coupling,zero,one,*bins,self.archive)
        # Exercise the documented ordinary installation path without the
        # custom reopener or chmod. No fixture executable is ever launched.
        installed=self.root/"ordinary unzip"
        subprocess.run(["unzip","-q",str(self.archive),"-d",str(installed)],check=True,timeout=20)
        with zipfile.ZipFile(self.archive) as z:
            for item in z.infolist():
                name=item.filename.removeprefix(ROOT+"/")
                expected=0o755 if name in EXECUTABLES else 0o644
                self.assertEqual(item.create_system,3)
                self.assertEqual(item.external_attr>>16,stat.S_IFREG|expected)
                path=installed/item.filename
                self.assertEqual(stat.S_IMODE(path.stat().st_mode),expected)
                self.assertEqual(os.access(path,os.X_OK),name in EXECUTABLES)
        root,package,_,manifest=reopen(self.archive,self.root/"verified")
        self.assertEqual(actual,package)
        self.assertTrue(REQUIRED<=manifest["files"].keys())
        self.assertIn("examples/flow_transfer.yaml",manifest["files"])
        self.assertIn("examples/cabg_75.yaml",manifest["files"])
        self.assertFalse((root/"examples/private-local.json").exists())
        self.assertFalse((root/"gui/static/untracked.js").exists())
        put(source,"gui/server.py",b"changed tracked source")
        with self.assertRaisesRegex(ValueError,"tracked source files differ"):
            stage(source,coupling,zero,one,*bins,self.root/"dirty.zip")
        self.assertFalse((self.root/"dirty.zip").exists())


if __name__=="__main__":unittest.main()
