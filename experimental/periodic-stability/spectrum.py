"""Spectral analysis of an explicitly verified discrete affine return map."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np

def spectrum(folder,margin=1e-5):
    folder=Path(folder)
    if not 0<margin<.1:raise ValueError("Invalid unit-circle margin")
    m=json.loads((folder/"summary.json").read_text())
    if m["schema_version"]!=1 or m["method"]!="fixed_grid_affine_be":
        raise ValueError("Unsupported return map")
    with (folder/"monodromy.csv").open(newline="") as f:
        rows=list(csv.reader(f))
    names=rows[0][1:];n=m["physical_dimension"]
    if len(names)!=n or len(rows)!=n+1 or [r[0] for r in rows[1:]]!=names or len(set(names))!=n:
        raise ValueError("Invalid monodromy coordinate identity")
    M=np.array([r[1:] for r in rows[1:]],dtype=float)
    if M.shape!=(n,n) or not np.isfinite(M).all():raise ValueError("Invalid monodromy")
    # Similarity scaling keeps mixed volume/flow coordinates explicit.
    scales=np.array([100. if x.startswith("V_") else 10. for x in names])
    A=M*scales[np.newaxis,:]/scales[:,np.newaxis]
    values,vectors=np.linalg.eig(A)
    norm=max(1.,float(np.linalg.norm(A,ord=np.inf)))
    residual=float(np.linalg.norm(A@vectors-vectors*values[np.newaxis,:],ord=np.inf))/norm
    cond=float(np.linalg.cond(vectors))
    radius=float(max(abs(values)))
    finite=np.isfinite([residual,radius]).all()
    well=finite and np.isfinite(cond) and cond<=1e8 and residual<=1e-9
    if not m["fixed_point_verified"]:status="return_map_only_no_verified_orbit"
    elif not well:status="inconclusive_eigensystem"
    elif radius>1+margin:status="unstable_discrete"
    elif radius<1-margin:status="attracting_discrete"
    else:status="inconclusive_near_unit_circle"
    return dict(scope="discrete fixed-grid affine BE on admitted invariant leaf; not full feedback Floquet",
        classification=status,spectral_radius=radius,eigenvector_condition=cond if np.isfinite(cond) else None,
        eigenpair_residual=residual,unit_circle_margin=margin,
        multipliers=[dict(real=float(z.real),imag=float(z.imag),magnitude=float(abs(z))) for z in values],
        removed_inventory_modes=m["removed_inventory_modes"])

def main():
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("--margin",type=float,default=1e-5);a=p.parse_args()
    report=spectrum(a.folder,a.margin)
    (a.folder/"spectrum.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("EON_PERIODIC_SPECTRUM "+json.dumps(report,allow_nan=False))
if __name__=="__main__":main()
