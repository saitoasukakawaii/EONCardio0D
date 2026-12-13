"""Reintegrate the three windows with an independent midpoint sum (standard library)."""
import csv
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def table(name):
    with (HERE/name).open() as f:
        return list(csv.DictReader(f))


def pressure(points, lo, hi, inertia, damping, stiffness, tissue_scale):
    # Write all candidate equations as force balances before solving for dP.
    T = hi-lo
    n = 16000
    total = error = 0.
    i = 0
    for j in range(n):
        u = (j+.5)/n
        t = lo+T*u
        while points[i+1][0] < t:
            i += 1
        a, b = points[i]
        c, d = points[i+1]
        x = b+(d-b)*(t-a)/(c-a)
        atrium = .15
        if (t-.92)%1 < .09:
            atrium += .1*math.sin(math.pi*((t-.92)%1)/.09)**2
        ventricle = .1
        if t < .3:
            ventricle += 2.4*math.sin(math.pi*t/.6)**2
        elif t < .45:
            ventricle += 2.4*math.cos(math.pi*(t-.3)/.30)**2
        w = 2*math.sin(math.pi*u)**2
        omega = math.tau/T
        k = inertia*omega**2*math.cos(math.tau*u)-damping*omega*math.sin(math.tau*u)+stiffness*w
        total += k*x-tissue_scale*(2.5*atrium-20*ventricle)*w
        error += abs(k)*(.09/664)
    return total/(n*.00047*133.322), error/(n*.00047*133.322)


def check():
    points = [((int(r["x"])-315)/1247,(331-float(r["y"]))*3e-2/664) for r in table("kg.csv")]
    mass = .0004
    for row in table("force.csv"):
        for name, scale in [("literal",1.),("normalized",mass)]:
            value, spread = pressure(points,float(row["start"]),float(row["end"]),
                                     mass,scale*.0004,scale*9000.,scale)
            if name=="literal" and abs(value-float(row["required_dp_mmHg"]))>.01:
                raise ValueError("force reconstruction")
            print("UNITS",",".join(map(str,[row["window"],name,value,spread])))


if __name__=="__main__":
    check()
