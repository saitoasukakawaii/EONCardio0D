"""Digitize figures 10 and 13 of Drost & Drost. Attribution and sources in protocol.md."""
import argparse
from pathlib import Path

from pypdf import PdfReader

from common import ROOT, PAPER, T, LEVELS, check, crop, integral, sha, write

# Pinned PDF only. First path operation of each feature, numbered from
# zero in the page content stream. All figure-local matrices are translations.
PANELS = {
    "zero": (15, (5296, 5638, 5980, 6315), (6643, 7135, 7635, 8116),
             (8927, 8955, 8977, 9009), 9184, 9387),
    "proximal": (11, (631, 934, 1232, 1481), (1751, 2231, 2650, 2899),
                 (3200, 3225, 3243), 3364, 3688),
    "distal": (11, (3862, 4168, 4464, 4687), (4914, 5398, 5778, 5970),
               (6403, 6423, 6441), 6562, 6819),
}
UPPER = (15, (856, 1197, 1540, 1865), (2100, 2628, 3139, 3639),
         (3885, 3914, 3936, 3968), 4143, 4365)


def path(ops, start, paint=b"S", color=None):
    mat = next(a for a, op in reversed(ops[start-14:start]) if op == b"cm")
    check(mat[:4] == [1, 0, 0, 1], f"transform {start}")
    if color is not None:
        last = next(a for a, op in reversed(ops[:start]) if op == b"rg")
        check(tuple(last) == color, f"unexpected color {start}")
    points, i = [], start
    while ops[i][1] != paint:
        a, op = ops[i]
        check(op in (b"m", b"l", b"h"), f"path {start}")
        if a:
            x, y = a
            points.append((float(mat[4])+float(x), float(mat[5])+float(y)))
        i += 1
    return points


def scale(ticks):
    delta = (ticks[-1]-ticks[0])/(len(ticks)-1)
    check(delta > 0 and max(abs(u-i*delta-ticks[0]) for i, u in enumerate(ticks)) < .005,
          "irregular ticks")
    return delta


def pressure(ops, name, folder):
    if name == "zero":
        x0, x5 = (path(ops, n)[0][0] for n in (4717, 4765))
        ticks = [path(ops, n)[0][1] for n in (4899, 4954, 5017)]
        curve = path(ops, 5236)
    else:
        combined = path(ops, 441)
        x0, x5 = combined[0][0], combined[2][0]
        ticks = [combined[4][1], path(ops, 505)[0][1], path(ops, 568)[0][1]]
        curve = path(ops, 787)
    dx, dy = (x5-x0)*2, scale(ticks)/20
    t, p = zip(*(((x-x0)/dx, 60+(y-ticks[0])/dy) for x, y in curve))
    check(t[0] == 0 and .888 < t[-1] < .89 and min(p) > 60, "pressure range")
    integral(t, p)
    write(folder / f"pressure_{name}.csv",
          (dict(time_s=u, value=v) for u, v in zip(t, p)))
    return dict(panel=name, x0=x0, units_s=dx, y60=ticks[0], units_mmhg=dy,
                n=len(t), last_s=t[-1], p0=p[0], p_last=p[-1])


def edge(points, zero, offset, dx, dy, negative_lobe=False):
    # PDF polygons run in either direction and can start in the middle.
    # Remove the closing edges along zero without clipping negative flows.
    # In the proximal 90% blue patch two interior zero crossings are
    # shared by adjacent subpaths. Preserve one copy at each crossing.
    z = sorted(x for x, y in points if abs(y-zero) < .009)
    check(2 <= len(z) <= 3 or (negative_lobe and len(z) == 6), "unexpected closure")
    xy = [(x, y) for x, y in points if abs(y-zero) >= .009]
    if negative_lobe:
        check(len(z) == 6 and z[1] == z[2] and z[3] == z[4], "zero crossings")
        xy += [(z[1], zero), (z[3], zero)]
    xy.sort()
    check(abs(xy[0][0]-z[0]) < .002 and abs(xy[-1][0]-z[-1]) < .002, "edge endpoints")
    return [((x-offset)/dx, (y-zero)/dy) for x, y in xy]


def flow(ops, name, folder):
    _, systole, diastole, ticks, line, frame = UPPER if name == "upper" else PANELS[name]
    vertical = [path(ops, n)[0][1] for n in ticks]
    zero, dy = vertical[0], scale(vertical)
    walls = path(ops, frame)
    x0, x4 = walls[0][0], walls[2][0]
    dx = (x4-x0)/(4*T)
    black = path(ops, line)
    for group, (level, red, blue) in enumerate(zip(LEVELS, systole, diastole)):
        s = path(ops, red, b"f", (1, 0, 0))
        d = path(ops, blue, b"f", (0, 0, 1))
        offset = min(x for x, y in s)
        check(abs(offset-x0-group*T*dx) < .006, "panel origin")
        left = edge(s, zero, offset, dx, dy)
        right = edge(d, zero, offset, dx, dy, name == "proximal" and level == 90)
        split = (left[-1][0]+right[0][0])/2
        check(.00085 < right[0][0]-left[-1][0] < .00115, "red/blue boundary")
        t, q = zip(*(left+right))
        check(t[0] == 0 and .8888 < t[-1] < .8892, "time axis")
        volume = integral(t, q)
        write(folder / f"{name}_{level}.csv", (dict(time_s=a, value=b) for a, b in zip(t, q)))
        # No line joining two different stenosis levels belongs to either beat.
        a, b = zip(*(((x-offset)/dx, (y-zero)/dy) for x, y in black
                     if x0+group*T*dx-.001 <= x < x0+(group+1)*T*dx-.001))
        first, last = max(a[0], t[0]), min(a[-1], t[-1])
        check(first < .005 and last > .885, "stroke coverage")
        stroke = integral(*crop(a, b, first, last))
        fill = integral(*crop(t, q, first, last))
        yield dict(panel=name, reduction=level, x0=offset, units_s=dx, y0=zero, units_ml_s=dy,
                   red=len(left), blue=len(right), red_end_s=left[-1][0], blue_start_s=right[0][0],
                   split_s=split, last_s=t[-1], q0=q[0], q_last=q[-1], volume_ml=volume,
                   black_n=len(a), first_common_s=first, last_common_s=last,
                   black_ml=stroke, fill_ml=fill, delta_ml=stroke-fill,
                   matched=int(abs(stroke-fill) <= max(.002, .01*abs(fill))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"figure")
    parser.add_argument("--upper-out", type=Path, help="also extract the multiscale Fig. 13 upper row")
    args = parser.parse_args()
    check(sha(args.paper) == PAPER, "expected PMC11933184.1 PDF")
    pdf = PdfReader(args.paper)
    pages = {n: pdf.pages[n-1].get_contents().operations for n in (11, 15)}
    write(args.out/"p_axes.csv", (pressure(pages[15], k, args.out) for k in ("zero", "multi")))
    groups = [a for name, (n, *_) in PANELS.items() for a in flow(pages[n], name, args.out)]
    write(args.out/"q_axes.csv", groups)
    print("strokes vs fills", sum(a["matched"] for a in groups), "/", len(groups),
          "flow vertices", sum(a["red"]+a["blue"] for a in groups))
    if args.upper_out:
        rows = list(flow(pages[15], "upper", args.upper_out))
        write(args.upper_out/"q_axes.csv", rows)
        print("upper: strokes vs fills", sum(a["matched"] for a in rows), "/", len(rows),
              "flow vertices", sum(a["red"]+a["blue"] for a in rows))


if __name__ == "__main__":
    main()
