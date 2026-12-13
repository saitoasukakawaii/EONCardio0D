"""Retain the exact successful Linux comparison after a standard-header fix.

No rerun of the already completed physical protocols or source diagnostic.
The strict volume waveform check consumes the archived FAILED status.
"""
import hashlib,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
r=json.loads((HERE/"receipt.json").read_text())
def blob(data):return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
ok=True
for dep in r["dependencies"]:
    p=ROOT/dep["path"]
    if not p.is_file():ok=False;print("Missing:",dep["path"]);continue
    data=p.read_bytes()
    if blob(data)!=dep["blob"] and dep["path"]==r["reviewed_portability_only_edit"]["path"]:
        line=r["reviewed_portability_only_edit"]["line"].encode()
        if data.count(line)==1:data=data.replace(line,b"",1)
    if blob(data)!=dep["blob"]:ok=False;print("Changed:",dep["path"])
if ok:
    report=r["report"]
    assert report["pressure_comparator_pass"]
    assert report["clock"]["max_error"]==0
    assert all(x["within_limits"] for k in ("off","both","tilt-off") for x in report["cases"][k].values())
    assert len(report["cases"]["tilt-both"])==5
    assert not any(x["within_limits"] for x in report["cases"]["tilt-both"].values())
    out=ROOT/"results/cvsim21";out.mkdir(parents=True,exist_ok=True)
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    (out/"reused_receipt.json").write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print("Reused exact Linux source diagnostic and original conservative failures. No calculation repeated.")
with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("reuse="+str(ok).lower()+"\n")
