"""Build the local Figure 7 comparison from the checked evidence. No network."""
import argparse
import json
from pathlib import Path

import audit_resistance as audit
from trial import AXES, HERE, LEVELS, OBS, SD_R, picture, require


def build(folder):
    screen,mass,witnesses,randomized = audit.check(folder)
    return payload(folder,screen["variants"]["median"]["scores"],mass,witnesses,randomized)


def payload(folder,scores,mass,witnesses,randomized):
    marks = {}
    for prior in SD_R:
        marks[prior] = {}
        for method in ("local","direct"):
            groups = audit.points(folder,prior,method)
            marks[prior][method] = {p:[[i-4,j,k,w] for (i,j,k),w in points.items()]
                                    for p,points in groups.items()}
    runs = {k:[] for k in LEVELS}
    for row in audit.table(HERE,"support"):
        runs[row["panel"]].append([int(row[k]) for k in ("x","first_y","end_y_exclusive")])
    margins = {k:[] for k in "Tcr"}
    for row in audit.table(folder,"marginals"):
        values = [float(row[name]) for name in ("center","width")]
        values += [float(row[name+"_"+obs]) for name in SD_R for obs in OBS]
        margins[row["axis"]].append(values)
    return dict(axes=AXES,grid=picture(.5),levels=LEVELS,obs=OBS,marks=marks,
                source=runs,margins=margins,score=scores,
                posterior=mass["prior"],families=witnesses,sobol=randomized)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--evidence",type=Path,default=HERE/"evidence")
    args = p.parse_args()
    template = (HERE/"report.html").read_text(encoding="utf8")
    require(template.count("__EON_DATA__")==1,"Template placeholder")
    raw = json.dumps(build(args.evidence),separators=(",",":"),allow_nan=False).replace("<",r"\u003c")
    with args.output.open("x",encoding="utf8") as f:
        f.write(template.replace("__EON_DATA__",raw))
    print(args.output,args.output.stat().st_size)
