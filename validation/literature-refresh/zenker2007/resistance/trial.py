"""Fixed settings for the three-parameter experiment. Standard library only."""
import csv
import hashlib
import io
from itertools import product
import math
from pathlib import Path
from statistics import NormalDist
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(1,str(HERE.parent/"inference"))
from design import BALANCE_LIMIT, COLUMNS3, PA_LIMIT, require

PIXEL_SHA = "93c33805c6697eb1c99bebc24e51fcb23e0eb854e56aa25ef8d69841705aa803"
PIXELS = dict(A=8439,B=21143,C=13347)
AXES = dict(A=(326.41,251.95,262.70,161.11,228.65),
            B=(324.11,889.92,262.83,161.20,227.82),
            C=(309.75,1524.52,249.07,161.45,228.92))
FRACTION = .90
LEVELS = dict(A=30,B=50,C=70)
SD_R = dict(archive=.25,paper=.5)
OBS = ("prior","before","30","40","50","60","70")
GRIDS = dict(median=.5,q05=.05,q95=.95)
WIDTH = len(COLUMNS3.split(","))
BINS = (((625,3325,45),(3325,3825,60),(3825,9825,75)),
        ((0,.0125,15),(.0125,.15,30),(.15,1.65,30),(1.65,3.45,15)),
        ((0,.45,24),(.45,1.65,36),(1.65,3.45,15)))
CHECKS = list(product((850,3350,3500,3600,3800,4825,6800,9500),
                      (.00001,.01,.1,.5,1.,3.),(.01,.1,.5,1.,1.5,3.)))
# Shared by the median projection and all 12 stiff pressure controls.
MEDIAN_R_MIN = 0.001281560344654542


def minimum(sd,q):
    p = -math.expm1(math.log1p(-q)/1000000)
    norm = NormalDist(1,sd)
    low = norm.cdf(0)
    value = norm.inv_cdf(low+p*(1-low))
    if sd == .25 and q == .5:
        # One ulp in erf(-4/sqrt(2)) shifts this tail quantile by ~1e-13.
        # Check the derivation, then use the archived binary64 grid origin
        # so control inputs and their order can still be checked exactly.
        require(abs(value-MEDIAN_R_MIN) <= 1e-12, "Median resistance grid origin")
        return MEDIAN_R_MIN
    return value


def picture(q):
    return ([31+188.65*i for i in range(4,51)],
            [minimum(.5,q)+.07204*i for i in range(51)],
            [minimum(.25,q)+.04507*i for i in range(51)])


STIFF = list(product((850,3800,4825,9500),(.00001,.1,1.),(minimum(.25,.5),)))


def project(panel,t,c,r):
    x,y,w,h,z = AXES[panel]
    u,v = (t-3000)/4500,c/2.5
    return x+w*(u-v),y+h*(u+v)-z*r/2


def prior_log(t,c,r,sd):
    return -.5*(((t-4825)/1000)**2+((c-1)/.5)**2+((r-1)/sd)**2)


def events(t,c,r):
    return (t<3825,c<.1,r<.45)


def support(path=HERE/"support.csv"):
    data = path.read_bytes().replace(b"\r\n",b"\n")
    require(hashlib.sha256(data).hexdigest()==PIXEL_SHA,"Figure 7 digest")
    reader = csv.reader(io.StringIO(data.decode("ascii")))
    require(next(reader)==["panel","x","first_y","end_y_exclusive"],"Pixel schema")
    points = {key:[] for key in AXES}
    for key,x,lo,hi in reader:
        points[key].extend((int(x),y) for y in range(int(lo),int(hi)))
    for key,cloud in points.items():
        require(len(set(cloud))==len(cloud)==PIXELS[key],"Figure support")
    return points
