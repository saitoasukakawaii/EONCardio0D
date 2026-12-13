"""Exploratory source-resistance diagnosis. Estimate on mild only."""
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from balance import STEP, KS, drop, elastance, hill, ot, rms, traces, write


def residual(data, k, use_lvot, normalize=True):
    x,p,q,v = data
    if use_lvot:
        q = q+np.gradient(ot(p),2*STEP)
    if np.any(1-k*q<=0):
        raise ArithmeticError("Singular source correction")
    e = elastance(x) if normalize else .08+2.92*hill(x*STEP)
    return -drop(v)-drop(p/(e*(1-k*q)))-drop(ot(p))


def main(path,out):
    raw = dict(traces(path))
    rows = []
    for storage_flow in (False,True):
        # Invert one scalar from the mild window endpoints only. Keep the
        # official source coefficient for the primary comparison.
        k = brentq(lambda c: residual(raw["mild"],c,storage_flow)[-1],0,.001)
        for name,data in raw.items():
            original = residual(data,KS,storage_flow)
            alternative = residual(data,k,storage_flow)
            unnormalized = residual(data,KS,storage_flow,False)
            rows.append([name,int(storage_flow),k,original[-1],rms(original),
                         alternative[-1],rms(alternative),
                         unnormalized[-1],rms(unnormalized)])
    write(out/"source.csv", "case include_storage_flow inferred_ks_s_ml "
          "table_end_ml table_rms_ml inferred_end_ml inferred_rms_ml "
          "no_peak_normalization_end_ml no_peak_normalization_rms_ml",rows)


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
