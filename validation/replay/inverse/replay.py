"""Tonini 2025 Table 2. Only LV SV fixes the unspecified total storage."""
import csv
import json
import math
import statistics
import subprocess
from pathlib import Path

ROOT = Path("out")
ROOT.mkdir(exist_ok=True)
HERE = Path(__file__).parent
TARGET = 64.1

def forward(v, n, tag):
    csvfile = ROOT/(tag+".csv")
    subprocess.run(["build/tonini", str(HERE/"tonini.yaml"), str(n), str(v),
                    str(csvfile)], check=True)
    with csvfile.open() as f:
        data = {name: list(map(float, values)) for name, *values in zip(*csv.reader(f))}
    assert len(data["beat"]) == n*2 and data["beat"] == [24]*n+[25]*n
    if not all(math.isfinite(x) for col in data.values() for x in col):
        raise ValueError("invalid trace")
    y = {k: a[-n:] for k, a in data.items()}
    lv = y["V_LV"]
    sv = max(lv)-min(lv)
    print("STEP", tag, v, sv, flush=True)
    return sv, data, y


def check(data, y):
    # Reconstruct all volume changes and valve laws at backward-Euler endpoints.
    ports = {"LA":("pven","MV"), "LV":("MV","AV"), "SA":("AV","art"),
             "SC":("art","cap"), "SV":("cap","ven"), "RA":("ven","TV"),
             "RV":("TV","PValve"), "PA":("PValve","part"), "PC":("part","pcap"),
             "PV":("pcap","pven")}
    n = len(y["beat"])
    dt = .75/n
    worst, flux = 0., 0.
    for name, (qin, qout) in ports.items():
        v = data["V_"+name]
        sign = int(name=="PV") - int(name=="PC")
        for j in range(n):
            rate = y["Q_"+qin][j]-y["Q_"+qout][j]+sign*y["Q_shunt"][j]
            worst = max(worst, abs(v[j+n]-v[j+n-1]-dt*rate))
    for name, a, b in [("MV","LA","LV"), ("AV","LV","SA"),
                       ("TV","RA","RV"), ("PValve","RV","PA")]:
        for pa,pb,q in zip(y["P_"+a],y["P_"+b],y["Q_"+name]):
            w = .5-math.atan(100*math.pi*(pa-pb))/math.pi
            expected = (pa-pb)*math.exp(-w*math.log(94168)-(1-w)*math.log(.0063))
            flux = max(flux, abs(q-expected))
    if worst>1e-8 or flux>1.1e-7:
        raise ValueError((worst, flux))
    period = max(max(abs(a-b) for a,b in zip(col[:n],col[n:]))
                 for k,col in data.items() if k.startswith("V_"))
    return dict(max_balance_ml=worst, valve_error_ml_s=flux, max_beat_dV_ml=period)


def metrics(y):
    mean = statistics.fmean
    lv, rv = y["V_LV"], y["V_RV"]
    sv = max(lv)-min(lv)
    # BSA is inferred only for reporting indexed metrics. No indexed score.
    bsa = (42.7 + TARGET)/59.7
    rows = {"LV_SV":(sv,TARGET), "LV_ESV":(min(lv),42.7),
            "LV_EF":(100*sv/max(lv),60.), "RV_EF":(100*(1-min(rv)/max(rv)),52.2),
            "RV_minus_RA_max":(max(a-b for a,b in zip(y["P_RV"],y["P_RA"])),17.4)}
    for name, high, low, avg in [("SA",109.6,71.3,None), ("PA",23.6,15.9,19.5),
                                  ("LA",10.3,5.7,8.8), ("RA",9.6,4.4,6.9),
                                  ("LV",110.5,4.,None), ("RV",25.2,3.4,None)]:
        p = y["P_"+name]
        rows[name+"_max"], rows[name+"_min"] = (max(p),high), (min(p),low)
        if avg is not None:
            rows[name+"_mean"] = mean(p),avg
    rows.update({"PWP_min":(min(y["P_PV"]),11.5), "PWP_mean":(mean(y["P_PV"]),12.),
                 "SVR":((mean(y["P_SA"])-mean(y["P_RA"]))/(mean(y["Q_AV"])*.06),16.2),
                 "PVR":((mean(y["P_PA"])-mean(y["P_LA"]))/(mean(y["Q_PValve"])*.06),2.09),
                 "shunt_pct":(100*mean(y["Q_shunt"])/mean(y["Q_PValve"]),4.73),
                 "I_LA_max":(max(y["V_LA"])/bsa,22.2), "I_LV_EDV":(max(lv)/bsa,59.7),
                 "I_RA_max":(max(y["V_RA"])/bsa,29.3), "I_RV_EDV":(max(rv)/bsa,68.2),
                 "I_RV_ESV":(min(rv)/bsa,32.6), "I_CO":(mean(y["Q_AV"])*.06/bsa,2.9)})
    return rows


if __name__ == "__main__":
    # Secant iteration changes only the systemic vein's initial inventory.
    x0, x = 2850., 3150.
    g0 = forward(x0, 3000, "nominal")[0]-TARGET
    for k in range(5):
        sv,data,y = forward(x,3000,"trial"+str(k))
        g = sv-TARGET
        if abs(g)<1e-4:
            break
        x0, x, g0 = x, x-g*(x-x0)/(g-g0), g
    else:
        raise RuntimeError("volume closure failed")
    coarse = metrics(y)
    _,data,y = forward(x,6000,"fine")
    print("BUDGET",json.dumps(check(data,y)))
    with (ROOT/"comparison.csv").open("w",newline="") as f:
        w = csv.writer(f)
        w.writerow(["key","scope","paper","dt_250us","dt_125us","error_pct"])
        for key,(value,ref) in metrics(y).items():
            scope = ("fit" if key=="LV_SV" else "indexed" if key.startswith("I_")
                     else "proxy" if key.startswith("PWP") else "derived" if key in
                     ("SVR","PVR","shunt_pct","LV_EF") else "comparison")
            row = [key,scope,ref,coarse[key][0],value,100*(value/ref-1)]
            print("ROW",json.dumps(row))
            w.writerow(row)
