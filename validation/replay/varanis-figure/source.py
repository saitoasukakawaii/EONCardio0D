"""Locate Fig. 13 and report geometric calibration data only. No page redistribution."""
import hashlib
import sys
import os
from pathlib import Path
import urllib.request
from collections import Counter
import pymupdf as fitz
import numpy as np

TMP = Path(os.environ.get("RUNNER_TEMP", "results/varanis-figure"))
PDF = "https://link.springer.com/content/pdf/10.1007/s11517-026-03638-5.pdf"
FIG = "https://media.springernature.com/{}/springer-static/image/art%3A10.1007%2Fs11517-026-03638-5/MediaObjects/11517_2026_3638_Fig13_HTML.png"


def get(url, file):
    path = TMP / file
    if not path.exists():
        TMP.mkdir(exist_ok=True,parents=True)
        req=urllib.request.Request(url, headers={"User-Agent":"EONCardio0D/1.0 (figure analysis, DOI 10.1007/s11517-026-03638-5)"})
        with urllib.request.urlopen(req,timeout=20) as response:
            data=response.read(25000000)
            if not data.startswith((b"%PDF",b"\x89PNG",b"\xff\xd8")):
                raise ValueError("Unexpected figure format")
        path.write_bytes(data)
    print("SOURCE",file,hashlib.sha256(path.read_bytes()).hexdigest(),flush=True,file=sys.stderr)
    return path


def source():
    try:
        path=get(PDF,"varanis.pdf")
        doc=fitz.open(path)
        page=doc[14]
        assert "pulmonary" in page.get_text().lower()
        return doc
    except Exception as e:
        print("PDF unavailable:",e)
    for width in ("full","lw1200","lw685"):
        try:
            return fitz.Pixmap(str(get(FIG.format(width),"fig13-"+width+".png")))
        except Exception as e:
            print(width,e)
    raise ValueError("Use the publisher's PDF locally in results/varanis-figure/varanis.pdf")


def pixels(pix):
    q=fitz.Pixmap(fitz.csRGB,pix)
    return np.frombuffer(q.samples,dtype=np.uint8).reshape(q.height,q.width,q.n)[:,:,:3].copy()


def describe(arr):
    print("RASTER",arr.shape)
    r,g,b=arr.astype(int).transpose(2,0,1)
    gray=(arr.max(2).astype(int)-arr.min(2)<9)&(r<155)
    for i in (0,1):
        counts=gray.sum(i)
        print("AXES",i,[(int(k),int(counts[k])) for k in counts.argsort()[:-23:-1]])
    colors=Counter(map(tuple,arr[abs(b-r)>40].astype(int).tolist()))
    print("COLORS",colors.most_common(9))


if __name__=="__main__":
    doc=source()
    if isinstance(doc,fitz.Document):
        page=doc[14]
        print("PAGE",page.rect,page.get_images()[:10])
        for d in page.get_drawings():
            if len(d["items"])>16:
                print("PATH",len(d["items"]),d["rect"],d["color"])
        print("TICKS",[(round(x,2),round(y,2),w) for x,y,_,_,w,*_ in page.get_text("words") if w.replace(".","").isdigit()][:75])
        for im in page.get_images():
            if im[2]>500 and im[3]>300:
                describe(pixels(fitz.Pixmap(doc,im[0])))
    else:
        describe(pixels(doc))
