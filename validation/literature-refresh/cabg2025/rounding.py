"""Post hoc checks on Table III precision. No attribution of SIMNON arithmetic."""
import argparse
import itertools
import math
from pathlib import Path

import numpy as np

from avanzolini import INIT, PRINT, FIELDS, circuit, half_last
from common import ROOT, check, read, write


def integrate(x0, pi, dtype=np.float64):
    # Fixed RK4, binary64 clock and trigonometric functions, with an
    # optional binary32 vector arithmetic experiment. Not a SIMNON emulator.
    x = np.array(x0, dtype=dtype)
    h = .002

    def evaluate(time, values):
        return np.array(circuit(time, values, pi=pi, positive=np.maximum)[0], dtype=dtype)

    for step in range(800):
        t = step*h
        k1 = evaluate(t, x)
        k2 = evaluate(t+.001, x+.001*k1)
        k3 = evaluate(t+.001, x+.001*k2)
        k4 = evaluate(t+h, x+h*k3)
        x += (h/6)*(k1+2*k2+2*k3+k4)
    dx, other = circuit(1.6, x, pi=pi, positive=np.maximum)
    return np.vstack((x, np.asarray(dx), np.asarray(other)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT/"base")
    args = parser.parse_args()
    x = np.array(list(map(float, INIT)))[:, None]
    radius = np.array(list(map(half_last, INIT)))[:, None]
    cases = np.array(list(itertools.product((-1., 1.), repeat=12))).T
    nominal = integrate(x, math.pi)[:, 0]
    rounded_pi = integrate(x, 3.1416)[:, 0]
    single = integrate(x, math.pi, np.float32)[:, 0]
    corners = integrate(x+radius*cases, math.pi)
    check(corners.shape == (30, 4096) and np.isfinite(corners).all(), "corner ensemble")
    outputs = []
    for i, (label, printed, native) in enumerate(zip(FIELDS, PRINT, read(args.folder/"table3.csv"), strict=True)):
        check(abs(nominal[i]-float(native["rk4"])) < 2.e-8, "Table I vs native")
        lo, hi = float(np.min(corners[i])), float(np.max(corners[i]))
        outputs.append(dict(field=label, table_III=printed, nominal=float(nominal[i]),
                            pi_31416=float(rounded_pi[i]), float32_vectors=float(single[i]),
                            corner_min=lo, corner_max=hi,
                            in_corner_span=int(lo <= float(printed) <= hi)))
    write(args.folder/"rounding.csv", outputs)
    # Intervals from the three displayed FINAL operands. The affine
    # momentum residual uses the printed R2 and L1 as exact here.
    a, b, c = map(float, PRINT[:3])
    e, f, g = map(half_last, PRINT[:3])
    center, span = (a-.0675*b-c)/.000825, (e+.0675*f+g)/.000825
    print("DX2 by displayed final pressure and flow intervals", center-span, center+span)
    print(outputs[13])


if __name__ == "__main__":
    main()
