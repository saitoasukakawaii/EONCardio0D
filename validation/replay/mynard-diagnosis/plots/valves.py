"""Compare native C++ outputs with independently measured effective areas."""
import csv
from pathlib import Path
import sys


with Path(sys.argv[1]).open() as f:
    rows = list(csv.DictReader(f))
navy, coral, teal, axis = "#163147", "#B44229", "#037368", "#455D70"
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="615" viewBox="0 0 960 615">',
       '<title>Effective area of pulmonary and mitral valves</title>',
       '<rect width="960" height="615" fill="#fff"/>',
       '<g font-family="DejaVu Sans, sans-serif">']


def label(x, y, text, size=13, color=axis, anchor="start", weight=400):
    svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
               f'font-weight="{weight}" font-size="{size}">{text}</text>')


def line(x1, y1, x2, y2, color, width=1):
    svg.append(f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')


def dot(x, y):
    svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.7" fill="#fff" stroke="{navy}" stroke-width="1.7"/>')


dot(65, 25)
label(78, 30, "Digitized effective area", 14, navy)
line(310, 25, 338, 25, teal, 3)
label(347, 30, "EON, prescribed pressure gradient", 14, teal)
label(929, 30, "Area (cm²)", anchor="end")
cases = [("PV", "Normal pulmonary valve", 8),
         ("PV_PH", "Pulmonary hypertension", 8),
         ("MV", "Normal mitral valve", 8),
         ("MV_MS", "Mitral stenosis", 2.4)]
for idx, (case, title, ymax) in enumerate(cases):
    left = 65 + (idx % 2)*470
    bottom = 262 + (idx // 2)*265
    label(left, bottom-188, title, 19, navy, weight=700)
    for i in range(5):
        y = bottom-i*43
        line(left, y, left+394, y, "#D5E0E4")
        label(left-10, y+5, f"{ymax*i/4:g}", anchor="end")
    for i in range(5):
        label(left+394*i/4.5, bottom+22, 100*i, anchor="middle")
    if idx >= 2:
        label(left+197, bottom+58, "Time from first sample (ms)", anchor="middle")
    data = [row for row in rows if row["case"] == case]

    def point(r, key):
        return left+394*float(r["time_s"])/.45, bottom-172*float(r[key])/ymax

    points = " ".join("%.1f,%.1f" % point(r, "eon128_cm2") for r in data)
    svg.append(f'<polyline points="{points}" fill="none" stroke="{teal}" stroke-width="3"/>')
    for r in data[::4]:
        dot(*point(r, "observed_cm2"))
svg.append("</g></svg>")
print("\n".join(svg))
