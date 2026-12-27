"""Extract Fig. 4 paths, verify independent publisher ticks and raster coverage.

Inputs (in order): arXiv 2011.15040, published JCP 457 111083. See protocol.md.
Requires pypdf 6.21.4, pypdfium2 5.13.0 and Pillow 13.0.0 only for extraction.
"""
import argparse
import hashlib
import math
from pathlib import Path

import pypdfium2
from pypdf import PdfReader
from pypdf.generic import ContentStream

from common import PANELS, ROOT, Y_STEP, check, grid, sha, write

PRINT = "7222e0922a889541710f9a0fa7ac595bc2160c8f4a3bc7d65893d954dddd7f7a"
FINAL = "a94b50abcb0913e71a15e1fb9272c475974d95aa68daa77f604dcd8b038c5206"
FORM = "d3598596e6ece65b16ee5eb4741d87d862c02b6ea6f5912f1d3417a9d65fd1ee"
COLORS = ((.4, .76077, .64706), (.98825, .55293, .38431),
          (.55293, .62746, .79608), (.90588, .54118, .76471))


def centerlines(file, out):
    paper = PdfReader(file)
    obj = paper.pages[16]["/Resources"]["/XObject"]["/Im4"]
    check(hashlib.sha256(obj.get_data()).hexdigest() == FORM, "Fig. 4 form")
    ops = ContentStream(obj, paper).operations
    curves = []
    for i, (_, op) in enumerate(ops):
        if (op == b"S" and i >= 836 and ops[i-834][1] == b"m"
                and all(k == b"l" for _, k in ops[i-833:i])):
            points = [tuple(map(float, a)) for a, _ in ops[i-834:i]]
            curves.append((tuple(map(float, ops[i-836][0])), points))
    check(len(curves) == 56 and curves[:28] == curves[28:], "duplicate paths")
    axes, offset = [], 0
    for (panel, fields), start, count in zip(PANELS.items(), (58, 3022, 16407, 20288),
                                             (2, 3, 4, 3), strict=True):
        x = [float(ops[start+2*i][0][0]) for i in range(5)]
        y = [float(ops[start+30+2*i][0][1]) for i in range(count)]
        edge = float(ops[start+30+2*count][0][0])
        step = (y[-1]-y[0])/(count-1)
        check(x[0] == 0 and max(abs(v-i*x[-1]/4) for i, v in enumerate(x)) < 2.e-5,
              "time ticks")
        check(max(abs(v-y[0]-i*step) for i, v in enumerate(y)) < 2.e-5, "value ticks")
        axes.append(dict(panel=panel, x_08=x[-1], x_frame=edge, y_zero=y[0],
                         y_step=step, units_per_step=Y_STEP[panel], frame_s=.8*edge/x[-1]))
        rows = [dict(x=a) for a, _ in curves[0][1]]
        for j, field in enumerate(fields):
            color, points = curves[offset+j]
            check(color == ((0.,) if field == "M" else COLORS[j % 4]), field+" color")
            for row, (a, b) in zip(rows, points, strict=True):
                check(a == row["x"] and 0 <= a <= edge, field+" time")
                row[field] = b
        offset += len(fields)
        write(out/(panel+".csv"), rows)
    check(offset == 28, "trace count")
    write(out/"axes.csv", axes)
    return axes


def outlines(ops):
    """Path endpoint boxes of filled subpaths. Only straight tick/frame edges used."""
    transform, color = (1., 1., 0., 0.), ()
    stack, parts = [], []
    for i, (args, op) in enumerate(ops):
        if op == b"q":
            stack.append((transform, color))
        elif op == b"Q":
            transform, color = stack.pop()
        elif op == b"cm":
            a, b, c, d, x, y = map(float, args)
            sx, sy, tx, ty = transform
            check(not b and not c, "unexpected rotation")
            transform = (a*sx, d*sy, tx+x*sx, ty+y*sy)
        elif op in (b"rg", b"g"):
            color = tuple(map(float, args))
        elif op in (b"m", b"l", b"c", b"y", b"v"):
            if op == b"m":
                parts.append([])
            sx, sy, tx, ty = transform
            parts[-1].append((tx+sx*float(args[-2]), ty+sy*float(args[-1])))
        elif op in (b"f", b"f*", b"n"):
            if op != b"n":
                for points in parts:
                    x, y = zip(*points)
                    yield i, color, (min(x), max(x), min(y), max(y))
            parts = []


def fit(values, first):
    """Line through equally spaced tick indices; return origin and step."""
    mid = (len(values)-1)*.5
    slope = sum((i-mid)*v for i, v in enumerate(values))/sum(
        (i-mid)**2 for i in range(len(values)))
    intercept = sum(values)/len(values)-(mid+first)*slope
    check(max(abs(v-intercept-(i+first)*slope)
              for i, v in enumerate(values)) < .01, "tick fit")
    return intercept, slope


def publication(file, axes, out):
    boxes = list(outlines(PdfReader(file).pages[13].get_contents().operations))
    rows = []
    for ax, tick, frame, n in zip(axes, (80, 3001, 19438, 22707),
                                  (147, 3055, 19486, 22786), (1, 2, 3, 2), strict=True):
        marks = [r for i, c, r in boxes if i == tick and c == (.502,)*3]
        x = sorted(set((a+b)/2 for a, b, c, d in marks if abs(d-c-3.753) < .02))
        y = sorted(set((c+d)/2 for a, b, c, d in marks if abs(b-a-3.753) < .02))
        check(len(x) == 4 and len(y) == n, "visible ticks")
        x0, dx = fit(x, 1)
        first = 1
        if n == 1:
            # Right zero tick partly occluded in x, full thickness preserved.
            clipped = [(c+d)/2 for a, b, c, d in marks
                       if 2.40 < b-a < 2.44 and .25 < d-c < .28]
            check(len(clipped) == 1, "partial tick")
            y = clipped+y
            first = 0
        y0, dy = fit(y, first)
        bounds = [r for i, c, r in boxes if i == frame and c == (0.,)*3]
        # Reconstruct frame center from outer edges and half-width at the left.
        left, right = min(r[0] for r in bounds), max(r[1] for r in bounds)
        half = x0-left
        frame_s = (right-left-2*half)*.2/dx
        check(.48 < half < .52 and abs(frame_s-ax["frame_s"]) < .0002, "duration")
        check(abs(dy-ax["y_step"]) < .02, "value scale")
        rows.append(dict(panel=ax["panel"], x0_pt=x0, pt_per_s=dx/.2, y0_pt=y0,
                         pt_per_unit=dy/ax["units_per_step"], frame_s=frame_s,
                         frame_difference_ms=1.e3*(frame_s-ax["frame_s"])))
    write(out/"publication.csv", rows)
    return rows


def coverage(file, panel, out):
    t, data = grid(out)
    scale = 8
    with pypdfium2.PdfDocument(file) as doc:
        page = doc[13]
        x0, _, _, top = page.get_bbox()
        bitmap = page.render(scale=scale).to_pil().convert("RGB")
    pixels = bitmap.load()
    radius = .75*scale
    rows = []
    for key, color in (("active", COLORS[1]), ("dissipated", COLORS[2])):
        target = tuple(round(255*v) for v in color)
        hits = 0
        for s, power in zip(t, data[key], strict=True):
            x = scale*(panel["x0_pt"]+s*panel["pt_per_s"]-x0)
            y = scale*(top-panel["y0_pt"]-power*panel["pt_per_unit"])
            hits += any((i+.5-x)**2+(j+.5-y)**2 <= radius**2 and
                        max(abs(a-b) for a, b in zip(pixels[i, j], target)) <= 30
                        for i in range(math.floor(x-radius), math.ceil(x+radius))
                        for j in range(math.floor(y-radius), math.ceil(y+radius)))
        rows.append(dict(trace=key, hits=hits, count=len(t), fraction=hits/len(t)))
    write(out/"coverage.csv", rows)
    check(all(r["fraction"] >= .97 for r in rows), "published stroke coverage")
    print(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preprint", type=Path)
    parser.add_argument("published", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"figure")
    args = parser.parse_args()
    check(sha(args.preprint) == PRINT and sha(args.published) == FINAL, "PDF SHA-256")
    axes = centerlines(args.preprint, args.out)
    panels = publication(args.published, axes, args.out)
    coverage(args.published, panels[0], args.out)


if __name__ == "__main__":
    main()
