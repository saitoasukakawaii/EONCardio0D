"""Reuse original passed protocols, refine only failed tilt+reflex path.
No tolerance change, phase alignment or modification to physical equations.
"""
import argparse,json,hashlib,subprocess
from pathlib import Path
import numpy as np
from verify import call,read,cols,compare,peak,PIN,sha
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
def blob(data):return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def validate_lock():
    lock=json.loads((HERE/"baseline_lock.json").read_text())
    for x in lock["dependencies"]:
        b=(ROOT/x["path"]).read_bytes()
        if x["path"].endswith(("/reference.c","/replay.cpp")):
            a=lock["grid_guard_extension"].encode();z=lock["grid_guard_original"].encode()
            assert b.count(a)==1
            b=b.replace(a,z,1)
        assert blob(b)==x["blob"],"Stale baseline: "+x["path"]
    return lock
def diagnostic(ref,got):
    a=ref["atrial_s"];b=got["atrial_s"]
    same=ref["beats"]==got["beats"]
    diff=np.abs(a-b)
    ids=np.flatnonzero(same&(diff>.001))
    pd=np.max(abs(cols(ref,["P"+str(i) for i in range(21)])-
                  cols(got,["P"+str(i) for i in range(21)])),axis=1)
    ix=int(np.argmax(pd))
    return {"max_same_beat_clock_difference_s":float(np.max(diff[same])),
            "different_beat_sample_count":int(np.count_nonzero(~same)),
            "first_same_beat_clock_difference_gt_1ms_s":float(ref["time_s"][ids[0]]) if len(ids) else None,
            "max_pressure_error_time_s":float(ref["time_s"][ix]),
            "atrial_clock_error_at_max_pressure_s":float(b[ix]-a[ix]),
            "source_beats_final":int(ref["beats"][-1]),"native_beats_final":int(got["beats"][-1])}
def result(ref,got,m,limits):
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
    sel=got["time_s"]>=35
    metrics={"MAP_mmHg":float(got["P0"][sel].mean()),"HR_signal_bpm":float(got["hr_signal"][sel].mean()),
             "CO_L_min":float(got["Q0"][sel].mean()*.06)}
    return dict(summary=m,scores=scores,within_limits=all(scores[k]<=v for k,v in limits.items()),
        reference_inventory_drift_ml=float(np.max(abs(ref_inventory-ref_inventory[0]))),
        source_reported_leg_volume_difference_ml=float(np.max(abs(ref["V12"]-ref["source_V12_ml"]))),
        loss_max_error_ml=loss_error,metrics_last5s_sample_means=metrics,
        source_and_native_columns=len(got.dtype.names),samples=len(got),errors=errors,clock_diagnostic=diagnostic(ref,got))
def main():
    p=argparse.ArgumentParser()
    for key in ("author","native","source","archive","out"):p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args();lock=validate_lock();a.out.mkdir(parents=True,exist_ok=False)
    assert subprocess.check_output(["git","-C",str(a.source),"rev-parse","HEAD"],text=True).strip()==PIN
    author=a.author.resolve();native=a.native.resolve();out=a.out.resolve();arc=a.archive.resolve()
    report=json.loads((arc/"report.json").read_text());params=arc/"parameters.txt";init=arc/"initial.txt"
    assert sha(params)==report["parameter_sha256"] and sha(init)==report["initial_sha256"]
    assert report["clock"]["max_error"]<1e-8
    for mode in ("off","both","tilt-off"):
        assert all(x["within_limits"] for x in report["cases"][mode].values())
    assert report["return_diagnostic"]["recovery"]["max_mass_error_ml"]<1e-7
    assert abs(report["return_diagnostic"]["source_angle_deg"][2]-report["return_diagnostic"]["source_angle_deg"][1])>50
    limits=report["engineering_limits"]
    for n in (2048,4096):
        folder=arc/("tilt-both_"+str(n))
        ref=read(folder/"author.csv");got=read(folder/"native.csv")
        old=report["cases"]["tilt-both"][str(n)]
        old["clock_diagnostic"]=diagnostic(ref,got)
        print(json.dumps({"archived_tilt_both":n,"clock_diagnostic":old["clock_diagnostic"]}),flush=True)
    report["baseline_reuse"]={"source_commit":lock["source_commit"],"run":lock["run"],"artifact":lock["artifact"],
        "reused":"three passed protocols at two grids, exact clock, and continuous recovery"}
    # Recheck the SAME author parameter/initial tables, not rerun old waveforms.
    call([author,"parameters"],out/"parameters.txt");call([author,"initial"],out/"initial.txt")
    np.testing.assert_array_equal(np.loadtxt(out/"parameters.txt"),np.loadtxt(params))
    np.testing.assert_allclose(np.loadtxt(out/"initial.txt"),np.loadtxt(init),rtol=0,atol=1e-12)
    # Prospective refinement levels; stop only once two successive levels pass
    # or all three are exhausted. Retain every failure and the original limit.
    streak=0
    for n in (8192,16384,32768):
        d=out/("tilt-both_"+str(n));d.mkdir()
        call([author,"tilt-both",n,40],d/"author.csv")
        m=json.loads(call([native,params,init,"tilt-both",n,40],d/"native.csv"))
        ref=read(d/"author.csv");got=read(d/"native.csv")
        assert len(ref)==5121
        z=result(ref,got,m,limits);report["cases"]["tilt-both"][str(n)]=z
        print(json.dumps({"mode":"tilt-both","denom":n,"scores":z["scores"],"clock_diagnostic":z["clock_diagnostic"],"pass":z["within_limits"],"summary":m}),flush=True)
        streak=streak+1 if z["within_limits"] else 0
        if streak==2:break
    report["tilt_refinement_consecutive_passes"]=streak
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    summary=json.loads(json.dumps(report));del summary["clock"]["errors"]
    for modes in summary["cases"].values():
        for z in modes.values():del z["errors"]
    print(json.dumps(summary,indent=2,allow_nan=False))
    if streak<2:raise SystemExit("Tilt+reflex source comparison still open")
if __name__=="__main__":main()
