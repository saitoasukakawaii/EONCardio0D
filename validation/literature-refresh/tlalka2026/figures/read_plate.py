"""Read only the three pinned original TIFFs, without plotting or curve fitting."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import correlate

from calibration import (PLATES,BOXES,PV_BOX,VOL,PRESS,NAMES,axes,abscissa,indices)

# Bounds include the legend frame and its anti-aliased margin.
LEGENDS = {
    3:((1290,306,1937,438),(1290,1144,1950,1276),(1290,1981,1922,2113)),
    6:((1528,55,2151,182),(1514,461,2151,589),(1541,869,2151,997)),
    7:((1824,55,2142,183),(1801,460,2142,587),(1826,867,2142,994))
}


def plate(path,n):
    w,h,size,digest = PLATES[n]
    if Path(path).stat().st_size!=size:
        raise ValueError(f"expected Figure {n} at original size")
    raw = Path(path).read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError(f"expected PLOS Figure {n} TIFF")
    with Image.open(BytesIO(raw)) as pic:
        if pic.format!="TIFF" or pic.size!=(w,h) or pic.n_frames!=1:
            raise ValueError("image layout changed")
        image = np.asarray(pic.convert("RGB"),dtype=np.int16)
    for c,box in enumerate(BOXES[n]):
        ticks(image,box,*axes(n,c))
    if n==3:
        ticks(image,PV_BOX,VOL,PRESS)
    return image


def tick_centers(mask):
    edges = np.flatnonzero(np.diff(np.r_[0,mask,0]))
    return (edges[::2]+edges[1::2]-1)/2


def ticks(im,box,xaxis,yaxis):
    x,y,b,r = box
    xt = (im[b+3:b+11,x:r].max(2)<90).sum(0)>=6
    yt = (im[y:b,x-9:x-2].max(2)<90).sum(1)>=5
    if not (np.array_equal(tick_centers(xt)+x,xaxis.pixels) and
            np.array_equal(tick_centers(yt)+y,yaxis.pixels)):
        raise ValueError("image scale or axis coordinates changed")


def masks(rgb,cut=28):
    r,g,b = rgb.transpose(2,0,1)
    return dict(purple=(r-g>cut)&(b-r>cut)&(g<135),
                pink=(np.minimum(r,b)-g>cut)&(abs(r-b)<12)&(g>104),
                green=(g-r>2*cut)&(g-b>2*cut))


def loops(im,cut=28):
    x,y,b,r = PV_BOX
    area = im[y+4:b-4,x+4:r-4]
    for name,mask in masks(area,cut).items():
        if name!="pink":
            i,j = np.nonzero(mask)
            yield name,np.column_stack((j+x+4,i+y+4))


def read_line(mask,col,top,bottom):
    # Use the nominal column. An endpoint can start one or two pixels
    # inside it. Use the closest available column up to two pixels away.
    center = round(col)
    for k in sorted(range(center-2,center+3),key=lambda x:abs(x-col)):
        rows = np.flatnonzero(mask[top:bottom,k])+top
        if len(rows):
            if rows[-1]-rows[0]>25:
                raise ValueError("ambiguous line or legend")
            return k,float(np.median(rows)),len(rows)
    return None,None,0


def read_dot(mask,col,top,bottom):
    # 6.5 px radius disk inside a 14 px printed point. Search ±7 px
    # horizontally and the entire panel vertically, independent of the
    # reference CSVs. Reject all incomplete disks and thin line segments.
    x = round(col)
    block = mask[top:bottom,x-15:x+16].astype(np.int16)
    v,u = np.mgrid[-7:8,-7:8]
    disk = (u*u+v*v<=6.5**2).astype(np.int16)
    hits = correlate(block,disk,mode="constant")[:,8:-8]
    best = int(hits.max())
    if best!=disk.sum():
        return None,None,best
    i,j = np.where(hits==best)
    if np.ptp(i)>3 or np.ptp(j)>3:
        raise ValueError("ambiguous point")
    return x-7+float(j.mean()),top+float(i.mean()),best


def marks(im,n,cut=28):
    inks = masks(im,cut)
    for x,y,r,b in LEGENDS[n]:
        for mask in inks.values():
            mask[y:b+1,x:r+1] = False
    for c,(box,key) in enumerate(zip(BOXES[n],NAMES)):
        _,y,b,_ = box
        xaxis,yaxis = axes(n,c)
        read = read_line if n==3 else read_dot
        for ink in (("purple","pink") if n==7 else ("purple",)):
            for k in indices(n):
                time = abscissa(n,k)
                x0 = xaxis.pixel(time)
                x,z,count = read(inks[ink],x0,y+1,b-1)
                yield dict(figure=n,channel=key,ink=ink,window=k,time_s=time,
                           x_px=x,y_px=z,pixels=count,
                           reading=None if x is None else yaxis.value(z),
                           two_pixels=2/abs(yaxis.scale))
