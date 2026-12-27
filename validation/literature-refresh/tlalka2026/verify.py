"""Reproduce the study offline from the pinned article and author summaries."""
import argparse
from pathlib import Path

import audit_tlalka
import controls
import reference
import simulate
import sources
import summaries


def compute(exe,archive,xml,root,jobs):
    root.mkdir(parents=True)
    output = root/"evidence"
    output.mkdir()
    data = sources.extract(archive,xml,output/"source.json")
    simulate.simulate(exe,root/"raw",jobs)
    summaries.summarize(root/"raw",output,data)
    reference.reference(root/"pressure",jobs)
    controls.short(exe,root/"pressure",output)
    controls.long(root/"pressure",root/"raw",output,data)
    audit_tlalka.check(output,exe,archive,xml)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("xml",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    args = p.parse_args()
    compute(args.exe.resolve(),args.archive,args.xml,args.output,args.jobs)
