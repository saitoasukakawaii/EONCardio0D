"""Read-only evidence audit: reconstruct signs and balances from actual raw volumes."""
import csv
import json
import math
import pathlib
import sys
path = pathlib.Path(sys.argv[1])
rows = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(path.open(newline=""))]
assert len(rows) >= 200
last = 0.
local = global_error = interface = exchange = 0.
for i, row in enumerate(rows):
    assert all(math.isfinite(x) for x in row.values())
    assert abs(row["t0"]-last) < 1e-14 and row["t1"] > row["t0"]
    last = row["t1"]
    if i:
        for j in (0, 1):
            assert abs(row[f"v{j}_before"]-rows[i-1][f"v{j}_after"]) < 1e-14
    for j, keys in [(0, ("q0_p_m3", "q0_d_m3")), (1, ("q1_in_m3", "q1_out_m3"))]:
        local = max(local, abs(row[f"v{j}_after"]-row[f"v{j}_before"]-sum(row[k] for k in keys)))
    global_error = max(global_error, abs(row["v0_after"]+row["v1_after"]))
    interface = max(interface, abs(row["q0_p_m3"]+row["q1_out_m3"]),
                    abs(row["q0_d_m3"]+row["q1_in_m3"]))
    exchange += abs(row["q0_p_m3"])+abs(row["q0_d_m3"])
assert abs(last-.08)<1e-14 and rows[-1]["control_ticks"] == 8
assert local<1e-11 and global_error<1e-10 and interface<1e-12
assert exchange>1e-10 and abs(rows[-1]["r_scale"]-1)>1e-5
report = dict(scope="new synthetic nonlinear native 1D / implicit 0D held-pressure coupling",
              accepted_windows=len(rows), max_domain_balance_m3=local, max_global_balance_m3=global_error,
              max_interface_balance_m3=interface, absolute_port_exchange_m3=exchange,
              final_resistance_scale=rows[-1]["r_scale"])
path.with_suffix(".json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
print(json.dumps(report, indent=2))
