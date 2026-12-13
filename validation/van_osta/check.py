"""Regression checks for EON and a descriptive comparison against plot medians."""
import csv
import math
from pathlib import Path
import sys


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as stream:
        return [{key: (value if key == "model" else float(value) if value else None)
                 for key, value in row.items()} for row in csv.DictReader(stream)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main(eon, pfc):
    uncontrolled, controlled = rows(eon), rows(pfc)
    lookup = {}
    steps = (0.1, 0.5, 1.0, 2.0, 5.0)
    for active, group in enumerate((uncontrolled, controlled)):
        require(len(group) == (30 if active else 70), "Incomplete experiment")
        seen = set()
        for row in group:
            dt = row["dt_ms"]
            threshold = row["threshold"] if active else row["threshold_x1000"]
            scale = row["flow_scale"] if active else 1000
            model = row.get("model", "mixed_r")
            key = model, dt, scale, threshold
            require(dt in steps and key not in seen, f"Unexpected step or duplicate {key}")
            seen.add(key)
            for k, value in row.items():
                if k not in ("model", "total_start"):
                    require(value is not None and math.isfinite(value), f"Invalid {k} {key}")
            if active:
                require(row["budget_drift_mL"] < 1e-5 and row["score"] < threshold
                        and row["score_final"] < threshold, f"PFC balance {key}")
                require(abs(row["final_MAP_mmHg"] - 90) < 1e-5 and
                        abs(row["final_VR_L_min"] - 5) < 1e-5, f"PFC targets {key}")
            else:
                require(row["drift_mL"] < 1e-5 and row["eq21"] < row["threshold_eq21"]
                        and row["eq21_final"] < row["threshold_eq21"], f"Balance {key}")
            if dt <= 2:
                require(row["total_start"] and 1 <= row["total_start"] <= (250 if active else 100)
                        and max(row["final_V_mL"], row["final_p_mmHg"]) <= 0.1,
                        f"Fine-grid accuracy {key}")
            if dt == 0.1:
                require(row["final_V_mL"] == row["final_p_mmHg"] == 0, "Reference mismatch")
            if model == "mixed_r" and scale == 1000:
                lookup[active, dt, threshold] = row

    # A discrepancy between different physical models is descriptive.
    # The digitized medians are approximate and do not enter the pass criteria.
    print("pfc dt_ms EON_first_beat EON_accurate_from EON_V EON_p paper_index paper_V paper_p")
    for ref in rows(Path(__file__).with_name("paper.csv")):
        key = ref["pfc"], ref["dt_ms"], ref["threshold"]
        row = lookup[key]
        print(*key[:2], int(row["first_beat"]), int(row["total_start"]),
              f"{row['total_V_mL']:.5f}", f"{row['total_p_mmHg']:.5f}",
              ref["median_index"], ref["median_V_mL"], ref["median_p_mmHg"])
    print("EON numerical checks passed")


if __name__ == "__main__":
    main(*sys.argv[1:])
