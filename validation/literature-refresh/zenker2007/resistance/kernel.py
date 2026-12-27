"""Local Gaussian KDE on a Cartesian grid with widely separated volume planes."""
from functools import lru_cache
import math

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist

from trial import require


def profile(c,r,dt):
    # The full 51^3 grid sets the rank even though four small-volume
    # planes are unavailable. No kth-neighbor ball reaches another plane.
    points = np.stack(np.meshgrid(c,r,indexing="ij"),axis=-1).reshape(-1,2)
    k = round(math.sqrt(51**3))
    radii = cKDTree(points).query(points,k=[k+1])[0][:,0]
    require(k==364 and radii.max()<dt,"Check cross-plane neighbors")
    indices = [0,25,1274,1300,2500,2600]
    for i in indices:
        full = np.linalg.norm(points-points[i],axis=1)
        require(abs(np.partition(full,k)[k]-radii[i])<1e-12,"Neighbor rank")
    return cdist(points,points,metric="sqeuclidean"),radii/radii.mean()


def verify(axes,weights,width,density,excluded):
    coords = np.stack(np.meshgrid(*axes,indexing="ij"),axis=-1).reshape(-1,3)
    sigma = np.tile(width,len(axes[0]))
    w = weights.ravel()
    errors = []
    for i in (0,len(width)-1,w.size//2,w.size-len(width),w.size-1,int(w.argmax())):
        d2 = np.sum((coords-coords[i])**2,axis=1)
        terms = w*np.exp(-.5*d2/sigma**2)/(math.sqrt(2*math.pi)*sigma)**3
        ref = math.fsum(terms)
        terms[i] = 0
        leave = math.fsum(terms)/(1-w[i])
        errors.extend([abs(ref/density.flat[i]-1),abs(leave/excluded.flat[i]-1)])
    require(max(errors)<1e-9,"Explicit 3D kernel evaluation")
    return float(max(errors))


def local(axes,weights):
    t,c,r = axes
    dt = np.diff(t).min()
    lower = min(float(np.diff(c).min()),float(np.diff(r).min()))
    dist,scale = profile(c,r,dt)
    w = weights.reshape(len(t),-1)
    require(abs(w.sum()-1)<1e-12 and np.all((w>=0)&(w<1)),"First posterior mass")
    # Rows are source kernels. The third dimension still contributes to
    # the normalization when off-plane terms underflow in double precision.
    def mix(bw,exclude):
        sigma = scale*bw
        require(math.exp(-.5*(dt/sigma.max())**2)==0,"Kernel overlaps volume planes")
        kernel = dist*(-.5/sigma**2)[:,None]
        np.exp(kernel,out=kernel)
        kernel /= ((math.sqrt(2*math.pi)*sigma)**3)[:,None]
        if exclude:
            np.fill_diagonal(kernel,0.)
            return (w@kernel)/(1-w)
        return w@kernel

    @lru_cache(maxsize=None)
    def loss(log_bw):
        out = mix(math.exp(log_bw),True)
        require(np.all(out>0) and np.isfinite(out).all(),"Invalid leave-one-out density")
        return float(-np.sum(w*np.log(out)))

    lo = math.log(lower)
    # Every leave-one-out mixture is bounded by the highest component
    # peak. Beyond this scale, even that bound loses to the lower endpoint.
    hi = loss(lo)/3-math.log(math.sqrt(2*math.pi)*float(scale.min()))
    require(lo<hi and math.exp(hi)<np.ptp(t),"Kernel bandwidth bracket")
    grid = np.linspace(lo,hi,17)
    values = list(map(loss,grid))
    choices = [lo,hi]
    for i in range(1,len(grid)-1):
        if values[i]<=min(values[i-1],values[i+1]):
            opt = minimize_scalar(loss,bounds=(grid[i-1],grid[i+1]),method="bounded",
                                  options={"xatol":1e-9})
            require(opt.success,opt.message)
            choices.append(opt.x)
    if min(values)==values[0]:
        opt = minimize_scalar(loss,bounds=(lo,grid[1]),method="bounded",
                              options={"xatol":1e-9})
        require(opt.success,opt.message)
        choices.append(opt.x)
    best = min(choices,key=loss)
    bw = math.exp(best)
    density = mix(bw,False)
    excluded = mix(bw,True)
    error = verify(axes,w,scale*bw,density,excluded)
    report = dict(relative=[float(scale.min()),float(scale.max())],minimum=lower,
                  bandwidth=bw,upper=math.exp(hi),loss=loss(best),
                  relative_error=error,ranks=364,loss_at_bounds=[values[0],values[-1]])
    return density.reshape(weights.shape),report
