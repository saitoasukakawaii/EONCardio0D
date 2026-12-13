"""Read-only diagnostics from pinned archived data. Never change paper criteria."""
import csv
import json
from pathlib import Path
import sys
import numpy as np
from linear_reference import linear_circuit,modes,waveform_metrics,exponential_storage

BASE=Path(__file__).resolve().parents[1]/"replay"
def rows(path):
    with (BASE/path).open(encoding="utf-8",newline="") as f: return list(csv.DictReader(f))

def analyze():
    report={"scope":"Archive recalculation and local tangent analysis only; not new full-loop paper verification."}
    # Frozen KS local system in SI mechanics and mmHg/mL hydraulics.
    mass,area,elastance,g,ke,kf=.0004,.00047,.25,400.,538.24,.0004
    lam=elastance*g
    B=133.322*1e6*area**2*elastance
    ks=[]
    for sign in (1,-1):
        roots=np.roots([mass,kf+mass*lam,ke+kf*lam-sign*B,ke*lam])
        ks.append(dict(pressure_feedback_sign=sign,max_real_per_s=float(max(roots.real)),eigenvalues=[[float(x.real),float(x.imag)] for x in roots]))
    report["KS_mechanical_local"]={"coupling_N_per_m":B,"cases":ks,"note":"Opposite feedback sign is a diagnostic alternative, not a proposed paper correction. Frozen local system is not global stability."}
    t=rows("ks-regurgitation/traces.csv")
    groups=[]
    for source in sorted({r["source"] for r in t}):
        for n in (10000,20000):
            group=[r for r in t if r["source"]==source and int(r["steps"])==n]
            ar,= [r for r in group if r["case"]=="AR"]
            healthy,=[r for r in group if r["case"]=="healthy" and int(r["floor_deg"])==5]
            groups.append(dict(source=source,steps=n,opening_advance_ms=1000*(float(healthy["AV_onset"])-float(ar["AV_onset"])),
                               pressure_cross_advance_ms=1000*(float(healthy["pressure_cross_s"])-float(ar["pressure_cross_s"])),
                               reverse_peak_ml_s=float(ar["AV_dias_reverse"])))
    report["KS_event_archive"]=groups
    # The additional term if replacing L Qdot with d(LQ)/dt is Ldot Q.
    # CGS pressure conversion is explicit. Only use interior samples; no near-zero area.
    m=[]
    data=rows("mynard-followup/profile.csv")
    for mst in (.15,.10):
        group=[r for r in data if float(r["mst"])==mst]
        t,a,q=[np.array([float(r[k]) for r in group]) for k in ("t_s","eon_area","eon_q")]
        if np.any(a<=0) or np.any(np.diff(t)<=0): raise ValueError("Invalid area or time")
        da=(a[2:]-a[:-2])/(t[2:]-t[:-2])
        term=-1.06*q[1:-1]*da/(a[1:-1]**2*1333.22)
        m.append(dict(mst=mst,interior_samples=len(term),length_cm=1.,extra_term_mmHg_min=float(min(term)),
                      extra_term_mmHg_max=float(max(term)),extra_term_mmHg_rms=float(np.sqrt(np.mean(term**2)))))
    report["Mynard_extra_momentum_term"]=m
    # Publisher Fig 13 original pixel calibration. Rebuild pairs independently
    # from archived observations and native samples at identical physical time.
    specs={"a":("Ppul",[77.2,115.85,154.2,192.8],30,-5,46.05,328.95),
           "b":("Pao",[50.8,86.5,122.2,158.,193.8],110,-10,389.2,672.),
           "c":("Qpa",[264.8,298.2,331.8,365.2,398.55],400,-100,46.05,328.95),
           "d":("Qsa",[269.8,303.,336.1,369.35,402.55],400,-100,389.2,672.)}
    obs=rows("varanis-figure/observations.csv"); samples=rows("varanis-figure/samples.csv")
    figures=[]
    for panel,(name,ticks,y0,dy,left,right) in specs.items():
        k,b=np.polyfit(ticks,y0+dy*np.arange(len(ticks)),1)
        pts=sorted((int(r["x"]),k*(float(r["y_top"])+float(r["y_bottom"]))/2+b) for r in obs if r["panel"]==panel and int(r["b_milli"])==40)
        x,a=np.array(pts).T
        t=(x-left)*1.6/(right-left)
        for source in ("table","history"):
            s={int(r["x"]):float(r["value"]) for r in samples if r["panel"]==panel and r["source"]==source}
            if set(s)!=set(x) or len(x)!=282: raise ValueError("Pair mismatch")
            z=np.array([s[int(i)] for i in x])
            d=waveform_metrics(a,z)
            peaks=[]
            for beat in (0,1):
                ix=np.flatnonzero((t>=beat*.8)&(t<(beat+1)*.8))
                peaks.append(float(1000*(t[ix[np.argmax(z[ix])]]-t[ix[np.argmax(a[ix])]])))
            figures.append(dict(quantity=name,source=source,peak_lag_ms=peaks,**d))
    report["Varanis_fixed_phase"]=figures
    report["Varanis_local_inventory_example_ml"]=exponential_storage(89.24,1.47,.023)-exponential_storage(86,1.47,.023)
    A,_,_,_=linear_circuit([.08,1.6,20.5,None],[(0,1,.003,.000062),(1,2,1.07,.0017),(2,3,.075,0)])
    report["Sharma_postclosure_modes"]=modes(A)
    return report

if __name__=="__main__":
    s=json.dumps(analyze(),indent=2,allow_nan=False)+"\n"
    if len(sys.argv)>1: Path(sys.argv[1]).write_text(s,encoding="utf-8")
    print(s)
