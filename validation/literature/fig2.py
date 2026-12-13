"""Compare the solid LV volume trace in Sharma Fig. 2c at 19 fixed phases."""
import argparse
import csv
import math
from pathlib import Path

# 1965 x 672 pixel image embedded on page 5 of doi:10.3389/fbioe.2026.1841734.
# Ordinate estimates in pixels, read from the solid line. The dashed line is a
# different reference model. Left/right axis pixels 1436.7/1930.7 map to 29/30 s.
ORDINATES = (213.5, 215, 403, 494.5, 534.5, 549.5, 532.5, 532.5, 484, 353,
             297, 266, 250.5, 241.5, 235, 230, 226.5, 221, 181.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="EON sharma.csv")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.source.open(newline="") as src:
        volumes = {round(float(r["phase_s"]), 9): float(r["V_LV"]) for r in csv.DictReader(src)}
    errors = []
    with args.output.open("w", newline="") as dst:
        writer = csv.writer(dst, lineterminator="\n")
        writer.writerow(["phase_s", "figure_mL", "EON_mL", "EON_minus_figure_mL"])
        for i, y in enumerate(ORDINATES, 1):
            t = i/20
            ref = 40 + (581-y)*100/(581-127.5)
            errors.append(volumes[t]-ref)
            writer.writerow([t, round(ref, 2), round(volumes[t], 4), round(errors[-1], 4)])
    print(f"Approximate LV volume RMSE: {math.sqrt(sum(e*e for e in errors)/len(errors)):.2f} mL")


if __name__ == "__main__":
    main()
