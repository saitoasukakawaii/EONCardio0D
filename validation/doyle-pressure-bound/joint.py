"""Exact outer inventory envelope for Doyle Table 2 failing Fontan."""
from fractions import Fraction as F
from itertools import combinations, product
import json

from bound import verify_source

# Coordinates are Q (L/min), W = (Rv+Rpa) Q and P = mean Pp (mmHg).
T, CA, CV, CD = map(F, (".013", ".0018", ".025", ".028"))
D, S, RPV = F(".7"), F(".3"), F("1.2")
CP0, R0, SPLIT = F(".00768"), F("2.9"), F(15, 29)
RC_MIN, RC_MAX = F("19.53"), F("21.7")*F(10, 9)
V0 = F("4.107")
LOW, HIGH = F(".95"), F("1.05")
EMIN, EMAX = F(".188")*LOW, F(".188")*HIGH
QMIN = LOW*max(F("2.92"), F(".0378")/T)
QMAX = HIGH*min(F("2.92"), F(".0378")/T)


def interval(pair):
    lo, hi = pair
    if not all(isinstance(x, F) for x in pair):
        raise TypeError("use exact Fraction endpoints")
    if not 0 < lo <= hi:
        raise ValueError("expected a positive ordered interval")
    return lo, hi


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


def vertices(rows, extra=()):
    """Intersect triples of planes. All inequalities are a.x <= b."""
    points = set()
    for (a, h), (b, k), (c, m) in combinations(rows + extra, 3):
        u = cross(b, c)
        det = dot(a, u)
        if det:
            point = tuple(F(h*i+k*j+m*l, det)
                          for i, j, l in zip(u, cross(c, a), cross(a, b)))
            if all(dot(n, point) <= rhs for n, rhs in rows):
                points.add(point)
    return points


def envelope(cp_scale, series_scale):
    """Return outer bounds in mL, or None if the pressure/flow bands conflict."""
    cp_lo, cp_hi = (CP0*x for x in interval(cp_scale))
    r_lo, r_hi = (R0*x for x in interval(series_scale))
    rows = (
        ((-1, 0, 0), -QMIN), ((1, 0, 0), QMAX),
        ((r_lo, -1, 0), 0), ((-r_hi, 1, 0), 0),
        ((0, 0, -1), -13*LOW), ((0, 0, 1), 13*HIGH),
        ((0, -SPLIT, -1), -16*LOW), ((0, SPLIT, 1), 16*HIGH),
    )
    # The lower LV budget is the larger of E-SV and the 06D bound.
    # Include their intersection so a minimum on the crease is not lost.
    kink = (((T-CD*(RPV/D+S*T/cp_lo), 0, CD), EMIN),)
    points = vertices(rows, kink)
    if not points:
        return None

    def budget(point):
        q, w, p = point
        esv = EMIN-T*q
        lv_d = CD*(p-S*T*q/cp_lo-RPV*q/D)
        base = V0+(CA+CV)*(p+w)
        lower = base+cp_lo*p+CA*RC_MIN*q+S*esv+D*max(esv, lv_d)
        upper = base+cp_hi*p+CA*RC_MAX*q+EMAX
        return 1000*lower, 1000*upper

    values = [budget(point) for point in points]
    return min(x for x, _ in values), max(y for _, y in values)


def classify(bounds, inventory_ml):
    lo, hi = interval(inventory_ml)
    if bounds is None:
        return "pressure_flow_conflict"
    if hi < bounds[0]:
        return "insufficient_inventory"
    if lo > bounds[1]:
        return "excess_inventory"
    return "unresolved"


def main():
    sha, doi = verify_source()
    edges = list(map(F, (".90", ".95", "1", "1.05", "1.10")))
    bands = list(zip(edges, edges[1:]))
    cells = []
    for cp, r in product(bands, repeat=2):
        bounds = envelope(cp, r)
        cells.append(dict(cp_scale=list(map(str, cp)), series_scale=list(map(str, r)),
                          outer_ml_exact=list(map(str, bounds)) if bounds else None,
                          outer_ml=list(map(float, bounds)) if bounds else None,
                          at_ml={str(v): classify(bounds, (F(v), F(v)))
                                 for v in (4950, 5000, 5050)}))
    print(json.dumps(dict(schema_version=1, doi=doi, source_sha256_lf=sha,
                          scope="failing_Fontan_periodic_forward_fixed_resistance_ratio",
                          targets=["Pp", "Ppa", "LVEDV", "SVl", "COl"],
                          relative_tolerance="1/20", paper_requalified=False,
                          cells=cells), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
