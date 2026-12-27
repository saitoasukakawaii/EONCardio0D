"""Independent pressure-state reference with dense accepted delay history.

Integrate the three time lags by the method of steps. All delays are at
least 0.2 seconds, so none of the current interval enters a past lookup.
Run the baseline law using the differential equations for all 11 pressures,
11 stressed volumes and nine feedback states. No native code is imported.
"""
import argparse
from bisect import bisect_left
from math import cos, exp, log, pi, sin, tan
from pathlib import Path
import time

import numpy as np
from scipy.integrate import solve_ivp
from spec import GAIN, require

INITIAL = [7.]*11+[70.,1.96,14.35,427.77,11.69,350.,7/.12,7/.06,40.60,177.59,7/.27]+[100.]+[0.]*8


def currents(y):
    lv,ao,u,v,x,w,ra,rv,a,p,la = y[:11]

    def valve(dp,r=.005):
        return dp/r if dp>0 else dp/(1000*r)

    return (valve(lv-ao),(ao-u)/.01,(u-v)/(2+y[24]),(v-ra)/.038,(u-x)/.001,
            (x-w)/(1.5+y[25]),valve(w-ra,.016),valve(ra-rv),valve(rv-a),
            (a-p)/.04,(p-la)/.0056,valve(la-lv))


def pulse(x,on,top,off):
    if x<=on or x>=off:
        return 0.,0.
    slope = pi/(top-on if x<top else top-off)
    phi = (x-on if x<top else x-off)*slope
    return .5*(1-cos(phi)),.5*slope*sin(phi)


def venous(v,c):
    require(abs(v)<500,"reference left venous domain")
    z = tan(pi*v/2000)**2
    return (1+z)**2/(c*(1-z))


def derivative(gain,beat,history):
    start,period,left,right = beat
    setpoint,tau,k,arterial,cardiac,tone = gain

    def aff(t):
        u = exp((history(t)-setpoint)/11.758)
        return (2.52+47.78*u)/(1+u)

    def sym(t):
        firing = 2.1+14.01*exp(-k*aff(t))
        return log(1+max(0.,firing-2.66))

    def rhs(t,y):
        av,arch,up,back,iliac,low,ven,tv,pv,pulm,ret,mv = currents(y)
        s1,s2 = sym(t-2),sym(t-5)
        g = exp((aff(t-.2)-25)/7.06)
        vag = (3.2+6.3*g)/(1+g)
        ds,du,dl,delv,derv,dvag,dtone,dbottom = y[23:31]
        stim = [(s1*cardiac-ds)/tau,(1.31*arterial*s1-du)/6,(arterial*s1-dl)/6,
                (.475*s1-delv)/8,(.282*s1-derv)/8,(.09*vag-dvag)/(.75*tau),
                (tone*s2-dtone)/20,(tone*s2/2-dbottom)/20]
        dv = [mv-av,av-arch,arch-iliac-up,up-back-stim[6],iliac-low,low-ven-stim[7],
              back+ven-tv,tv-pv,pv-pulm,pulm-ret,ret-mv]
        x = (t-start)/period
        vent = pulse(x,0,.30,.45)
        atrium = pulse(x,.90,.96,1.)

        def heart(i,minimum,maximum,shape):
            E = minimum+(maximum-minimum)*shape[0]
            dE = (maximum-minimum)*shape[1]/period
            return E*dv[i]+y[i]*dE/E

        load = 0.
        if 280<t<310:
            load = -pi*sin(pi*(t-280)/30)
        elif 520<t<550:
            load = pi*sin(pi*(t-520)/30)
        dp = [heart(0,.1,left,vent),dv[1]/.28,dv[2]/2.05,venous(y[14],61.11)*dv[3],
              dv[4]/1.67,venous(y[16],50)*dv[5]+load,
              heart(6,.12,.24,atrium),heart(7,.06,right,vent),
              dv[8]/5.8,dv[9]/25.37,heart(10,.27,.50,atrium)]
        return dp+dv+[(y[1]-y[22]+6.37*dp[1])/2.076]+stim

    return rhs


def solve(setting,seconds=10,method="DOP853",tol=2e-11,max_step=.0025,progress=False,
          visit=None):
    require(seconds in (10,700) and 0<=setting<len(GAIN),"invalid pressure experiment")
    ends,dense = [],[]
    events = [(0.,.83,1.75,.52)]
    y = np.array(INITIAL)
    nfev,steps = 0,0
    tick = time.perf_counter()

    def history(t):
        if t<=0:
            return 100.
        if t>ends[-1]:
            require(t-ends[-1]<2e-12,"history beyond accepted step")
            t = ends[-1]
        return dense[bisect_left(ends,t)](t)[22]

    times = (np.arange(2001)/200 if seconds==10 else np.linspace(220,740,40000))
    times = times[times<=seconds]
    state = np.full((len(times),len(y)),np.nan)
    start,j = 0.,0
    for block in range(1,seconds*5+1):
        boundary = block/5
        while start<boundary:
            beat = events[-1]
            event = beat[0]+beat[1]
            end = min(boundary,event)
            sol = solve_ivp(derivative(GAIN[setting],beat,history),(start,end),y,
                            method=method,dense_output=True,max_step=max_step,
                            rtol=tol,atol=tol)
            require(sol.success,sol.message)
            if visit is not None:
                visit(len(events)-1,beat,sol)
            y = sol.y[:,-1]
            steps += len(sol.t)-1
            nfev += sol.nfev
            end_j = times.searchsorted(end,side="right")
            if end_j>j:
                state[j:end_j] = sol.sol(times[j:end_j]).T
                j=end_j
            ends.append(end)
            dense.append(sol.sol)
            start = end
            if end==event:
                next_beat = (event,.83+y[23]+y[28],1.75+y[26],.52+y[27])
                require(.05<next_beat[1]<10 and min(next_beat[2:])>0,"reference beat")
                events.append(next_beat)
        while ends[0]<boundary-5.2:
            del ends[0],dense[0]
        if progress and block%250==0:
            print(setting,"at",boundary,"seconds",steps,"steps",round(time.perf_counter()-tick,2),
                  "elapsed",flush=True)
    require(j==len(times) and np.isfinite(state).all(),"incomplete pressure samples")
    beats = np.asarray(events)
    index = np.searchsorted(beats[:,0],times,side="right")-1
    # Emit the same channels as the native early probe.
    trace = np.column_stack((times,index,beats[index],state[:,:22],
                             np.array([currents(u) for u in state]),state[:,22:]))
    return dict(trace=trace,events=beats,setting=setting,method=method,seconds=seconds,
                tol=tol,max_step=max_step,nfev=nfev,steps=steps)


def compute(setting,path,**kwargs):
    start = time.perf_counter()
    result = solve(setting,**kwargs)
    with path.open("xb") as f:
        np.savez(f,**result)
    print(setting,result["method"],result["seconds"],"s",result["nfev"],"evaluations",
          result["steps"],"accepted steps",round(time.perf_counter()-start,2),"s elapsed",flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index",type=int,choices=(0,1,2))
    p.add_argument("output",type=Path)
    p.add_argument("--method",choices=("DOP853","Radau"),default="DOP853")
    p.add_argument("--seconds",type=int,choices=(10,700),default=10)
    p.add_argument("--tol",type=float,default=2e-11)
    args = p.parse_args()
    compute(args.index,args.output,seconds=args.seconds,method=args.method,tol=args.tol,progress=True)
