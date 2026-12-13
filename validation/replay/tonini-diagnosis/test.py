"""Tonini Eqs. 23-24 at equal inventory, without any new fit."""
import csv
from pathlib import Path
import subprocess
import numpy as np
import yaml

root = Path(__file__).resolve().parent
src = root.parent/"inverse"/"tonini.yaml"
out = Path("results/initial")
out.mkdir(parents=True, exist_ok=True)
sv0 = 2822.5978639519935
names = "V_LA V_LV P_SA P_SC P_SV V_RA V_RV P_PA P_PC P_PV Q_art Q_ven Q_part Q_pven".split()


def norm(x):
    # On a uniform linear interpolant h * sup |d/dt| = max |delta x|.
    return np.abs(x).max(axis=0)+np.abs(np.diff(x, axis=0)).max(axis=0)


def simulate(n, label, shift):
    cfg = yaml.safe_load(src.read_text())
    nodes = {node["name"]:node for node in cfg["modules"]}
    nodes["PV"]["Vinit"] += shift
    nodes["SV"]["Vinit"] = sv0-shift
    path = out/f"{label}_{n}.yaml"
    cfg["steps_per_cycle"] = n
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    trace = path.with_suffix(".csv")
    subprocess.run(["build/eon-tonini2025",path,str(n),str(sv0-shift),trace,"--states"],check=True)
    with trace.open() as f:
        if next(csv.reader(f)) != ["beat","phase",*names]:
            raise ValueError("state order")
    data = np.loadtxt(trace,skiprows=1,delimiter=",")
    if data.shape != (25*n+1,16) or not np.isfinite(data).all():
        raise ValueError(trace)
    np.testing.assert_array_equal(data[1:,0],np.repeat(np.arange(1,26),n))
    np.testing.assert_allclose(data[1:,1],np.tile(np.arange(1,n+1)*(.75/n),25),atol=1e-12,rtol=0)
    a = data[:,2:]
    vol = sum(a[:,i]*nodes[k[2:]].get("C",1) for i,k in enumerate(names[:10]))
    np.testing.assert_allclose(vol,3531.0793639519935,atol=1e-7,rtol=0)
    ratios = []
    for b in range(2,26):
        prev = a[(b-2)*n:(b-1)*n+1]
        x = a[(b-1)*n:b*n+1]
        ratios.append(norm(x-prev)/norm(x))
    r = np.asarray(ratios)
    if not np.isfinite(r).all():
        raise ValueError("invalid norms")
    with path.with_suffix(".norms.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(["beat",*names])
        for i,row in enumerate(r,2):
            w.writerow([i,*row])
    return [label,n,shift,r[0].max(),names[r[0].argmax()],r[-1].max(),names[r[-1].argmax()],
            np.ptp(x[:,1]),x[:,2].max(),x[:,2].min(),np.max(abs(vol-vol[0]))]


def parallel(a,b,c,d):
    return (a+b+c*d/(c+d))/.06,100*c/(c+d)


def main():
    with (out/"distance.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow("case steps PV_transfer_ml distance2 worst2 distance25 worst25 LV_SV SBP DBP drift_ml".split())
        for n in [3000,6000]:
            for label,shift in [("baseline",0),("add_PV",20),("remove_PV",-20)]:
                row = simulate(n,label,shift)
                w.writerow(row)
                print("DISTANCE",",".join(map(str,row)))
    values = [.071,.038,.018,.35]
    witness = [.0708,.038,.01755,.3535]
    if [round(v,p) for v,p in zip(witness,[3,3,3,2])] != values:
        raise ValueError("Table 1 precision")
    if [round(v,2) for v in parallel(*witness)] != [2.09,4.73]:
        raise ValueError("Table 2 precision")
    print("PULMONARY",parallel(*values),parallel(*witness))


if __name__ == "__main__":
    main()
