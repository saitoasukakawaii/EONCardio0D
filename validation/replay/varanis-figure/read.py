"""Extract axis marks and colored traces from the identified Springer raster."""
from source import get, fitz, FIG, pixels
import hashlib
import numpy as np


def image():
    path=get(FIG.format("lw685"),"fig13-lw685.png")
    if hashlib.sha256(path.read_bytes()).hexdigest()!="9c33216e00d4ade42fa35cfa5a5676dc9245ac4939268f38e388fcd222e44705":
        raise ValueError("Different edition or raster. Recalibrate before reading.")
    rgb=pixels(fitz.Pixmap(str(path))).astype(int)
    if rgb.shape!=(444,685,3):
        raise ValueError(rgb.shape)
    return rgb


def read(rgb):
    r,g,b=rgb.transpose(2,0,1)
    # Only chart interiors, excluding panel letters, legends, axes and labels.
    # The last (stiff) line is visible over all four panels.
    for panel,left,lo,hi in (("a",47,46,219),("b",390,46,219),
                             ("c",47,239,411),("d",390,239,411)):
        for x in range(left,left+282):
            yy=np.where((r-b)[lo:hi,x]>36)[0]+lo
            if len(yy):
                yield panel,40,x,yy[0],yy[-1]
    # Sample the visible blue lines near the extrema only. No interpolation
    # through occlusion, no assignment by closeness to any simulation.
    for case,color in [(10,(48,83,102)),(23,(12,34,63))]:
        ink=np.abs(rgb-color).max(axis=2)<=7
        for offset in (0,141):
            for start,end,lo,hi in ((47,62,198,217),(78,103,60,101)):
                for x in range(start+offset,end+offset):
                    yy=np.where(ink[lo:hi,x])[0]+lo
                    if len(yy):
                        yield "a",case,x,yy[0],yy[-1]


if __name__=="__main__":
    from pathlib import Path
    import argparse
    import csv
    import sys

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="compare all coordinates with the archive")
    args=parser.parse_args()
    rgb=image()
    rows=[["panel","b_milli","x","y_top","y_bottom"]]
    rows.extend([list(map(str,r)) for r in read(rgb)])
    if args.check:
        with Path(__file__).with_name("observations.csv").open(newline="") as f:
            if rows!=list(csv.reader(f)):
                raise ValueError("Digitized coordinates changed")
        print("Confirmed",len(rows)-1,"measurements on the pinned raster")
    else:
        csv.writer(sys.stdout,lineterminator="\n").writerows(rows)
