"""Plot calculated traces and sparse paper landmarks, with no temporal warping."""
import argparse
import csv
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

mpl.rcParams.update({"axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor":"#c4d2e0", "axes.labelcolor":"#445974",
                     "xtick.color":"#445974", "ytick.color":"#445974",
                     "axes.axisbelow":True, "svg.fonttype":"none", "svg.hashsalt":"EON-VAL",
                     "path.simplify_threshold":.35, "font.size":10})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    root = parser.parse_args().out
    with (root/"landmarks.csv").open() as f:
        pts = list(csv.DictReader(f))
    for case, name in [("ks_simple", "KS 2006    /    Simple, beat 11"),
                       ("ks_full", "KS 2006    /    With valve and AV-plane dynamics, beat 11"),
                       ("sharma", "Sharma 2026    /    Healthy baseline, beat 30")]:
        wave = np.genfromtxt(root/"literature/waves"/(case+".csv"), delimiter=",", names=True,
                            usecols=("phase_s", "P_LV", "V_LV", "Q_AV"))
        fig, axes = plt.subplots(1, 4, figsize=(14, 4.2))
        fig.subplots_adjust(left=.052, right=.985, bottom=.17, top=.715, wspace=.40)
        fig.text(.052,.89,name,weight="bold",size=15,color="#122e4c")
        for ax, key, title, unit in zip(axes, ("P_LV","V_LV","Q_AV","PV_phase"),
                ("LV pressure","LV volume","Aortic valve flow","LV pressure–volume"),
                ("mmHg","mL","mL/s","mmHg")):
            pv = key == "PV_phase"
            ref = [r for r in pts if r["case"] == case and r["channel"] == key]
            ax.plot(wave["V_LV" if pv else "phase_s"], wave["P_LV" if pv else key],
                    lw=1.9, color="#026b9d", label="EONCardio0D")
            ax.scatter([float(r["paper_V" if pv else "phase_s"]) for r in ref],
                       [float(r["paper_value"]) for r in ref], s=27, color="#c85420",
                       edgecolor="white", lw=.6, zorder=3, label="Paper landmarks")
            ax.set_xlabel("LV volume (mL)" if pv else "Time in beat (s)")
            ax.set_title(f"{title} ({unit})", loc="left", fontsize=11, weight="bold", color="#122e4c", pad=10)
            ax.grid(axis="y", color="#d9e4ed", lw=.7)
            if key == "Q_AV":
                ax.set_xlim(0,.4)
        fig.legend(*axes[0].get_legend_handles_labels(), ncol=2, frameon=False,
                   bbox_to_anchor=(.995,.97), loc="upper right")
        path = root/(case+".svg")
        fig.savefig(path, metadata={"Date":None})
        path.write_text("\n".join(s.rstrip() for s in path.read_text().splitlines())+"\n")
        plt.close(fig)


if __name__ == "__main__":
    main()
