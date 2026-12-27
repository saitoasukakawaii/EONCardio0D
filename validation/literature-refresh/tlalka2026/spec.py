"""Pinned inputs and comparison axes for the Tlalka study."""
from math import fsum
from pathlib import Path

HERE = Path(__file__).resolve().parent
ZIP_SHA = "6379841bdc16b74a194a154d819c0d3b177e4d8ef0a2515cd4333055bdd1470d"
JULIA_SHA = "984dd8dda2efbfbdf78ddc00cb3a9628a3de802483830814ffeb43835cb4db22"
PAPER_SHA = "a396dd84792fd820e80c796482062dc135bc6321c9f5e95614abb637d688b339"
NAMES = ("HR","MAP","SV")
LABELS = ("base","1","2")
# Tables 4 and 5. Columns are baseline, solution 1, solution 2.
GAIN = ((92.,2.,.0675,.53,-.13,-265.4),
        (94.,44.,.15,2.99,-.35,-97.),
        (95.,43.,.15,2.96,-.34,-96.))
LOSSES = (.4982,.00023898,.00023892)
TARGET = (1.2281,.9325,.6186,270,270)
PRINTED = ((1.0435,.9474,.8788,180,180),
           (1.2351,.9196,.6213,270,270),
           (1.2333,.9197,.6224,270,270))
LIMIT = .01
ROUND = .00005
DRIFT = 1e-7
GRID = .002
PRESSURE = .01
VOLUME = .01
FLOW = .2
BEAT_KEYS = ("t_s","period_s","lv0_ml","lv1_ml","lv_min","lv_max","wrap",
             "ao_min","ao_max","ao_mean","av_ml","av_back_ml","mv_ml","mv_back_ml",
             "av_drain_ml","mv_drain_ml","av_drain_back_ml","mv_drain_back_ml")
COLUMNS = ("t_s,beat,start_s,period_s,elv,erv,"+
           ",".join(f"{letter}{k}" for letter,n in (("p",11),("v",11),("q",12))
                    for k in range(n))+
           ",afferent,sym_period,upper_r,lower_r,left_peak,right_peak,vag_period,"
           "upper_tone,lower_tone")


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def loss(values,targets=TARGET):
    require(len(targets)>=len(values)>0,"invalid objective")
    return fsum(((x-t)/t)**2 for x,t in zip(values,targets))


def within_printed(values):
    require(len(values)==3,"three amplitude terms expected")
    return loss([t+max(0,abs(x-t)-ROUND) for x,t in zip(values,TARGET)])
