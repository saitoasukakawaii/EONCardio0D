"""Extract numerical evidence from pinned open-access article and supplement.

Only these two EMF/PDF hybrids are understood. No general PDF reader or
external renderer is required to regenerate the coordinate tables.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
import struct
from xml.etree import ElementTree as ET
import zipfile
import zlib

from common import RANGES, S2, S3, check, digest, write

DOC = "9b5129dde9a738d2574972c4416279636a91aaf7ce4da6053fe36c463477f6da"
XML = {
    "15df045b4a068f4f479274908311d11b6ed70ec145b22257a5fc76f6c2d2398f",  # Europe PMC
    "25acb4b89126d2f7855bf370e5eb62d4ae14b0bcbd915dc04cdc01626d64725e",  # PMC Open Data
}
PDF = {2: "97385614580cad4a262118d317a1fdcfd8901ce34d615bbc4df89b2425d8c2aa",
       3: "4bb6bf9ed49fb19efaa41fb4a4acc7307090e5130918e63395ee43f88bebb92f"}
# Left-to-right ordering was not used to infer series identity.
# Match each panel's drawing matrix to the labelled graphic, then the
# stroke colours to the visible legend.
PANELS = {36.72595: "S2A", 313.3354: "S2B", 6.140473: "S2C",
          182.6924: "S2D", 359.6714: "S2E", 7.232757: "S3A",
          183.826: "S3B", 360.5134: "S3C"}
COLORS = {"0.2706 0.6784 0.6314": "A", "0.4275 0.2706 0.6784": "B",
          "0.6784 0.2706 0.3176": "D", "0.5216 0.6784 0.2706": "H",
          "0": "HFpEF", "0.749 0.1451 0.1059": "co",
          "0.2706 0.2706 0.6706": "counter", "0.2157 0.4039 0.4902": "LV"}


def article_tables(xml, word):
    article = ET.parse(xml).getroot()
    tab = article.find(".//body//table-wrap[@id='tab1']")
    main = [["".join(c.itertext()).strip() for c in tr] for tr in tab.findall(".//tr")]
    check(main[0][1:3] == ["Baseline", "HFpEF"] and main[1] == ["LP", "FEA"]*4, "table 1")
    tables = word.findall(".//{*}tbl")

    def table(n):
        def text(c):
            return "".join(e.text or "" for e in c.findall(".//{*}t")).strip()
        return [[text(c) for c in tr.findall("./{*}tc")] for tr in tables[n].findall("./{*}tr")]

    s1, s2 = table(0), table(1)
    check(s1[0][1:] == ["Baseline", "HFpEF"] and s1[1][2::3] == ["LP", "LP"], "S1")
    check([r[0] for r in s2[1:]] == ["HFpEF", *"ABCDEFGH"], "S2")
    rows = []

    def add(source, case, metric, value):
        metric = metric.split("(")[0].strip().replace(" ", "")
        units = {"CO": "L/min", "SV": "mL", "LVEDP": "mmHg", "LAPmean": "mmHg",
                 "PP": "mmHg", "LVPpeak": "mmHg"}
        check(re.fullmatch(r"\d+\.\d\d", value), value)
        rows.append(dict(source=source, case=case, metric=metric, unit=units[metric], value=value))

    for case, column in zip(("Baseline", "HFpEF", "pulsatile", "continuous"), (1, 3, 5, 7)):
        for row in main[2:]:
            add("T1", case, row[0], row[column])
    for case, column in zip(("Baseline", "HFpEF"), (2, 5)):
        for row in s1[2:]:
            add("S1", case, row[0], row[column])
    for row in s2[1:]:
        for key, v in zip(s2[0][1:], row[1:]):
            add("S2", row[0], key, v)
    check(len(rows) == 66, "LP table coverage")
    return rows


def content(emf, n):
    # EMR_HEADER, followed by a GDICOMMENT with a PDF representation.
    kind, size = struct.unpack_from("<II", emf)
    record, total = struct.unpack_from("<II", emf, size)
    check(kind == 1 and record == 70 and size+total <= len(emf), "EMF header")
    comment = emf[size:size+total]
    check(comment[12:16] == b"GDIC" and comment[40:44] == b" FDP", "EMF representation")
    length, offset = struct.unpack_from("<II", comment, 48)
    payload = comment[12+offset:12+offset+length]
    check(payload.startswith(b"%PDF-1.3") and sha256(payload).hexdigest() == PDF[n], "PDF digest")
    before, data = payload.split(b"stream\n", 1)
    check(b"4 0 obj" in before and b"/FlateDecode" in before, "PDF stream")
    return " ".join(zlib.decompress(data).decode("latin1").split())


def frame(panel, paths):
    borders = [p for p in paths if len(p) == 2]
    # S3C strokes its horizontal baseline twice. Use the extent of
    # axis/tick lines and verify all four complete edges separately.
    xs, ys = zip(*(point for pair in borders for point in pair))
    left, right, bottom, top = min(xs), max(xs), max(ys), min(ys)
    w, h = right-left, bottom-top
    check(w > 0 and h > 0 and all([(left, y), (right, y)] in borders for y in (bottom, top))
          and all([(x, bottom), (x, top)] in borders for x in (left, right)), f"{panel} frame")
    xmin, xmax, dx, ymin, ymax, dy = RANGES[panel]
    # Verify labelled positions against every lower and left tick.
    xticks = [x for (x, y), (u, v) in borders if y == bottom and x == u and 0 < y-v < 6]
    yticks = [y for (x, y), (u, v) in borders if x == left and y == v and 0 < u-x < 6]
    X = ([left+i*dx*w/(xmax-xmin) for i in range(len(xticks))] if dx
         else [186+2/3, 290, 393+1/3])
    Y = [bottom-i*dy*h/(ymax-ymin) for i in range(len(yticks))]
    check(len(xticks) == (int((xmax-xmin)/dx+1e-5)+1 if dx else 3)
          and len(yticks) == int((ymax-ymin)/dy+1e-5)+1, f"{panel} tick count")
    residual = max(abs(a-b) for a, b in zip(xticks+yticks, X+Y))
    check(residual < .0001, f"{panel} ticks")
    return dict(panel=panel, left=left, bottom=bottom, width=w, height=h,
                xmin=xmin, xmax=xmax, ymin=ymin, ymax=ymax,
                x_ticks=len(xticks), y_ticks=len(yticks), max_tick_error=residual)

def graphics(t, n, out):
    axes, metadata, bars = [], [], []
    graphics_paths = defaultdict(list)
    curves = {}
    counts = defaultdict(int)
    pattern = r"q ([0-9. -]+) cm ([0-9.mlhre -]+) S Q"
    strokes = list(re.finditer(pattern, t))
    check(len(strokes) == (219 if n == 2 else 115), "unparsed stroke")
    for index, hit in enumerate(strokes):
        matrix = tuple(map(float, hit[1].split()))
        panel = PANELS.get(matrix[-2])
        if panel is None:
            continue  # overlay legend and its own axes
        check(matrix[1:3] == (0., 0.) and matrix[0] > 0 and matrix[3] < 0, "affine frame")
        commands = hit[2].split()
        rectangle = commands[-1] == "re"
        if rectangle:
            check(panel == "S3C" and len(commands) == 5, "unknown rectangle")
        else:
            check(commands[2::3] == ["m"]+["l"]*(len(commands)//3-1)
                  and len(commands) % 3 == 0, "unknown path")
            points = list(zip(map(float, commands[::3]), map(float, commands[1::3])))
            if len(points) == 2:
                graphics_paths[panel].append(points)
                continue
        color = t[:hit.start()].rsplit(" SC ", 1)[0].split()[-3:]
        name = COLORS["0" if color[-1] == "0" else " ".join(color)]
        if rectangle:
            x, y, w, h = map(float, commands[:-1])
            check(abs(y+h-374) < .0001, "bar base")
            bars.append(dict(case=name, x=x, y=y, w=w, h=h))
            continue
        key = panel, name
        copies = counts[key]
        counts[key] += 1
        if copies:
            check(key == ("S3A", "LV") and points == curves[key], "unexplained duplicate")
            continue
        curves[key] = points
        # The white legend is painted later in its clipping rectangle.
        # Count hidden centres, keeping every underlying vector vertex.
        covered = 0
        if panel in ("S2A", "S2B"):
            left, bottom, width, height = (
                (166.6248, 677.2649, 122.7344, 53.27015) if panel == "S2A"
                else (465.0236, 679.943, 41.39275, 50.01606))
            check(f"{left} {bottom} {width} {height} re W n" in t[hit.end():], "legend")
            for x, y in points:
                px, py = matrix[0]*x+matrix[4], matrix[3]*y+matrix[5]
                covered += int(left <= px <= left+width and bottom <= py <= bottom+height)
        metadata.append(dict(panel=panel, case=name, stroke=index, color=" ".join(color[-3:])
                             if name != "HFpEF" else "0", vertices=len(points),
                             behind_legend=covered))
    expected = {("S2"+p, k) for p in "ABCDE" for k in (S2[:-1] if p == "A" else S2)}
    if n == 3:
        expected = {("S3"+p, k) for p in "AB" for k in S3}
        check(counts["S3A", "LV"] == 4 and tuple(r["case"] for r in bars) == S3, "S3")
        write(out/"bars.csv", bars)
    check(set(curves) == expected, "trace coverage")
    for panel in sorted(graphics_paths):
        axes.append(frame(panel, graphics_paths[panel]))
    for row in metadata:
        key = row["panel"], row["case"]
        row["copies"] = counts[key]
        path = out/f"{key[0]}_{key[1]}.csv"
        write(path, [dict(x=x, y=y) for x, y in curves[key]])
        row["sha256"] = digest(path)
    return axes, metadata


def extract(docx, xml, out):
    check(digest(docx) == DOC and digest(xml) in XML, "unexpected document version")
    out.mkdir(exist_ok=True, parents=True)
    axes, traces = [], []
    with zipfile.ZipFile(docx) as source:
        word = ET.fromstring(source.read("word/document.xml"))
        write(out/"tables.csv", article_tables(xml, word))
        for n in (2, 3):
            t = content(source.read(f"word/media/image{n}.emf"), n)
            frames, paths = graphics(t, n, out)
            axes.extend(frames)
            traces.extend(paths)
    check(len(axes) == 8 and len(traces) == 30, "panel coverage")
    write(out/"axes.csv", axes)
    write(out/"traces.csv", traces)
    print(len(axes), "frames,", len(traces), "unique traces,", sum(t["vertices"] for t in traces),
          "points, 3 bars, 66 LP values")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docx", type=Path, required=True)
    parser.add_argument("--xml", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    extract(args.docx, args.xml, args.out)
