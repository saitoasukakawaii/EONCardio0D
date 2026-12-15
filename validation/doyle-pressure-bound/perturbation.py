"""06H. Local minimum changes at fixed 5 L and summary identifiability."""
import json
import numpy as np
from scipy.optimize import minimize, least_squares, nnls

from radius_bound import ceiling, excluded_radius
from dynamics import DEFAULT_FILLING, GOAL, KEYS, TARGET, orbit, replay, verify_source
from filling_check import integrate

NAMES = ("Rc", "Cls", "Cp", "Rv_plus_Rpa", "Rpv", "Cd", "diastolic_fraction")
LO = np.r_[np.expm1(-.1)*np.ones(2), -.1, -.1, -.2, -.2, -.2]
HI = np.r_[np.expm1(.1)*np.ones(2), .1, .1, .2, .2, .2]
BAND = .05-1e-6


def decode(z):
    return np.r_[np.log1p(z[:2]), 1+z[2:4]], np.array(DEFAULT_FILLING)*(1+z[4:])


def predict(z):
    x, filling = decode(z)
    return orbit(x, 5., filling)[0]/GOAL


def optimize(norm):
    def margins(y):
        e = predict(y[:7])-1
        band = np.r_[BAND-e, BAND+e]
        if norm == "linf":
            return np.r_[band, y[7]-y[:7], y[7]+y[:7]]
        return band

    def cost(y):
        return y[-1] if norm == "linf" else y@y

    starts = [np.zeros(7), np.array([-.02, .03, -.09, -.09, .15, -.1, -.03]),
              np.array([.03, -.02, -.04, -.08, .02, -.15, -.05])]
    runs = []
    for seed in starts:
        bounds = list(zip(LO, HI))
        if norm == "linf":
            bounds.append((0., .2))
            seed = np.r_[seed, max(abs(seed))]
        fit = minimize(cost, seed, method="SLSQP", bounds=bounds,
                       constraints={"type": "ineq", "fun": margins},
                       options={"maxiter": 300, "ftol": 1e-11})
        if not fit.success or min(margins(fit.x)) < -1e-8:
            raise ArithmeticError((norm, fit.message, fit.x))
        runs.append(fit.x[:7])
    scores = [float(np.linalg.norm(z, np.inf if norm == "linf" else 2)) for z in runs]
    return runs[np.argmin(scores)], scores


def jacobian(z, h):
    return np.column_stack([(predict(z+v)-predict(z-v))/(2*h) for v in h*np.eye(7)])


def verify(z):
    if not (np.all(LO <= z) and np.all(z <= HI)):
        raise ArithmeticError("outside parameter box")
    x, filling = decode(z)
    check = replay(x, 5., filling)
    tr = integrate(x, filling, 5000)
    difference = float(max(abs(tr/GOAL-predict(z))))
    if not (check["within_5pct"] and max(abs(tr/GOAL-1)) < .05 and difference < 1e-6):
        raise ArithmeticError("independent replay failed")
    return dict(relative_changes=z.tolist(), replay=check, trapezoidal=tr.tolist(),
                normalized_difference=difference, LVEDP_mmHg=check["values"]["LVEDV"]/filling[1])


def stationarity(z, norm):
    """Fit nonnegative multipliers to active inequality gradients."""
    residual = predict(z)-1
    j = jacobian(z, 1e-5)
    active = np.flatnonzero(abs(residual) >= BAND-1e-7)
    rows = np.sign(residual[active, None])*j[active]
    labels = [KEYS[i] for i in active]
    if min(np.min(z-LO), np.min(HI-z)) < 1e-7:
        raise ArithmeticError("parameter bounds need explicit multipliers")
    gradient = 2*z
    if norm == "linf":
        indices = np.flatnonzero(abs(z) >= max(abs(z))-1e-7)
        faces = np.eye(7)[indices]*np.sign(z[indices, None])
        rows = np.vstack([np.column_stack([rows, np.zeros(len(rows))]),
                          np.column_stack([faces, -np.ones(len(faces))])])
        labels.extend(NAMES[i] for i in indices)
        gradient = np.r_[np.zeros(7), 1.]
    weights, error = nnls(rows.T, -gradient)
    if error > 1e-5:
        raise ArithmeticError(("stationarity", error))
    return dict(active=labels, multipliers=weights.tolist(), residual=float(error))


def rank_report(z):
    # Scale the hypothetical LVEDP row by source LVEDV target / source Cd.
    j = jacobian(z, 1e-5)
    np.testing.assert_allclose(j, jacobian(z, 5e-6), rtol=1e-6, atol=1e-7)
    np.testing.assert_allclose(j[2]*GOAL[2], .3*j[0]*GOAL[0]+.7*j[1]*GOAL[1], atol=1e-8)
    np.testing.assert_allclose(j[5]*GOAL[5]*.013, j[6]*GOAL[6], atol=1e-9)
    extra = j[7]/(1+z[5])
    extra[5] -= predict(z)[7]/(1+z[5])**2
    _, singular, vh = np.linalg.svd(j, full_matrices=False)
    augmented = np.linalg.svd(np.vstack([j, extra]), compute_uv=False)
    tol = 1e-7
    if not (sum(singular > tol) == 6 and sum(augmented > tol) == 7):
        raise ArithmeticError("review local ranks")
    null = vh[-1] if vh[-1, 4] > 0 else -vh[-1]
    return dict(jacobian=j.tolist(), tolerance=tol, singular_values=singular.tolist(),
                rank=6, null_direction=null.tolist(), with_LVEDP_rank=7,
                with_LVEDP_singular_values=augmented.tolist())


def profile(z, change):
    # Hold Rpv fixed and preserve the candidate summaries, not the original targets.
    target = predict(z)
    def restore(free):
        return np.insert(free, 4, z[4]+change)

    result = least_squares(lambda free: predict(restore(free))-target, np.delete(z, 4),
                           bounds=(np.delete(LO, 4), np.delete(HI, 4)), gtol=1e-13)
    if not result.success or max(abs(result.fun)) > 1e-8:
        raise ArithmeticError("could not match the reference point")
    return dict(rpv_shift=change, normalized_summary_difference=float(max(abs(result.fun))),
                **verify(restore(result.x)))


def run():
    sha, doi = verify_source()
    lower = excluded_radius()
    report = dict(schema_version=1, doi=doi, source_sha256_lf=sha, inventory_ml=5000,
                  parameters=NAMES, metrics=KEYS, targets=TARGET, optimizer_band=BAND,
                  paper_requalified=False, excluded_radius_exact=str(lower),
                  excluded_Pp_ceiling_exact=str(ceiling(lower)), solutions={})
    for norm in ("linf", "l2"):
        z, scores = optimize(norm)
        if max(abs(z)) <= lower:
            raise ArithmeticError("conflict with continuous lower bound")
        report["solutions"][norm] = dict(start_scores=scores, **verify(z),
                                         local=rank_report(z), kkt=stationarity(z, norm))
        if norm == "linf":
            report["profiles"] = [profile(z, shift) for shift in (-.04, .04)]
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
