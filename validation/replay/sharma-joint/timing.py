"""Change only atrial timing. Separate selection on A-wave samples from other comparisons."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import numpy as np
import yaml
from joint import OUT, SOURCES, run, writer, assess

# At 60/min. Phase of onset determines duration. Both atria use the same pulse.
ONSET = (900, 905, 910, 915, 920, 925, 930, 935)
HEADER = "case n LV_peak net PP P_pct V_pct Q_pct PV_pct AO_rmse AO10_rmse maxlag_ms MV_pct E_peak A_peak old7 sinus_ok mitral_ok drift"


class Ignore:
    def writerow(self, row):
        pass


def sample(args):
    origin, start, n = args
    c = yaml.safe_load(SOURCES[origin].read_text())
    for chamber in c["modules"]:
        if chamber["name"] in ("LA","RA"):
            chamber.update(start=start/1000, rise=(1000-start)/2000, fall=(1000-start)/2000)
    c["steps_per_cycle"] = n
    label = f"{origin}_a{start}_{n}"
    source = OUT/(label+"_input.yaml")
    source.write_text(yaml.safe_dump(c,sort_keys=False))
    y, path, drift = run(label,source,"paired")
    mitral=[]
    v = assess(label,y,path,drift,Ignore(),mitral)
    a = np.array([row[2:] for row in mitral if row[1]>=.90])
    cost = np.sqrt(np.mean(a[:,2]**2))
    t,q = y["phase_s"],y["Q_MV"]
    last = np.flatnonzero(t>.85)
    it = last[np.argmax(q[last])]
    jt = last[np.argmin(q[last])]
    return [*v,cost,1000*t[it],1000*t[jt],q[jt]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    header = HEADER + " A_rmse A_peak_ms reverse_ms reverse_peak"
    with ThreadPoolExecutor(args.workers) as pool:
        sweep = list(pool.map(sample, [("selected",s,10000) for s in ONSET]))
        writer(OUT/"scan.csv", header, sweep)
        start = ONSET[np.argmin([row[-4] for row in sweep])]
        refined = list(pool.map(sample,[(k,start,n) for k in SOURCES for n in (20000,40000)]))
        writer(OUT/"timing.csv",header,refined)


if __name__=="__main__":
    main()
