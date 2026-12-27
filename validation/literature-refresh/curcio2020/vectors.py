"""Read CC BY vector graphics from Curcio et al., Figures 2-4, using pypdf.

The PDF is a single pinned version. Reject unfamiliar drawing primitives
instead of guessing how another PDF encodes axes, line styles or circles.
"""
import argparse
from dataclasses import dataclass
import hashlib
import logging
import math
from pathlib import Path

from common import CHANNELS, write
from tables import HERE, require

PDF_SHA = "cc7cc9a3a3bf7304ed5e5c23e8969db990319eabb5bc1d16fcf0d5899e01f4bb"
# Limits and tick intervals read from the printed labels, left to right by row.
AXES = {
    "pa": [(25, 70, 5), (35, 85, 5), (25, 70, 5), (20, 90, 10)],
    "hr": [(70, 170, 10), (70, 140, 10), (70, 170, 10), (70, 160, 10)],
    "co": [(1, 4, .5), (1.5, 4, .5), (1, 8, 1), (1, 4, .5)],
}


@dataclass
class Stroke:
    index: int
    color: tuple
    dashed: bool
    parts: list

    def box(self):
        xs, ys = zip(*(part[-1] for part in self.parts))
        return min(xs), max(xs), min(ys), max(ys)

    def center(self):
        x0, x1, y0, y1 = self.box()
        return (x0+x1)/2, (y0+y1)/2

    def subject(self):
        x, y = self.center()
        return 1+(x > 310)+2*(y < 525)


def strokes(page):
    current = None
    for index, (v, op) in enumerate(page.get_contents().operations):
        if op == b"q":
            require(current is None, "nested graphics state")
            current = Stroke(index, (), False, [])
            offset = None
            painted = False
        elif op == b"cm":
            require(current and offset is None and v[:4] == [1, 0, 0, 1], "affine transform")
            offset = tuple(map(float, v[-2:]))
        elif op == b"SCN":
            current.color = tuple(map(float, v))
        elif op == b"d":
            require(v == [[3, 2], 0], "dash pattern")
            current.dashed = True
        elif op in (b"m", b"l", b"c"):
            require(current and offset is not None and not painted, "unexpected path")
            coords = tuple((offset[0]+float(x), offset[1]+float(y))
                           for x, y in zip(v[::2], v[1::2]))
            current.parts.append(coords)
        elif op == b"S":
            require(current and current.color and current.parts, "unsupported line")
            painted = True
        elif op == b"Q":
            require(current and painted, "missing stroke")
            yield current
            current = None
        elif current:
            require(op in (b"CS", b"gs", b"w", b"j", b"J", b"M", b"h"), str(op))
    require(current is None, "unfinished path")


def frame(objects, channel, s):
    axes = [a.box() for a in objects if a.color == (.137, .129, .122) and len(a.parts) == 2]
    bottom, top = sorted((a for a in axes if a[1]-a[0] > 100), key=lambda a: a[2])
    left, right = sorted((a for a in axes if a[3]-a[2] > 100), key=lambda a: a[0])
    x0, x1, y0, _ = bottom
    y1 = top[2]
    yr0, yr1, dy = AXES[channel][s-1]
    xtop, dt = (600, 100) if (channel, s) == ("hr", 4) else (500, 50)
    # Figure 4d also has a short vertical frame stroke at the top left.
    xticks = sorted((a+b)/2 for a, b, c, d in axes if 1 < d-c < 4 and abs(d-y0) < 1)
    yticks = sorted((c+d)/2 for a, b, c, d in axes if 1 < b-a < 4 and
                    min(abs(b-x0), abs(a-x0)) < 1)
    require(len(xticks) == xtop//dt+1 and len(yticks) == round((yr1-yr0)/dy)+1,
            f"tick count {channel}/{s}")

    def deviation(values, lo, hi):
        return max(abs(v-lo-i*(hi-lo)/(len(values)-1)) for i, v in enumerate(values))

    deviation_pt = max(deviation(xticks, x0, x1), deviation(yticks, y0, y1),
                       abs(left[0]-x0), abs(right[0]-x1), abs(top[0]-x0), abs(top[1]-x1))
    require(deviation_pt < 1, "axis calibration")
    return dict(x0=x0, x1=x1, y0=y0, y1=y1, t_max=xtop, y_min=yr0, y_max=yr1,
                min_per_pt=xtop/(x1-x0), value_per_pt=(yr1-yr0)/(y1-y0),
                ticks=len(xticks)+len(yticks), tick_error_pt=deviation_pt)


def roots(control):
    # Derivative of a cubic Bezier, divided by 3.
    p, q, r, s = control
    a, b, c = s-3*r+3*q-p, 2*(r-2*q+p), q-p
    if abs(a) < 1e-12:
        return [] if abs(b) < 1e-12 else [-c/b]
    d = b*b-4*a*c
    if d < 0:
        return []
    return [(-b+math.sqrt(d))/(2*a), (-b-math.sqrt(d))/(2*a)]


def value(ctrl, t):
    u = 1-t
    if len(ctrl) == 2:
        return u*ctrl[0]+t*ctrl[1]
    return u**3*ctrl[0]+3*u*u*t*ctrl[1]+3*u*t*t*ctrl[2]+t**3*ctrl[3]


@dataclass
class Arc:
    x: tuple
    y: tuple
    t0: float
    t1: float
    xmin: float
    xmax: float

    def at(self, x):
        if x <= self.xmin:
            t = self.t0
        elif x >= self.xmax:
            t = self.t1
        elif len(self.x) == 2:
            t = (x-self.x[0])/(self.x[1]-self.x[0])
        else:
            lo, hi = self.t0, self.t1
            for _ in range(48):
                mid = (lo+hi)/2
                if value(self.x, mid) < x:
                    lo = mid
                else:
                    hi = mid
            t = (lo+hi)/2
        return value(self.y, t)


def segments(stroke, calib):
    # Split at all horizontal and vertical extrema, including small
    # backtracking portions of the original illustrator's curves.
    start = stroke.parts[0][0]
    for part in stroke.parts[1:]:
        x, y = zip(start, *part)
        start = part[-1]
        x = tuple(calib["t_max"] if a == calib["x1"] else
                  (a-calib["x0"])*calib["min_per_pt"] for a in x)
        y = tuple((b-calib["y0"])*calib["value_per_pt"]+calib["y_min"] for b in y)
        cuts = [0, 1]
        if len(x) == 4:
            cuts.extend(t for t in roots(x)+roots(y) if 0 < t < 1)
        cuts = sorted(set(cuts))
        for a, b in zip(cuts, cuts[1:]):
            lo, hi = value(x, a), value(x, b)
            if hi < lo:
                a, b, lo, hi = b, a, hi, lo
            yield Arc(x, y, a, b, lo, hi)


def extent(arcs, time, width=0):
    values = []
    for arc in arcs:
        if arc.xmin <= time+width and arc.xmax >= time-width:
            if arc.xmin == arc.xmax:
                values.extend((value(arc.y, arc.t0), value(arc.y, arc.t1)))
            else:
                values.extend((arc.at(time-width), arc.at(time+width)))
    if not values:
        return None
    return min(values), max(values)

def sample(arcs, calib, t):
    hit = extent(arcs, t)
    near = extent(arcs, t, calib["min_per_pt"])
    central = "" if not hit or hit[1]-hit[0] > 1e-7 else round(sum(hit)/2, 9)
    dy = calib["value_per_pt"]
    return dict(value=central, low=round(near[0]-dy, 9) if near else "",
                high=round(near[1]+dy, 9) if near else "")


def plate(objects, channel, s):
    calib = frame(objects, channel, s)
    curves = [a for a in objects if len(a.parts) > 100]
    require(len(curves) == 2 and sum(a.dashed for a in curves) == 1, "model paths")
    markers = [a for a in objects if a.color == (.188, .463, .725)]
    points = []
    meta = dict(subject=s, channel=channel, **calib, count=len(markers))
    samples = {}
    for curve in curves:
        key = "dashed" if curve.dashed else "solid"
        arcs = list(segments(curve, calib))
        meta[key+"_start"] = min(a.xmin for a in arcs)
        meta[key+"_end"] = max(a.xmax for a in arcs)
        samples[key] = arcs
        meta[key+"_ambiguous"] = 0

    for marker in sorted(markers, key=lambda a: a.center()):
        require(list(map(len, marker.parts)) == [1, 3, 3, 3, 3], "expected four quarter circles")
        a, b, c, d = marker.box()
        require(4 < b-a < 5 and 4 < d-c < 5, "unexpected marker size")
        x, y = marker.center()
        t = (x-calib["x0"])*calib["min_per_pt"]
        v = (y-calib["y0"])*calib["value_per_pt"]+calib["y_min"]
        obs = dict(subject=s, channel=channel, index=len(points)+1, operator=marker.index,
                   minute=round(t, 9), observed=round(v, 9))
        for key, arcs in samples.items():
            for k, val in sample(arcs, calib, t).items():
                obs[key+("" if k == "value" else "_"+k)] = val
        points.append(obs)

    rows = []
    for i in range(501):
        row = dict(subject=s, minute=i)
        for key in ("solid", "dashed"):
            result = sample(samples[key], calib, i)
            if result["value"] == "" and meta[key+"_start"] <= i <= meta[key+"_end"]:
                meta[key+"_ambiguous"] += 1
            for k, val in result.items():
                row[key+("" if k == "value" else "_"+k)] = val
        rows.append(row)
    return meta, points, rows


def extract(pdf, out):
    require(hashlib.sha256(pdf.read_bytes()).hexdigest() == PDF_SHA, "expected PMC7781723.1.pdf")
    import pypdf
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = pypdf.PdfReader(pdf)
    require(len(reader.pages) == 21, "PDF length")
    meta, markers = [], []
    for channel, number in zip(CHANNELS, (11, 12, 13)):
        paths = list(strokes(reader.pages[number-1]))
        series = []
        for s in range(1, 5):
            panel = [a for a in paths if a.subject() == s]
            scale, points, rows = plate(panel, channel, s)
            meta.append(scale)
            markers.extend(points)
            series.extend(rows)
            print(channel, s, len(points), "markers; max tick error",
                  round(scale["tick_error_pt"], 4), "pt; ambiguous",
                  scale["solid_ambiguous"], scale["dashed_ambiguous"])
        write(out / f"paths_{channel}.csv", series)
    write(out / "axes.csv", meta)
    write(out / "markers.csv", markers)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    extract(args.pdf, args.out)
