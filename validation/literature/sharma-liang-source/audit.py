"""EXT-24: source-only diagnostics, independent of the production solver.

Uses the existing digitizations and source-equation transcriptions. No
new fit is admitted to a verified example, no strict gate is changed.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

REPLAY = Path(__file__).resolve().parents[2] / "replay"
LIANG = REPLAY / "liang-followup" / "observations.csv"
LIANG_CURVES = REPLAY / "liang-followup" / "curves.csv"
SHARMA = REPLAY / "sharma-sinus" / "fig2a.csv"
SHARMA_EXTREMA = REPLAY / "sharma-sinus" / "extrema.csv"


def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def rmse(x):
    return float(np.sqrt(np.mean(np.asarray(x)**2)))


def liang(out):
    """Orthogonal projection eliminates arbitrary septal displacement.

    With fixed wall laws and measured volumes, the two pressure values
    must lie on an affine line as z varies. Its normal is proportional
    to (e_R, e_L). Hence this is an exact minimum joint pressure error
    over ALL possible independent z(t) values, not just constant Es.
    """
    raw = np.loadtxt(LIANG, delimiter=",", skiprows=1)
    ms, vl, vr, pl, pr = raw.T
    if not np.array_equal(ms, np.arange(0, 800, 8)) or not np.isfinite(raw).all():
        raise ValueError("Unexpected source coverage")
    observed = np.column_stack((pl, pr))
    archived = rows(LIANG_CURVES)
    if [int(x["ms"]) for x in archived] != ms.tolist():
        raise ValueError("Archived phase grid mismatch")
    fs = 1-vl[0]/380
    ordered = 225.9+204/(.8**-4+1.1**-4)
    printed = 429.9-204/(.8**-4+1.1**-4)
    result, pointwise = [], []
    for name, peak, fr, archive in [
        ("printed", printed, 1., "printed"),
        ("ordered", ordered, 1., "ordered_LV"),
        ("ordered_both", ordered, fs, "ordered_both"),
    ]:
        shape = -np.expm1(-np.minimum(ms, peak)/400)*np.exp(-np.maximum(0, ms-peak)/20)
        el, er = .07/fs+6*fs*shape, .05/fr+1.2*fr*shape
        length = np.hypot(el, er)
        normal = np.column_stack((er/length, el/length))
        tangent = np.column_stack((-el/length, er/length))
        base = np.column_stack((el*vl, er*vr))
        z = (el*vl-er*vr)/(45+el+er)
        model = base + z[:, None]*np.column_stack((-el, er))
        previous = np.array([[float(x[archive+"_LV"]),float(x[archive+"_RV"])] for x in archived])
        np.testing.assert_allclose(model, previous, atol=1e-8, rtol=0)
        error = observed-model
        perpendicular = np.sum(normal*(observed-base), axis=1)
        parallel = np.sum(tangent*error, axis=1)
        np.testing.assert_allclose(np.sum(error**2, axis=1), perpendicular**2+parallel**2, atol=1e-8, rtol=0)
        # The least-squares projection allows a different arbitrary z at
        # every phase. Both pressures are scored in the same mmHg units.
        projected = observed-perpendicular[:, None]*normal
        projected_rmse = rmse(projected-observed)
        # Additional optimistic bound: allow a single common pressure
        # offset P0 and a single total unstressed-volume correction V0sum.
        # Their independent chamber allocations cannot be identified
        # after eliminating z. Fit ALL samples only for a lower bound;
        # no independent holdout or physiological estimate is claimed.
        X = np.column_stack((np.sum(normal, axis=1), -el*er/length))
        coef, _, rank, singular = np.linalg.lstsq(X, perpendicular, rcond=None)
        if rank != 2:
            raise ValueError("Unidentifiable offset/volume design")
        relaxed = perpendicular-X@coef
        lower = rmse(relaxed)/math.sqrt(2)
        assert lower <= projected_rmse <= rmse(error)+1e-12
        result.append(dict(case=name, peak_ms=float(peak),
            archived_joint_rmse_mmHg=rmse(error),
            arbitrary_septum_lower_bound_mmHg=projected_rmse,
            removable_tangent_component_rmse_mmHg=rmse(parallel)/math.sqrt(2),
            unconstrained_shared_offset_volume_lower_bound_mmHg=lower,
            diagnostic_common_pressure_offset_mmHg=float(coef[0]),
            diagnostic_total_unstressed_volume_ml=float(coef[1]),
            offset_volume_design_condition=float(singular[0]/singular[-1]),
            source_pressure_range_mmHg=[float(observed.min()),float(observed.max())]))
        for i,t in enumerate(ms):
            pointwise.append(dict(case=name,ms=int(t),observed_LV=pl[i],observed_RV=pr[i],
                predicted_LV=model[i,0],predicted_RV=model[i,1],
                best_arbitrary_septum_LV=projected[i,0],best_arbitrary_septum_RV=projected[i,1],
                unavoidable_joint_distance_mmHg=perpendicular[i],
                relaxed_joint_distance_mmHg=relaxed[i]))
    write_csv(out/"liang_projection.csv",pointwise)
    # Regression of this diagnostic only. These are not paper thresholds.
    np.testing.assert_allclose([r["arbitrary_septum_lower_bound_mmHg"] for r in result],
        [12.823601213607832,4.929458224609631,3.6620954403426316],atol=1e-8,rtol=0)
    np.testing.assert_allclose([r["unconstrained_shared_offset_volume_lower_bound_mmHg"] for r in result],
        [7.396842615951238,3.057741948110149,2.394972826076215],atol=1e-8,rtol=0)
    return result


def sharma(out):
    """Source figure test of fixed high-frequency modal shape.

    Reconstruct the five-state postclosure linear systemic operator
    from the archived supplementary-equation parameters. Estimate only
    an affine local background and two quadrature amplitudes on the
    first three trough/crest pairs. Predict the final two pairs without
    adjusting frequency, damping, pressure points or sample times.
    """
    cs, ca, cv, rs, ls, ra, la, rv = .08,1.6,20.5,.003,.000062,1.07,.0017,.075
    A = np.array([[0,-1/cs,0,0,0],
        [1/ls,-rs/ls,-1/ls,0,0],
        [0,1/ca,0,-1/ca,0],
        [0,0,1/la,-ra/la,-1/la],
        [0,0,0,1/cv,-1/(rv*cv)]],float)
    modes = np.linalg.eigvals(A)
    mode = max(modes,key=lambda z:z.imag)
    if not mode.imag>0 or not mode.real<0:
        raise ValueError("No decaying oscillatory source mode")
    period, decay = 2*math.pi/mode.imag, -1/mode.real
    samples = [r for r in rows(SHARMA) if r["region"] in ("trough","crest")]
    assert [r["region"] for r in samples] == ["trough","crest"]*5
    t = (np.array([float(r["x"]) for r in samples])-116.67)/494.26
    p = (580.48-np.array([float(r["y"]) for r in samples]))/3.2358
    age=t-t[0]
    X=np.column_stack((np.ones_like(t),age/.05,np.exp(mode.real*age)*np.cos(mode.imag*age),
                      np.exp(mode.real*age)*np.sin(mode.imag*age)))
    train=slice(0,6)
    test=slice(6,None)
    coef,_,rank,singular=np.linalg.lstsq(X[train],p[train],rcond=None)
    if rank != 4:
        raise ValueError("Insufficient source samples")
    prediction=X@coef
    baseline=X[:,:2]@np.linalg.lstsq(X[train,:2],p[train],rcond=None)[0]
    # Ordinates only: exact propagation of independent +/-2 pixel
    # perturbations of TRAIN readings through the linear fit. This is
    # a deterministic sensitivity envelope, not a confidence interval.
    pad=2/3.2358
    W=X@np.linalg.pinv(X[train])
    radius=pad*np.sum(abs(W),axis=1)
    held_lower=np.maximum(0.,abs(prediction[test]-p[test])-radius[test]-pad)
    held_upper=abs(prediction[test]-p[test])+radius[test]+pad
    original=[r for r in rows(SHARMA_EXTREMA) if r["case"]=="original"]
    assert len(original)==5
    model_times=np.array([[float(r["valley_s"]),float(r["peak_s"])] for r in original]).ravel()
    lag=t-model_times
    # Global timestamp offset is exploratory only. It cannot change
    # the source-model trough-to-crest amplitude discrepancy.
    original_amp=np.array([float(r["rise_mmHg"]) for r in original])
    paper_amp=p[1::2]-p[::2]
    report=dict(source_mode_period_ms=period*1000,source_mode_decay_ms=decay*1000,
        digitized_trough_period_ms=float(np.mean(np.diff(t[::2]))*1000),
        train_points=6,holdout_points=4,train_rmse_mmHg=rmse(prediction[train]-p[train]),
        holdout_rmse_mmHg=rmse(prediction[test]-p[test]),
        affine_only_holdout_rmse_mmHg=rmse(baseline[test]-p[test]),
        holdout_ordinate_sensitivity_rmse_lower_mmHg=rmse(held_lower),
        holdout_ordinate_sensitivity_rmse_upper_mmHg=rmse(held_upper),
        design_condition=float(singular[0]/singular[-1]),
        original_extrema_mean_lag_ms=float(lag.mean()*1000),
        original_lag_after_constant_shift_max_ms=float(max(abs(lag-lag.mean()))*1000),
        original_first_swing_mmHg=float(original_amp[0]),paper_first_swing_mmHg=float(paper_amp[0]),
        original_max_swing_error_mmHg=float(max(abs(original_amp-paper_amp))),
        source_period_and_decay_not_fitted=True)
    assert 13.65<report["source_mode_period_ms"]<13.70
    assert 41.2<report["source_mode_decay_ms"]<41.5
    assert report["holdout_rmse_mmHg"]<.6 and report["affine_only_holdout_rmse_mmHg"]>1.
    write_csv(out/"sharma_modal.csv",[
        dict(region=r["region"],subset="calibration" if i<6 else "held_out",
            time_s=t[i],observed_mmHg=p[i],fixed_mode_mmHg=prediction[i],
            affine_only_mmHg=baseline[i],prediction_ordinate_radius_mmHg=radius[i])
        for i,r in enumerate(samples)])
    return report


def write_csv(path,data):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)


def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    result=dict(scope="source-figure compatibility diagnostics only; original Sharma and Liang strict acceptance unchanged",
        source_sha256={str(x.relative_to(REPLAY)):hashlib.sha256(x.read_bytes()).hexdigest()
                       for x in (LIANG,LIANG_CURVES,SHARMA,SHARMA_EXTREMA)},
        liang=liang(a.out),sharma=sharma(a.out))
    (a.out/"report.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("EON_SHARMA_LIANG_SOURCE_REPORT "+json.dumps(result,allow_nan=False))


if __name__=="__main__":main()
