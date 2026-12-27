"""Extract Figure 7 left-column scatter support as vertical runs (no solver).

Adapted from Zenker, Rubin & Clermont 2007 (CC BY, doi:10.1371/journal.pcbi.0030204.g007).
"""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np
from pypdf import PdfReader

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from spec import PDF_SHA, require

JPEG = "4b6686f2542db48a0b7cdc5f8cf9ca10bf8f35afd65c3d3183057f356adca650"
BOXES = ((80,600,45,515),(75,600,680,1140),(70,580,1320,1760))


def extract(path,output):
    require(sha256(path.read_bytes()).hexdigest()==PDF_SHA,"Article digest")
    page = PdfReader(path).pages[8]
    im, = [x for x in page.images if x.image.size==(1297,1877)]
    require(sha256(im.data).hexdigest()==JPEG,"Embedded image digest")
    colored = np.ptp(np.asarray(im.image,dtype=int),axis=2)>=65
    with output.open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["panel","x","first_y","end_y_exclusive"])
        for label,(left,right,top,bottom) in zip("ABC",BOXES):
            mask = colored[top:bottom,left:right]
            print(label,int(mask.sum()))
            for x,col in enumerate(mask.T,left):
                edges = np.flatnonzero(np.diff(np.r_[0,col,0]))+top
                for low,high in edges.reshape(-1,2):
                    writer.writerow([label,x,low,high])
    print(sha256(output.read_bytes()).hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    extract(args.pdf,args.output)
