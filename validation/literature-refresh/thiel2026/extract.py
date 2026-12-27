"""Audit two author supplements and read scalar values from the unmodified Figure 3 JPEG.

The script reads source files supplied separately. No model output, interpolation
grid of author simulations or third-party image processing service is used.
"""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from thiel_model import P, panels

ASSETS = {
    "previous-mmc.docx": ("S0010482525000186-mmc1.docx",
                          "c78caec2903a843c71c0056a783fb1202dc46662d4452429e78766a690beff80"),
    "apx.docx": ("S0010482525017251-mmc1.docx",
                 "4d7b429d091bb9cdd3a92ae602b144974f07f9ee94df9a18c1ab0a72cb260f76"),
    "gr3.jpg": ("S0010482525017251-gr3_lrg.jpg",
                "3f7a69f85d0a8ad6ac8e0ae363ccb8098b3e2755935babdc0c5b3d8dddeb71d1")}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
FIELDS = ("panel","e","r","dv","variable","x","y","value","flag","radius","count",
          "rms","one_px","rgb_distance","radius_change")


def tables(path):
    with ZipFile(path) as doc:
        root = ET.fromstring(doc.read("word/document.xml"))

    def words(cell):
        return "".join(n.text or "" for n in cell.iter() if n.tag in (W+"t", M+"t")).strip()

    return [[[words(c) for c in row.findall(W+"tc")] for row in t.findall(W+"tr")]
            for t in root.iter(W+"tbl")]


def check_sources(root):
    for name, (suffix, expected) in ASSETS.items():
        path = root/name
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected:
            url = "https://ars.els-cdn.com/content/image/1-s2.0-"+suffix
            raise ValueError(f"Missing or different {path}. Compare to {url}")
    rows = tables(root/"previous-mmc.docx")[0][1:]
    if len(rows) != len(P) or {row[0]:float(row[1]) for row in rows} != P:
        raise ValueError("Mismatch with supplementary Table S-1")
    equations = [row[-1] for table in tables(root/"apx.docx") for row in table]
    if equations != [f"(A{i})" for i in range(1,14)]:
        raise ValueError("Unexpected appendix labels")
    print("Verified three source hashes, 36 coefficients and A1–A13 labels")


def coordinates(panel, triple, row):
    """Linear interpolation between labelled tick centres, pixels from top left."""
    import numpy as np
    e, r, dv = triple
    if panel == 2:
        x = np.interp(r,[.2,.4,.6,.8,1],[2533,2683,2833,2984,3134])
        if r < .2:
            x = 2533+(r-.2)*750
    else:
        x = (307 if panel == 0 else 1395)+(e-.5)*260
    if panel == 0:
        yr = ([878,729,580,432,283], [1710,1561,1413,1264,1115])[row]
        y = np.interp(r,[.2,.4,.6,.8,1],yr) if r >= .2 else yr[0]+(.2-r)*745
    else:
        y = np.interp(dv,[-500,-250,0,250,500],[952,785,617,450,283])+832*row
    return float(x), float(y)


def colour_scale(im, row):
    import numpy as np
    from scipy.spatial import cKDTree
    # Exclude both black rims and compression next to the legend edges.
    top = (256,1088)[row]
    bottom = top+723
    yy = np.arange(top+8,bottom-8)
    rgb = np.array([np.median(im[y-1:y+2,3304:3321],axis=(0,1)) for y in yy])
    ticks = ([256,497,738,979],[1088,1269,1450,1630,1811])[row]
    labels = ([125,90,55,20],[9,7,5,3,1])[row]
    values = np.interp(yy,ticks,labels)
    # Repeated colours are inevitable with discrete colours and JPEG encoding.
    unique, inverse = np.unique(rgb,axis=0,return_inverse=True)
    means = np.bincount(inverse.ravel(), weights=values)/np.bincount(inverse.ravel())
    return cKDTree(unique), means, labels[0], labels[-1]


def read(im, scale, panel, row, x, y):
    import numpy as np
    tree, values, upper, lower = scale
    left, right = [(253,985),(1342,2073),(2430,3161)][panel]
    top = (256,1088)[row]
    fits = []
    for radius in (5,9,15,22,32,46,64):
        x0, x1 = max(left+6,round(x)-radius), min(right-6,round(x)+radius)
        y0, y1 = max(top+6,round(y)-radius), min(top+717,round(y)+radius)
        yy, xx = np.mgrid[y0:y1+1,x0:x1+1]
        dx, dy = xx-x, yy-y
        dist, index = tree.query(im[yy,xx])
        keep = (dist <= 8) & (dx**2+dy**2 <= radius**2)
        dx, dy = dx[keep], dy[keep]
        if dx.size < 35:
            continue
        # Do not extrapolate beneath lettering from a single visible side.
        if min((d>0).sum() for d in (dx,-dx,dy,-dy)) < .1*dx.size:
            continue
        mat = np.column_stack([np.ones(dx.size),dx,dy])
        data = values[index[keep]]
        w = np.exp(-.5*((dx**2+dy**2)/(.6*radius)**2))
        weights = w
        for _ in range(4):
            roots = np.sqrt(weights)
            fit, _, rank, _ = np.linalg.lstsq(mat*roots[:,None],data*roots,rcond=None)
            if rank < 3:
                raise ValueError("Singular colour fit")
            residual = data-mat@fit
            sigma = max((upper-lower)/256, float(1.4826*np.median(abs(residual))))
            weights = w*np.minimum(1, 1.5*sigma/np.maximum(1e-12,abs(residual)))
        rms = np.sqrt(np.average(residual**2,weights=weights))
        value = fit[0]
        flag = "low" if value <= lower+.02*(upper-lower) else (
               "high" if value >= upper-.02*(upper-lower) else "read")
        fits.append(dict(value=value,flag=flag,radius=radius,count=dx.size,rms=rms,
                         one_px=np.hypot(*fit[1:]),rgb_distance=np.median(dist[keep])))
        if len(fits) == 2:
            break
    if not fits:
        return dict(flag="obscured")
    result = fits[0]
    if len(fits) == 2:
        result["radius_change"] = fits[1]["value"]-fits[0]["value"]
    return result


def extract(path):
    from PIL import Image
    import numpy as np
    with Image.open(path) as image:
        if image.mode != "RGB" or image.size != (3589,2041):
            raise ValueError("Unexpected Figure 3 raster")
        im = np.asarray(image)
    for row, variable in enumerate(("map","co")):
        scale = colour_scale(im,row)
        for panel, triple in panels():
            x,y = coordinates(panel,triple,row)
            e,r,dv = triple
            yield dict(panel=panel+1,e=e,r=r,dv=dv,variable=variable,x=x,y=y,
                       **read(im,scale,panel,row,x,y))


def contour_crossings(path):
    """Additional check using annotated levels on separate line scans."""
    from PIL import Image
    import numpy as np
    with Image.open(path) as image:
        im = np.asarray(image)
    positions = (((480,710,800,910),(1690,1880,1950),(2640,2820,3050)),
                 ((1150,1300,1340),(1540,1880,1950),(2820,3050)))
    for row,groups in enumerate(positions):
        scale = colour_scale(im,row)
        for panel,coords in enumerate(groups):
            for coord in coords:
                horizontal = row==1 and panel==0
                lo,hi = (266,423) if horizontal else ((1640,1790) if row else (275,965))
                line = im[coord,lo:hi] if horizontal else im[lo:hi,coord]
                ids = np.where(line.max(axis=1)<60)[0]+lo
                centres = [float(v.mean()) for v in np.split(ids,np.where(np.diff(ids)>1)[0]+1)
                           if len(v)>2]
                if len(centres)!=3:
                    raise ValueError("Expected three distinct ink traces")
                for c,ratio in zip(centres,(.9,1.,1.1) if horizontal else (1.1,1.,.9)):
                    x,y = (c,coord) if horizontal else (coord,c)
                    fit = read(im,scale,panel,row,x,y)
                    yield dict(panel=panel+1,variable=("map","co")[row],x=x,y=y,
                               contour=ratio*(65,3)[row],value=fit["value"],radius=fit["radius"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--contours", type=Path)
    args = parser.parse_args()
    check_sources(args.sources)
    with args.out.open("x",encoding="utf-8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
        writer.writeheader()
        for record in extract(args.sources/"gr3.jpg"):
            writer.writerow({k:format(v, ".8g") if isinstance(v,float) else v
                             for k,v in record.items()})
    if args.contours:
        with args.contours.open("x",encoding="utf-8",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=("panel","variable","x","y","contour","value","radius"),
                                    lineterminator="\n")
            writer.writeheader()
            for row in contour_crossings(args.sources/"gr3.jpg"):
                writer.writerow({k:format(v,".8g") if isinstance(v,float) else v for k,v in row.items()})


if __name__ == "__main__":
    main()
