"""Replay Fig. S2A (Ozturk et al., 2022, CC BY) on an analytic synthetic load."""
import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path
import subprocess
import tempfile

from common import ROOT, calibrated, check, integral, read, write

C1, C2, R = 1.8, 2.5, .4
ALPHA = 1/C1+1/C2
TAU = R/ALPHA
GRIDS = (8, 64, 100, 256, 1024, 4096)


def signal(key, seam):
    t, y = calibrated(ROOT/"source", "S2A", key)
    check(t[0] == 0 and t[-1] == 1 and len(t) == 100 and min(y) >= 0, "S2A grid")
    if seam == "joined":
        # Match the observed integral on the nearly uniform graphics grid.
        a, b = t[1], 1-t[-2]
        join = (a*y[0]+b*y[-1])/(a+b)
        y = (join, *y[1:-1], join)
    elif seam == "retimed":
        t, y = tuple(i/100 for i in range(101)), (*y, y[0])
    else:
        raise ValueError("unknown seam rule")
    return t, tuple(v/.06 for v in y)


class Reference:
    """x=volume of the receiving node above V0. Solve x' + x/tau = q."""

    def __init__(self, t, q):
        self.t, self.q = t, q
        self.cumulative = [0.]
        x = 0.
        for i in range(len(t)-1):
            h = t[i+1]-t[i]
            x = self.advance(x, i, h)
            self.cumulative.append(self.cumulative[-1]+.5*h*(q[i]+q[i+1]))
        self.x = [x/(-math.expm1(-1/TAU))]
        for i in range(len(t)-1):
            self.x.append(self.advance(self.x[-1], i, t[i+1]-t[i]))
        check(abs(self.x[0]-self.x[-1]) < 1.e-11, "analytic periodicity")

    def slope(self, i):
        return (self.q[i+1]-self.q[i])/(self.t[i+1]-self.t[i])

    def advance(self, x, i, h):
        loss = -math.expm1(-h/TAU)
        return x+(TAU*self.q[i]-x)*loss+TAU*self.slope(i)*(h-TAU*loss)

    def at(self, phase):
        i = min(bisect_right(self.t, phase)-1, len(self.q)-2)
        h = phase-self.t[i]
        flow = self.q[i]+h*self.slope(i)
        area = self.cumulative[i]+.5*h*(flow+self.q[i])
        return flow, area, ALPHA*self.advance(self.x[i], i, h)


def model(ref, method, n):
    x = ref.x[0]
    a = dict(type="C", name="one", C=C1, V0=500, Vinit=500-x, Pext=50)
    b = dict(type="C", name="two", C=C2, V0=500, Vinit=500+x, Pext=50)
    source = {"type": "FlowSource", "name": "drive", "from": "one", "to": "two"}
    back = {"type": "R", "name": "back", "from": "two", "to": "one", "R": R}
    return dict(title="Synthetic two-store load", hr=60, integrator=method,
                steps_per_cycle=n, tol=1e-10, max_cycles=30, modules=[a, b, source, back])

def trial(exe, folder, ref, key, seam, method, n):
    # The public file API, including an independently supplied waveform.
    case = folder/"load.json"
    case.write_text(json.dumps(model(ref, method, n)), encoding="utf-8")
    sidecar = folder/"source.json"
    sidecar.write_text(json.dumps([dict(kind="transfer", name="drive",
                                        samples=list(zip(ref.t, ref.q)))]), encoding="utf-8")
    proc = subprocess.run([exe, case, "--boundaries", sidecar, "--diagnostics",
                           "--out", folder/"out"], capture_output=True, timeout=30)
    label = key, seam, method, n
    check(proc.returncode == 0, (label, proc.stderr.decode("utf-8", "replace")))
    data = json.loads(proc.stdout)
    check(data["converged"] and "boundary_net_ml" not in data, (label, "closed system"))
    drive, back = data["diagnostics"]["branch_transport"]
    check((drive["branch"], back["branch"]) == ("drive", "back") and
          "prescribed" not in back, (label, "source identity"))
    amount = integral(ref.t, ref.q)
    fields = dict(forward_ml=amount, net_ml=amount, reverse_ml=0.)
    transport = max(abs(d[k]-v) for k, v in fields.items() for d in [drive, drive["prescribed"]])
    rows = read(folder/"out"/"load.csv")
    check(len(rows) == n, (label, "output step count"))
    p_err, q_err, local, total, last = 0., 0., 0., 0., 0.
    for i, row in enumerate(rows, 1):
        check(all(math.isfinite(float(x)) for x in row.values()), (label, "nonfinite sample"))
        phase = i/n
        flow, area, head = ref.at(phase)
        numerical = float(row["P_two"])-float(row["P_one"])
        actual = float(row["Q_drive"])
        check(abs(float(row["phase_s"])-phase)<1e-14 and
              abs(float(row["Q_back"])*R-numerical)<1e-9, (label, "output constitutive law"))
        p_err = max(p_err, abs(numerical-head))
        q_err = max(q_err, abs(flow-actual))
        local = max(local, abs(float(row["Mean_Q_drive"])/n-(area-last)))
        last = area
        total += actual/n
    drift = data["volume_max_drift_ml"]
    closure = abs(back["net_ml"]-drive["net_ml"])
    record = dict(case=key, seam=seam, method=method, steps=n, cycles=data["cycles"],
                  reference_ml=amount, drive_ml=drive["net_ml"], return_ml=back["net_ml"],
                  endpoint_bias_ml=total-amount, transport_error_ml=transport,
                  step_error_ml=local, endpoint_error_ml_s=q_err, closure_ml=closure,
                  head_max_error_mmhg=p_err, max_drift_ml=drift)
    check(max(transport, local) < 5.e-9 and q_err < 1.e-8 and drift < 1.e-7 and closure < 3.e-7, record)
    if n == 4096:
        check(p_err < (1.e-7 if method == "rk4" else .04), record)
    if n == 8 and method == "rk4":
        check(p_err < 2.e-5, record)
    return record

def run(exe, grids=GRIDS):
    evidence = read(ROOT/"measured"/"waves.csv")
    check([row["case"] for row in evidence] == list("ABDH"), "S2A set")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for entry in evidence:
            key = entry["case"]
            for seam in ("joined", "retimed"):
                ref = Reference(*signal(key, seam))
                check(abs(ref.cumulative[-1]-float(entry[seam+"_ml"])) < 1e-9,
                      (key, seam, "trace cross-check"))
                for method in ("rk4", "backward_euler"):
                    for n in grids:
                        rows.append(trial(exe, Path(tmp), ref, key, seam, method, n))
    return rows


def compare_archive(rows):
    def key(row):
        return row["case"], row["seam"], row["method"], int(row["steps"])

    saved = read(ROOT/"transfer"/"sweep.csv")
    index = {key(row): row for row in saved}
    check(len(saved) == len(index) == 96, "transfer archive grid")
    for row in rows:
        previous = index[key(row)]
        check(row.keys() == previous.keys(), "transfer archive fields")
        for name, value in row.items():
            if isinstance(value, float):
                check(math.isclose(value, float(previous[name]), abs_tol=2.e-8, rel_tol=1.e-10),
                      (key(row), name, value, previous[name]))


def seam_sensitivity():
    for key in "ABDH":
        a, b = [Reference(*signal(key, seam)) for seam in ("joined", "retimed")]
        change = b.cumulative[-1]-a.cumulative[-1]
        gaps = [b.at(i/4096)[2]-a.at(i/4096)[2] for i in range(4096)]
        check(abs(math.fsum(gaps)/len(gaps)-R*change) < 1.e-8, (key, "period mean"))
        print(f"{key} retimed - joined: {change:+.6f} mL, "
              f"max |head change| {max(map(abs, gaps)):.6f} mmHg")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the full sweep as CSV")
    parser.add_argument("--quick", action="store_true", help="check the coarsest and finest grids")
    args = parser.parse_args()
    if args.quick and args.out:
        parser.error("only the full sweep produces an archive")
    result = run(args.exe.resolve(), (8, 4096) if args.quick else GRIDS)
    if args.out:
        write(args.out, result)
    else:
        compare_archive(result)
    seam_sensitivity()
    print(f"{len(result)} synthetic load comparisons. Peak step error "
          f"{max(r['step_error_ml'] for r in result):.3g} mL.")
