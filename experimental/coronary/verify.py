"""New implicit paths; independent source-law reconstruction and Radau transient.

Original three-layer example is illustrative, not clinical or full 2015 paper
reproduction. Keep the old RK4 output as archived reference (no RK4 rerun).
"""
import argparse,csv,hashlib,json,subprocess,runpy
from pathlib import Path
import numpy as np
import yaml
from scipy.integrate import solve_ivp
ROOT=Path(__file__).resolve().parents[2]
STATIC=runpy.run_path(str(ROOT/"validation/mynard/test_coronary.py"))["analytic"]
def run(exe,src,dest,steps,beats,mode=None):
    cmd=[str(exe.resolve()),str(src),str(dest)]
    if mode:cmd += [mode,str(steps),str(beats),"1e-5"]
    else:cmd += [str(steps),str(beats)]
    p=subprocess.run(cmd,text=True,capture_output=True)
    dest.mkdir(parents=True,exist_ok=True)
    (dest/"stdout.txt").write_text(p.stdout);(dest/"stderr.txt").write_text(p.stderr)
    if p.returncode:raise RuntimeError(p.stderr)
    m=json.loads((dest/"summary.json").read_text());y=np.genfromtxt(dest/"waveform.csv",delimiter=",",names=True,deletechars="")
    assert len(y)==steps and all(np.isfinite(y[k]).all() for k in y.dtype.names)
    assert m["volume_drift_ml"]<=1e-7 and m.get("max_local_balance_ml",m.get("local_balance_ml",1))<=1e-8
    q={r["branch"]:float(r["net_ml"]) for r in csv.DictReader((dest/"transport.csv").open())}
    return m,y,q,cmd
def score(cfg,y):
    h=next(a for a in cfg["modules"] if a["type"]=="MynardHeart")
    nodes={a["name"]:a for a in cfg["modules"] if a["type"]=="Chamber"}
    errp=errq=0.;layers={}
    for d in (a for a in cfg["modules"] if a["type"]=="CoronaryLayer"):
        name=d["name"];vent=h["rv"] if d["wall"]=="RV" else h["lv"]
        pv=y["P_"+vent];sv=y["V_"+vent]-nodes[vent]["V0"]
        outer=y["P_"+h["rv"]] if d["wall"]=="septum" else y["Ppc_"+h["name"]]
        pim=(1-d["depth"])*outer+d["depth"]*pv+d["alpha"]*pv/sv
        va=y["V_"+name+".a"];vv=y["V_"+name+".v"]
        assert min(va)>0 and min(vv)>0 and min(sv)>0
        pa=y["P_"+name+".a"];pb=y["P_"+name+".v"]
        errp=max(errp,float(np.max(abs(pim-y["Pim_"+name]))),
            float(np.max(abs(pa-pim-d["Ptm1"]-(va-d["V1"])/d["C1"]))),
            float(np.max(abs(pb-pim-d["Ptm2"]-(vv-d["V2"])/d["C2"]))))
        a=(d["V1"]/va)**2;b=(d["V2"]/vv)**2
        for port,q in [("in",(y["P_"+d["from"]]-pa)/(d["R1"]*a)),
                       ("mid",(pa-pb)/(d["Rm"]*(.75*a+.25*b))),
                       ("out",(pb-y["P_"+d["to"]])/(d["R2"]*b))]:
            errq=max(errq,float(np.max(abs(y["Q_"+name+"."+port]-q))))
        layers[name]=dict(min_a_ml=float(min(va)),min_v_ml=float(min(vv)),
            min_Pim_mmHg=float(min(pim)),max_Pim_mmHg=float(max(pim)))
    assert errp<=1e-8 and errq<=1e-8,(errp,errq)
    return dict(max_pressure_error_mmHg=errp,max_flow_error_ml_s=errq,layers=layers)
def main():
    p=argparse.ArgumentParser();p.add_argument("--be",type=Path,required=True);p.add_argument("--time",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);report={}
    cfg,expected=STATIC()
    src=a.out/"steady.json";src.write_text(json.dumps(cfg))
    m,y,q,cmd=run(a.be,src,a.out/"steady",500,2)
    e=max(float(np.max(abs(y[k]-v))) for k,v in expected.items())
    assert e<=1e-8
    report["steady"]=dict(summary=m,max_analytic_error=e,reconstruction=score(cfg,y),command=cmd)
    # New imposed reservoir pressure: independently integrate only the six
    # coronary storage volumes. The sealed heart stays at its analytic
    # constant pressures; no production residual/Jacobian is imported.
    for d in cfg["modules"]:
        if d["name"]=="A":d["P"]=72
    src=a.out/"transient.json";src.write_text(json.dumps(cfg))
    ds=[d for d in cfg["modules"] if d["type"]=="CoronaryLayer"]
    heart=next(d for d in cfg["modules"] if d["type"]=="MynardHeart")
    nodes={d["name"]:d for d in cfg["modules"] if d["type"]=="Chamber"}
    def rhs(t,x):
        result=[]
        for j,d in enumerate(ds):
            va,vv=x[2*j:2*j+2];vent=heart["rv"] if d["wall"]=="RV" else heart["lv"]
            p=expected["P_"+vent];outer=expected["P_RV"] if d["wall"]=="septum" else .5
            pim=(1-d["depth"])*outer+d["depth"]*p+d["alpha"]*p/(nodes[vent]["Vinit"]-nodes[vent]["V0"])
            pa=pim+d["Ptm1"]+(va-d["V1"])/d["C1"];pv=pim+d["Ptm2"]+(vv-d["V2"])/d["C2"]
            wa=(d["V1"]/va)**2;wv=(d["V2"]/vv)**2
            qi=(72-pa)/(d["R1"]*wa);qm=(pa-pv)/(d["Rm"]*(.75*wa+.25*wv));qo=(pv-5)/(d["R2"]*wv)
            result.extend([qi-qm,qm-qo])
        return result
    init=np.array([d[k] for d in ds for k in ("V1","V2")])
    for n in (100,200):
        m,y,q,cmd=run(a.time,src,a.out/("transient_"+str(n)),n,1,"fixed")
        ref=solve_ivp(rhs,(0,.8),init,method="Radau",rtol=1e-11,atol=1e-12,t_eval=y["phase_s"],max_step=.005)
        assert ref.success and ref.y.shape==(6,n) and m["bdf2"]>0
        got=np.array([y["V_"+d["name"]+p] for d in ds for p in (".a",".v")])
        error=float(np.max(abs(got-ref.y)))
        assert error<.002
        report["transient_"+str(n)]=dict(summary=m,max_storage_error_ml=error,reconstruction=score(cfg,y),command=cmd)
        np.savetxt(a.out/("radau_"+str(n)+".csv"),np.column_stack([ref.t,ref.y.T]),delimiter=",")
    assert report["transient_100"]["max_storage_error_ml"]/report["transient_200"]["max_storage_error_ml"]>3.
    m,y,q,cmd=run(a.time,src,a.out/"adaptive",100,1,"adaptive")
    ref=solve_ivp(rhs,(0,.8),init,method="Radau",rtol=1e-11,atol=1e-12,t_eval=y["phase_s"],max_step=.005)
    got=np.array([y["V_"+d["name"]+p] for d in ds for p in (".a",".v")])
    error=float(np.max(abs(got-ref.y)))
    assert ref.success and m["bdf2"]>0 and m["max_accepted_estimate"]<=1 and error<.0002
    report["adaptive"]=dict(summary=m,max_storage_error_ml=error,reconstruction=score(cfg,y),command=cmd)
    src=ROOT/"validation/mynard/coronary.yaml";cfg=yaml.safe_load(src.read_text())
    for n in (10000,20000):
        m,y,q,cmd=run(a.be,src,a.out/("closed_"+str(n)),n,14)
        rec=score(cfg,y)
        assert m["periodic"],m
        for name,d in rec["layers"].items():
            d["net_ml_per_beat"]=[q[name+"."+port] for port in ("in","mid","out")]
            assert min(d["net_ml_per_beat"])>0
            assert abs(q[name+".in"]-q[name+".mid"])<1e-3 and abs(q[name+".mid"]-q[name+".out"])<1e-3
        report["closed_"+str(n)]=dict(summary=m,reconstruction=rec,CO_L_min=q["AV"]*75/1000,
            source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),command=cmd)
    # Numerical comparison only to the previously archived illustrative RK4
    # values from validation/mynard/beds.md; not a new clinical target.
    old={"Epi":.988838,"Mid":.845065,"Endo":.716381}
    fine=report["closed_20000"];coarse=report["closed_10000"]
    assert abs(fine["CO_L_min"]-coarse["CO_L_min"])<.005
    for name,ref in old.items():
        f=fine["reconstruction"]["layers"][name]["net_ml_per_beat"][0]
        c=coarse["reconstruction"]["layers"][name]["net_ml_per_beat"][0]
        assert abs(f-c)<.005 and abs(f-ref)<.005
        fine["reconstruction"]["layers"][name]["archived_RK4_inlet_ml"]=ref
    result=dict(scope="Implicit coronary T17–T19, illustrative reduced 0D circulation; no full paper acceptance",cases=report)
    (a.out/"report.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(result,indent=2,allow_nan=False))
if __name__=="__main__":main()
