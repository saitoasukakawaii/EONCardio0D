"""Optional digitization of the LV pressure panel for severe stenosis, Fig. 4."""
import csv
import hashlib
import sys
from pathlib import Path

import fitz
import numpy as np

raw = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(raw).hexdigest() != "3f921527d8bcf30ed598a69a4c3952de6359e60733fc2b0ff714e374671de907":
    raise ValueError("Unexpected edition")
pdf = fitz.open(stream=raw, filetype="pdf")
pix = fitz.Pixmap(pdf, pdf[8].get_images()[0][0])
ink = np.frombuffer(pix.samples, dtype="uint8").reshape(1278, 1937)
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("pixel", "row", "p_lv_mmHg"))
# Opening at x=1429. Avoid both the caption above and the return limb below.
for x in range(1429, 1700, 2):
    rows = np.flatnonzero(ink[48:315, x] < 75) + 48
    if not len(rows) or np.ptp(rows) > 38:
        raise ValueError(f"Check LV stroke at x={x}")
    out.writerow((x, round(float(rows.mean()), 3), round((392-rows.mean())/1.94, 5)))
