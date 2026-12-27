"""Read fixed locations in the PLOS PDF. Does not import a solver or use its output.

Source Zenker, Rubin & Clermont (2007), doi:10.1371/journal.pcbi.0030204,
CC BY. Derived coordinates only. Pixel positions have their origin at upper left.
"""
import argparse
import csv
from hashlib import sha256
from pathlib import Path

import numpy as np
from pypdf import PdfReader

from spec import CHANNELS, PDF_SHA, SERIES, TRANSIENT, readings


def panel(pdf, page, size):
    im, = [x.image for x in pdf.pages[page-1].images if x.image.size==size]
    return np.asarray(im, dtype=float)


def strokes(a, x, lo, hi, threshold=155):
    ids = np.flatnonzero(a[lo:hi,x]<threshold)+lo
    if not ids.size:
        raise ValueError(f"No identifiable stroke at pixel {x}")
    groups = np.split(ids, np.where(np.diff(ids)>1)[0]+1)
    return [(float(np.average(g,weights=255-a[g,x])),len(g)) for g in groups]


def center(a, x, lo, hi):
    # Dotted lines require several columns. Suppress white JPEG background.
    y = np.arange(lo,hi)
    strip = a[lo:hi,x-5:x+6]
    # Vertical time ticks at multiples of 500 s extend into the lowest
    # pressure trace. Their columns are substantially taller than a dash.
    if lo==277:
        strip = strip[:,(strip<219).sum(axis=0)<6]
    weights = np.maximum(219-strip,0).sum(axis=1)
    if weights.sum()<30:
        raise ValueError(f"Indistinct dashes at {x} rows {lo}..{hi}")
    return float(np.average(y,weights=weights))


def read(path):
    if sha256(path.read_bytes()).hexdigest()!=PDF_SHA:
        raise ValueError("Unreviewed layout. Expected the PLOS printable PDF.")
    pdf = PdfReader(path)
    starling = panel(pdf,4,(1397,618))
    for pv in range(11,34):
        x = round(125.5+(1383.5-125.5)*pv/40)
        # Restrict the upper curve to the area above its right-end label.
        segments = strokes(starling,x,0,542)
        if pv==33:
            segments = [(y,w) for y,w in segments if not 36<y<54]
        if len(segments)!=6:
            raise ValueError(f"Ambiguous Starling curves at {pv}: {segments}")
        for name,(y,_) in zip(SERIES,reversed(segments)):
            yield 3,name,pv,(561-y)*45/(561-8),x,y

    fluid = panel(pdf,4,(931,313))
    for t in range(100,3600,100):
        if t in (600,1500,1600,2000,2100,3000):
            continue
        x = round(26+(913.5-26)*t/4000)
        # Exclude legend, annotations, axes and the four vertical timing rules.
        pulse = (96,127) if t<600 or t>3000 else (10,27) if 1600<t<2000 else (32,126)
        for name,(lo,hi) in zip(CHANNELS,[(172,213),(277,295),pulse,(216,260)]):
            y = center(fluid,x,lo,hi)
            yield 4,name,t,(295-y)*180/(295-5.5),x,y

    transient = panel(pdf,13,(932,356))
    for t in TRANSIENT:
        x = round(41+(924.5-41)*t/45)
        y = strokes(transient,x,48,150,183)[-1][0]
        yield 8,"SV_ml",t,5+(317.5-y)*25/(317.5-5),x,y

    pressure = panel(pdf,13,(671,579))
    for v in range(5,51,5):
        x = round(46.5+(661.5-46.5)*v/50)
        # At the last tick the curve ends at the inner edge of the axis.
        x = min(x,661)
        y = max(strokes(pressure,x,36,500),key=lambda pair:pair[1])[0]
        yield 9,"P_mmHg",v,-5+(535-y)*40/(535-5.5),x,y


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    rows = list(read(args.pdf))
    if len(rows)!=279:
        raise ValueError("Unexpected number of readings")
    with args.output.open("x",encoding="utf8",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["figure","series","input","reading","column_px","row_px"])
        for fig,name,abscissa,ordinate,x,y in rows:
            writer.writerow([fig,name,abscissa,f"{ordinate:.6f}",x,f"{y:.6f}"])
    print(len(readings(args.output)),sha256(args.output.read_bytes()).hexdigest())


if __name__=="__main__":
    main()
