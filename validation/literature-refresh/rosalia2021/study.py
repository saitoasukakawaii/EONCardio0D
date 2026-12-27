"""Shared numerical checks. The replay path uses only the Python standard library."""
import cmath
import csv
import io
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SETS = ("block", "s2v", "s2a")
MODES = ("flow", "modulated", "start")
GRIDS = (256, 512, 1024, 2048, 4096, 8192)
STATE = "t_s p_mmhg extension_um geometry_ml source_ml outlet_ml liquid_ml wall_ml path_ml".split()
META = "volume_ml bias_mmhg cf_ml_mmhg cw_ml_mmhg rw_mmhg_s_ml load_mmhg_s_ml source_ml_s fast_s".split()
CHANNELS = "p_mmhg filtered_mmhg storage_ml wall_ml_s load_ml_s".split()
OMEGA = 2j*math.pi


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, ".14g") if isinstance(v, float) else v
                             for k, v in row.items()})


def read(name):
    with (ROOT/name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def probe(exe, name, mode, n=256, graded=False):
    args = [exe, name, mode, str(n)]+(["graded"] if graded else [])
    out = subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE).stdout
    reader = csv.reader(io.StringIO(out))
    fields = next(reader)
    columns = META if mode == "parameters" else (
        ["t_s"]+CHANNELS+["defect_ml"] if mode == "linear" else
        STATE+["defect_ml", "iterations", "substeps"])
    require(fields == columns, fields)
    data = [tuple(map(float, row)) for row in reader]
    require(len(data) == (1 if mode == "parameters" else n+1), "unexpected length")
    require(all(len(row) == len(columns) and all(map(math.isfinite, row)) for row in data),
            "invalid row")
    return data


def phasors(meta, s=OMEGA):
    """Sine reference. The observable is Im(z exp(i omega t))."""
    _, _, cf, cw, rw, load, source, _ = meta
    tau = cw*rw
    p = source/(1/load+s*(cf+cw/(1+s*tau)))
    lag = p/(1+s*tau)
    return (p, lag, cf*p+cw*lag, s*cw*lag, p/load)


def harmonics(exe, name, meta, n, include_nonlinear=True):
    # Compare with both the sampled BE operator and the continuous ODE.
    discrete = phasors(meta, (1-cmath.exp(-OMEGA/n))*n)
    continuous = phasors(meta)
    v, bias = meta[:2]
    means = (bias, bias, v, 0., 0.)
    data = probe(exe, name, "linear", n)
    require(all(row[0] == 3+i/n for i, row in enumerate(data)), "fourth period clock")
    signal = [cmath.exp(OMEGA*row[0]) for row in data]
    rows = []
    for j, key in enumerate(CHANNELS):
        ideal, be = continuous[j], discrete[j]
        values = [row[j+1]-means[j] for row in data]
        z = 2j*sum(u.conjugate()*y for u, y in zip(signal[:-1], values[:-1]))/n
        err = max(abs((be*u).imag-y) for u, y in zip(signal, values))/abs(ideal)
        rows.append(dict(case=name, n=n, signal=key, amplitude=abs(ideal),
                         phase_deg=math.degrees(cmath.phase(ideal)), observed=abs(z),
                         observed_deg=math.degrees(cmath.phase(z)),
                         continuous_rel=abs(z/ideal-1), discrete_rel=err,
                         balance_ml=data[-1][-1]))
    nonlinear = []
    if include_nonlinear:
        for factor, mode in ((1, "full"), (.5, "half"), (.25, "quarter")):
            wave = probe(exe, name, mode, n)
            require(all(row[0] == 3+i/n for i, row in enumerate(wave)), "nonlinear clock")
            values = [(row[1]-bias)/factor for row in wave]
            residual = [y-(continuous[0]*u).imag for u, y in zip(signal, values)]
            nonlinear.append(dict(case=name, n=n, amplitude_factor=factor,
                                  max_normalized=max(map(abs, residual))/abs(continuous[0]),
                                  rms_normalized=math.sqrt(sum(x*x for x in residual[:-1])/n)
                                  /abs(continuous[0]), balance_ml=wave[-1][9]))
    return rows, nonlinear
