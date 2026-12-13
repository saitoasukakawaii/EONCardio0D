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
    from base64 import b64encode
    page=doc[5]
    drawings=page.get_drawings()
    for i in (31,122,281,434):
        parts=drawings[i]["items"]
        print("TICKS",i,[(round(a.x,2),round(a.y,2),round(b.x,2),round(b.y,2)) for tag,a,b in parts if tag=="l"])
    # Small numeric tick marks and parameter cells for transcription checks
    for ix,(pageid,box) in enumerate([(5,(150,181,291,192)),(5,(138,78,151,184)),(5,(317,78,332,183)),
                                       (5,(158,341,291,351)),(5,(142,245,158,344)),
                                       (3,(350,94,530,158)),(3,(350,172,530,224))]):
        img=doc[pageid].get_pixmap(matrix=fitz.Matrix(6,6),clip=fitz.Rect(*box),colorspace=fitz.csGRAY)
        src=np.frombuffer(img.samples,np.uint8)
        img=fitz.Pixmap(fitz.csGRAY,img.width,img.height,np.where(src>180,255,0).astype(np.uint8).tobytes(),0)
        print("TICK",ix,b64encode(img.tobytes()).decode())
    for i in (35,123,283,436):
        path=drawings[i]["items"]
        print("PTS",i,[(round(a.x,2),round(a.y,2)) for tag,a,b in path[:7]],[(round(b.x,2),round(b.y,2)) for tag,a,b in path[-6:]])


if __name__=="__main__":
    path=Path(sys.argv[1])
    download(path)
    with fitz.open(path) as doc:
        inspect(doc)
