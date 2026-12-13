"""New 21-compartment conservative volume solver against pinned C pressure RK4.

Same physical sample times, original default parameters and estimated initial
pressures; no phase shifting, fitting, offset corrections or volume reset.
The source-specific fixed-step clock is tested separately before closed loop.
"""
import argparse,hashlib,json,math,subprocess
from pathlib import Path
import numpy as np
PIN="8ae91dd5e2626c3a08075fc719db1045a596757c"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def call(cmd,out,stdin=None):
    with out.open("w") as f:
        p=subprocess.run(list(map(str,cmd)),input=stdin,text=True,stdout=f,stderr=subprocess.PIPE,check=False)
    (out.with_suffix(".stderr")).write_text(p.stderr)
    if p.returncode:raise RuntimeError(str(cmd)+": "+p.stderr[-2000:])
    return p.stderr
def read(p):
    x=np.genfromtxt(p,delimiter=",",names=True)
    assert all(np.isfinite(x[k]).all() for k in x.dtype.names)
    return x
def cols(x,keys):return np.array([x[k] for k in keys]).T
def compare(a,b):
    assert a.shape==b.shape and a.dtype.names==b.dtype.names
    np.testing.assert_array_equal(a["time_s"],b["time_s"])
    return {k:{"max":float(np.max(abs(a[k]-b[k]))),"rms":float(np.sqrt(np.mean((a[k]-b[k])**2)))} for k in a.dtype.names}
def peak(errors,keys,metric):return max(errors[k][metric] for k in keys)
def main():
    p=argparse.ArgumentParser()
    for key in ("author","native","source","out"):p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    author=a.author.resolve();native=a.native.resolve();out=a.out.resolve()
    assert subprocess.check_output(["git","-C",str(a.source),"rev-parse","HEAD"],text=True).strip()==PIN
    params=out/"parameters.txt";init=out/"initial.txt"
    call([author,"parameters"],params);call([author,"initial"],init)
    par=np.loadtxt(params)[:,1]
    # Source clock under a changing HR and inotropic input. Binary-exact
    # uniform step; exercises pending atrial/ventricular timing separately.
    rows=[]
    for i in range(1,32769):
        t=i/1024
        hr=70 if t<4 else 110 if t<12 else 145 if t<19 else 55
        rows.append(f"{1/1024:.17g} {hr} {par[46]*(1+.1*math.sin(t)):.17g} {max(.3,par[52]*(1+.1*math.cos(t))):.17g}")
    inp="\n".join(rows)+"\n";(out/"clock_input.txt").write_text(inp)
    call([author,"clock"],out/"clock_author.csv",inp);call([native,params,"clock"],out/"clock_native.csv",inp)
    clock=compare(read(out/"clock_author.csv"),read(out/"clock_native.csv"))
    assert max(v["max"] for v in clock.values())<1e-8,clock
    report={"scope":"CVSim-21 pinned source, fixed-grid controlled numerical comparisons, not Heldt 2002 patient/orthostatic paper reproduction",
        "source_commit":PIN,"parameter_sha256":sha(params),"initial_sha256":sha(init),
        "clock":{"samples":32768,"max_error":max(v["max"] for v in clock.values()),"errors":clock},"cases":{}}
    # Numerical limits fixed BEFORE calculations. Pressure versus conservative
    # volume RK4 differ at discrete pacing and valve switches; compare all
    # physical channels on the same grid. Return excluded from source match.
    limits={"pressure_rms_mmHg":.12,"volume_rms_ml":.15,"flow_rms_ml_s":4.,
            "HR_signal_rms_bpm":.12,"pressure_max_mmHg":2.,"volume_max_ml":3.,
            "flow_max_ml_s":120.,"HR_signal_max_bpm":1.5}
    report["engineering_limits"]=limits
    for mode,seconds in [("off",20),("both",20),("tilt-off",40),("tilt-both",40)]:
        modes={}
        for denom in (2048,4096):
            d=out/(mode+"_"+str(denom));d.mkdir()
            call([author,mode,denom,seconds],d/"author.csv")
            log=call([native,params,init,mode,denom,seconds],d/"native.csv")
            m=json.loads(log);ref=read(d/"author.csv");got=read(d/"native.csv")
            assert len(ref)==seconds*128+1
            errors=compare(ref,got)
            P=["P"+str(i) for i in range(21)];V=["V"+str(i) for i in range(21)];Q=["Q"+str(i) for i in range(24)]
            scores={"pressure_rms_mmHg":peak(errors,P,"rms"),"volume_rms_ml":peak(errors,V,"rms"),
                    "flow_rms_ml_s":peak(errors,Q,"rms"),"HR_signal_rms_bpm":errors["hr_signal"]["rms"],
                    "pressure_max_mmHg":peak(errors,P,"max"),"volume_max_ml":peak(errors,V,"max"),
                    "flow_max_ml_s":peak(errors,Q,"max"),"HR_signal_max_bpm":errors["hr_signal"]["max"]}
            inventory=cols(got,V).sum(axis=1)+got["loss_ml"]
            assert np.max(abs(inventory-inventory[0]))<=1e-7 and m["max_mass_error_ml"]<=1e-7
            assert m["max_local_error_ml"]<=1e-9 and m["max_venous_remap_error_mmHg"]<=1e-8
            assert min(cols(got,V).min(axis=0))>0
            ref_inventory=cols(ref,V).sum(axis=1)+ref["loss_ml"]
            loss_error=float(np.max(abs(got["loss_ml"]-ref["loss_ml"])))
            assert loss_error<1e-6
            sel=got["time_s"]>=seconds-5
            metrics={"MAP_mmHg":float(got["P0"][sel].mean()),"HR_signal_bpm":float(got["hr_signal"][sel].mean()),
                     "CO_L_min":float(got["Q0"][sel].mean()*.06)}
            result=dict(summary=m,scores=scores,within_limits=all(scores[k]<=v for k,v in limits.items()),
                reference_inventory_drift_ml=float(np.max(abs(ref_inventory-ref_inventory[0]))),
                source_reported_leg_volume_difference_ml=float(np.max(abs(ref["V12"]-ref["source_V12_ml"]))),
                loss_max_error_ml=loss_error,metrics_last5s_sample_means=metrics,
                source_and_native_columns=len(got.dtype.names),samples=len(got),errors=errors)
            modes[str(denom)]=result
            print(json.dumps({"mode":mode,"denom":denom,"scores":scores,"summary":m,"pass":result["within_limits"]}),flush=True)
        report["cases"][mode]=modes
        (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    # Source return branch is audited, not silently used as a ground truth.
    call([author,"return-probe"],out/"return_source.csv")
    call([native,params,"return-probe"],out/"return_continuous.csv")
    sr=read(out/"return_source.csv");nr=read(out/"return_continuous.csv")
    assert abs(sr["angle_deg"][2]-sr["angle_deg"][1])>50
    assert abs(nr["angle_deg"][2]-nr["angle_deg"][1])<.001
    assert abs(nr["angle_deg"][-1]-nr["angle_deg"][-2])<.001
    # Continuous physical return is a separate NEW protocol; no paper claim.
    d=out/"recovery";d.mkdir()
    m=json.loads(call([native,params,init,"recovery",2048,70],d/"native.csv"))
    x=read(d/"native.csv");v=cols(x,["V"+str(i) for i in range(21)]).sum(axis=1)+x["loss_ml"]
    assert np.max(abs(v-v[0]))<1e-7 and m["max_mass_error_ml"]<1e-7
    assert x["angle_deg"][-1]==0 and 0<x["loss_ml"][-1]<max(x["loss_ml"])
    report["return_diagnostic"]={"source_angle_deg":sr["angle_deg"].tolist(),"continuous_angle_deg":nr["angle_deg"].tolist(),
        "time_s":sr["time_s"].tolist(),"source_loss_ml":sr["loss_ml"].tolist(),"continuous_loss_ml":nr["loss_ml"].tolist(),
        "scope":"Source return discontinuity preserved as diagnostic; separate continuous return engineering protocol",
        "recovery":m,"peak_loss_ml":float(max(x["loss_ml"]))}
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    # Keep full report in logs, excluding the verbose per-channel maps.
    summary=json.loads(json.dumps(report))
    del summary["clock"]["errors"]
    for modes in summary["cases"].values():
        for result in modes.values():del result["errors"]
    print(json.dumps(summary,indent=2,allow_nan=False))
    if not all(c["4096"]["within_limits"] for c in report["cases"].values()):
        raise SystemExit("Fine-grid source comparison failed (do not promote)")
if __name__=="__main__":main()
