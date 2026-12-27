"""Regazzoni et al. 2022 (doi:10.1016/j.jcp.2022.111083), figure-derived data."""
import csv
import hashlib
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UNIT = 133.322e-6  # mmHg mL to J
VESSELS = ("SA", "SV", "PA", "PV")
CHAMBERS = ("LA", "LV", "RA", "RV")
VALVES = ("MV", "AV", "TV", "PValve")
POWER = ("dM", "active", "dissipated")
PANELS = {
    "balance": POWER,
    "stored": (*("E_"+k for k in (*CHAMBERS, *VESSELS)), *("K_"+k for k in VESSELS), "M"),
    "active": tuple("act_"+k for k in CHAMBERS),
    "loss": tuple("loss_"+k for k in (*VALVES, *VESSELS)),
}
Y_STEP = dict(balance=10., stored=.5, active=5., loss=1.)
R = dict(zip(VESSELS, (.8, .26, .1625, .1625)))  # published Table 3
C = dict(zip(VESSELS, (1.2, 60., 10., 16.)))
L = dict(zip(VESSELS, (.005, .0005, .0005, .0005)))
EP = dict(zip(CHAMBERS, (.09, .08, .07, .05)))
EA = dict(zip(CHAMBERS, (.07, 2.75, .06, .55)))
RO, RC = .0075, 75000.


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, ".14g") if isinstance(v, float) else v
                             for k, v in row.items()})


def integral(t, y):
    check(len(t) == len(y) > 1 and all(b > a for a, b in zip(t, t[1:])), "sample times")
    return math.fsum(.5*(b-a)*(u+v) for a, b, u, v in zip(t, t[1:], y, y[1:]))


def grid(folder=ROOT/"figure"):
    data, times = {}, ()
    axes = {r["panel"]: r for r in read(folder/"axes.csv")}
    for panel, fields in PANELS.items():
        rows = read(folder/(panel+".csv"))
        check(len(rows) == 834 and tuple(rows[0]) == ("x", *fields), panel)
        ax = axes[panel]
        zero, one = float(ax["y_zero"]), float(ax["y_step"])
        t = tuple(.8*float(row["x"])/float(ax["x_08"]) for row in rows)
        check(not times or times == t, "panel alignment")
        check(t[0] == 0 and max(abs(a-.001*i) for i, a in enumerate(t)) < 5.e-7, "grid")
        times = t
        for field in fields:
            data[field] = tuple((float(row[field])-zero)*Y_STEP[panel]/one for row in rows)
    return times, data
