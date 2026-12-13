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


def trace(paths, axis_id, curve_id, low, high, grid):
    # Axis stroke at index 9, labelled upper limit at bottom of item list.
    # For pressures the first labelled tick is above the lower frame edge.
    axes=paths[axis_id]["items"]
    _,start,end=axes[9]
    _,_,top=axes[-1]
    _,_,zero=axes[11 if axis_id in (31,122) else 10]
    curve=paths[curve_id]["items"]
    points=[curve[0][1]]+[q[2] for q in curve]
    x,y=np.asarray([(p.x,p.y) for p in points]).T
    t=800*(x-start.x)/(end.x-start.x)
    value=low+(high-low)*(zero.y-y)/(zero.y-top.y)
    if not (all(q[0]=="l" for q in curve) and np.all(np.diff(t)>0)
            and abs(t[0])<.1 and t[-1]>800):
        raise ValueError(f"Unexpected path {curve_id}: {t}")
    print("AXIS",axis_id,curve_id,len(t),start.x,end.x,zero.y,top.y,min(value),max(value))
    return np.interp(grid,t,value)


if __name__=="__main__":
    path=Path(sys.argv[1])
    download(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!="5889d542e1dc67755dc136362541a067f6d832f5b8fbad5cb00727c5a2f42a4f":
        raise ValueError("Recheck page layout and path IDs for this PDF")
    with fitz.open(path) as doc:
        paths=doc[5].get_drawings()
        from base64 import b64encode
        for ix,box in enumerate([(298,163,555,204),(295,205,560,241),(308,483,420,560),(42,373,291,447)]):
            img=doc[3].get_pixmap(matrix=fitz.Matrix(5,5),clip=fitz.Rect(*box),colorspace=fitz.csGRAY)
            src=np.frombuffer(img.samples,np.uint8)
            img=fitz.Pixmap(fitz.csGRAY,img.width,img.height,np.where(src>180,255,0).astype(np.uint8).tobytes(),0)
            print("TICK",ix,b64encode(img.tobytes()).decode())
    grid=np.arange(0,800,8)
    out=np.column_stack((grid,trace(paths,434,436,40,130,grid),
                         trace(paths,281,283,40,130,grid),
                         trace(paths,122,123,0,140,grid),
                         trace(paths,31,35,0,30,grid)))
    np.savetxt(sys.argv[2],out,fmt=["%d"]+["%.10f"]*4,delimiter=",",
               comments="",header="ms,LV,RV,PL,PR")
    for row in out[::5]: print("SAMPLE",*row)
