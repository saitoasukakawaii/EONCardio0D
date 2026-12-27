"""Standard library helpers for the Curcio 2020 study and offline checks."""
import csv
import io
import math
from pathlib import Path
import subprocess

from tables import HERE, columns, csvtext, require

CHANNELS = ("pa", "hr", "co")
NAMES = ("pa", "pv", "hr", "co", "es_ml", "ed_ml", "drive", "refill_ml")
LIMITS = {"pa": .01, "pv": .01, "hr": .01, "co": .001}
MODES = ("baseline", "nominal", "no_refill")


def read(name):
    with (HERE / name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    text = csvtext(list(rows[0]), ([row[key] for key in rows[0]] for row in rows))
    Path(path).write_bytes(text.encode())


def series(exe, subject, mode="nominal", n=100, spacing="minute"):
    args = [Path(exe).resolve(), str(subject), mode, str(n), spacing]
    if n == "controlled":
        n = 100
    text = subprocess.check_output(args, text=True)
    data = {k: [] for k in text[:text.index("\n")].split(",")}
    for row in csv.DictReader(io.StringIO(text)):
        for key, s in row.items():
            v = float(s)
            require(math.isfinite(v), f"nonfinite {key}")
            data[key].append(v)
    if mode == "equilibrium":
        require(data["minute"] == [0], "steady grid")
    elif spacing == "probes":
        col = columns()[subject-1]
        ticks = [0, round(float(col["start"])*100), round(float(col["stop"])*100)]
        times = [(tick+j)/100 for tick in ticks for j in range(-50, 51) if tick+j >= 0]
        require(data["minute"] == times, "probe grid")
    else:
        per = {"minute": 1, "tenth": 10, "step": n, "end": .002}[spacing]
        require(len(data["minute"]) == int(500*per)+1 and
                all(t == i/per for i, t in enumerate(data["minute"])), "output grid")
    require(0 <= data["max_error_ml"][-1] < 1e-6, "volume defect")
    return data


def difference(a, b, key):
    require(len(a[key]) == len(b[key]), "different grids")
    return max(abs(x-y) for x, y in zip(a[key], b[key]))
