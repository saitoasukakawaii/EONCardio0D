"""Use measured signed net aortic volumes on all beats, including absent ES."""
from pathlib import Path
import sys
import numpy as np
from sensitivity import read, write


def analyze(root):
    records, values = [], []
    for mode in ("red", "green"):
        x = read(mode, root/(mode+".csv"))[0]
        mask = x["unresolved"] > 0
        # Only valid here if the missing event is AV closure and signed
        # aortic volume is zero. Never impute an end-systolic volume.
        if not (np.all(x["ed_s"]>0) and np.all(x["unresolved"][mask]==1)
                and np.array_equal(mask, x["es_s"]==0)
                and np.all(np.abs(x["AV_net"][mask]) < 1e-10)):
            raise ValueError("inspect unresolved events for this RR series")
        for i in np.flatnonzero(mask):
            records.append([mode, int(x["beat"][i]), x["RR"][i], x["ed_s"][i],
                            x["es_s"][i], x["AV_net"][i], x["MV_net"][i], x["delta_lv"][i]])
        for label, sample in (("all", x), ("with_ES", x[~mask])):
            v = sample["AV_net"]
            rr = sample["RR"]
            co = .06*v/rr
            ef = 100*v/sample["Vlved"]
            values.append([mode, label, len(sample), v.mean(), ef.mean(), co.mean(),
                           co.std(), .06*v.sum()/rr.sum()])
    write(root, "absent", "arm beat RR_s MV_close_s AV_close_or_zero_s AV_net_ml MV_net_ml delta_lv_ml", records)
    write(root, "throughput", "arm subset n net_ml_per_beat net_EF_mean net_CO_mean net_CO_sd time_CO", values)


if __name__ == "__main__":
    analyze(Path(sys.argv[1]))
