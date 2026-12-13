"""Compare Table 1 trends and infer mean throughputs independently from Table 2."""
import csv
from pathlib import Path
import sys

# Table 1, second column, arXiv:1409.2814v1 p.6. A flat trend is qualitative.
TRENDS = {
    "+": "Pla Plaed Plaes Plved Prved Vla Vlaed Vlaes Vlv Vlved Vlves Ppas_d Ppvn",
    "-": "Plv Plves Praes Prves Vra Vraes Vrv Vrved Psas Psas_s Psas_d Pp Ppas_s Psvn SV EF SW CO",
    "=": "Pra Praed Prv Vraed Vrves Ppas",
}
TREND = {k: sign for sign, labels in TRENDS.items() for k in labels.split()}


def main(out):
    data = Path(__file__).resolve().parent.parent / "af"
    with (data / "comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    with (data / "table2.csv").open() as f:
        table = {x["metric"]: x for x in csv.DictReader(f)}
    modes = ("nsr", "af", "control")
    if len(rows) != 111 or len(TREND) != 37 or set(TREND) != set(table):
        raise ValueError("coverage")
    ref, eon = {}, {}
    for mode in modes:
        ref[mode] = {k: float(v[mode+"_mean"]) for k, v in table.items()}
        eon[mode] = {r["metric"]: float(r["mean"]) for r in rows if r["mode"] == mode}
        if set(eon[mode]) != set(table) or not all(0 < v < 1e4 for v in eon[mode].values()):
            raise ValueError(mode)
    with (out/"trends.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["metric","table1","paper_change_pct","eon_change_pct","sign_matches"])
        for metric, sign in TREND.items():
            delta = [100*(d["af"][metric]/d["nsr"][metric]-1) for d in (ref, eon)]
            matched = "" if sign == "=" else int(delta[1] * (1 if sign=="+" else -1) > 0)
            w.writerow([metric, sign, *delta, matched])
    with (out/"balance.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow("mode source systemic_lpm pulmonary_lpm residual_lpm inferred_RR_s beat_CO_lpm".split())
        for mode in modes:
            for label, d in (("paper", ref[mode]), ("eon", eon[mode])):
                # Long-window averages of (21)-(26), ignoring end terms. Use the
                # full serial resistance, including the venous return branch.
                sysq = .06*(d["Psas"]-d["Pra"])/(.003+.05+.5+.52+.075)
                pulq = .06*(d["Ppas"]-d["Pla"])/(.002+.01+.05+.07+.006)
                rr = .06*d["SV"]/sysq
                w.writerow([mode, label, sysq, pulq, sysq-pulq, rr, d["CO"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
