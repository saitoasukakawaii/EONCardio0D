"""Independent exact direct-versus-restored tail and volume ledger audit."""
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

path=Path(sys.argv[1])
with path.open(newline="") as f:direct=list(csv.DictReader(f))
with Path(str(path)+".restart.csv").open(newline="") as f:resumed=list(csv.DictReader(f))
assert len(resumed)>=100 and len(direct)>len(resumed)
assert direct[-len(resumed):]==resumed, "Independent exact restart tail mismatch"
assert float(resumed[0]["t0"])==.08*(91/200)
assert float(resumed[-1]["t1"])==.08
local=global_drift=interface=exchange=0.
for r in resumed:
    x={k:float(v) for k,v in r.items()}
    assert all(math.isfinite(v) for v in x.values())
    local=max(local,abs(x["v0_after"]-x["v0_before"]-x["q0_p_m3"]-x["q0_d_m3"]),
              abs(x["v1_after"]-x["v1_before"]-x["q1_in_m3"]-x["q1_out_m3"]))
    global_drift=max(global_drift,abs(x["v0_after"]+x["v1_after"]))
    interface=max(interface,abs(x["q0_p_m3"]+x["q1_out_m3"]),abs(x["q0_d_m3"]+x["q1_in_m3"]))
    exchange+=abs(x["q0_p_m3"])+abs(x["q0_d_m3"])
assert local<1e-11 and global_drift<1e-10 and interface<1e-12 and exchange>1e-10
checkpoint=Path(str(path)+".checkpoint").read_bytes()
assert checkpoint.startswith(b"EONCOUPLE 1 ") and b"EONHYBRIDPORT" in checkpoint and b"CARDIO1D" in checkpoint
report={"scope":"same-build nonlinear native 0D/1D persisted continuation, short single artery",
        "checkpoint_time_s":float(resumed[0]["t0"]),"final_time_s":float(resumed[-1]["t1"]),
        "matched_steps":len(resumed),"exact_raw_tail":True,"checkpoint_bytes":len(checkpoint),
        "checkpoint_sha256":hashlib.sha256(checkpoint).hexdigest(),
        "max_domain_balance_m3":local,"max_global_balance_m3":global_drift,
        "max_interface_balance_m3":interface,"absolute_port_exchange_m3":exchange}
Path(str(path)+".restart.json").write_text(json.dumps(report,indent=2)+"\n")
print("EON_NATIVE_RESTART_REPORT "+json.dumps(report))
