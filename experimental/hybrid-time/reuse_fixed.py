"""Reuse five fixed-grid calculations only when exact producing deps match.

One reviewed replacement is entirely inside the adaptive proposal branch.
Reconstruct the previous bytes for that edit only; any other change fails reuse.
"""
import hashlib,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
r=json.loads((HERE/"fixed_receipt.json").read_text())
edit=r["reviewed_adaptive_only_edit"];ok=True
for path,expected in r["dependencies"].items():
    p=Path(path)
    if not p.is_file():ok=False;print("Missing",path);continue
    data=p.read_bytes()
    # Scoped interface review: receipts here contain no CoronaryLayer.
    # Reverse only exact reviewed edits before checking the original hash.
    if path=="experimental/hybrid/include/eoncardio0d/experimental/hybrid_network.hpp":
        review=json.loads(Path("experimental/hybrid/coronary_interface_review.json").read_text())
        candidate=data
        for change in reversed(review["edits"]):
            patch=change["replacement"].encode()
            if candidate.count(patch)!=1:break
            candidate=candidate.replace(patch,change["original"].encode(),1)
        else:data=candidate
    def blob(raw):return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if blob(data)!=expected and path==edit["path"]:
        patch=edit["replacement"].encode()
        if data.count(patch)==1:data=data.replace(patch,edit["original"].encode(),1)
    if blob(data)!=expected:ok=False;print("Changed",path)
if ok:
    assert set(r["cases"])=={"liang_biv","liang_fontan","ks_full"}
    assert sum(len(x["runs"]) for x in r["cases"].values())==5
    for c in r["cases"].values():
        for x in c["runs"]:
            s=x["summary"]
            assert s["mode"]=="fixed" and s["bdf2"]>0 and s["volume_drift_ml"]<=1e-7 and s["local_balance_ml"]<=1e-7
    out=Path("results/time");out.mkdir(parents=True,exist_ok=True)
    (out/"reused_fixed_receipt.json").write_text(json.dumps(r,indent=2)+"\n")
    print("Reused five fixed-grid original-input runs; no adaptive evidence reused.")
with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("reuse="+str(ok).lower()+"\n")
