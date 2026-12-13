"""Paper-constraint diagnostics, never modify the original VAL inputs or thresholds."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import yaml

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
sys.path.insert(0,str(REPO/"validation/val"))
from curves import compare
OUT=Path("results/mechanics")
OUT.mkdir(parents=True,exist_ok=True)
raw=np.loadtxt(HERE/"kg.csv",skiprows=1,delimiter=",")
phase=(raw[:,0]-315)/1247
displacement=(331-raw[:,1])*.03/664
if not (len(phase)==313 and np.all(np.diff(phase)>0) and phase[0]==0 and phase[-1]==1):
    raise ValueError("bad figure")
np.testing.assert_allclose(displacement[0],displacement[-1],atol=1.e-8)


def dump(label, header, rows):
    with (OUT/(label+".csv")).open("w",newline="") as stream:
        w=csv.writer(stream,lineterminator="\n")
        w.writerow(header.split())
        for row in rows:
            if not np.isfinite(row[1:]).all():
                raise ValueError(row)
            w.writerow(row)
            print(label.upper(),",".join(map(str,row)))


def elasticity(t):
    x=(t-.92)%1
    a=.15+.05*np.where(x<.09,1-np.cos(2*np.pi*x/.09),0.)
    v=.1+1.2*np.where(t<.3,1-np.cos(np.pi*t/.3),np.where(t<.45,1+np.cos(np.pi*(t-.3)/.15),0.))
    return a,v


def weighted(t0,t1,t,x):
    # w and w' vanish at the window endpoints. Transfer both time derivatives
    # from displacement to w analytically. All lengths m and forces N.
    dt=t1-t0
    grid=np.linspace(t0,t1,4001)
    ea,ev=elasticity(grid)
    y=np.interp(grid,t,x)
    p=2*np.pi*(grid-t0)/dt
    w=(1-np.cos(p))/dt
    dw=2*np.pi*np.sin(p)/dt**2
    d2w=(2*np.pi)**2*np.cos(p)/dt**3
    integral=lambda z: (z[1:-1].sum()+.5*(z[0]+z[-1]))*dt/(len(grid)-1)
    coeff=.0004*d2w-.0004*dw+9000*w
    area=.00047*133.322
    tissue=integral((2.5*ea-20*ev)*w)
    required=(integral(coeff*y)-tissue)/area
    err=integral(np.abs(coeff))*(3*.03/664)/area
    return required,err,integral(w*y)*1.e3


def execute(name,config):
    path=OUT/(name+".yaml")
    path.write_text(yaml.safe_dump(config,sort_keys=False))
    r=subprocess.run(["build/eon-cardio0d",path,"--out",OUT],capture_output=True,text=True)
    if r.returncode not in (0,2):
        raise RuntimeError(r.stderr)
    info=json.loads(r.stdout)
    if info["cycles"]!=config["max_cycles"] or info["volume_max_drift_ml"]>1.e-7:
        raise ValueError(name)
    return np.genfromtxt(OUT/(name+".csv"),names=True,delimiter=",")


def ks():
    cfg=yaml.safe_load((REPO/"examples/ks_full.yaml").read_text())
    base=execute("ks_measured_force",cfg)
    time=np.r_[0.,base["phase_s"]]
    x=np.r_[base["KG_m_Left"][-1],base["KG_m_Left"]]
    dp=np.r_[base["P_LV"][-1]-base["P_LA"][-1],base["P_LV"]-base["P_LA"]]
    # Avoid the seam of the fixed 11th cycle, which is not a periodic endpoint.
    rows=[]
    for label,lo,hi in [("systole",.22,.36),("relaxed",.56,.85),("atrial",.93,.999)]:
        ref,spread,mm=weighted(lo,hi,phase,displacement)
        oracle,_,model_mm=weighted(lo,hi,time,x)
        g=np.linspace(lo,hi,4001)
        w=1-np.cos(2*np.pi*(g-lo)/(hi-lo))
        actual=np.average(np.interp(g,time,dp),weights=w)
        rows.append([label,lo,hi,mm,ref,spread,model_mm,oracle,actual])
    dump("force","window start end figure_mm required_dp_mmHg error_3px_mmHg eon_mm recovered_dp_mmHg actual_dp_mmHg",rows)
    if max(abs(r[-1]-r[-2]) for r in rows)>.5:
        raise ValueError("Weak-form reconstruction failed on native output")
    def quantities(y):
        return [y["P_LV"].max(),y["V_LV"].min(),y["V_LV"].max(),y["Mean_Q_AV"].mean()]
    rows=[["dynamic",*quantities(base)]]
    for n in (10000,20000):
        np.savetxt(OUT/"sweep.txt",np.interp(np.linspace(0,1,n+1),phase,displacement))
        path=OUT/f"prescribed{n}.csv"
        with path.open("w") as f:
            subprocess.run(["build/sweep","examples/ks_full.yaml",OUT/"sweep.txt",str(n)],stdout=f,check=True)
        y=np.genfromtxt(path,names=True,delimiter=",")
        if len(y)!=n:
            raise ValueError(n)
        rows.append([f"figure_{n}",*quantities(y)])
    dump("response","source LV_peak V_min V_max AV_net",rows)


def sharma():
    readings=yaml.safe_load((REPO/"validation/val/readings.yaml").read_text())["sharma"]
    limits=yaml.safe_load((REPO/"validation/val/criteria.yaml").read_text())["literature"]
    rows=[]
    original=yaml.safe_load((REPO/"examples/sharma.yaml").read_text())
    for label,pc,pv,reset,kv in [
            ("supplement",1,0,False,7),("no_chamber_offset",0,0,False,7),
            ("common_offset",1,1,False,7),("common_offset_fixed_pressure",1,1,True,7),
            ("zero_gauge",0,-1,False,7),("no_offset_alt_vortex",0,0,False,3.5),
            ("alternative_vortex",1,0,False,3.5)]:
        import copy
        cfg=copy.deepcopy(original)
        for m in cfg["modules"]:
            if m["type"]=="Chamber":
                m["Pext"]=pc
            if m["type"] in ("RC","RCL"):
                m["Pext"]=pv
                if reset:
                    m["Vinit"]-=m["C"]*pv
            if m["name"]=="AV":
                m["Kv"]=kv
        d=execute(label,cfg)
        metrics=[]
        compare(label,readings,OUT/(label+".csv"),metrics,[])
        curve={r["channel"]:r["nrmse_pct"] for r in metrics}
        peaks=[d["P_LV"].max(),d["Mean_Q_AV"].mean(),np.ptp(d["P_AO"])]
        errors=[curve[k] for k in ("P_LV","V_LV","Q_AV","PV_phase")]
        count=sum(lo<=v<=hi for v,(lo,hi) in zip(peaks,limits["sharma_ranges"].values()))
        count+=sum(err<=limits["curve_nrmse_pct"] for err in errors)
        rows.append([label,*peaks,*errors,d["V_LV"].min(),d["V_LV"].max(),d["Q_AV"].min(),count])
        if label=="supplement":
            base=d
        if label=="no_chamber_offset":
            no_offset=d
        if label in ("zero_gauge","common_offset"):
            ref=base if label=="zero_gauge" else no_offset
            for k in ("P_LV","P_AO","Q_AV","V_LV"):
                shift=(1 if label=="common_offset" else -1) if k.startswith("P_") else 0
                np.testing.assert_allclose(d[k],ref[k]+shift,rtol=0,atol=1.e-4)
    dump("sharma","scenario LV_peak AV_net PP_AO P_nrmse V_nrmse Q_nrmse PV_nrmse V_min V_max Q_min passed",rows)


if __name__=="__main__":
    ks()
    sharma()
