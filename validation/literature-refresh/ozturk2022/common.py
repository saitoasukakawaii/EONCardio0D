"""Ozturk et al., 2022, doi:10.3389/fphys.2022.815787 (CC BY)."""
import csv
import hashlib
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
S2 = ("A", "B", "D", "H", "HFpEF")
S3 = ("co", "counter", "LV")
UNIT = 133.322e-6
# Nominal ranges read from the tick labels. The local graphics frames are
# independently checked against border lines and intermediate ticks.
# Each row gives the horizontal min, max, step and vertical min, max, step.
RANGES = {
    "S2A": (0, 1, .2, 0, 14, 2), "S2B": (0, 1, .2, 0, 180, 50),
    "S2C": (0, 1, .2, 60, 180, 20), "S2D": (0, 80, 20, -5, 30, 5),
    "S2E": (0, 160, 50, 0, 180, 50), "S3A": (0, 160, 50, 0, 160, 50),
    "S3B": (0, 110, 20, 0, 35, 5), "S3C": (0, 0, 0, 0, 40, 10),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, ".13g") if isinstance(v, float) else v
                             for k, v in row.items()})


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def integral(x, y):
    check(len(x) == len(y) and len(x) > 1, "sample count")
    return math.fsum((b-a)*(u+v)*.5 for a, b, u, v in zip(x, x[1:], y, y[1:]))


def root_mean_square(errors):
    return math.sqrt(math.fsum(d*d for d in errors)/len(errors))


def calibrated(base, panel, case):
    data = read(base/f"{panel}_{case}.csv")
    frame, = [r for r in read(base/"axes.csv") if r["panel"] == panel]
    x0, x1, _, y0, y1, _ = RANGES[panel]
    x, y, w, h = (float(frame[k]) for k in ("left", "bottom", "width", "height"))
    points = [(x0+(float(r["x"])-x)*(x1-x0)/w, y0+(y-float(r["y"]))*(y1-y0)/h)
              for r in data]
    check(len(points) > 1 and all(x0 <= a <= x1 and y0 <= b <= y1 for a, b in points),
          (panel, case, "outside frame"))
    return tuple(zip(*points))
