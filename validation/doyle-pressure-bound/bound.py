"""Exact necessary condition for the Doyle failing Fontan periodic orbit."""
import hashlib
import json
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "validation/literature-refresh/doyle2021/doyle2021.py"
HISTORY = ROOT / "docs/literature-refresh/doyle2021-receipt.json"
SOURCE_SHA = "2c1748b00af39791db9f65d11edcd00a40ef4218692ba3dd299a7e8d089310dd"


def certificate(tolerance=F(1, 20), rc_floor=F("19.53")):
    """Source units L, min, mmHg. Only three Table 2 targets are used."""
    if not all(isinstance(x, F) for x in (tolerance, rc_floor)):
        raise TypeError("exact rational arguments required")
    if not 0 <= tolerance < 1 or rc_floor <= 0:
        raise ValueError("invalid bounds")
    d, s, period = F(".7"), F(".3"), F(".013")
    ca, cv, cp, cd = map(F, (".0018", ".025", ".00768", ".028"))
    series, rpv = F("2.9"), F("1.2")
    available = 5 - sum(map(F, ("2.1", "1.5", ".507")))
    storage = ca + cv + cp + d*cd
    # Vascular pressure drops minus the relaxation of the LV volume bound.
    slope = ((ca+cv)*series + ca*rc_floor
             - cd*(rpv + d*s*period/cp) - s*period)
    if slope <= 0:
        raise ValueError("cannot substitute the lower flow limit")
    retained = 1 - tolerance
    flow = F(".0378") / period
    demand = storage*13 + s*F(".188") + slope*flow
    deficit = retained*demand - available
    return dict(flow_floor_L_min=retained*flow, flow_coefficient_min=slope,
                Pp_floor_mmHg=13*retained,
                Pp_ceiling_mmHg=13*retained-deficit/storage,
                inventory_deficit_ml=1000*deficit,
                necessary_relative_tolerance=1-available/demand,
                excluded=deficit > 0)


def verify_source():
    sha = hashlib.sha256(SOURCE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    paper = history["receipt"]["paper"]["failing"]["paper"]
    if (sha != SOURCE_SHA or history["doi"] != "10.1093/imammb/dqab012"
            or [paper[k] for k in ("Pp", "LVEDV", "SVl", "Ppa", "COl")]
            != [13, .188, .0378, 16, 2.92]):
        raise ValueError("review source constants and targets before reuse")
    return sha, history["doi"]


def main():
    sha, doi = verify_source()
    result = certificate()
    if not result["excluded"]:
        raise ArithmeticError("strict separation lost")
    print(json.dumps(dict(schema_version=1, doi=doi, source_sha256_lf=sha,
                          scope="periodic_forward_failing_Fontan_Rc_ge_19.53_fixed_vascular_storage",
                          tolerance="1/20", paper_requalified=False,
                          exact={k: str(v) if isinstance(v, F) else v for k, v in result.items()},
                          approximate={k: float(v) for k, v in result.items() if isinstance(v, F)}),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
