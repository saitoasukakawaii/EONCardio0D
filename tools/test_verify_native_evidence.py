import copy
import json
from pathlib import Path
import tempfile
import unittest
from verify_native_evidence import TRANSIENT,PERIODIC,verify,digest_file


class EvidenceTest(unittest.TestCase):
    def fixture(self,root,periodic=False):
        graph={"version":2};manifest={"version":1,"domains":[],"junctions":[]}
        completion={"status":"completed","mode":"periodic","converged":False} if periodic else {"status":"completed","accepted_steps":1}
        metadata={"converged":False} if periodic else None
        names=PERIODIC if periodic else TRANSIENT
        contents={"graph.json":graph,"manifest.json":manifest,"complete.json":completion,"periodic.json":metadata}
        for name in names:
            (root/name).write_text(json.dumps(contents[name]) if name in contents else "fixture\n",encoding="utf-8")
        inventory={name:{"bytes":(root/name).stat().st_size,"sha256":digest_file(root/name)} for name in names}
        provenance={"source_graph_sha256":inventory["graph.json"]["sha256"],"manifest_sha256":inventory["manifest.json"]["sha256"],
                    "completion_sha256":inventory["complete.json"]["sha256"]}
        if periodic:provenance["periodic_metadata_sha256"]=inventory["periodic.json"]["sha256"]
        return {"format":"eon-native-computation-report","schema_version":1,"job_id":"fixture","mode":"periodic" if periodic else "transient",
                "converged":False if periodic else None,"manifest":manifest,"native_completion":completion,"periodic_metadata":metadata,
                "provenance":provenance,"retained_native_files":sorted(names),"native_file_inventory":inventory}

    def test_exact_bytes_and_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);report=self.fixture(root)
            self.assertEqual(verify(report,root)["matched_files"],len(TRANSIENT))
            (root/"fields.csv").write_text("changed\n",encoding="utf-8")
            with self.assertRaises(ValueError):verify(report,root)

    def test_periodic_metadata_and_path_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);report=self.fixture(root,True)
            self.assertEqual(verify(report,root)["mode"],"periodic")
            invalid=copy.deepcopy(report);invalid["converged"]=True
            with self.assertRaises(ValueError):verify(invalid,root)
            invalid=copy.deepcopy(report);invalid["retained_native_files"].append("../evil")
            invalid["native_file_inventory"]["../evil"]={"bytes":0,"sha256":"0"*64}
            with self.assertRaises(ValueError):verify(invalid,root)

if __name__=="__main__":unittest.main()
