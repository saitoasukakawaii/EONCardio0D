"""Optional extraction from the user's copy of Fig. 4. Usage: python digitize.py article.pdf > fig4.csv"""
import csv
import hashlib
import sys

import fitz
import numpy as np

raw = open(sys.argv[1], "rb").read()
if hashlib.sha256(raw).hexdigest() != "3f921527d8bcf30ed598a69a4c3952de6359e60733fc2b0ff714e374671de907":
    raise ValueError("Different edition or scan. Check pixel calibration before extraction.")
pdf = fitz.open(stream=raw, filetype="pdf")
pix = fitz.Pixmap(pdf, pdf[8].get_images()[0][0])
ink = np.frombuffer(pix.samples, dtype="uint8").reshape(1278, 1937)


def gradient(case, x, start):
    # Middle panel at 3.31 px/mmHg. Start from first visible zero
    # crossing. Near-vertical strokes at the lower clip need interpolation.
    if x == start:
        return 0.
    if x - start == 2:
        return (gradient(case, x+2, start) / 2)
    if case == "severe" and x >= 1699:
        if x == 1699:
            return 5.
        if x == 1701:
            return 0.
    if (case == "severe" and x >= 1703) or (case == "mild" and x >= 1088):
        # Negative gradient clipped in middle panel. Read black LV minus
        # grey AoT in upper panel. Interpolate initial overlap.
        if case == "mild" and x < 1104:
            return np.interp(x, [1088, 1104], [-2., gradient(case, 1104, start)])
        column = ink[100:390, x]
        lv = np.flatnonzero(column < 75).mean()
        aot = np.flatnonzero(column < 200)[0] + 4  # half of grey line width
        return (aot - lv) / 1.94
    stroke = np.flatnonzero(ink[450:794, x] < 120) + 450
    # Mask dashed zero line when the trace separates from it.
    if stroke.min() < 780:
        stroke = stroke[stroke < 784]
    elif stroke.max() > 788:
        stroke = stroke[stroke > 786]
    return (785 - stroke.mean()) / 3.31


out = csv.writer(sys.stdout, lineterminator="\n")
if "--fig5" in sys.argv:
    # Independent opening-state traces. Red and blue curves permit
    # automatic separation, excluding points hidden under another curve.
    pix = fitz.Pixmap(pdf, pdf[9].get_images()[0][0])
    rgb = np.frombuffer(pix.samples, dtype="uint8").reshape(1047, 1772, 3).astype(float)
    diff = rgb[:, :, 0] - rgb[:, :, 2]
    out.writerow(["case", "pixel", "time_s", "zeta"])
    for case, onset, end, signal in [("mild", 388, 1057, -diff), ("severe", 384, 1228, diff)]:
        for x in range(onset, end+1, 4):
            rows = np.flatnonzero(signal[:880, x] > 120)
            if x >= 1110:  # crop out the legend
                rows = rows[rows > 300]
            if len(rows):
                out.writerow([case, x, round((x-onset)/1538, 8), round((876-rows.mean())/792, 6)])
    sys.exit(0)

out.writerow(["case", "pixel", "dp_mmHg", "area_cm2"])
for name, start, end in [("normal", 248, 364), ("mild", 838, 1160), ("severe", 1429, 1835)]:
    for x in range(start, end + 1, 2):
        # Lower panel. Crop away the phase labels a & b.
        low = 858 if name == "normal" else 1000
        area_y = (np.flatnonzero(ink[low:1198, x] < 140) + low).mean()
        dp = gradient(name, x, start)
        assert np.isfinite(area_y + dp)
        out.writerow([name, x, round(dp, 4), round((1187 - area_y) / 47.6, 4)])
