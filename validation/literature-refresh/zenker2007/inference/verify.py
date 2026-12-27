"""Run all two-observation experiments into a fresh directory. No network required."""
import argparse
import json
from pathlib import Path

import audit_inference
import grid
import posterior
import refine
import saturation
import smoothing
import tails


def main(exe,root,jobs):
    raw,extra,outside,results = (root/k for k in ("raw","extra","tails","evidence"))
    root.mkdir(parents=True)
    grid.run(exe,raw,jobs)
    posterior.output(raw,results)
    smoothing.save(raw,results)
    refine.compute(exe,raw,extra,jobs)
    tails.compute(exe,raw,outside,jobs)
    for key,observations in (("refinement",refine.verify(raw,extra)),
                             ("tails",tails.evaluate(raw,outside)),
                             ("saturation",saturation.compare(exe))):
        with (results/(key+".json")).open("x",encoding="utf8") as f:
            json.dump(observations,f,indent=2,allow_nan=False)
            f.write("\n")
    audit_inference.check(results,exe)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    main(args.exe.resolve(),args.output,args.jobs)
