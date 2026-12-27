"""Predict pulmonary pressure with EON, keeping the author's Ppul out of the model."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from scipy.linalg import expm

from circuit import vascular
from observations import archive, compare
from spec import DT, SHA256, PULMONARY_LIMITS as LIMITS, PULMONARY_NUMERICAL as NUMERICAL


def model(q, psa, pith, parameters):
    # One full respiratory cycle, using exactly the reported sample order.
    n = len(q)
    def wave(name, kind, values):
        samples = [[j*DT,float(x)] for j,x in enumerate(values)]
        return dict(name=name, kind=kind, samples=samples+[[n*DT, samples[0][1]]])
    return dict(hr=60/(n*DT), steps_per_cycle=n, max_cycles=4, tol=1e-8, integrator="rk4",
                modules=[dict(type="Junction", name="pul", Qsource=0),
                         {"type":"RCR", "name":"lungs", "from":"pul", "to":"sa",
                          "Rp":parameters["rp"], "Rd":parameters["rd"], "C":parameters["c"],
                          "V0":0, "Vinit":1},
                         dict(type="Pressure", name="sa", P=0)],
                boundaries=[wave("pul","flow",q), wave("sa","pressure",psa),
                            wave("lungs","reference",pith)])


def matrix_solution(q, psa, pith, p):
    # Independent piecewise-linear solution in transmural coordinates.
    # [x, u, du/dt]' = [(-x+u)/tau, du/dt, 0]. Close the periodic map
    # with a direct weighted sum, independently of the CLI initializer.
    tau = p["c"]*p["rd"]
    a, b, c = expm(DT*np.array([[-1/tau,1/tau,0], [0,0,1], [0,0,0]]))[0]
    u = psa-pith+p["rd"]*q
    add = b*u+c*(np.roll(u,-1)-u)/DT
    x = np.empty_like(u)
    x[0] = np.dot(add[::-1],a**np.arange(len(q)))/(1-a**len(q))
    for j in range(1,len(q)):
        x[j] = a*x[j-1]+add[j-1]
    return x+pith+p["rp"]*q, x*p["c"]


def run(exe, cfg, directory):
    path = directory/"model.json"
    path.write_text(json.dumps(cfg, allow_nan=False), encoding="utf8")
    run = subprocess.run([exe, path, "--out", directory/"output", "--diagnostics", "--rcr-periodic-init"],
                         capture_output=True, text=True, timeout=60)
    if run.returncode:
        raise RuntimeError(f"EON exit {run.returncode}: {run.stderr}")
    answer = json.loads(run.stdout)
    raw = np.genfromtxt(directory/"output/model.csv", names=True, delimiter=",")
    n = cfg["steps_per_cycle"]
    if not (answer["converged"] and answer["rcr_periodic_initialization"] and len(raw) == n
            and np.allclose(raw["phase_s"], np.arange(1,n+1)*DT, rtol=0, atol=1e-12)):
        raise ValueError("Unexpected time grid or initialization")
    # EON writes (dt, ..., T), author supplies (0, ..., T-dt).
    return np.roll(raw["P_pul"],1), np.roll(raw["V_lungs"],1), answer


def score(exe, body, met, d):
    p = vascular(body, met)
    q, psa, pith = d["qivc"]+d["qsvc"], d["psa"], d["pith"]
    with TemporaryDirectory(prefix="eon-lung-") as tmp:
        pred, volume, summary = run(exe, model(q,psa,pith,p), Path(tmp))
    ref, vref = matrix_solution(q,psa,pith,p)
    diag = summary["diagnostics"]["rcr_periodicity"]
    numerical = dict(pressure_mmhg=float(max(abs(pred-ref))),
                     volume_ml=float(max(abs(volume-vref))),
                     initial_ml=abs(float(summary["volume_initial_ml"]-vref[0])),
                     inlet_mean_mmhg=abs(float(diag["periodic_inlet_mean_mmhg"]-ref.mean())),
                     drift_ml=summary["volume_max_drift_ml"])
    # Holdout: Ppul is accessed only after completing both solutions.
    errors = compare(pred, d["ppul"])
    e = pred-d["ppul"]
    remaining = e-e[0]*np.exp(-np.arange(len(e))*DT/(p["c"]*p["rd"]))
    return dict(body=body, met=met, samples=len(q), cycles=summary["cycles"], scaling=p,
                peak_sample=int(np.argmax(abs(e))), initial_error_mmhg=float(e[0]),
                after_initial_mode_max_mmhg=float(abs(remaining).max()),
                numerical=numerical, pressure_mmhg=errors, valid=max(numerical.values()) < NUMERICAL,
                passed=errors["rmse"] <= LIMITS["rmse_mmhg"] and errors["max_abs"] <= LIMITS["max_mmhg"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    waves = archive(args.archive)
    args.out.mkdir(parents=True, exist_ok=False)
    rows = [score(args.exe.resolve(),b,m,d) for (b,m),d in waves.items()]
    report = dict(sha256=SHA256, scope="Prescribed caval flow, Psa and Pith. Predict Ppul only.",
                  limits=LIMITS, numerical_limit=NUMERICAL, rows=rows,
                  passed=sum(x["passed"] for x in rows), valid=sum(x["valid"] for x in rows))
    (args.out/"pulmonary.json").write_text(json.dumps(report, allow_nan=False, indent=2)+"\n", encoding="utf8")
    for x in rows:
        e = x["pressure_mmhg"]
        print(x["body"], x["met"], "bias/RMSE/max (mmHg):", *(f"{e[k]:.6f}" for k in ("bias","rmse","max_abs")),
              "numerical:", "%.3g"%max(x["numerical"].values()))
    print("Numerical:", report["valid"], "  Holdout:", report["passed"])
    if min(report["passed"],report["valid"]) != 12:
        raise SystemExit(2)
