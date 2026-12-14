"""Source-derived RLC coefficients, independent matrix-exponential reference."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.linalg import expm
from scipy.integrate import solve_ivp

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    candidates = [args.build / "frost_rlc", args.build / "frost_rlc.exe",
                  args.build / "Release" / "frost_rlc.exe"]
    exe = next((p.resolve() for p in candidates if p.is_file()), None)
    if exe is None:
        raise FileNotFoundError("native executable not found")
    source = json.loads(Path(__file__).with_name("source.json").read_text(encoding="utf-8"))
    proto = source["protocol"]
    p1, p2 = proto["p1"], proto["p2"]
    t = np.linspace(0, proto["duration"], 101)
    receipts = []
    for case in source["cases"]:
        r, c1, c2, l = (case[k] for k in ("r", "c1", "c2", "l"))
        a = np.array([[0., -1/c1-1/c2], [1/l, -r/l]])
        z = np.array([p1-p2, proto["q0"]])
        exact = np.array([expm(a*ti) @ z for ti in t])
        ivp = solve_ivp(lambda _, y: a @ y, (0., t[-1]), z, method="DOP853",
                        t_eval=t, rtol=1e-12, atol=1e-12)
        if not ivp.success or ivp.y.shape != (2, 101):
            raise RuntimeError("independent DOP853 failed")
        ref_gap = np.max(np.abs(ivp.y.T-exact), axis=0)
        total = c1*p1+c2*p2
        ref_p1 = (total+c2*exact[:,0])/(c1+c2)
        ref_p2 = (total-c1*exact[:,0])/(c1+c2)
        ref = np.column_stack((ref_p1, ref_p2, exact[:,1],
                               c1*ref_p1, c2*ref_p2, c2*(ref_p2-p2)))
        for h in proto["steps"]:
            tag = f"{case['id']}-{h:.0e}"
            raw = args.out / f"{tag}.csv"
            record = {"case": case["id"], "dt": h, "status": "FAIL",
                      "independent_reference_max_error": ref_gap.tolist()}
            try:
                run = subprocess.run([str(exe), *map(str,(r,c1,c2,l,h,p1,p2))],
                                     capture_output=True, text=True, check=False, timeout=90)
                raw.write_text(run.stdout, encoding="utf-8")
                (args.out / f"{tag}.stderr.txt").write_text(run.stderr, encoding="utf-8")
                if run.returncode:
                    raise RuntimeError(f"native exit {run.returncode}")
                with raw.open(newline="", encoding="utf-8") as stream:
                    reader = csv.DictReader(stream)
                    columns = ("t","p1","p2","q","v1","v2","transport")
                    if reader.fieldnames != list(columns):
                        raise ValueError("unexpected CSV schema")
                    y = np.array([[float(row[k]) for k in columns] for row in reader])
                if y.shape != (101,7) or not np.isfinite(y).all():
                    raise ValueError("invalid native sample data")
                if not np.allclose(y[:,0],t,rtol=0,atol=1e-13):
                    raise ValueError("native sample time mismatch")
                errors = np.max(np.abs(y[:,1:]-ref),axis=0)
                energy = .5*(c1*y[:,1]**2+c2*y[:,2]**2+l*y[:,3]**2)
                metrics = {"pressure":float(max(errors[:2])), "flow":float(errors[2]),
                           "volume":float(max(errors[3:5])), "transport":float(errors[5]),
                           "inventory":float(np.max(np.abs(y[:,4]+y[:,5]-total))),
                           "transport_balance":float(np.max(np.abs(y[:,6]-(y[:,5]-c2*p2)))),
                           "energy_increase":float(max(0., np.max(np.diff(energy))))}
                record["metrics"] = metrics
                limits = {"pressure":proto["pressure_atol"],"flow":proto["flow_atol"],
                          "volume":proto["volume_atol"],"inventory":proto["inventory_atol"],
                          "transport":proto["transport_atol"],"transport_balance":proto["transport_atol"],
                          "energy_increase":proto["energy_increase_atol"]}
                passed = (ref_gap[0]<=1e-8 and ref_gap[1]<=1e-7
                          and all(metrics[k]<=limits[k] for k in limits))
                record["status"] = "PASS" if passed else "FAIL"
                record["limits"] = limits
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                record["error"] = str(exc)
            receipts.append(record)
            print(json.dumps(record, allow_nan=False))
    (args.out / "receipt.json").write_text(json.dumps({"scope":source["scope"],"records":receipts},
                                                     indent=2, allow_nan=False)+"\n",encoding="utf-8")
    return 0 if len(receipts)==8 and all(x["status"]=="PASS" for x in receipts) else 2

if __name__ == "__main__":
    sys.exit(main())
