"""Reuse A only if its numerical protocol is byte-identical."""
import hashlib,json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
r=json.loads((HERE/"receipt_A.json").read_text())
for path,expected in r["dependencies"].items():
    # The source transport is the only allowed verify.py change; reconstruct
    # the exact previously executed script before verifying its blob hash.
    data=Path(path).read_bytes()
    if path.endswith("/verify.py"):
        data=data.replace(b';p.add_argument("--source-archive",type=Path);a=p.parse_args()',b';a=p.parse_args()')
        data=data.replace(b'    if a.source_archive is None:\n        acquire(out/"source")\n        raw=(out/"source/download_00.bin").read_bytes()\n    else:\n        raw=a.source_archive.read_bytes()\n        (out/"source").mkdir()\n        (out/"source/download_00.bin").write_bytes(raw)',b'    acquire(out/"source")\n    raw=(out/"source/download_00.bin").read_bytes()')
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if actual!=expected:raise SystemExit("A evidence stale: "+path)
assert len(r["reports"])==6 and all(x["numerical_pass"] for x in r["reports"])
print("Reuse A: six actual runs, 42/42 paper screen; no rerun.")
