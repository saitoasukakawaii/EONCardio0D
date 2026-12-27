"""Bidirectional PV contour checks in 1 mL by 1 mmHg coordinates."""
import numpy as np
from scipy.spatial import cKDTree

from calibration import VOL,PRESS

ARC_SAMPLES = 10000


def segments(query,vertices):
    """Exact minimum over line segments, including repeated vertices.

    A nearest-vertex bound lets us skip blocks whose bounding rectangle
    cannot improve that bound. Do not join the last vertex to the first.
    """
    query,vertices = (np.asarray(z,dtype=float) for z in (query,vertices))
    if any(z.ndim!=2 or z.shape[1]!=2 or len(z)<1 or not np.isfinite(z).all()
           for z in (vertices,query)):
        raise ValueError("expected finite pairs of coordinates")
    best = cKDTree(vertices).query(query)[0]**2
    for k in range(0,len(vertices)-1,64):
        block = vertices[k:k+65]
        gap = np.maximum(0,np.maximum(query-block.max(0),block.min(0)-query))
        selected = np.flatnonzero((gap*gap).sum(1)<best)
        if not len(selected):
            continue
        x,y = block[:-1].T
        u,v = np.diff(block,axis=0).T
        length2 = u*u+v*v
        # A zero length segment projects to either endpoint.
        length2[length2==0] = 1.
        for a in range(0,len(selected),1024):
            ids = selected[a:a+1024]
            dx,dy = query[ids,0,None]-x,query[ids,1,None]-y
            t = np.clip((dx*u+dy*v)/length2,0.,1.)
            d2 = (dx-u*t)**2+(dy-v*t)**2
            best[ids] = np.minimum(best[ids],d2.min(1))
    return np.sqrt(best)


def resample(path,n=ARC_SAMPLES):
    """Take midpoints of n equal arc-length intervals once each."""
    edges = np.diff(path,axis=0)
    length = np.r_[0,np.cumsum(np.hypot(*edges.T))]
    keep = np.r_[True,np.diff(length)>0]
    if n<1 or length[-1]<=0:
        raise ValueError("empty path")
    pos = (np.arange(n)+.5)*length[-1]/n
    return np.column_stack([np.interp(pos,length[keep],a[keep]) for a in path.T])


def coords(ink):
    x,y = ink.T
    return np.column_stack((VOL.value(x),PRESS.value(y)))


def statistics(distances):
    q = np.percentile(distances,[50,95,100])
    return dict(count=len(distances),within=int((distances<=1).sum()),
                fraction=float((distances<=1).mean()),
                median=float(q[0]),p95=float(q[1]),maximum=float(q[2]))


def compare(curve,pixels):
    arc = resample(curve)
    cloud = coords(pixels)
    return {"ink_to_path":statistics(segments(cloud,curve)),
            "path_to_ink":statistics(cKDTree(cloud).query(arc)[0])}


def path_gap(a,b):
    # An estimated symmetric Hausdorff distance using a fixed arc grid.
    return max(float(segments(resample(i),j).max()) for i,j in ((a,b),(b,a)))


def occlusion(curve,ink,other):
    samples = resample(curve)
    deficit = cKDTree(coords(ink)).query(samples)[0]>1
    near = cKDTree(coords(other)).query(samples)[0]<=1
    return dict(missing=int(deficit.sum()),near_other=int((deficit & near).sum()),
                still_missing=int((deficit & ~near).sum()))
