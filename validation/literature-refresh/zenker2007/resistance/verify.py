"""Recompute the three-parameter study in a new folder, without downloading data."""
import argparse
from pathlib import Path

import audit_resistance
import control
import families
import integral
import panels
import scan
import sobol_check


def compute(exe,root,jobs):
    root.mkdir(parents=True)
    folder,output = root/"raw",root/"evidence"
    output.mkdir()
    scan.run(exe,folder,jobs,["control","median","integral","q95","q05"])
    control.compare(folder,output)
    families.construct(exe,output)
    panels.save(folder,output)
    integral.save(folder,output)
    sobol_check.compute(exe,root/"scrambles",jobs)
    sobol_check.save(root/"scrambles",output)
    audit_resistance.check(output,exe)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    args = p.parse_args()
    compute(args.exe.resolve(),args.output,args.jobs)
