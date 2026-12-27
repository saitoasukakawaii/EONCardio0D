"""Observable definitions shared by the native and pressure-state trials."""
from dataclasses import dataclass
import numpy as np

from spec import LIMIT, NAMES, PRINTED, ROUND, TARGET, loss, require


def samples(directory,n):
    data = np.loadtxt(directory/f"samples-{n}.csv",delimiter=",",skiprows=1).T
    expected = np.linspace(220,740,n)
    expected = expected[expected<=700]
    require(data.shape==(4,len(expected)) and np.isfinite(data).all() and
            abs(data[0]-expected).max()<3e-13 and np.all(data[3]>0),"digital time grid")
    return data


def turns(signal):
    delta = np.diff(signal)
    require(np.all(delta!=0),"sample plateau, define a tie policy before scoring")
    hi, = np.nonzero((delta[:-1]>0)&(delta[1:]<0))
    lo, = np.nonzero((delta[:-1]<0)&(delta[1:]>0))
    require(len(hi)>0 and len(lo)>0 and abs(len(hi)-len(lo))<=1,"peak and trough count")
    return hi+1,lo+1


def average(markers,data):
    # Inclusive endpoints and each series' own first marker, as in iter.jl.
    require(len(markers)==len(data)>0 and np.all(np.diff(markers)>0),"invalid marker sequence")
    starts = markers[0]+30*np.arange(16)
    selected = (markers>=starts[:,None]) & (markers<=starts[:,None]+30)
    n = selected.sum(axis=1)
    require(np.all(n>0) and data[0]>0,"empty window or reference value")
    t = np.array([markers[group].mean() for group in selected])
    v = data/data[0]
    y = np.array([v[group].mean() for group in selected])
    require(np.isfinite(y).all(),"non-finite relative change")
    return t,y,n


@dataclass
class Measures:
    time: np.ndarray
    value: np.ndarray
    n: np.ndarray
    initial: list
    extras: dict

    @classmethod
    def build(cls,channels,**extras):
        t,y,n = [np.stack(x) for x in zip(*(average(*pair) for pair in channels))]
        return cls(t,y,n,[pair[1][0] for pair in channels],extras)

    def amplitudes(self):
        return [float(f(v)) for f,v in zip((max,min,min),self.value)]

    def peaks(self):
        return [int(f(v)) for f,v in zip((np.argmax,np.argmin,np.argmin),self.value)]

    def objective(self):
        h,_,v = self.peaks()
        return loss(self.amplitudes()+[self.time[0,h],self.time[2,v]],(*TARGET[:3],505,505))

    def compare(self,setting,archive):
        columns = self.peaks()
        for j,key in enumerate(NAMES):
            ref = np.asarray(archive[setting][j])
            error = self.value[j,:15]-ref
            require(len(ref)==15 and np.isfinite(error).all(),"reference length")
            worst = int(abs(error).argmax())
            diff = self.amplitudes()[j]-PRINTED[setting][j]
            yield dict(channel=key,passed=int(sum(abs(error)<=LIMIT)),
                       max_error=float(abs(error[worst])),worst=worst,
                       rmse=float(np.sqrt(np.mean(error**2))),bias=float(error.mean()),
                       first=float(self.initial[j]),peak=columns[j],
                       time_s=float(self.time[j,columns[j]]),amplitude=self.amplitudes()[j],
                       table_error=float(diff),engineering=int(abs(diff)<=LIMIT),
                       printed=int(abs(diff)<=ROUND))

    def records(self,setting,name):
        for j,key in enumerate(NAMES):
            for i in range(16):
                yield dict(setting=setting,mode=name,channel=key,window=i,
                           time_s=float(self.time[j,i]),relative=float(self.value[j,i]),
                           n=int(self.n[j,i]))


def digital(data,following=False):
    t,v,p,h = data
    vmax,vmin = turns(v)
    pmax,pmin = turns(p)
    extras = dict(lv_max=len(vmax),lv_min=len(vmin),ao_max=len(pmax),ao_min=len(pmin),
                  first_vmax_s=float(t[vmax[0]]),first_vmin_s=float(t[vmin[0]]),
                  first_pmax_s=float(t[pmax[0]]),first_pmin_s=float(t[pmin[0]]))
    if following and vmin[0]<vmax[0]:
        vmin = vmin[1:]
    m = min(len(vmax),len(vmin))
    vmax,vmin = vmax[:m],vmin[:m]
    if following:
        require(np.all(vmin>vmax) and np.all(vmin[:-1]<vmax[1:]),"peak order")
    k = min(len(pmax),len(pmin))
    # Equality selects the minimum times for arterial pressure.
    pt = t[pmax] if len(pmax)<len(pmin) else t[pmin]
    sv = v[vmax]-v[vmin]
    hr = 60/h[vmax]
    ap = (p[pmax[:k]]+2*p[pmin[:k]])/3
    return Measures.build([(t[vmax],hr),(pt,ap),(t[vmax],sv)],**extras)


def per_beat(data,net):
    complete = data[data["t_s"]>=220]
    mid = complete["t_s"]+.5*complete["period_s"]
    p = complete["ao_mean"] if net else (2*complete["ao_min"]+complete["ao_max"])/3
    sv = complete["av_ml"] if net else complete["lv_max"]-complete["lv_min"]
    return Measures.build([(mid,60/complete["period_s"]),(mid,p),(mid,sv)])


def phase_cases(data,setting,archive):
    for i in range(20):
        offset = .05*i*data[3,0]
        subset = data[:,data[0]>=220+offset]
        series = digital(subset)
        row = dict(setting=setting,index=i,skip_s=float(offset),
                   first_s=subset[0,0],**series.extras)
        for score in series.compare(setting,archive):
            key = score["channel"]
            row[key+"_passed"] = score["passed"]
            row[key+"_max_error"] = score["max_error"]
            row[key+"_w2"] = series.value[NAMES.index(key),2]
            row[key+"_peak"] = score["peak"]
        yield row
