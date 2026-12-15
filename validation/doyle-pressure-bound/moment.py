"""Continuous-time filling bound for the 06E parameter box."""
from fractions import Fraction as F
from math import factorial

from joint import T, D, S, RPV, CD, CV, CP0, R0, EMAX, QMAX


def limits():
    cp = CP0*F(".9")
    resistance = R0*F(".9")
    x = D*T*(1/CD+1/cp)/RPV
    # Positive Taylor partial sum bounds exp(x)-1 from below.
    lower = 1/x-1/sum(x**i/factorial(i) for i in range(1, 7))
    upper = F(1, 2)+T*(1/CV+1/cp)/(8*resistance)
    coefficient = RPV/(D*T)-lower/CD+S*(upper-lower)/cp
    if not (0 < lower < upper < 1 and coefficient > 0):
        raise ArithmeticError("invalid moment bounds")
    ceiling = EMAX/CD+T*QMAX*coefficient
    return dict(outflow_moment_min=lower, inflow_moment_max=upper,
                Pp_ceiling_mmHg=ceiling, Pp_required_mmHg=F("12.35"))
