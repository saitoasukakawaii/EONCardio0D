"""Optional plotting dependency: matplotlib. Inputs come from run.py and fig2.py."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                     "text.color": "#122c45", "axes.labelcolor": "#39536c",
                     "axes.edgecolor": "#c0d1df", "axes.spines.top": False,
                     "axes.spines.right": False, "xtick.color": "#486278",
                     "ytick.color": "#486278", "axes.axisbelow": True,
                     "axes.titleweight": "bold", "axes.titlepad": 14,
                     "svg.fonttype": "none", "svg.hashsalt": "EONCardio0D",
                     "path.simplify_threshold": .3})
blue, red, green, purple = "#006aa7", "#ce5028", "#018574", "#714fa7"


def read(path, keys):
    data = defaultdict(list)
    with path.open(newline="") as src:
        for row in csv.DictReader(src):
            for k in keys:
                data[k].append(float(row[k]))
    return data


def panels(title, titles, labels):
    fig, axes = plt.subplots(1, len(titles), figsize=(12.6, 4.55))
    fig.subplots_adjust(left=.066, right=.98, bottom=.16, top=.72, wspace=.33)
    fig.text(.066, .91, title, fontsize=16, weight="bold")
    for ax, heading, label in zip(axes, titles, labels):
        ax.set_title(heading, loc="left", fontsize=12)
        ax.set_xlabel(label[0], labelpad=6)
        ax.set_ylabel(label[1], labelpad=5)
        ax.grid(axis="y", color="#e0e9f0", linewidth=.8)
        ax.margins(x=.015, y=.07)
        ax.tick_params(length=3)
    return fig, axes


def save(fig, directory, name):
    path = directory/(name+".svg")
    fig.savefig(path, metadata={"Date": None})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(line.rstrip() for line in lines)+"\n", encoding="utf-8")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("waves", type=Path)
    parser.add_argument("--out", type=Path, default=Path("results/plots"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    time = "Time in beat (s)"
    ml = "Volume (mL)"
    pressure = "Pressure (mmHg)"
    flow = "Flow (mL/s)"
    keys = ["phase_s", "P_LV", "P_AO", "V_LV", "Q_AV", "Q_MV"]
    def case(name):
        return read(args.waves/(name+".csv"), keys)

    fig, (a, b, c) = panels("Sharma et al. 2026   /   Healthy baseline, beat 30",
                            ["Left ventricular volume", "Chamber and aortic pressures", "Valve flow"],
                            [(time, ml), (time, pressure), (time, flow)])
    s = case("sharma")
    pts = read(HERE/"fig2.csv", ["phase_s", "figure_mL"])
    a.plot(s["phase_s"], s["V_LV"], color=blue, lw=2, label="EON")
    a.scatter(pts["phase_s"], pts["figure_mL"], color=red, edgecolors="white",
              s=29, zorder=5, label="Fig. 2c (read-off)")
    a.legend(frameon=False, fontsize=8, loc="lower right")
    for ax, key, other, first, second in [(b, "P_LV", "P_AO", "LV", "Aortic sinus"),
                                          (c, "Q_AV", "Q_MV", "Aortic", "Mitral")]:
        ax.plot(s["phase_s"], s[key], color=blue, label=first)
        ax.plot(s["phase_s"], s[other], color=green, label=second)
        ax.legend(frameon=False, fontsize=8, loc="center right" if ax is b else "upper right")
    save(fig, args.out, "sharma")

    for stem, caption, cases in [
        ("ks", "Korakianitis & Shi 2006   /   Beat 11, before periodic convergence",
         [("ks_simple", "Simple", blue), ("ks_full", "With mechanics", red)]),
        ("scenarios", "Sharma et al. 2026   /   Exploratory parameter estimates, beat 30",
         [("sharma_s1", "S1", blue), ("sharma_s2", "S2", red), ("sharma_s3", "S3", green)])]:
        fig, (a, b, c) = panels(caption, ["LV pressure–volume loop", "Aortic valve flow",
                                        "Forward transvalvular gradient"],
                                [(ml, pressure), (time, flow), (time, "Pressure drop (mmHg)")])
        for name, label, color in cases:
            s = case(name)
            a.plot(s["V_LV"], s["P_LV"], color=color, label=label)
            b.plot(s["phase_s"], s["Q_AV"], color=color)
            grad = [p-q if f > 0 else float("nan")
                    for p, q, f in zip(s["P_LV"], s["P_AO"], s["Q_AV"])]
            c.plot(s["phase_s"], grad, color=color)
        a.legend(loc="center", fontsize=8, frameon=False)
        b.axhline(0, lw=.7, color="#778899")
        for ax in (b, c):
            ax.set_xlim(0, .4)
        save(fig, args.out, stem)

    fig, (a, b, c) = panels("Matched closed loop   /   Beat 37 at 0.1 ms, displayed every 5 ms",
                            ["Aortic sinus pressure", "Aortic valve flow", "Pressure difference"],
                            [(time, pressure), (time, flow), (time, "EON minus sv (mmHg)")])
    names = ["P_AO", "Q_AV"]
    s = read(HERE.parent/"svzero/trace.csv", ["phase_s"]+[k+"_"+v for k in names for v in ("eon","sv")])
    for ax, key in zip((a, b), names):
        ax.plot(s["phase_s"], s[key+"_eon"], color=blue, lw=2, label="EON")
        ax.plot(s["phase_s"], s[key+"_sv"], color=red, ls=(0,(4,3)), lw=1.4, label="svZeroDSolver")
    a.legend(frameon=False, fontsize=8, loc="upper right")
    c.plot(s["phase_s"], [x-y for x, y in zip(s["P_AO_eon"], s["P_AO_sv"])], color=purple)
    c.axhline(0, lw=.7, color="#778899")
    save(fig, args.out, "matched")


if __name__ == "__main__":
    main()
