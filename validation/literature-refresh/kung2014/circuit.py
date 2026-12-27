"""Independent nodal analysis for Fig. 1 and Table 2 of Kung et al. (2014)."""
import math
import numpy as np
from spec import BODY

# Directed edges. In the steady-flow limit inductors are wires, capacitors
# are open circuits and the leg-vein diode is forward biased (checked below).
EDGES = {
    "uba": ("ao", "ub", .573), "ubv": ("ub", "svc", 2.), "svc": ("svc", "pul", .05),
    "tha": ("ao", "tha", .068), "aba": ("tha", "aba", .517),
    "lega": ("aba", "lega", 1.269), "legc": ("lega", "legv", 3.),
    "legv": ("legv", "abv", .699), "abv": ("abv", "thv", .05), "thv": ("thv", "pul", .025),
    "la": ("tha", "l", 7.154), "lv": ("l", "thv", .045),
    "ka": ("tha", "k", 5.039), "kv": ("k", "thv", .472),
    "ia": ("aba", "i", 11.048), "iv": ("i", "l", .201)}
LEGS = ("lega", "legc", "legv")
AORTA = ("tha", "aba")
LUNG = (.020+.100)/2


def systemic(r):
    """Apply unit flow at the ascending aorta. Fix pulmonary pressure to zero."""
    nodes = sorted({n for a,b,_ in EDGES.values() for n in (a,b)}-{"pul"})
    matrix = np.zeros((len(nodes), len(nodes)))
    for name,(a,b,_) in EDGES.items():
        vector = np.array([int(n == a)-int(n == b) for n in nodes])
        matrix += np.outer(vector, vector)/r[name]
    values = np.linalg.solve(matrix, [int(n == "ao") for n in nodes])
    pressures = dict(zip(nodes, values))
    if pressures["legv"] <= pressures["abv"]:
        raise ArithmeticError("Static leg diode not conducting")
    return float(pressures["ao"])


def vascular(name, met):
    """Figs. 1, 3 and Eqs. 1, 3, 5, 12, 13. Units are mL, mmHg, seconds."""
    _,kg,cm = BODY[name]
    bsa = math.sqrt(kg*cm/3600.)
    reference = {key:r for key,(_,_,r) in EDGES.items()}
    svr = systemic(reference)
    rest = 33*.06/bsa
    body_scale = rest/(svr+LUNG)
    fraction = 1-8.882*math.log(met)/33
    pvr_scale = 1+.4329*math.log(fraction)
    target = rest*fraction-LUNG*body_scale*pvr_scale
    sys_scale = target/(svr*body_scale)

    def resistance(leg):
        return {key:r*body_scale*(leg if key in LEGS else sys_scale if key in AORTA else 1.)
                for key,r in reference.items()}

    lo, hi = .0001, 1.01
    if not systemic(resistance(lo)) < target < systemic(resistance(hi)):
        raise ArithmeticError("Unbracketed leg scale")
    for _ in range(46):
        leg = (lo+hi)/2
        if systemic(resistance(leg)) < target:
            lo = leg
        else:
            hi = leg
    if abs(systemic(resistance(leg))-target) > 1e-11:
        raise ArithmeticError("Static resistance mismatch")
    return dict(bsa=bsa, reference_svr=svr, body_scale=body_scale, pvr_scale=pvr_scale,
                sys_scale=sys_scale, leg_scale=leg, target_tvr=rest*fraction,
                rp=.01*body_scale*pvr_scale, rd=.05*body_scale*pvr_scale,
                c=4*body_scale**(-4/3)*pvr_scale**(-3/4))
