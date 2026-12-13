"""Optional check. Run with the Med Eng Phys publisher PDF as argument."""
import fitz
import hashlib
import numpy as np
from pathlib import Path
import sys

raw = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(raw).hexdigest() != "c113e39149a495e3575e29739603d3ef8f9dba45e9b3f5c18293335d6e3c3efb":
    raise ValueError("Pixel calibration requires this edition of the article")
doc = fitz.open(stream=raw, filetype="pdf")
pix = fitz.Pixmap(doc, doc[10].get_images()[0][0])
im = np.frombuffer(pix.samples, dtype="uint8").reshape(1240,1689)
print("x,y")
for x in [*range(315,1562,4),1562]:
    print("%d,%.1f"%(x,np.flatnonzero(im[:1030,x]>125).mean()))
