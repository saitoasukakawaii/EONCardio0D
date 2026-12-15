"""Independent mL/s trapezoidal reference for 06G, without production kernels."""
import numpy as np


def integrate(x, filling, inventory_ml, steps=1000, *, observations=False):
    rc, cls, cp, series = x
    rpv, cd, d = filling
    resistance = .06*np.array([1., 21.7*np.exp(rc), 2.9*series, rpv])
    # Column j moves volume from j to j+1 in a four-node ring.
    incidence = np.roll(np.eye(4), 1, axis=0)-np.eye(4)
    phases = []
    for systole, frac in ((False, d), (True, 1-d)):
        c = np.array([7*np.exp(cls) if systole else 1000*cd, 1.8, 25., 7.68*cp])
        offset = np.array([-500. if systole else 0., 2100., 1500., 507.])
        g = 1/resistance
        g[3 if systole else 0] = 0.
        a = -((incidence*g) @ incidence.T)/c
        h = .78*frac/steps
        step = np.linalg.solve(np.eye(4)-h*a/2, np.eye(4)+h*a/2)
        affine = np.eye(5)
        affine[:4, :4] = step
        affine[:4, 4] = offset-step@offset
        phases.append((affine, c, offset, g, h))
    cycle = np.linalg.matrix_power(phases[1][0], steps) @ np.linalg.matrix_power(phases[0][0], steps)
    # Solve all four closure equations plus the independent volume constraint.
    lhs = np.vstack([np.eye(4)-cycle[:4, :4], np.ones(4)])
    start = np.linalg.lstsq(lhs, np.r_[cycle[:4, 4], inventory_ml], rcond=None)[0]
    v = np.r_[start, 1.]
    integrals = np.zeros(3)
    arterial = []
    for j, (step, c, offset, g, h) in enumerate(phases):
        grid = np.empty((steps+1, 4))
        grid[0] = v[:4]
        for k in range(steps):
            v = step @ v
            grid[k+1] = v[:4]
        if j == 0:
            edv = v[0]
        p = (grid-offset)/c
        flows = -(p @ incidence)*g
        if j == 0 and observations:
            extra = [p[-1, 0], flows[0, 3]*.06, p[0, 3], p[-1, 3],
                     p[0, 2], d*.78, p[0, 0]]
        if grid.min() <= 0 or flows.min() < -1e-6:
            raise ArithmeticError("nonphysical discrete orbit")
        np.testing.assert_allclose(grid.sum(axis=1), inventory_ml, rtol=0, atol=1e-6)
        arterial.append(p[:, 1-j])
        ppa = p[:, 2]-.06*1.4*series*flows[:, 2]
        integrals += np.trapezoid(np.column_stack([ppa, p[:, 3], flows[:, 0]]), dx=h, axis=0)
    np.testing.assert_allclose(v[:4], start, rtol=0, atol=1e-6)
    high, low = np.max(arterial), np.min(arterial)
    sv = integrals[2]/1000
    summary = np.array([high, low, .3*high+.7*low, integrals[0]/.78, integrals[1]/.78,
                     sv*60/.78, sv, edv/1000])
    return (summary, np.array(extra)) if observations else summary
