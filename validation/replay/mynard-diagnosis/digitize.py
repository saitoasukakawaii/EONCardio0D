"""Optional numeric input extraction from Fig. 6 and 7 of the user's article copy."""
import csv
import hashlib
import sys

import fitz
import numpy as np


def curve(column):
    """Dark core of a single trace. Ignore the thin grey dashes on the pressure axis."""
    dark = np.flatnonzero(column < 30)
    if dark.size < 2:
        raise ValueError("Check image scale and black level")
    return (int(dark[0]) + int(dark[-1])) / 2


raw = open(sys.argv[1], "rb").read()
if hashlib.sha256(raw).hexdigest() != "3f921527d8bcf30ed598a69a4c3952de6359e60733fc2b0ff714e374671de907":
    raise ValueError("Different edition. Recalibrate the axes.")
pdf = fitz.open(stream=raw, filetype="pdf")
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(["case", "pixel", "dp_mmHg", "area_cm2"])

# End intervals before the gradient is truncated at the bottom of the middle panel.
for name, start, end in [("PV", 284, 618), ("PV_PH", 1180, 1496),
                         ("MV", 628, 1004), ("MV_MS", 1506, 1886)]:
    pulm = name.startswith("PV")
    page, index = (9, 1) if pulm else (10, 0)
    pix = fitz.Pixmap(pdf, pdf[page].get_images()[index][0])
    scan = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    # Pressure zero from the unoccluded dashed baseline. Area zero from the closed segment.
    pzero, pscale, azero, ascale = ((862.0, 41.0, 1466.5, 54.25) if pulm
                                   else (861.6, 49.0, 1420.5, 48.45))
    for x in range(start, end+1, 2):
        y1, y2 = (575, 987) if pulm else (550, 963)
        dp = (pzero - y1 - curve(scan[y1:y2, x])) / pscale
        a1, a2 = (1063, 1480) if pulm else (1033, 1440)
        # Exclude letter annotations on the lower plots.
        if name == "PV" and x >= 590:
            a1 = 1300
        if name == "PV_PH" and 1270 <= x <= 1310:
            a2 = 1280
        if name == "MV" and 810 <= x <= 845:
            a1 = 1150
        if name == "MV" and x >= 998:
            a1 = 1250
        area = (azero - a1 - curve(scan[a1:a2, x])) / ascale
        out.writerow([name, x, round(dp, 6), round(area, 6)])
