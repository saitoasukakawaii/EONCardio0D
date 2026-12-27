"""Separate 14-state pressure/flow implementation for the Thiel centre.

No EON configuration, imported checkpoint or production pressure functions
are used to form the initial conditions or right-hand side.
"""
from math import cos, exp, pi, sqrt
import numpy as np
from scipy.integrate import solve_ivp

# Four chamber volumes, six vascular pressures and four arterial flows.
START = np.array([25,90,28,96,80,80,74.38/20.5,14,14,5,0,0,0,0], float)
C = np.array([.08,.9,20.5,.18,3.8,20.5])
V0 = np.array([50,450,2000,50,200,600])
PORTS = ("TV","PV","MV","AV","AO","SART","SVN","PAS","PART","PVN")
NODES = ("RA","RV","LA","LV","AO","SART","SVN","PAS","PART","PVN")


def read(t,z):
    ra,rv,la,lv,ao,sa,sv,pa,pt,pv,qa,qs,qp,qt = z
    phase = (t*70/60) % 1.
    age = (phase+.08) % 1.
    a = .5-.5*cos(2*pi*age/.09) if age < .09 else 0.
    v = (.5-.5*cos(pi*phase/.3) if phase < .3 else
         .5+.5*cos(pi*(phase-.3)/.15) if phase < .45 else 0.)
    pra = ra*(.1575*(1-a)+.225*a)
    pla = la*(.2125*(1-a)+.45*a)
    prv = v*.45*rv+(1-v)*(.047*exp(.028*rv)+2.5)
    plv = v*1.7*lv+(1-v)*(.064*exp(.033*lv)+2.5)
    tr = 400*sqrt(max(0.,pra-prv))
    pu = 350*sqrt(max(0.,prv-pa))
    mv = 400*sqrt(max(0.,pla-plv))
    av = 350*sqrt(max(0.,plv-ao))
    return ((pra,prv,pla,plv,ao,sa,sv,pa,pt,pv),
            (tr,pu,mv,av,qa,qs,(sv-pra)/.01,qp,qt,(pv-pla)/.006))


def rhs(t,z,onset,dv):
    p,q = read(t,z)
    tv,pu,mv,av,qa,qs,sv,qp,qt,pv = q
    ao,sa,vs,pa,pt,vp = p[4:]
    age = (t-onset)*1000
    # Analytic trapezoid. Compute the pressure input directly.
    source = dv*max(0.,min(age,10-age,1.))/(.009*20.5)
    return (sv-tv,tv-pu,pv-mv,mv-av,(av-qa)/.08,(qa-qs)/.9,(qs-sv)/20.5+source,
            (pu-qp)/.18,(qp-qt)/3.8,(qt-pv)/20.5,(ao-sa-.003*qa)/.000062,
            (sa-vs-.6*qs)/.0017,(pa-pt-.002*qp)/.000052,(pt-vp-.06*qt)/.0017)


def solve(times, onset, dv, method="Radau", start=0., initial=START, stop=False,
          rtol=2e-9, atol=2e-10):
    def ra_zero(t,z):
        return z[0]
    ra_zero.terminal = True
    ra_zero.direction = -1
    right = float(times[-1])
    knots = [x for x in (onset,onset+.001,onset+.009,onset+.01) if start < x < right]
    def augmented(t,z):
        # Four quadratures in addition to the 14 physical states.
        return (*rhs(t,z[:14],onset,dv), *read(t,z[:14])[1][:4])
    z = initial if stop else np.r_[initial,np.zeros(4)]
    system = (lambda t,z:rhs(t,z,onset,dv)) if stop else augmented
    result = []
    for end in knots+[right]:
        sol = solve_ivp(system,(start,end),z,method=method,
                        dense_output=not stop,rtol=rtol,atol=atol,max_step=.002,
                        events=ra_zero if stop else None)
        if not sol.success:
            raise RuntimeError(sol.message)
        if sol.status == 1:
            return float(sol.t_events[0][0])
        if not stop:
            result.extend(sol.sol(times[(times>start)&(times<=end)]).T)
        z = sol.y[:,-1]
        start = end
    if stop:
        raise ValueError("No RA zero crossing detected")
    states = np.asarray(result)
    obs = np.array([read(t,z[:14]) for t,z in zip(times,states)])
    volumes = np.column_stack((states[:,:4],V0+C*states[:,4:10]))
    return volumes,obs[:,0],obs[:,1],states[:,14:]
