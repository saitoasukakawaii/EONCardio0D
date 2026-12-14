"""Native medical mesh CLI handoff fixtures; no actual meshing."""
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from suite_medical import MedicalMeshController


class MedicalMeshTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source=self.root/"medical"
        self.source.mkdir()
        (self.source/"manifest.json").write_text("{}")
        self.manifest=hashlib.sha256((self.source/"manifest.json").read_bytes()).hexdigest()
        self.output=self.root/"mesh"
        self.exe=self.root/"eonmesh"
        self.exe.write_text("fixture")
        self.pin=hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.registry=self.root/"registry.json"
        self.registry.write_text(json.dumps({"schema":"eon-suite-medical-mesh-registry.v1","executable":str(self.exe),
            "executable_sha256":self.pin,"jobs":[{"id":"case","label":"Fixture","source":str(self.source),
            "output":str(self.output),"manifest_sha256":self.manifest}]}))
        self.calls=[]
        self.source_report={"schema":"eonmedimage.medical-geometry-bundle","version":1,"coordinate_system":"LPS",
            "units":"mm","manifest_sha256":self.manifest,"source_sha256":"a"*64}
        self.quality={"tetrahedra":10}
        self.slot=threading.BoundedSemaphore(1)
        self.controller=MedicalMeshController(self.slot,self.registry,self.native)
        self.addCleanup(self.controller.close)

    def native(self,args):
        self.calls.append(args[0])
        if args[0]=="medical-check":return self.source_report
        if args[0]=="medical-build":
            self.output.mkdir()
            (self.output/"manifest.json").write_text(json.dumps({"source_sha256":"a"*64}))
            return {"medical":self.source_report,"mesh":self.quality}
        if args[0]=="check":return self.quality
        raise AssertionError(args)

    def op(self,action):
        self.controller.start({"job_id":"case","action":action,"manifest_sha256":self.manifest})
        self.controller.thread.join(5)
        self.assertFalse(self.controller.thread.is_alive())
        return self.controller.snapshot()["jobs"][0]["last"]

    def test_build_and_recheck_original(self):
        self.assertTrue(self.op("check-source")["ok"])
        result=self.op("build")
        self.assertTrue(result["ok"])
        self.assertEqual(result["receipt"]["source_manifest_sha256"],self.manifest)
        self.assertTrue(self.op("recheck")["ok"])
        self.assertFalse(self.op("build")["ok"])
        self.assertEqual(self.calls.count("medical-build"),1)

    def test_input_identity_and_output_changed(self):
        self.assertTrue(self.op("build")["ok"])
        (self.output/"manifest.json").write_text(json.dumps({"source_sha256":"b"*64}))
        self.assertFalse(self.op("recheck")["ok"])
        (self.source/"manifest.json").write_text("changed")
        self.assertFalse(self.op("check-source")["ok"])

    def test_reject_browser_path_and_shared_slot(self):
        with self.assertRaises(ValueError):
            self.controller.start({"job_id":"case","action":"build","manifest_sha256":self.manifest,"output":"/tmp/x"})
        self.slot.acquire()
        try:
            with self.assertRaises(ValueError):
                self.controller.start({"job_id":"case","action":"build","manifest_sha256":self.manifest})
        finally:self.slot.release()
        self.assertEqual(self.calls,[])


if __name__=="__main__":unittest.main()
