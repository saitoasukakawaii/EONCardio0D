"""Rebuild the illustration from the two archived tables and EON CSV."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
plt.rcParams.update({"svg.hashsalt": "EON-Mynard2012-v1", "font.size": 10,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "text.color": "#19324d", "axes.labelcolor": "#19324d",
                     "axes.edgecolor": "#afbec9", "xtick.color": "#405970",
                     "ytick.color": "#405970"})


def records(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def arr(rows, key):
    return np.array([float(r[key]) for r in rows])


native = [r for r in records(Path(sys.argv[1])) if r["n"]=="128" and r["length_cm"]=="1"]
profile = records(HERE/"profile.csv")
area = [r for r in records(HERE.parent/"mynard2012"/"fig4.csv") if r["case"]=="severe"]
fig, (ax, bx) = plt.subplots(1, 2, figsize=(11.2, 4.4))
fig.subplots_adjust(left=.08, right=.98, top=.70, bottom=.21, wspace=.25)
fig.text(.08,.91,"Mynard 2012   /   Severe aortic stenosis", weight="bold", fontsize=17)
for a, title, unit in ((ax, "A    Effective area", "Area (cm²)"),
                       (bx, "B    Mid-ejection volume change", "Cumulative volume (mL)")):
    a.set_axisbelow(True)
    a.grid(axis="y", color="#d8e0e7", linewidth=.6)
    a.set_title(title, loc="left", fontsize=12, color="#19324d", weight="bold", pad=10)
    a.set_ylabel(unit)
for mst, color, label in [(.15, "#485fbf", "Table III   Mst = 0.15"),
                          (.10, "#008270", "Area hypothesis   Mst = 0.10")]:
    nr = [r for r in native if float(r["mst"])==mst]
    pr = [r for r in profile if float(r["mst"])==mst]
    ax.plot((arr(nr,"pixel")-1429)*200/148, arr(nr, "area_cm2"), color=color, lw=2, label=label)
    bx.plot(arr(pr,"t_s")*1000, arr(pr,"av_drop"), color=color, lw=2)
ax.scatter((arr(area,"pixel")[::4]-1429)*200/148, arr(area, "area_cm2")[::4],
           edgecolor="#c3541c", fc="white", s=16, zorder=4, label="Fig. 4   area")
bx.plot(arr(pr,"t_s")*1000, arr(pr,"lv_drop"), color="#c3541c", ls="--", lw=2,
        label="LV estimate*")
ax.set_xlabel("Time from opening (ms)")
bx.set_xlabel("Time from LV contraction (ms)")
ax.set_xlim(0,550)
bx.set_xlim(120,335)
ax.set_ylim(-.04,1.10)
bx.set_ylim(-3,100)
fig.legend(loc="upper left", bbox_to_anchor=(.067,.88), frameon=False, ncol=4)
fig.text(.08,.035, "* Fig. 4 LV pressure and Table I elastance. Valve length assumed 1 cm. The LV estimate omits outflow tract storage.",
         color="#405970", fontsize=9)
fig.savefig(HERE/"comparison.svg", metadata={"Date": None})
plt.close(fig)
