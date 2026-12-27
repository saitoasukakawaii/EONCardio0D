"""Register supplemental PV polylines to the LP panels of the published raster."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
import re

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from common import ROOT, UNIT, calibrated, check, digest, integral, write

ARTICLE = "d466255b5fcbb29e752572c0aab80ae85897b6334ba8b270dcec9bf326ca365b"
IMAGE = "db338284863b9cfdc4c1545e4d21136dbbbd187592edc1c1c4e662a1275106b3"
# Approximate axes from page 7. Top row only, in original JPEG pixels.
FRAMES = {"5A": (166, 869, 71, 601, 160, 160), "5B": (1071, 1779, 71, 601, 110, 30),
          "5C": (1983, 2690, 71, 630, 0, 60)}
TARGETS = (("5A", "S2E", "HFpEF", -5.), ("5B", "S2D", "HFpEF", 30.),
           ("5A", "S3A", "co", 0.), ("5B", "S3B", "co", 0.))


def image(pdf):
    check(digest(pdf) == ARTICLE, "unexpected PDF edition")
    data = pdf.read_bytes()
    hit = re.search(rb"\b66 0 obj\r<<[^>]*?/Length (\d+)[^>]*?/Width 2709>>stream\r\n", data)
    check(hit, "figure object")
    payload = data[hit.end():hit.end()+int(hit[1])]
    check(sha256(payload).hexdigest() == IMAGE, "unexpected JPEG stream")
    rgb = np.asarray(Image.open(io.BytesIO(payload)), dtype=float)
    check(rgb.shape == (1657, 2709, 3), "pixel dimensions")
    r, g, b = rgb.transpose(2, 0, 1)
    return r, g, b, (r+2*g+b)/4


def center(line, position):
    # Darkness of the median profile across the border, excluding its ends.
    weights = np.maximum(235.-line, 0.)
    check(weights.sum() > 0 and max(weights) > 30, "missing axis")
    return float(position+np.average(np.arange(-5, 6), weights=weights))


def frame(lum, panel):
    x0, x1, y0, y1, vs, ps = FRAMES[panel]
    a, b = [center(np.median(lum[y0+10:y1-10, x-5:x+6], 0), x) for x in (x0, x1)]
    c, d = [center(np.median(lum[y-5:y+6, x0+10:x1-10], 1), y) for y in (y0, y1)]
    return dict(panel=panel, left=a, right=b, top=c, bottom=d,
                px_ml=(b-a)/vs if vs else 0., px_mmhg=(d-c)/ps)


def ink(rgb, panel, name, threshold):
    x0, x1, y0, y1 = FRAMES[panel][:4]
    r, g, b, l = (z[y0:y1, x0:x1] for z in rgb)
    main, other = (b, r) if name == "HFpEF" else (r, b)
    iy, ix = np.nonzero((main-other > threshold) & (main-g > 8) & (l < 220))
    return np.column_stack((ix+x0, iy+y0))


def project(axes, v, p):
    points = np.array([axes["left"]+v*axes["px_ml"], axes["bottom"]-p*axes["px_mmhg"]])
    distance = np.r_[0., np.hypot(*np.diff(points, axis=1)).cumsum()]
    samples = np.linspace(0, distance[-1], int(np.ceil(distance[-1]*2))+1)
    return np.column_stack([np.interp(samples, distance, row) for row in points])

def pressure_bars(lum, axes, source):
    # Cross-check the four LP bars in the main figure. Evaluate the top
    # horizontal line inside each bar, well away from the side borders.
    from common import read
    tab = {r["case"]: float(r["value"]) for r in read(source/"tables.csv")
           if r["source"] == "T1" and r["metric"] == "PP"}
    rows = []
    for x, name in zip((2132, 2268, 2404, 2540), ("Baseline", "HFpEF", "pulsatile", "continuous")):
        weights = np.maximum(190-lum[100:570, x-34:x+35], 0).mean(1)
        center_i = weights.argmax()
        check(5 < center_i < len(weights)-6 and weights[center_i]>30, "bar top")
        local = np.arange(center_i-5, center_i+6)
        y = float(100+np.average(local, weights=weights[local]))
        pp = (axes["bottom"]-y)/axes["px_mmhg"]
        rows.append(dict(case=name, x=x, top_px=y, figure_mmhg=pp, printed_mmhg=tab[name],
                         difference=pp-tab[name]))
    return rows


def register(pdf, source, out):
    out.mkdir(exist_ok=True, parents=True)
    rgb = image(pdf)
    axes = {key: frame(rgb[-1], key) for key in FRAMES}
    write(out/"frames.csv", list(axes.values()))
    write(out/"pressures.csv", pressure_bars(rgb[-1], axes["5C"], source))
    matches, searches, sensitivity = [], [], []
    for panel, origin, name, estimate in TARGETS:
        scale = axes[panel]
        volume, pressure = np.array(calibrated(source, origin, name))
        path = project(scale, volume, pressure)
        curve_tree = cKDTree(path)
        for contrast in (24, 32, 48):
            pixels = ink(rgb, panel, name, contrast)
            pixel_tree = cKDTree(pixels)
            # The same masks can be inspected without the publisher PDF.
            if contrast == 32:
                write(out/f"ink_{origin}.csv", [dict(x=x, y=y) for x, y in pixels])
            for shift in dict.fromkeys((0., estimate)):
                displacement = (shift*scale["px_ml"], 0)
                to_image = pixel_tree.query(path+displacement)[0]
                to_path = curve_tree.query(pixels-displacement)[0]
                path_work = -UNIT*integral(volume, pressure)
                moved_work = -UNIT*integral(volume+shift, pressure)
                for margin in (3, 4, 5):
                    fwd = float(np.mean(to_image <= margin))
                    rev = float(np.mean(to_path <= margin))
                    record = dict(panel=panel, source=origin, case=name, shift_ml=shift,
                                  threshold=contrast, margin=margin, curve_points=len(path),
                                  ink_pixels=len(pixels), curve_to_ink=fwd, ink_to_curve=rev,
                                  p95_to_ink=float(np.percentile(to_image, 95)),
                                  p95_to_curve=float(np.percentile(to_path, 95)),
                                  dv_span_ml=float(np.ptp(volume+shift)-np.ptp(volume)),
                                  dwork_j=float(moved_work-path_work),
                                  within=int(min(fwd, rev) >= .95))
                    sensitivity.append(record)
                    if contrast == 32 and margin == 4:
                        matches.append(record)
            # The reverse direction is sensitive to the centre of the line.
            # Cap large distances at 5 px, leaving all pixels in the mean.
            for i in range(-20, 21):
                shift = estimate+i*.05
                delta = (shift*scale["px_ml"], 0)
                distances = curve_tree.query(pixels-delta)[0]
                cost = float(np.mean(np.minimum(distances, 5.)**2))
                searches.append(dict(panel=panel, source=origin, case=name,
                                     threshold=contrast, shift_ml=shift, capped_mse_px2=cost))
    write(out/"registration.csv", matches)
    write(out/"sensitivity.csv", sensitivity)
    write(out/"search.csv", searches)
    print("Figure 5: 4 bars, 6 directed comparisons, 54 sensitivity pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=ROOT/"source")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    register(args.pdf, args.source, args.out)
