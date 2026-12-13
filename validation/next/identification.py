"""Bounded parameter identification with fixed calibration/holdout split.

The callback must return predictions in specified observation order. No internal
solver imports, no phase/amplitude alignment. Scaled coordinates make the
reported Jacobian singular values dimensionless with respect to the bounds.
"""
from dataclasses import dataclass
import numpy as np
from scipy.optimize import least_squares

@dataclass(frozen=True)
class Parameter:
    name: str
    unit: str
    lower: float
    upper: float

def identify(parameters, model, observed, sigma, calibration, holdout, starts):
    bounds=np.array([(p.lower,p.upper) for p in parameters],float)
    if not len(parameters) or len({p.name for p in parameters})!=len(parameters) or not np.all(np.isfinite(bounds)) or np.any(bounds[:,1]<=bounds[:,0]):
        raise ValueError("Invalid bounds")
    obs,sd=np.asarray(observed,float),np.asarray(sigma,float)
    if obs.ndim!=1 or sd.shape!=obs.shape or not np.all(np.isfinite(obs)) or not np.all(np.isfinite(sd)) or np.any(sd<=0):
        raise ValueError("Invalid observations or uncertainty")
    def idx(a):
        a=np.asarray(a)
        if a.ndim!=1 or a.dtype.kind not in "iu" or not len(a) or len(set(a.tolist()))!=len(a) or np.any(a<0) or np.any(a>=len(obs)):
            raise ValueError("Invalid split")
        return a
    c,h=idx(calibration),idx(holdout)
    if np.intersect1d(c,h).size: raise ValueError("Overlapping calibration/holdout")
    lo,span=bounds[:,0],bounds[:,1]-bounds[:,0]
    def predict(z):
        out=np.asarray(model(lo+z*span),float)
        if out.shape!=obs.shape or not np.all(np.isfinite(out)): raise ValueError("Invalid prediction")
        return out
    def residual(z): return ((predict(z)-obs)/sd)[c]
    runs=[]
    candidates=[]
    for start in starts:
        start=np.asarray(start,float)
        if start.shape!=lo.shape or not np.all(np.isfinite(start)) or np.any(start<lo) or np.any(start>lo+span):
            raise ValueError("Invalid start")
        z=(start-lo)/span
        try:
            initial=residual(z)
            fit=least_squares(residual,z,bounds=(0,1),jac="3-point",max_nfev=2000,
                              xtol=1e-10,ftol=1e-10,gtol=1e-10)
            entry=dict(start=start.tolist(),initial_calibration_chi2=float(initial@initial),
                       fitted=(lo+span*fit.x).tolist(),calibration_chi2=float(fit.fun@fit.fun),
                       success=bool(fit.success),message=str(fit.message),nfev=fit.nfev)
            if fit.success: candidates.append((fit,entry))
        except (ValueError,RuntimeError,FloatingPointError) as exc:
            entry=dict(start=start.tolist(),success=False,message=str(exc))
        runs.append(entry)
    if not candidates: return dict(status="FAILED",runs=runs)
    # Holdout is evaluated once, after selection on calibration residual ONLY.
    fit,best=min(candidates,key=lambda z:z[1]["calibration_chi2"])
    pred=predict(fit.x)
    singular=np.linalg.svd(fit.jac,compute_uv=False)
    return dict(status="CALIBRATION_ONLY",parameters=[dict(name=p.name,unit=p.unit,lower=p.lower,upper=p.upper) for p in parameters],
                calibration_indices=c.tolist(),holdout_indices=h.tolist(),runs=runs,
                fitted=best["fitted"],holdout_observed=obs[h].tolist(),holdout_predicted=pred[h].tolist(),
                holdout_rmse=float(np.sqrt(np.mean((pred[h]-obs[h])**2))),
                scaled_jacobian=fit.jac.tolist(),singular_values=singular.tolist(),
                active_bounds=fit.active_mask.tolist())
