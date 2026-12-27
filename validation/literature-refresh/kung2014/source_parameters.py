"""Reconstruct the published input processing and isolate its text precision.

Based on Ethan Kung (2018), doi:10.17632/r654xpb8n2.1, CC BY 4.0.
Independent parameter calculation for the two symmetric-lung examples only.
"""
from math import log, sqrt

import numpy as np

from spec import BODY, heart_rate

HEART = "CCsa csa dsa Vsa0 Trr Rmyo Lav Kav Kao".split()
BEDS = """Ruba Luba Cub Rubv Cao Rthao Lthao Cthao Rabao Labao Cabao Rlega Llega Clega
Rlegc Clegv Rlegv R0abivc dummy2 R0thivc dummy3 Rla Cl Rlv Rka Ck Rkv Ria Ci Riv
Csvc Cabivc Cthivc Rsvc Rp1 Rp2 Ca1 Ca2 Rd1 Rd2""".split()
LEGS = ("Rlega", "Rlegc", "Rlegv")


def parallel(a, b):
    return 1/(1/a + 1/b)


def systemic(r, leg=1.):
    # Reduce the three-port triangle at the liver by a star transform.
    art, liver, gut = r["Rabao"], r["Rla"], r["Ria"] + r["Riv"]
    total = art+liver+gut
    load = r["R0abivc"] + leg * sum(r[k] for k in LEGS)
    visceral = art*liver/total + parallel(liver*gut/total+r["Rlv"], art*gut/total+load)
    lower = r["Rthao"] + parallel(visceral, r["Rka"]+r["Rkv"]) + r["R0thivc"]
    return parallel(lower, r["Ruba"]+r["Rubv"]+r["Rsvc"])


def leg_scale(r, target):
    # Match the archived discrete selection, including its first uphill step.
    grid = np.linspace(1.05, .001, 5000)
    distance = np.abs(systemic(r, grid) - target)
    larger = np.flatnonzero(np.diff(distance) > 0)
    return float(grid[larger[0]+1] if len(larger) else grid[-1])


def five(x):
    return float(format(x, ".5g"))


def generate(inputs, key, precision):
    if precision not in ("full", "hr5", "csv5"):
        raise ValueError(precision)
    ref = inputs["current"]
    r = dict(zip(BEDS, ref[30:]))
    if len(ref) != 70 or any(r[k+"1"] != r[k+"2"] for k in ("Rp","Ca","Rd")):
        raise ValueError("Need the symmetric reference model")
    body, met = key[0], int(key[1])
    _, weight, height = BODY[body]
    bsa = sqrt(weight*height/3600)
    sv, pv = systemic(r), (r["Rp1"] + r["Rd1"])/2
    rest = 32.998/bsa
    exercise = (32.998-8.882*log(met))/bsa
    growth = .06 * rest/(sv+pv)
    lung = 1+.432919*log(exercise/rest)
    sys0 = rest*sv/(sv+pv)
    sys = (exercise - lung*(rest-sys0))/sys0
    co = (1.2578*log(.0035*met)+9.8265)*bsa
    factors = [growth, lung, sys, 1., heart_rate(body,met), weight, height, met,
               .0337*met+.9663, co, bsa, .06*sys0]
    if precision == "csv5":
        factors = list(map(five, factors))
    elif precision == "hr5":
        factors[4] = five(factors[4])
    growth, lung, sys, _, hr, _, _, _, _, _, bsa, systemic_rest = factors
    for k in r:
        if k.startswith("R"):
            r[k] *= growth
        elif k.startswith("C"):
            r[k] *= growth**(-4/3)
        if k in ("Rp1","Rp2","Rd1","Rd2"):
            r[k] *= lung
        elif k in ("Ca1","Ca2"):
            r[k] *= lung**(-.75)
        elif k in ("Cthao","Cabao"):
            r[k] *= sys**(-.75)
        elif k.startswith("R"):
            if k in ("Rthao","Rabao"):
                r[k] *= sys
            if sys > 1:
                r[k] *= sys
    factors[3] = leg_scale(r, systemic_rest*sys)
    for k in LEGS:
        r[k] *= factors[3]
    tsvs = (.5 - .2*max(120-hr, 0)/60)*60/hr
    r.update(zip(HEART, ref[21:30]))
    r.update(Tsvs=tsvs, Tsas=.9*tsvs, T1=12/hr, a=(.3256*met+1.32)*bsa,
             Eoffset=.215-.016*met, Vsv0=67*bsa-100, P0ith=1.92*(met-1)-3.7, Apith=-3.9*met,
             fc=hr, fr=hr/4, P0iab=0., Apiab=0., coll=1., pi=3.14159265)
    # The last four statements lack a D exponent. Fortran first constructs
    # a single-precision literal before assigning the double-precision variable.
    for k, value in r.items():
        literal = format(value, ".9f")
        r[k] = float(np.float32(literal)) if k in ("Csvc","Cabivc","Cthivc","Rsvc") else float(literal)
    x = [v*(.942 + .058*met) for v in ref[:21]]
    if precision == "csv5":
        x = list(map(five, x))
        factors = list(map(five, factors))
    return dict(parameters=r, initial=x, scales=factors)


def check_archived(inputs):
    for key, original in inputs["cases"].items():
        calc = generate(inputs, key, "full")
        a, b = calc["parameters"], original["parameters"]
        if a != b:
            raise ArithmeticError(f"{key} source coefficient mismatch: {set(a.items()) ^ set(b.items())}")
        for group in ("initial", "scales"):
            np.testing.assert_allclose(calc[group], original[group], atol=5e-13, rtol=0)
