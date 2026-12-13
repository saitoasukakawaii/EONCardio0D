"""Add the simplified filling-volume constraint. Hold dynamic cases apart."""
from unittest.mock import patch
import numpy as np
import transfer as tr

# Fig.9c (a), Fig.9c plain line (b), plus the rounded value in section 3.1.
CASES = {"a_image": 120.8, "b_image": 130., "b_prose": 120.}
BASE = tr.model


def model(paper, case, ep, x, n, variant="base"):
    cfg, m = BASE(paper, case, ep, x[:2], n)
    m["SA"]["R"] = float(x[2])
    if variant != "base":
        # Scarsoglio 2014 pulmonary Kv, Fig. 10 stenotic limit instead of text.
        m["PValve"]["Kv"] = 7.
        if variant == "figure" and case == "MS":
            m["MV"]["max_deg"] = 45.
    cfg["title"] += f" + Vmax ({variant})"
    return cfg, m


def main():
    out = tr.OUT
    out.mkdir(parents=True, exist_ok=True)
    results, tests, history = [], [], []
    for label, vmax in CASES.items():
        paper = label[0]
        target = [*tr.PEAKS[paper], vmax]
        x = np.array([20. if paper == "a" else -300., .025, 1.07])
        def test(x):
            with patch.object(tr, "model", model):
                z = tr.run(paper, "simple", .07, x, "working", 10000)
            return np.array([z["LV_peak"], z["RV_peak"], z["Vmax"]])
        for i in range(5):
            val = test(x)
            history.append([label, i, *x, *val])
            if i == 4 or max(abs(target-val)) < .005:
                break
            jac = np.column_stack([(test(x+h)-val)/max(h)
                                    for h in np.diag([3., .002, .005])])
            x = np.clip(x+np.linalg.solve(jac, target-val),
                        [-160 if paper=="a" else -700, .001, .6], [600, .35, 2.])
        print(history[-1], flush=True)
        for n in (10000, 20000):
            name = f"{label}_{n}"
            with patch.object(tr, "model", model):
                z = tr.run(paper, "simple", .07, x, name+"_simple", n)
            results.append([name, "simple", *x, z["LV_peak"], z["RV_peak"], z["Vmax"],
                            z["AV_net"], z["drift"], z["periodic"]])
            if paper == "a":
                with patch.object(tr, "model", model):
                    full = tr.run(paper, "full", .07, x, name+"_full", n)
                results.append([name, "full", *x, full["LV_peak"], full["RV_peak"],
                                full["Vmax"], full["AV_net"], full["drift"], full["periodic"]])
                for case, y in (("simple", z), ("full", full)):
                    for k, t in tr.LIMITS["ks_"+case].items():
                        if case == "simple" and k == "P_LV_max":
                            continue
                        tol = .05*abs(t)
                        tests.append([name, case, k, t, y[k], tol, int(abs(y[k]-t)<=tol)])
                    for k, v in y.items():
                        if k.endswith("_nrmse_pct"):
                            tests.append([name, case, k, 0, v, 10, int(v<=10)])
                continue
            for key in ("MV_E", "TV_E", "AV_peak"):
                t = tr.BASIC_B[key]
                tests.append([name, "simple", key, t, z[key], .1*t, int(abs(z[key]-t)<=.1*t)])
            for variant in ("base", "kv7", "figure"):
                tag = name+"_"+variant
                for case, ref in tr.ks.TARGETS.items():
                    if variant=="figure" and case!="MS":
                        continue
                    def configure(c, variation):
                        return model("b", c, .07, x, n, variant)
                    with patch.object(tr.ks, "configure", configure):
                        y = tr.ks.measure(tr.EXE, out, tag, case)
                    if case == "healthy":
                        onset = y["AV_onset"]
                    if case == "AR":
                        y["AV_advance"] = onset - y["AV_onset"]
                    results.append([tag, case, *x, y["LV_peak"], y["RV_peak"], "",
                                    y["AV_net"], y["drift_ml"], y["converged"]])
                    for k, t in ref.items():
                        tol = .01 if k == "AV_advance" else t*(.05 if k in
                            ("LV_peak", "RV_peak", "AO_ED", "LV_ED") else .10)
                        tests.append([tag, case, k, t, y[k], tol, int(abs(y[k]-t)<=tol)])
    tr.save("storage_history.csv", "tag i dV Rpcp R_SA LV RV Vmax", history)
    tr.save("storage_summary.csv", "tag case dV Rpcp R_SA LV RV Vmax AV_net drift periodic", results)
    tr.save("storage_tests.csv", "tag case metric target computed tolerance within", tests)
    for suffix in (".csv", ".yaml", ".json"):
        (out / ("working"+suffix)).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
