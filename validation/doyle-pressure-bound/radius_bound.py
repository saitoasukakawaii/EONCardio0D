"""Conservative necessary change via the continuous filling inequality."""
from fractions import Fraction as F
from math import factorial

from joint import CD, CP0, CV, D, EMAX, QMAX, R0, RPV, T


def ceiling(radius):
    """Uniform bound for all seven relative changes in [-radius, radius]."""
    if not isinstance(radius, F) or not 0 <= radius <= F(".1"):
        raise ValueError("expected an exact radius in [0, 0.1]")
    lo, hi = 1-radius, 1+radius
    cp, cd, resistance = CP0*lo, CD*lo, R0*lo
    x = D*hi*T*(1/cd+1/cp)/(RPV*lo)
    a = 1/x-1/sum(x**i/factorial(i) for i in range(1, 7))
    b = F(1, 2)+T*(1/CV+1/cp)/(8*resistance)
    slope = RPV*hi/(D*lo*T)-a/cd+(1-D*lo)*(b-a)/cp
    if not (0 < a < b < 1 and slope > 0 and EMAX > T*QMAX):
        raise ArithmeticError("invalid interval substitution")
    return EMAX/cd+T*QMAX*slope


def excluded_radius():
    """Largest excluded whole basis point under this bound, on a 0–10% grid."""
    low, high = 0, 1000
    while high-low > 1:
        mid = (low+high)//2
        if ceiling(F(mid, 10000)) < F("12.35"):
            low = mid
        else:
            high = mid
    return F(low, 10000)
