"""Discrete saturation audit, using independent pressure coordinates and all RK4 stages."""
import argparse
import json
from pathlib import Path
import math
import numpy as np

from design import PA_LIMIT, require
from grid import evaluate as native
from independent import V0

TOTALS = (3400.,3566+2/3,3700.,3825.,4825.,6000.,6825.)


def saturated(total,steps):
    # Force every ejection to V0. This path has no contractility parameter.
    # Accumulate the minimum scale sufficient for that choice at every stage.
    v0,p0,k = V0,2.0324752955106176,.0656531511587801
    y = np.array([(total*7/36-700)/4,2*v0,3*v0,.5],dtype=float)
    peaks = [0.,0.]
    endpoint = []
    h = 1./steps
    for j in range(480*steps):
        volume = total+12.5*min(120,max(0,j/steps-240))
        q = 12.5 if 240*steps<=j<360*steps else 0.
        part = int(j>=240*steps)

        def rhs(z,elapsed):
            pa,es,ed,s = z
            pv = (volume+q*elapsed-(4*pa+700)-3100+400*s)/111.11
            rate = (40+140*s)/60
            r = 1.067*(.5+1.5*s)
            base = 69*(.5+1.5*s)/1.33
            peaks[part] = max(peaks[part],(pa-p0*math.expm1(k*(ed-v0)))/base)
            gap = pv-p0*math.expm1(k*(es-v0))
            fill = es
            if gap>0:
                fill -= math.log1p(gap*math.expm1(-k*(p0+pv)*(1/rate-4/15)/.0025)/(p0+pv))/k
            target = 1/(1+math.exp((pa-70)*4.595119850/25))
            return np.array([((ed-es)*rate-(pa-pv)/r)/4,(v0-es)*rate,(fill-ed)*rate,
                             .016*math.pi*(target-s)])

        a = rhs(y,0.)
        b = rhs(y+h*a/2,h/2)
        c = rhs(y+h*b/2,h/2)
        d = rhs(y+h*c,h)
        y += h*(a+2*b+2*c+d)/6
        if j+1 in (240*steps,480*steps):
            endpoint.append(float(y[0]))
    return [float(peaks[0]),float(max(peaks))],endpoint


def compare(exe):
    results = []
    for volume in TOTALS:
        scales,pressures = saturated(volume,20)
        precise,check = saturated(volume,40)
        require(max(abs(a-b) for a,b in zip(pressures,check))<PA_LIMIT,"Saturated pressure")
        sufficient = max(scales[1],precise[1])
        probes = np.array([[volume,sufficient+d] for d in (.01,.1,.5)])
        error = []
        for steps,expected in ((20,pressures),(40,check)):
            values = native(exe,steps,probes)
            require(np.all(values[:,2:4]==values[0,2:4]),"Scale affected a saturated trajectory")
            require(np.all(values[:,6]==0),"Different subdivision pattern")
            error.append(float(np.max(abs(values[0,2:4]-expected))))
        require(max(error)<PA_LIMIT,"Independent saturated path")
        results.append(dict(volume=volume,limits_20=scales,limits_40=precise,pressure=pressures,
                            same_observations_for=probes[:,1].tolist(),peak_error=error))
    return results


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    results = compare(args.exe.resolve())
    with args.output.open("x",encoding="utf8") as f:
        json.dump(results,f,indent=2,allow_nan=False)
        f.write("\n")
    print("Saturation checks",len(results),"grids 20 and 40 steps/second")
