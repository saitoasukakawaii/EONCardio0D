#!/usr/bin/env python3
"""Create exploratory Sharma S1–S3 JSON inputs from the healthy sharma.json.

    python3 sharma_cases.py examples/sharma.json build/cases

The paper does not supply the pathological settings. These parameters were
estimated using the plotted peaks in Fig. 3, then chosen on a coarse grid
against S1 peak pressure drop, S2 net stroke volume and S3 pulse pressure.
They are not independent validation targets. No healthy parameter was fitted.
"""

import argparse
from copy import deepcopy
import json
from math import isclose
from pathlib import Path


def scenarios(healthy):
    """Preserve initial blood volume, peak LV elastance and valve area scale."""
    modules = {m["name"]: m for m in healthy["modules"]}
    av, lv, sa = (modules[key] for key in ("AV", "LV", "SA"))
    emax = lv["Ep"] + lv["Ea"]
    checks = [(av["max_deg"], 75), (av.get("ref_deg", 75), 75),
              (lv["Ep"], 0.07), (emax, 2.5), (sa["C"], 1.6)]
    if not all(isclose(x, y) for x, y in checks):
        raise ValueError("Expected the healthy Sharma baseline")
    for index, label in enumerate(("AS", "AS + stiffer LV",
                                   "AS + stiffer LV + lower arterial compliance"), 1):
        case = deepcopy(healthy)
        case["title"] = f"Sharma 2026 | Exploratory S{index} | {label}"
        parts = {m["name"]: m for m in case["modules"]}
        # Limit leaflet excursion. Keep the healthy denominator in Eq. (13).
        parts["AV"].update(max_deg=49, ref_deg=75)
        if index >= 2:
            parts["LV"].update(Ep=0.12, Ea=emax - 0.12)
        if index == 3:
            # Keep SA.Vinit, hence Psat(0) rises from 100 to 133.33 mmHg.
            parts["SA"]["C"] = 1.2
        yield f"sharma_s{index}", case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="healthy sharma.json")
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    args.outdir.mkdir(parents=True, exist_ok=True)
    for name, case in scenarios(baseline):
        path = args.outdir / (name + ".json")
        if path.resolve() == args.baseline.resolve():
            parser.error("output would overwrite healthy baseline")
        path.write_text(json.dumps(case, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
