"""Regenerate the component-level experiment and all numerical archives."""
import argparse
from pathlib import Path

import numpy as np

from independent import reference, bulk, MM
from study import (SETS, GRIDS, MODES, META, STATE, harmonics, probe, require, write)


def compare(name, mode, n, mesh, values, ref):
    x = np.asarray(values)
    delta = np.abs(x[:, :len(STATE)]-ref)
    require(delta[:, 0].max() < 1e-13, "reference clock")
    peak = delta.max(axis=0)
    pressure = x[:, 1]*MM
    inventory = x[:, 3]*(1+pressure/bulk(pressure)[0])
    net = x[:, 4]-x[:, 5]
    balance = net-x[:, 6]-x[:, 7]
    result = dict(case=name, mode=mode, mesh=mesh, n=n,
                  extra=int(x[-1, 11])-n, max_iterations=int(x[-1, 10]),
                  worst_index=int(delta[:, 1].argmax()), first_mmhg=delta[1, 1])
    result.update({k: v for k, v in zip(STATE[1:], peak[1:])})
    result.update(transport_ml=peak[4:8].max(), net_ml=abs(net-(ref[:, 4]-ref[:, 5])).max(),
                  geometry_gap_ml=abs(net-(x[:, 3]-x[0, 3])).max(),
                  path_gap_ml=abs(net-(inventory-inventory[0])-x[:, 8]).max(),
                  balance_ml=max(abs(balance).max(), x[-1, 9]))
    if n == GRIDS[-1]:
        require(peak[1] < .01 and peak[2] < 1 and max(peak[3:]) < .001
                and result["net_ml"] < .001, (name, mode, n))
    return result


def generate(exe, out):
    out.mkdir(exist_ok=True, parents=True)
    scales, errors, samples, frequency, small, stability = [], [], [], [], [], []
    nmax = GRIDS[-1]
    for name in SETS:
        meta = probe(exe, name, "parameters")[0]
        scales.append(dict(case=name, **dict(zip(META, meta))))
        for n in GRIDS:
            linear, nonlinear = harmonics(exe, name, meta, n)
            frequency.extend(linear)
            small.extend(nonlinear)
        for mode in MODES:
            # Compare all grids to the tighter solve. Archive the effect
            # of tightening in separate fields, without rescaling limits.
            original, base_defect = reference(name, mode, nmax)
            ref, defect = reference(name, mode, nmax, .02)
            shift = np.abs(ref-original).max(axis=0)
            stability.append(dict(case=name, mode=mode, horizon_s=ref[-1, 0],
                                  base_defect_ml=base_defect, tight_defect_ml=defect,
                                  shift_mmhg=shift[1], shift_um=shift[2], shift_ml=max(shift[3:])))
            probes = {0, 1, 2, 3, 4, *range(0, nmax+1, nmax//64)}
            for graded in (False, True):
                for n in GRIDS:
                    data = probe(exe, name, mode, n, graded)
                    mesh = "graded" if graded else "uniform"
                    row = compare(name, mode, n, mesh, data, ref[::nmax//n])
                    errors.append(row)
                    probes.add(row["worst_index"]*(nmax//n))
            for i in sorted(probes):
                samples.append(dict(case=name, mode=mode, index=i, **dict(zip(STATE, ref[i]))))
    for path, rows in (("scales", scales), ("errors", errors), ("samples", samples),
                       ("frequency", frequency), ("small_signal", small), ("reference", stability)):
        write(out/(path+".csv"), rows)
        print(path, len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    generate(args.exe.resolve(), args.out)
