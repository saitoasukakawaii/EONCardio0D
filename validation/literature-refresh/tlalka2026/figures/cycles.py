"""Long-run PV recordings and comparison with pressure-state quadrature."""
from math import fsum
import subprocess

import numpy as np

from geometry import compare,path_gap,occlusion
from pressure_loops import ANCHORS
from spec import require

HZ = (2000,4000,8000,16000)
JOULE = 133.322e-6
FIELDS = ("anchor_s,beat,t_s,phase,lv_ml,lv_mmhg,av_ml_s,mv_ml_s,av_ml,mv_ml,"
          "ao_mmhg,upper_ml,lower_ml,upper_mmhg,lower_mmhg")


def simulate(exe,root):
    for hz in HZ:
        with (root/f"{hz}.csv").open("xb") as file:
            subprocess.run([exe,"loops","source","0",str(hz)],stdout=file,check=True)


def load(path,hz):
    with path.open(encoding="ascii") as f:
        require(f.readline().rstrip()==FIELDS,"PV channels")
        a = np.loadtxt(f,delimiter=",")
    require(a.shape[1]==15 and np.isfinite(a).all(),"invalid loop state")
    require(set(a[:,0])==set(ANCHORS),"missing or extra anchors")
    result = {}
    for at in ANCHORS:
        z = a[a[:,0]==at]
        _,idx,t,phase,v,p,_,_,av,mv = z[:,:10].T
        period = t[-1]-t[0]
        require(at<=t[0]<at+2 and .5<period<2 and np.all(idx==idx[0]),"wrong beat")
        require(phase[0]==0 and phase[-1]==1 and np.all(np.diff(phase)>0) and
                abs((t-t[0])/period-phase).max()<1e-11,"incomplete trajectory")
        require(abs(np.diff(t)[1:-1]*hz-1).max()<1e-8 and
                np.diff(t).max()*hz<1+1e-8,"grid spacing")
        require(abs(v-v[0]-mv+av).max()<1e-8 and av[0]==mv[0]==0,"valve balance")
        result[at] = z
    return result


def measure(z,hz):
    anchor,idx,t,phase,v,p,av,mv,q_av,q_mv = z[:,:10].T
    flux = p*(av-mv)
    work = -fsum((p[1:]+p[:-1])/2*np.diff(v))*JOULE
    return dict(hz=hz,anchor=int(anchor[0]),beat=int(idx[0]),start=t[0],period=t[-1]-t[0],
                n=len(z),dv=v[-1]-v[0],dp=p[-1]-p[0],v_min=v.min(),v_max=v.max(),
                p_min=p.min(),p_max=p.max(),av_ml=q_av[-1],mv_ml=q_mv[-1],
                work_j=work,closure_j=JOULE*(p[0]+p[-1])/2*(v[-1]-v[0]),
                work_flux_j=JOULE*fsum(np.diff(t)*(flux[1:]+flux[:-1])/2),
                residual_ml=abs(v-v[0]-q_mv+q_av).max())


def preview(z):
    """Retain extrema and every eighth state for the offline display only."""
    keep = np.r_[0:len(z):8,len(z)-1,z[:,4:8].argmin(0),z[:,4:8].argmax(0)]
    return z[np.unique(keep),:10]


def write_preview(path,data):
    with path.open("x",encoding="ascii",newline="") as f:
        header = ",".join(FIELDS.split(",")[:10])
        np.savetxt(f,np.vstack([preview(data[k]) for k in ANCHORS]),delimiter=",",
                   fmt=("%d","%d","%.11f","%.10g","%.10g","%.10g","%.9g","%.9g","%.9g","%.9g"),
                   header=header,comments="")


def trials(folder,reference,inks,output):
    native = {hz:load(folder/f"{hz}.csv",hz) for hz in HZ}
    write_preview(output/"preview.csv",native[8000])
    summary,shape,check = [],[],[]
    with np.load(reference,allow_pickle=False) as ref:
        for at in ANCHORS:
            z = native[8000][at]
            loop = z[:,4:6]
            rp = ref[f"loop{at}"]
            index,w8,w16 = ref[f"info{at}"]
            require(index==z[0,1] and rp.shape==(8193,3),"wrong pressure beat")
            phase = np.linspace(0,1,len(rp))
            delta = np.column_stack([np.interp(phase,z[:,3],q) for q in loop.T])-rp[:,1:]
            check.append(dict(anchor=at,beat=int(index),start=rp[0,0],
                              period=rp[-1,0]-rp[0,0],work8_j=w8*JOULE,work16_j=w16*JOULE,
                              volume_error_ml=abs(delta[:,0]).max(),
                              pressure_error_mmhg=abs(delta[:,1]).max(),
                              preview_gap=path_gap(preview(z)[:,4:6],loop)))
            for hz in HZ:
                trace = native[hz][at]
                info = measure(trace,hz)
                info["gap"] = 0. if hz==8000 else path_gap(trace[:,4:6],loop)
                info["gauss_delta_j"] = info["work_j"]-w16*JOULE
                summary.append(info)
            for key,pixels in inks.items():
                other = inks["green" if key=="purple" else "purple"]
                match = compare(loop,pixels)
                ok = all(x["fraction"]>=.90 for x in match.values())
                shape.append(dict(anchor=at,ink=key,match=ok,**match,
                                  **occlusion(loop,pixels,other)))
    return dict(loops=summary,contours=shape,pressure=check)
