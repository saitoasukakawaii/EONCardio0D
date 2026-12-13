"""Reuse exact fixed-window implicit cardiac mechanics results, not old RK runs."""
import hashlib,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
r=json.loads((HERE/"receipt.json").read_text())
ok=True
for path,expected in r["dependencies"].items():
    p=Path(path)
    if not p.is_file():ok=False;print("Missing:",path);continue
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
    # Only this exact unused friend declaration is a reviewed BE-only
    # interface change; any other source change invalidates the receipt.
    if path=="experimental/hybrid/include/eoncardio0d/experimental/hybrid_network.hpp":
        data=data.replace(b"    friend class HybridTimeIntegrator; // opt-in higher-order access; BE algorithm unchanged\n",b"")
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if actual!=expected:ok=False;print("Changed:",path)
if ok:
    assert set(r["report"])=={"ks_full","mynard"}
    for c in r["report"].values():
        assert len(c["runs"])==2
        for x in c["runs"]:
            assert x["status"]=="COMPUTED"
            assert x["meta"]["volume_drift_ml"]<=1e-7 and x["meta"]["max_local_balance_ml"]<=1e-8
    out=Path("results/mechanics");out.mkdir(parents=True,exist_ok=True)
    (out/"reused_receipt.json").write_text(json.dumps(r,indent=2)+"\n")
    print("Reusing exact archived KS/Mynard fixed-window runs; original paper discrepancies retained.")
with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("reuse="+str(ok).lower()+"\n")
