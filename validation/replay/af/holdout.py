"""Two prospectively fixed seeds. Keep all quantities and both event definitions."""
import csv
from pathlib import Path
import sys
import numpy as np
from study import intervals, simulate, ROOT, MEAN_TOL, SD_TOL
from intervals import FIG, check


def experiment(exe, mode, out, seed):
    out.mkdir(parents=True,exist_ok=True)
    # One additional period supplies a genuine terminal mitral closure, no wrapping.
    raw = simulate(exe,mode,out,intervals(mode,seed,5021),.0001,mode)
    check(len(raw)==5001 and raw["drift"].max()<1e-6,"missing beats or drift")
    check(np.all(raw["unresolved"]==0) and np.all((raw["ed_s"]>0)&(raw["ed_s"]<raw["es_s"])),
          "missing or unordered events")
    x = raw[:-1]
    np.testing.assert_allclose(x["MV_net"]-x["AV_net"],x["delta_lv"],atol=1.e-8,rtol=0)
    with (ROOT/"table2.csv").open() as f:
        goal = {r["metric"]:r for r in csv.DictReader(f)}
    following = raw["Vlved"][1:]
    a = {"Vlved":following, "Vrved":raw["Vrved"][1:], "RR":x["RR"], "SW":x["SW"], "Pp":x["Pp"]}
    a["SV"] = following-x["Vlves"]
    a["EF"] = 100*a["SV"]/following
    a["CO"] = .06*a["SV"]/x["RR"]
    np.testing.assert_allclose(a["SV"]-x["SV"],np.diff(raw["Vlved"]),atol=1.e-10)
    # This difference is a boundary term for summed volumes, not for mean SV/RR.
    check(abs((a["SV"]-x["SV"]).sum()-(following[-1]-x["Vlved"][0]))<1.e-8,"window closure")
    with (out/"stats.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow("seed mode key mean sd paper_mean paper_sd same_mean same_sd mean_ok sd_ok".split())
        for k in ("SV","EF","CO"):
            ref = float(goal[k][mode+"_mean"])
            sd = float(goal[k][mode+"_sd"])
            y = a[k]
            row = [seed,mode,k,y.mean(),y.std(),ref,sd,x[k].mean(),x[k].std(),
                   int(abs(y.mean()/ref-1)<=MEAN_TOL),int(abs(y.std()/sd-1)<=SD_TOL)]
            print("HOLDOUT",",".join(map(str,row)))
            w.writerow(row)
    with (out/"events.csv").open("w", newline="") as f:
        cols = {"beat":x["beat"],"RR":x["RR"],"ed":x["Vlved"],"es":x["Vlves"],
                "next_ed":following,"SV_ejection":x["SV"],"SV_filling":a["SV"],"AV_net":x["AV_net"],
                "CO_ejection":x["CO"],"CO_filling":a["CO"],"EF_filling":a["EF"]}
        w=csv.writer(f)
        w.writerow(cols)
        w.writerows(zip(*cols.values()))
    print("FLUX",",".join(map(str,[seed,mode,len(x),x["AV_net"].mean(),
          .06*x["AV_net"].sum()/x["RR"].sum(),np.max(np.abs(x["MV_net"]-x["AV_net"]-x["delta_lv"])),
          raw["drift"].max()])))
    if mode=="af":
        a["RR1"],a["RR2"],a["Vlved1"] = x["RR"][:-1],x["RR"][:-2],x["Vlved"]
        for fig,(k,u,b,p,r2) in FIG.items():
            xx = a[u][-4998:]
            yy = a[k][2:]
            fixed = 1-np.mean((yy-b*xx**p)**2)/np.var(yy)
            print("FIGURE",",".join(map(str,[seed,fig,r2,fixed])))


if __name__=="__main__":
    exe, mode, out = sys.argv[1:]
    for seed in (75001,75002):
        experiment(Path(exe),mode,Path(out)/str(seed),seed)
