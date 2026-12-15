"""06G. Compare one-at-a-time changes with conditional recalibration."""
import json
import numpy as np
from scipy.optimize import minimize

from filling_check import integrate
from dynamics import DEFAULT_FILLING, GOAL, KEYS, TARGET, orbit, replay, verify_source

BASE = np.array([0., 0., 1., 1.])
BOX = [(-.1, .1), (-.1, .1), (.9, 1.1), (.9, 1.1)]
NAMES = ("Rpv", "Cd", "diastolic_fraction")


def unpack(z, active, conditional):
    x = z[:4] if conditional else BASE
    filling = np.array(DEFAULT_FILLING)
    for i, change in zip(active, z[4:] if conditional else z):
        filling[i] *= 1+change
    return x, filling


def fit(active, conditional, liters):
    bounds = (BOX if conditional else []) + [(-.2, .2)]*len(active)

    def errors(z):
        x, filling = unpack(z, active, conditional)
        return orbit(x, liters, filling)[0]/GOAL-1

    def margins(y):
        e = errors(y[:-1])
        return np.r_[y[-1]-e, y[-1]+e]

    runs = []
    for step in (0., .1):
        z = np.r_[BASE if conditional else [], [step if i == 0 else -step for i in active]]
        t = max(abs(errors(z)))
        res = minimize(lambda y: y[-1], np.r_[z, t], method="SLSQP",
                       bounds=bounds+[(0., None)],
                       constraints={"type": "ineq", "fun": margins},
                       options={"maxiter": 160, "ftol": 1e-10})
        if not res.success or min(margins(res.x)) < -1e-7:
            raise ArithmeticError((active, conditional, liters, res.message))
        runs.append((float(max(abs(errors(res.x[:-1])))), res.x[:-1]))
    best = min(runs, key=lambda row: row[0])
    x, filling = unpack(best[1], active, conditional)
    result = replay(x, liters, filling)
    return dict(active=[NAMES[i] for i in active], recalibrated=conditional,
                inventory_ml=int(round(liters*1000)), x=x.tolist(), filling=filling.tolist(),
                start_scores=[r[0] for r in runs], replay=result)


def run():
    sha, doi = verify_source()
    rows = []
    for liters in (5., 5.05):
        for conditional in (False, True):
            for active in ((0,), (1,), (2,), (0, 1, 2)):
                row = fit(active, conditional, liters)
                tr = integrate(row["x"], row["filling"], row["inventory_ml"])
                ref = np.array([row["replay"]["values"][k] for k in KEYS])
                delta = float(max(abs(tr-ref)/GOAL))
                score = float(max(abs(tr/GOAL-1)))
                if not delta < 1e-6 or (score <= .05) != row["replay"]["within_5pct"]:
                    raise ArithmeticError(("trapezoidal disagreement", delta, score))
                row["trapezoidal"] = dict(values=dict(zip(KEYS, tr.tolist())),
                                          max_relative=score, normalized_difference=delta)
                rows.append(row)
    # Regression guard for a modified-model witness, independent of the optimum.
    if not any(row["inventory_ml"] == 5000 and row["active"] == ["Cd"]
               and row["recalibrated"] and row["replay"]["within_5pct"] for row in rows):
        raise ArithmeticError("lost fixed-inventory Cd witness")
    return dict(schema_version=1, doi=doi, source_sha256_lf=sha, targets=TARGET,
                scope="modified_parameters_local_search", paper_requalified=False,
                x=["log_Rc", "log_Cls", "Cp_scale", "series_scale"],
                filling=NAMES, relative_change_limit=.2, steps_per_phase=1000, rows=rows)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
