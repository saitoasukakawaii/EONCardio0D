"""Draw the observed Fig. 4 area and area predicted directly from Fig. 5."""
import csv
from pathlib import Path
import sys


with Path(sys.argv[1]).open() as f:
    rows = list(csv.DictReader(f))
navy, coral, teal, axis = "#163147", "#B44229", "#037368", "#455D70"
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="360" viewBox="0 0 960 360">',
       '<title>Effective aortic area from the opening index in Fig. 5, compared with Fig. 4</title>',
       '<rect width="960" height="360" fill="#fff"/>',
       '<g font-family="DejaVu Sans, sans-serif">']


def label(x, y, text, size=13, color=axis, anchor="start", weight=400):
    svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
               f'font-weight="{weight}" font-size="{size}">{text}</text>')


def line(x1, y1, x2, y2, color, width=1):
    svg.append(f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')


def dot(x, y):
    svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.7" fill="#fff" stroke="{navy}" stroke-width="1.7"/>')


dot(65, 25)
label(78, 30, "Fig. 4 area", 14, navy)
line(210, 25, 238, 25, coral, 3)
label(247, 30, "Fig. 5 × published maximum", 14, coral)
line(500, 25, 528, 25, teal, 3)
label(537, 30, "Fig. 5 × 0.68 cm²  ·  severe, hypothesis only", 14, teal)
for case, left, ymax, title in [("mild", 65, 4, "Mild stenosis"), ("severe", 535, 1.2, "Severe stenosis")]:
    label(left, 74, title, 19, navy, weight=700)
    label(left+394, 73, "Area (cm²)", anchor="end")
    for i in range(5):
        y = 296-i*50
        line(left, y, left+394, y, "#D5E0E4")
        label(left-10, y+5, f"{ymax*i/4:g}", anchor="end")
    for i in range(7):
        label(left+394*i/6, 316, 100*i, anchor="middle")
    label(left+197, 342, "Time from opening (ms)", anchor="middle")
    data = [row for row in rows if row["case"] == case]

    def point(r, key):
        return left+394*float(r["t_s"])/.6, 296-200*float(r[key])/ymax

    for key, color in [("area_table", coral), ("area_hypothesis", teal)]:
        if case == "mild" and key == "area_hypothesis":
            continue
        points = " ".join("%.1f,%.1f" % point(r, key) for r in data)
        svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3"/>')
    for r in data[::6]:
        dot(*point(r, "area_fig4"))
svg.append("</g></svg>")
print("\n".join(svg))
