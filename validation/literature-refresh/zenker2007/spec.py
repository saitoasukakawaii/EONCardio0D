"""Pinned author resources and numerical limits. Standard library only."""
import csv
import hashlib
import io
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_SHA = "ce0c0022d30ac76e258ab45bf71e8a5738f7f96e195fc23a3b5a893ce7fb660d"
PDF_SHA = "1b1206908610ec5b2c02cf315e55e772c2b4367ebce22e2059623becb1d16b3d"
POINT_SHA = "add7c801efcb23c863e3e7992438df70c2fb5e06f992e8b87a1be8de5b480e8e"
SERIES = ("logc=-2","logc=-1.5","logc=-1","logc=-0.5","logc=0","logc=0.5")
CHANNELS = ("Pa_mmHg","Pv_mmHg","HR_bpm","CO_ml_s")
TRANSIENT = (1,1.5,2,2.5,3,5,7.5,10,15,20,25,30,35,40,44)
FIG_LIMITS = {"3":.25,"4":2.,"8":.4,"9":.25}
NAMES = "ES_ml ED_ml Va_ml Vv_ml S Pa_mmHg Pv_mmHg HR_bpm CO_ml_s SV_ml predicted_SV_ml cap_ml_s".split()
TOLERANCE = dict(zip(NAMES,(.001,.001,.001,.001,1e-5,.0002,.0002,.001,.003,.001,.001,.003)))
CONSTANTS = {"text_s1":(2.0324752955106176,.0656531511587801,7.144138964462638),
             "table":(2.03,.066,7.14)}
LEDGER = 1e-7
RESIDUAL = 1e-8
FIT_TOL = {"relative":1e-3,"pressure_mmHg":.01}
BREAKS = (0,600,1600,2000,3000,3600)
RATES = (0.,-1.,0.,1.,0.)
GRID = [(vol,step/2) for step in range(-4,2) for vol in range(3000,8001,100)]
STEADY = [(vol,exp,fb) for fb in (0,1) for vol,exp in GRID]+[(4825,0,1),(3825,0,1)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def readings(path=HERE/"readings.csv"):
    raw = path.read_bytes().replace(b"\r\n",b"\n")
    require(hashlib.sha256(raw).hexdigest()==POINT_SHA,"Unexpected digitization")
    result = list(csv.DictReader(io.StringIO(raw.decode("utf8"))))
    expected = [("3",k,v) for v in range(11,34) for k in SERIES]
    expected += [("4",k,t) for t in range(100,3600,100)
                 if t not in (600,1500,1600,2000,2100,3000) for k in CHANNELS]
    expected += [("8","SV_ml",t) for t in TRANSIENT]
    expected += [("9","P_mmHg",v) for v in range(5,51,5)]
    require([(r["figure"],r["series"],float(r["input"])) for r in result]==expected,
            "Unexpected sampling")
    return result
