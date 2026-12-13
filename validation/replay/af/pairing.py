"""Post hoc timing sensitivity. Keep the originally registered event convention."""
import csv
from pathlib import Path
import sys
import numpy as np

root=Path(sys.argv[1])
modes=["nsr","af","control"]
with (root/"pairing.csv").open("w",newline="") as dst:
    w=csv.writer(dst)
    w.writerow(["mode","pairing","n","SV","SV_sd","EF","EF_sd","CO","CO_sd"])
    for mode in modes:
        x=np.genfromtxt(root/("beats-"+mode)/(mode+".csv"),names=True,delimiter=",")[20:]
        if len(x)!=5000 or not np.all(np.diff(x["beat"])==1):
            raise ValueError("Expected the exact 5000 recorded beats")
        if mode=="af":
            r=x["RR"]
        if mode=="control":
            np.testing.assert_array_equal(x["RR"],r)
        print("TIME_OUTPUT",mode, .06*x["SV"].sum()/x["RR"].sum())
        # Use the same interior interval with no wraparound in every comparison.
        for kind,ed,es,rr in [
            ("same_beat",x[1:-1],x[1:-1],x[1:-1]),
            ("previous_RR",x[1:-1],x[1:-1],x[:-2]),
            ("filling_interval",x[2:],x[1:-1],x[1:-1])]:
            sv=ed["Vlved"]-es["Vlves"]
            ef=100*sv/ed["Vlved"]
            co=.06*sv/rr["RR"]
            record=[mode,kind,len(sv),sv.mean(),sv.std(),ef.mean(),ef.std(),co.mean(),co.std()]
            print("PAIR",",".join(map(str,record)))
            w.writerow(record)
