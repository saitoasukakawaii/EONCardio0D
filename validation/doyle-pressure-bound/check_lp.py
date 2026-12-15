"""Optional independent HiGHS check in mL, s and mmHg. Requires SciPy."""
from fractions import Fraction as F
from itertools import combinations_with_replacement, product
from math import isclose

from scipy.optimize import linprog

from joint import envelope


def reference(cp, resistance, maximize):
    # Variables: stroke mL, mean Pv, mean Pp, LV mean mL.
    c = 7.68*float(cp[int(maximize)])
    r_min, r_max = (2.9*.06*float(r) for r in resistance)
    rc = 21.7*.06*(1/.9 if maximize else .9)
    rows = [
        [r_min/.78, -1, 1, 0], [-r_max/.78, 1, -1, 0],
        [0, 15, 14, 0], [0, -15, -14, 0],
    ]
    rhs = [0, 0, 29*16.8, -29*15.2]
    if not maximize:
        rows.extend([[-1, 0, 0, -1],
                     [-.3-28*(.7*.3/c+1.2*.06/.78), 0, .7*28, -1]])
        rhs.extend([-178.6, -.3*178.6])
    # Separate upper and lower relaxations. Only the upper uses LV <= Emax.
    sign = -1 if maximize else 1
    result = linprog([sign*x for x in (1.8*rc/.78, 26.8, c, 1)],
                     A_ub=rows, b_ub=rhs,
                     bounds=[(2.92*.95*13, 37.8*1.05), (None, None),
                             (12.35, 13.65), (None, 197.4 if maximize else None)],
                     method="highs")
    if result.status == 2:
        return None
    if not result.success:
        raise ArithmeticError(result.message)
    return 4107+sign*result.fun


if __name__ == "__main__":
    bands = list(combinations_with_replacement(map(F, (".9", ".95", "1", "1.05", "1.1")), 2))
    cases = list(product(bands, bands)) + [((F(".3"),)*2, (F(1),)*2),
                                            ((F(1),)*2, (F("1.2"),)*2)]
    for cp, r in cases:
        exact = envelope(cp, r)
        lp = tuple(reference(cp, r, upper) for upper in (False, True))
        if exact is None:
            ok = lp == (None, None)
        else:
            ok = all(b is not None and isclose(float(a), b, abs_tol=1e-7, rel_tol=0)
                     for a, b in zip(exact, lp))
        if not ok:
            raise ArithmeticError((cp, r, exact, lp))
    print(f"Matched both endpoints or infeasibility for {len(cases)} boxes")
