"""Independent SI, diameter and inverse-bulk formulation. Only regeneration needs SciPy."""
from math import pi, sin, cos

import numpy as np
from scipy.integrate import solve_ivp


# block, Table S2 ventricular scale, Table S2 atrial scale.
# Geometry, diameter coefficient, chosen bias and chosen excitation.
CASES = {
    "block": (0.010, 1., 1.2e-12, 0., 3500.),
    "s2v": (0.044, 0.070, 1.e-6, 8000., 1500.),
    "s2a": (0.092, 0.060, 1.4e-5, 800., 160.),
}
ATM, LIQUID, ALPHA, GAMMA, TAU, OMEGA = 101325., 2.2e9, 0.005, 1.4, 0.01, 2*pi
MM = 133.322


def bulk(pressure):
    """Effective bulk in Pa and dB/dp. Differentiate the ratio directly."""
    absolute = pressure+ATM
    gas = ALPHA*(ATM/absolute)**(1/GAMMA)
    grad = -gas/(GAMMA*absolute)
    denominator = 1/LIQUID+gas/(GAMMA*absolute)
    dden = (grad-gas/absolute)/(GAMMA*absolute)
    b = (1+gas)/denominator
    return b, (grad-b*dden)/denominator


def reference(name, mode, n, factor=1.):
    d0, length, k, bias, amplitude = CASES[name]
    initial_d = d0+bias*k
    v0 = pi*length*(initial_d/2)**2
    initial_b, _ = bulk(bias)
    cw = 2*v0/initial_d*(1+bias/initial_b)*k
    cf = v0/initial_b
    peak = (cw+cf)*OMEGA*amplitude
    g = (cw+cf)/.12
    horizon = 12*cf/(g+cw/TAU) if mode == "start" else 1.
    if mode == "flow":
        g = 0.

    def rhs(time, y):
        pressure, micro = y[:2]
        b, grad = bulk(pressure)
        diameter = d0+micro*1e-6
        u = (1.12-.12*cos(time*OMEGA)) if mode == "modulated" else 1.
        speed = (k*u*pressure-micro*1e-6)/TAU
        v = pi*length*(diameter/2)**2
        geom_rate = 2*v/diameter*speed
        source = peak if mode == "start" else peak*sin(time*OMEGA)
        outlet = g*(pressure-bias)
        wall = geom_rate+pressure*geom_rate/b
        liquid = source-outlet-wall
        dp = b*liquid/v
        return (dp, 1e6*speed, 1e6*source, 1e6*outlet, 1e6*liquid, 1e6*wall,
                1e6*pressure*v*(grad/b**2)*dp)

    t = np.linspace(0., horizon, n+1)
    r = solve_ivp(rhs, (0., horizon), (bias, 1e6*k*bias, 0., 0., 0., 0., 0.),
                  t_eval=t, method="Radau", rtol=factor*2e-10,
                  atol=factor*np.array([1e-7, 1e-8]+[1e-11]*5), max_step=horizon/80)
    if not r.success or len(r.t) != len(t) or not np.isfinite(r.y).all():
        raise ValueError(r.message)
    p, e, source, outlet, liquid, wall, path = r.y
    vol = 1e6*pi*length*((d0+1e-6*e)/2)**2
    check = peak*1e6*(t if mode == "start" else (1-np.cos(OMEGA*t))/OMEGA)
    storage = vol*(1+p/bulk(p)[0])
    defect = np.max(np.abs([source-check, source-outlet-liquid-wall,
                            source-outlet-(storage-storage[0])-path]))
    if not np.isfinite(defect) or defect > 2e-7:
        raise ValueError(f"independent inventory discrepancy {defect:g} mL")
    return np.array([t, p/MM, e, vol, source, outlet, liquid, wall, path]).T, defect
