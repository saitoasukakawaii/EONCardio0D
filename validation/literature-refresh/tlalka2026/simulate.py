"""Run the three coefficient sets and the predeclared sensitivities."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import itertools
from pathlib import Path
import subprocess
import time

CASES = ("source","eq10","slope6","eq6","rounded","crossings")
LEVELS = (2000,4000,8000)
EXTRA = (("eq10",0,16000,False),)
MATRIX = list(itertools.product(CASES,range(3),LEVELS[1:],[False]))
MATRIX += [(name,i,2000,False) for name in ("source","crossings") for i in range(3)]
MATRIX += [("eq10",i,8000,True) for i in range(3)] + list(EXTRA)
MATRIX += [("seed",0,hz,False) for hz in LEVELS[1:]]


def key(mode,index,hz,strict):
    return f"{mode}-{index}-{hz}" + ("-strict" if strict else "")


def simulate(exe,root,jobs):
    if not 1<=jobs<=16:
        raise ValueError("Expected 1 to 16 workers")
    root.mkdir(parents=True)
    def one(case):
        mode,index,hz,strict = case
        name = key(*case)
        dest = root/name
        begin = time.perf_counter()
        subprocess.run([exe,"run",mode,str(index),str(hz),dest]+(["strict"] if strict else []),
                       check=True)
        with (dest/"balance.csv").open(encoding="ascii",newline="") as f:
            row, = csv.DictReader(f)
        print(name,"beats",row["beats"],"drift",row["max_drift_ml"],"splits",row["splits"],
              "time",round(time.perf_counter()-begin,2),flush=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(one,MATRIX))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    args = p.parse_args()
    simulate(args.exe.resolve(),args.output,args.jobs)
