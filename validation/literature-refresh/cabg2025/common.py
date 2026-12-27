"""Shared, dependency-free I/O for the Avanzolini and Drost checks."""
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "avanzolini1988.yaml"
PAPER = "beeb0e15078cbad28fc5547211f591993a867a41224bc7302f696f9979b061c0"
T = .89
LEVELS = (0, 50, 75, 90)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src))


def write(path, rows):
    rows = list(rows)
    check(len(rows), str(path))
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w", encoding="utf-8", newline="") as dst:
        writer = csv.DictWriter(dst, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: format(v, ".14g") if isinstance(v, float) else v
                          for k, v in row.items()} for row in rows)


def run(exe, case, folder, *options):
    p = subprocess.run([exe, case, "--out", folder, *options], text=True,
                       capture_output=True, timeout=90)
    check(p.returncode == 0, f"{case.name}, exit {p.returncode} {p.stderr} {p.stdout[:200]}")
    data = json.loads(p.stdout)
    check(json.loads((folder / (case.stem+".json")).read_text(encoding="utf-8")) == data,
          "different stdout/file JSON")
    return data, [{k: float(v) for k, v in row.items()}
                  for row in read(folder / (case.stem+".csv"))]


def save_case(folder, name, data):
    path = folder / (name+".json")
    path.write_text(json.dumps(data, allow_nan=False, indent=2)+"\n", encoding="utf-8")
    return path


def integral(t, y):
    check(len(t) == len(y) > 1 and all(b > a for a, b in zip(t, t[1:])), "sample grid")
    return math.fsum(.5*(b-a)*(u+v) for a, b, u, v in zip(t, t[1:], y, y[1:]))


def within(t, y, x):
    """Linear interpolation on the observed interval only."""
    import bisect
    check(t[0] <= x <= t[-1], f"outside support {x} [{t[0]}, {t[-1]}]")
    i = bisect.bisect_left(t, x)
    if t[i] == x:
        return y[i]
    return y[i-1]+(x-t[i-1])/(t[i]-t[i-1])*(y[i]-y[i-1])


def crop(t, y, first, last):
    grid = [first]+[x for x in t if first < x < last]+[last]
    return grid, [within(t, y, x) for x in grid]


def curve(path):
    rows = read(path)
    t, y = zip(*((float(a["time_s"]), float(a["value"])) for a in rows))
    check(t[0] == 0. and all(b > a for a, b in zip(t, t[1:])) and
          all(map(math.isfinite, y)), "curve "+str(path))
    return t, y
