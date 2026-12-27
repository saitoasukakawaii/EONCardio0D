"""Rebuild the plotted observations, scores and unscaled contour checks."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from cycles import load,simulate,trials
from geometry import compare
from pressure_loops import compute
from read_plate import plate,marks,loops
from window_checks import HERE,load_sequences,metrics,readings


def write(path,records):
    with path.open("x",encoding="ascii",newline="") as f:
        table = csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
        table.writeheader()
        table.writerows(records)


def spans(inks):
    rows = []
    for name,pixels in inks.items():
        breaks = np.flatnonzero(np.any(np.diff(pixels,axis=0)!=[1,0],axis=1))+1
        for run in np.split(pixels,breaks):
            rows.append(dict(ink=name,y=run[0,1],left=run[0,0],right=run[-1,0]))
    return rows


def sensitivity(standard,variant):
    visibility = []
    movement = []
    for a,b in zip(standard,variant):
        if (a["reading"] is None)!=(b["reading"] is None):
            visibility.append([a["channel"],a["window"],a["ink"]])
        elif a["reading"] is not None:
            movement.append(abs(a["y_px"]-b["y_px"]))
    return dict(changed=visibility,max_change_px=max(movement))


def compile_data(paths,archive,folder,reference,output,root=HERE.parent/"evidence"):
    output.mkdir()
    items,colors,variations = [],[],[]
    native = load(folder/"8000.csv",8000)
    for n,path in zip((3,6,7),paths):
        im = plate(path,n)
        rows = list(marks(im,n))
        items.extend(rows)
        if n==3:
            inks = dict(loops(im))
            write(output/"contours.csv",spans(inks))
        for cut in (22,34):
            different = list(marks(im,n,cut))
            colors.append(dict(figure=n,cut=cut,**sensitivity(rows,different)))
            if n==3:
                for ink,points in loops(im,cut):
                    anchor = 220 if ink=="purple" else 500
                    match = compare(native[anchor][:,4:6],points)
                    variations.append(dict(ink=ink,anchor=anchor,cut=cut,
                                           points=len(points),
                                           ink_to_path=match["ink_to_path"]["fraction"],
                                           path_to_ink=match["path_to_ink"]["fraction"]))
    write(output/"readings.csv",items)
    scores = metrics(readings(output/"readings.csv"),load_sequences(root,archive))
    scores["color_check"] = colors
    scores["contour_check"] = variations
    scores.update(trials(folder,reference,inks,output))
    with (output/"scores.json").open("x",encoding="ascii") as f:
        json.dump(scores,f,indent=2,allow_nan=False)
        f.write("\n")
    for row in scores["comparison"]:
        print(row["figure"],row["setting"],row["mode"],row["passed"],"/",row["n"])
    for part in scores["contours"]:
        print(part["anchor"],part["ink"],part["ink_to_path"]["fraction"],
              part["path_to_ink"]["fraction"],"match",part["match"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("images",type=Path,nargs=3,metavar=("FIGURE3","FIGURE6","FIGURE7"))
    p.add_argument("output",type=Path)
    p.add_argument("--series",type=Path,default=HERE.parent/"evidence")
    args = p.parse_args()
    args.output.mkdir(parents=True)
    for n,path in zip((3,6,7),args.images):
        plate(path,n)
    load_sequences(args.series,args.archive)
    simulate(args.exe.resolve(),args.output)
    ref = args.output/"pressure.npz"
    compute(ref)
    compile_data(args.images,args.archive,args.output,ref,args.output/"evidence",args.series)


if __name__=="__main__":
    main()
