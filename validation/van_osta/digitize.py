"""Read approximate medians where the dashed lines cross figures 4 and 5."""
import argparse
import csv
import hashlib
from pathlib import Path
import sys

import pymupdf


# PDF object order for the specified Royal Society article, PyMuPDF 1.26.6.
PDF_SHA256 = "477662efd16f662bb8bd63015a3bb5250a85a6d7a0b65b2a3bb4ef7ae12f9767"


def crossing(path, x):
    """Midpoint of the vertical slice through a filled line outline, in PDF pt."""
    ys = []
    for item in path["items"]:
        if item[0] == "l":
            points = item[1:]
        elif item[0] == "c":
            _, a, b, c, d = item
            points = [a * (1-t)**3 + b * (3*t*(1-t)**2) + c * (3*t*t*(1-t)) + d * t**3
                      for t in [i/32 for i in range(33)]]
        else:
            raise ValueError("Unexpected median path")
        for a, b in zip(points, points[1:]):
            if min(a.x, b.x) <= x < max(a.x, b.x):
                ys.append(a.y + (b.y-a.y) * (x-a.x)/(b.x-a.x))
    if len(ys) != 2:
        raise ValueError(f"Expected two boundary intersections, got {ys}")
    return sum(ys)/2


def read_figure(page, fig):
    paths = page.get_drawings()

    def level(line):
        box = paths[line]["rect"]
        return (box.y0 + box.y1)/2

    def at_mark(line, dashed):
        box = paths[dashed]["rect"]
        if not (box.width < 1 and box.height > 70):
            raise ValueError("Unexpected threshold mark")
        return crossing(paths[line], (box.x0+box.x1)/2)

    # Each subpanel has its own x calibration. Extract the dashed location
    # independently. Use the plotted gridline centres as y references.
    if fig == 4:
        beats, volumes, pressures = 147, 47, 95
        zero, y_max, limit = 133, 145, 30
        low, high, log_max = 39, 43, -1
        threshold = 0.1
    else:
        beats, volumes, pressures = 71, 131, 198
        zero, y_max, limit = 59, 69, 100
        low, high, log_max = 115, 127, 1
        threshold = 0.01

    def error(y):
        log_y = -5 + (log_max + 5) * (level(low)-y) / (level(low)-level(high))
        return f"{10**log_y:.2g}"

    for i, dt in enumerate((0.1, 1, 2)):
        y = at_mark(beats+2*i, beats+1)
        index = limit * (level(zero)-y) / (level(zero)-level(y_max))
        v = at_mark(volumes+i, volumes+3)
        p = at_mark(pressures+i, pressures+3)
        yield fig, int(fig == 5), threshold, dt, round(index, 1), error(v), error(p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    if hashlib.sha256(args.pdf.read_bytes()).hexdigest() != PDF_SHA256:
        parser.error("PDF differs from calibrated edition")
    with pymupdf.open(args.pdf) as doc:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["figure", "pfc", "threshold", "dt_ms",
                         "median_index", "median_V_mL", "median_p_mmHg"])
        for fig in (4, 5):
            writer.writerows(read_figure(doc[fig+4], fig))


if __name__ == "__main__":
    main()
