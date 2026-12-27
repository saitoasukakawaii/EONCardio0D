"""Read the 50 x 50 face colors from each Zenker 2007 panel in Figures 5 and 6.

Converted and quantized from the original CC BY article (doi:10.1371/journal.pcbi.0030204).
No simulation data, original images or absolute density scale are used.
"""
import argparse
import csv
import hashlib
from pathlib import Path
import sys

import numpy as np
from pypdf import PdfReader

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from spec import PDF_SHA, require

# PDF page, image dimensions, left and right column edges, top and bottom
# of each row and the palette. Pixel coordinates, increasing downward.
LAYOUT = {
    5:(5,(932,1826),((103.5,450.5),(578.5,924.5)),
       ((43.5,358.5),(484,799.5),(925.5,1240.5),(1366.5,1681.5)),(8,929,1782)),
    6:(7,(932,1837),((105.5,453.5),(582.5,929.5)),
       ((43.5,361.5),(488.5,806.5),(932.5,1251.5),(1378.5,1696.5)),(25,926,1791)),
}


def samples(path):
    require(hashlib.sha256(path.read_bytes()).hexdigest()==PDF_SHA, "PDF digest")
    pdf = PdfReader(path)
    for fig,(page,size,widths,heights,(left,right,y)) in LAYOUT.items():
        im, = [i.image for i in pdf.pages[page-1].images if i.image.size==size]
        a = np.asarray(im,dtype=float)
        require(a.shape==(size[1],size[0],3),"Expected RGB")
        # Take medians away from the border ticks at both ends of the palette.
        palette = []
        for i in range(64):
            x = round(left+(right-left)*(i+.5)/64)
            palette.append(np.median(a[y-2:y+3,x-2:x+3],axis=(0,1)))
        palette = np.array(palette)
        require(len(np.unique(palette,axis=0))==64,"Ambiguous palette")
        for letter,(xmin,xmax) in zip("AB",widths):
            x = np.rint(xmin+(xmax-xmin)*(np.arange(50)+.5)/50).astype(int)
            for row,(ymin,ymax) in enumerate(heights,1):
                y = np.rint(ymax-(ymax-ymin)*(np.arange(50)+.5)/50).astype(int)
                pixels = np.median([a[y[:,None]+v,x+u] for v in (-1,0,1)
                                    for u in (-1,0,1)],axis=0)
                colors = np.argmin(((pixels[:,:,None,:]-palette)**2).sum(axis=3),axis=2)
                yield f"{fig}{letter}{row}",colors


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    panels = list(samples(args.pdf))
    with args.output.open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["panel","row",*(f"col{j}" for j in range(50))])
        for name,colors in panels:
            print(name,colors.min(),colors.max(),round(float(colors.mean()),2))
            for i,row in enumerate(colors):
                writer.writerow([name,i,*row])
    print(hashlib.sha256(args.output.read_bytes()).hexdigest())
