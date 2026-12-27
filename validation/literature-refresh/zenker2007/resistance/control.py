"""Independent pressure-coordinate controls for the resistance parameter."""
import argparse
from pathlib import Path

import numpy as np
from trial import BALANCE_LIMIT, CHECKS, PA_LIMIT, STIFF, WIDTH, require
from independent import reference

HEADER = ("T,c,r,pa240_reference,pa480_reference,pa240_20,pa480_20,pa240_40,pa480_40,"
          "residual_20,residual_40")


def compare(folder,output):
    params = np.asarray(CHECKS+STIFF)
    target = np.vstack([reference(np.asarray(CHECKS)),
                        reference(np.asarray(STIFF),method="Radau",max_step=2.)])
    results = []
    for steps in (20,40):
        table = np.load(folder/f"control-{steps}.npy",allow_pickle=False)
        require(table.shape==(len(params),WIDTH) and np.isfinite(table).all()
                and np.array_equal(table[:,:3],params),"Incomplete pressure control")
        require(np.all((0<=table[:,-1])&(table[:,-1]<=BALANCE_LIMIT)),"Volume drift")
        peaks = abs(table[:,3:5]-target)
        print(steps,peaks[:len(CHECKS)].max(axis=0),peaks[len(CHECKS):].max(axis=0))
        require(peaks.max()<=PA_LIMIT,"Independent reference deviation")
        results.append(table)
    a,b = results
    controls = np.column_stack((params,target,a[:,3:5],b[:,3:5],a[:,-1],b[:,-1]))
    with (output/"controls.csv").open("x",encoding="ascii",newline="") as f:
        np.savetxt(f,controls,fmt="%.17g",header=HEADER,comments="",delimiter=",")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    compare(args.folder,args.output)
