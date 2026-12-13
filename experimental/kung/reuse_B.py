"""B receipt: fail closed if any validated numerical dependency changed."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
r=json.loads((HERE/"receipt_B.json").read_text())
for path,expected in r["dependencies"].items():
    data=Path(path).read_bytes()
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if actual!=expected:raise SystemExit("B evidence stale: "+path)
assert len(r["reports"])==6 and all(x["numerical_pass"] for x in r["reports"])
print("Reuse B: six actual runs and 35 prior scored paper scalars; no rerun.")
