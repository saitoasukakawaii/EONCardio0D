"""Reconstruct Scarsoglio et al. 2014, supplement Figs 10–11, without refitting."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import numpy as np

BASE = Path(__file__).resolve().parent.parent / "af"
SEED = 14092814
N = 5020
# Same Gaussian dispersion as §2.2. Vary the Gaussian mean only in the
# fast arm, and the exponential scale (with mean compensation) in green.
SCALE = np.sqrt(.22**2-.05**2)
ARMS = {"black": (.5, 1/6, 37, .67),
        "red": (.5-1/6, 1/6, 31, 2.1),
        "green": (2/3-SCALE, SCALE, 37, 2.1)}


def intervals(mode):
    mu, scale = ARMS[mode][:2]
    rng = np.random.default_rng(SEED)
    ft = np.fft.rfft(rng.normal(size=N))
    ft[0] = 0
    ft[1:] /= np.sqrt(np.arange(1, len(ft)))
    pink = np.fft.irfft(ft, N)
    pink = (pink-pink.mean())/pink.std()
    gaussian = mu + .05*pink
    rr = gaussian + rng.exponential(scale=scale, size=N)
    # Eq. 10 + Table 8 require Tce = .45 sqrt(RR) < RR.
    # At an invalid beat condition eta on this lower limit using memorylessness.
    invalid = rr <= .2025
    rr[invalid] = .2025 + rng.exponential(scale=scale, size=invalid.sum())
    return rr, int(invalid.sum())


def read(mode, path):
    x = np.genfromtxt(path, delimiter=",", names=True)
    rr, replaced = intervals(mode)
    np.testing.assert_array_equal(x["beat"], np.arange(1, N+1))
    np.testing.assert_allclose(x["RR"], rr, rtol=0, atol=1e-14)
    np.testing.assert_allclose(x["Emax"][2:], .59*rr[1:-1]/rr[:-2]+.91, atol=1e-13, rtol=0)
    if any(not np.isfinite(x[m]).all() for m in x.dtype.names) or x["drift"].max() >= 1e-6:
        raise ValueError("nonfinite state or mass drift")
    x = x[20:]
    if mode == "black" and not {"MV_net", "AV_net", "delta_lv"}.intersection(x.dtype.names):
        # The original archived beats (49079719961) predate signed-flow output.
        return x, replaced, None
    residual = np.abs(x["MV_net"]-x["AV_net"]-x["delta_lv"]).max()
    if residual >= 1e-8:
        raise ValueError("LV balance")
    return x, replaced, residual


def characterize(mode, x, replaced, residual):
    mu, scale, ef_target, sd_target = ARMS[mode]
    rr = x["RR"]
    ok = x["unresolved"] == 0
    info = [mode, mu, .05, 1/scale, replaced, len(x), rr.mean(), rr.std(),
            rr.min(), rr.max(), int((~ok).sum()), residual, x["drift"].max(),
            .06*x["AV_net"].sum()/rr.sum() if residual is not None else None]
    # Do not allow fallback closures into any ED/ES diagnostic.
    events = []
    for tag in ("Plaed", "Plaes", "Vrved", "Vrves", "Psas_d", "Psas_s"):
        y = x[tag] if tag.startswith("Psas") else x[tag][ok]
        events.append([mode, tag, len(y), y.mean(), y.std(),
                       *np.quantile(y, [.05, .5, .95])])
    tests = []
    for definition in ("ejection", "filling"):
        i = np.flatnonzero(ok[:-1] & ok[1:]) if definition == "filling" else np.flatnonzero(ok)
        ed = x["Vlved"][i+int(definition == "filling")]
        sv = ed-x["Vlves"][i]
        ef, co = 100*sv/ed, .06*sv/rr[i]
        if definition == "ejection":
            np.testing.assert_allclose(ef, x["EF"][i], atol=1e-10, rtol=0)
            np.testing.assert_allclose(co, x["CO"][i], atol=1e-10, rtol=0)
        tests.append([mode, definition, len(i), ef.mean(), ef.std(), co.mean(), co.std(),
                      ef_target, sd_target, int(abs(ef.mean()/ef_target-1) <= .05),
                      int(abs(co.std()/sd_target-1) <= .20)])
    return info, events, tests


def write(folder, name, header, rows):
    with (folder/(name+".csv")).open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split())
        w.writerows(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--exe", type=Path, help="recompute red and green only, keep af.csv from the original run")
    opt = p.parse_args()
    root = opt.folder.resolve()
    data = {"black":read("black", root/"af.csv")}
    if opt.exe:
        def simulate(mode):
            src = root/(mode+".txt")
            np.savetxt(src, intervals(mode)[0])
            subprocess.run([opt.exe.resolve(), BASE/"scarsoglio.yaml", "af", ".0001",
                            src, root/(mode+".csv")], check=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(simulate, ["red", "green"]))
    details, events, screens = [], [], []
    for mode in ARMS:
        if mode != "black":
            data[mode] = read(mode, root/(mode+".csv"))
        info, event, tests = characterize(mode, *data[mode])
        details.append(info)
        events.extend(event)
        screens.extend(tests)
    write(root, "rr", "arm mu_G sd_G gamma conditioned n mean_s sd_s min_s max_s fallback_beats lv_residual_mL drift_mL net_lpm", details)
    write(root, "panels", "arm metric n mean sd q05 median q95", events)
    write(root, "outcomes", "arm definition n EF_mean EF_sd CO_mean CO_sd paper_EF_mean paper_CO_sd EF_mean_ok CO_sd_ok", screens)


if __name__ == "__main__":
    main()
