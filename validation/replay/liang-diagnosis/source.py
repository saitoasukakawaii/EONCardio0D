"""Read the publisher PDF privately. Do not republish pages or raw images."""
import hashlib
from pathlib import Path
import sys
import urllib.request
import fitz
import numpy as np

URL="https://www.jstage.jst.go.jp/article/jsmec/48/4/48_4_484/_pdf"


def download(path):
    if not path.exists():
        req=urllib.request.Request(URL, headers={"User-Agent":"EONCardio0D/1.0 (literature verification, DOI 10.1299/jsmec.48.484)"})
        with urllib.request.urlopen(req,timeout=35) as stream:
            data=stream.read(12_000_000)
        if not data.startswith(b"%PDF") or len(data)>=12_000_000:
            raise ValueError("Missing or oversized J-STAGE PDF")
        path.write_bytes(data)
    print("SOURCE_SHA256",hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)


def inspect(doc):
    for i in [3,5]:
        page=doc[i]
        print("PAGE",i+1,page.rect,len(page.get_drawings()))
        for info in page.get_image_info()[:25]:
            print("IMG",info["width"],info["height"],*[round(n,2) for n in info["bbox"]])
    page=doc[5]
    for i,p in enumerate(page.get_drawings()):
        x,y,x2,y2=p["rect"]
        if y<=330 and (x2-x>=50 or y2-y>=46 or len(p["items"])>45):
            print("VEC",i,tuple(round(c,2) for c in p["rect"]),p["type"],p["width"],p["dashes"],len(p["items"]),str(p["items"][0])[:120])
    for word in page.get_text("words"):
        if word[1]<329 and len(word[4])<6:
            print("WORD",tuple(round(c,2) for c in word[:4]),word[4])
    for word in doc[3].get_text("words"):
        if word[1]<190 and word[0]>290:
            print("VAL",tuple(round(c,2) for c in word[:4]),word[4])
    pix=page.get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csGRAY)
    arr=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)<160
    for y1,y2 in [(70,310),(353,559)]:
        cropped=arr[2*y1:2*y2,:]
        for axis in [0,1]:
            hist=cropped.sum(axis=axis)
            peaks=sorted(np.argsort(hist)[-18:])
            print("HIST",y1,axis,[(float(k)/2+(0 if axis==0 else y1),int(hist[k])) for k in peaks])


if __name__=="__main__":
    path=Path(sys.argv[1])
    download(path)
    with fitz.open(path) as doc:
        inspect(doc)
