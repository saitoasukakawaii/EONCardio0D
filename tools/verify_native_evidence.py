"""Verify original EON mixed-run files against a downloaded computation report.

This verifies byte identity and completion metadata, not scientific accuracy,
runtime authenticity, or a signature. Only the exact enumerated files are read.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

MAX_BYTES=64*1024*1024
BASE={"graph.json","manifest.json","complete.json"}
TRANSIENT=BASE|{"interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"}
PERIODIC=BASE|{"periodic.json","periodic_last.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv"}


def require(ok,message):
    if not ok:
        raise ValueError(message)


def load_json(path, limit=16*1024*1024):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=limit,
            "Missing, linked or oversized JSON: "+str(path))
    def no_duplicates(pairs):
        out={}
        for k,v in pairs:
            require(k not in out,"Duplicate JSON key: "+k)
            out[k]=v
        return out
    def invalid_constant(value):
        raise ValueError("Nonfinite JSON constant: "+value)
    return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=no_duplicates,
                      parse_constant=invalid_constant)


def digest_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def verify(report, directory):
    require(report.get("format")=="eon-native-computation-report" and report.get("schema_version")==1,
            "Unsupported native computation report")
    mode=report.get("mode")
    require(mode in ("transient","periodic"),"Invalid run mode")
    provenance=report.get("provenance")
    require(isinstance(provenance,dict),"Missing provenance")
    inventory=report.get("native_file_inventory")
    files=report.get("retained_native_files")
    require(isinstance(inventory,dict) and isinstance(files,list) and
            len(files)==len(set(files)) and set(files)==set(inventory),"Inconsistent file inventory")
    names=set(files)
    require(names==TRANSIENT if mode=="transient" else names in (PERIODIC,PERIODIC|{"periodic_previous.csv"}),
            "Unexpected or missing file names")
    require(all(isinstance(v,dict) and set(v)=={"bytes","sha256"} and type(v["bytes"]) is int and
                v["bytes"]>=0 and isinstance(v["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",v["sha256"])
                for v in inventory.values()),"Invalid file inventory")
    require(sum(v["bytes"] for v in inventory.values())<=MAX_BYTES,"Inventory exceeds native output budget")
    for name in sorted(names):
        path=directory/name
        entry=inventory[name]
        require(path.is_file() and not path.is_symlink(),"Missing or linked file: "+name)
        require(path.stat().st_size==entry["bytes"],"Size mismatch: "+name)
        require(digest_file(path)==entry["sha256"],"SHA-256 mismatch: "+name)
    for name,key in (("graph.json","source_graph_sha256"),("manifest.json","manifest_sha256"),
                     ("complete.json","completion_sha256")):
        require(inventory[name]["sha256"]==provenance.get(key),"Provenance mismatch: "+name)
    manifest=load_json(directory/"manifest.json")
    completion=load_json(directory/"complete.json")
    graph=load_json(directory/"graph.json")
    require(isinstance(graph,dict) and isinstance(manifest,dict) and isinstance(completion,dict),
            "Invalid native JSON")
    require(manifest==report.get("manifest") and manifest.get("version")==1,"Manifest report mismatch")
    require(completion==report.get("native_completion") and completion.get("status")=="completed",
            "Completion report mismatch")
    if mode=="periodic":
        meta=load_json(directory/"periodic.json")
        require(inventory["periodic.json"]["sha256"]==provenance.get("periodic_metadata_sha256"),"Periodic provenance mismatch")
        require(isinstance(meta,dict) and meta==report.get("periodic_metadata") and
                type(meta.get("converged")) is bool and
                completion.get("mode")=="periodic" and
                completion.get("converged") is meta["converged"] and report.get("converged") is meta["converged"],
                "Periodic completion mismatch")
    else:
        require(completion.get("mode")!="periodic" and report.get("converged") is None and report.get("periodic_metadata") is None,
                "Transient completion mismatch")
    return {"format":"eon-native-file-verification","schema_version":1,"job_id":report.get("job_id"),
            "mode":mode,"matched_files":len(names),"matched_bytes":sum(v["bytes"] for v in inventory.values()),
            "status":"byte_identity_and_report_metadata_matched",
            "scope":"not a signature, numerical revalidation, or clinical qualification"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--directory",type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(verify(load_json(args.report),args.directory),ensure_ascii=False,indent=2))
