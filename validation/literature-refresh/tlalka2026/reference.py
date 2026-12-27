"""Produce independent 10 s and 700 s reference runs in a new directory."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pressure import compute
from spec import require

CONFIGS = [(10,"DOP853"),(10,"Radau"),(700,"DOP853")]


def reference(output,jobs):
    require(1<=jobs<=16,"choose 1 to 16 workers")
    output.mkdir(parents=True)
    with ProcessPoolExecutor(max_workers=min(jobs,9)) as pool:
        tasks = [pool.submit(compute,i,output/f"{method}-{n}-{i}.npz",
                             seconds=n,method=method,progress=True)
                 for n,method in CONFIGS for i in range(3)]
        for task in tasks:
            task.result()


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    args = p.parse_args()
    reference(args.output,args.jobs)
