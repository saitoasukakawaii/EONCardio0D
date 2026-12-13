"""Independent pressure-coordinate affine map, not a call to the native residual kernel."""
import argparse
import csv
import json
import pathlib
import subprocess
import numpy as np
from scipy.linalg import expm

CA, CV, CD, CS = 1.25, 62.5, 10.0, 5.0
RA, RC, RP = .03, 1.02, .174
VT, VA0, VV0, VD0, VS0 = 5000.0, 1000.0, 2500.0, 0.0, -500.0

# Derived directly by eliminating Vh in Eqs. (7)-(8), using seconds/mL.
AD = np.array([[-1/(CA*RC), 1/(CA*RC)],
               [(1/RC-CA/(CD*RP))/CV, -(1/RC+1/RP+CV/(CD*RP))/CV]])
AS = np.array([[-(1/RC+1/RA+CA/(CS*RA))/CA, (1/RC-CV/(CS*RA))/CA],
               [1/(CV*RC), -1/(CV*RC)]])
D1 = (VT-VA0-VV0-VD0)/(CV*CD*RP)
D2 = (VT-VA0-VV0-VS0)/(CA*CS*RA)

def propagator(a, b, dt):
    m = np.zeros((3, 3))
    m[:2, :2] = a
    m[:2, 2] = b
    return expm(m*dt)

def orbit(bd, bs):
    ed = propagator(AD, bd, .7)
    es = propagator(AS, bs, .3)
    m = es @ ed
    radius = max(abs(np.linalg.eigvals(m[:2, :2])))
    assert radius < 1
    p = np.linalg.solve(np.eye(2)-m[:2, :2], m[:2, 2])
    return np.r_[p, 1.], float(radius)

def physical(p, phase):
    pa, pv = p[:2]
    va, vv = VA0+CA*pa, VV0+CV*pv
    vh = VT-va-vv
    ph = (vh-VS0)/CS if phase else (vh-VD0)/CD
    qa = (ph-pa)/RA if phase else 0.
    qp = 0. if phase else (pv-ph)/RP
    qc = (pa-pv)/RC
    return np.array([va, vv, vh, pa, pv, ph, qa, qc, qp, 0.])

def reference(n, p):
    rows = []
    for phase, a, b, count in [(0, AD, [0, D1], 7*n//10),
                                (1, AS, [D2, 0], 3*n//10)]:
        step = propagator(a, b, 1/n)
        for i in range(count+1):
            rows.append([phase, i, (.7 if phase else 0.)+i/n, *physical(p, phase)])
            if i < count:
                p = step @ p
    return np.array(rows)

def run(exe, n, out, p):
    proc = subprocess.run([str(exe), str(n)], text=True, capture_output=True, check=True)
    (out/f"native_{n}.csv").write_text(proc.stdout, encoding="utf-8")
    (out/f"native_{n}.log").write_text(proc.stderr, encoding="utf-8")
    rows = list(csv.DictReader(proc.stdout.splitlines()))
    names = ["phase", "step", "t", "Va", "Vv", "Vh", "Pa", "Pv", "Ph", "Qa", "Qc", "Qp", "external_ml"]
    got = np.array([[float(row[k]) for k in names] for row in rows])
    ref = reference(n, p.copy())
    np.savetxt(out/f"analytic_{n}.csv", ref, delimiter=",", header=",".join(names), comments="")
    assert got.shape == (n+2, 13) and np.all(np.isfinite(got))
    np.testing.assert_allclose(got[:, :3], ref[:, :3], rtol=0, atol=1e-12)
    ve = float(np.max(np.abs(got[:, 3:6]-ref[:, 3:6])))
    pe = float(np.max(np.abs(got[:, 6:9]-ref[:, 6:9])))
    qe = float(np.max(np.abs(got[:, 9:12]-ref[:, 9:12])))
    mass = float(np.max(np.abs(got[:, 3:6].sum(axis=1)-VT)))
    j = 7*n//10
    np.testing.assert_allclose(got[j, 3:6], got[j+1, 3:6], rtol=0, atol=1e-9)
    assert np.max(np.abs(got[0, 3:6]-got[-1, 3:6])) < 1e-7
    assert np.all(got[:, 3:6] >= 0) and np.all(got[:, 9:12] >= -1e-8)
    assert np.all(got[:j+1, 9] == 0) and np.all(got[j+1:, 11] == 0)
    assert mass < 1e-4 and np.max(np.abs(got[:, 12])) < 1e-9
    return dict(n=n, volume_error_ml=ve, pressure_error_mmhg=pe,
                flow_error_ml_s=qe, mass_error_ml=mass, stroke_volume_ml=float(got[j, 5]-got[0, 5]))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, required=True)
    ap.add_argument("--out", type=pathlib.Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    p, radius = orbit([0, D1], [D2, 0])
    literal, _ = orbit([0, D2], [D1, 0])
    # The printed b_d,b_s vectors appear to exchange the constants.
    # Diagnose both forms rather than silently modifying the paper.
    assert np.min(physical(literal, 0)[:3]) < 0
    exact = reference(1000, p.copy())
    sv = float(exact[700, 5]-exact[0, 5])
    assert np.min(exact[:, 3:6]) > 0 and np.min(exact[:, 9:12]) >= 0
    # These are new numerical verification tolerances, not historical
    # literature acceptance criteria or digitized figure agreement.
    results = [run(args.exe.resolve(), n, args.out, p) for n in (1000, 2000, 4000)]
    for key in ("volume_error_ml", "pressure_error_mmhg"):
        ratios = [results[i][key]/results[i+1][key] for i in range(2)]
        assert all(3.2 < q < 4.8 for q in ratios), (key, ratios)
    assert results[-1]["volume_error_ml"] < .01
    assert results[-1]["pressure_error_mmhg"] < .01
    assert results[-1]["flow_error_ml_s"] < .25
    report = {"source": "10.1186/s40929-019-0019-9", "scope": "Eq. (7)-(8) numerical reproduction, not digitized paper acceptance",
              "exact_periodic_start_ml": physical(p, 0)[:3].tolist(),
              "exact_stroke_volume_ml": sv, "exact_mean_output_l_min": sv*.06,
              "spectral_radius": radius, "literal_matrix_start_ml": physical(literal, 0)[:3].tolist(),
              "resolutions": results}
    (args.out/"report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
