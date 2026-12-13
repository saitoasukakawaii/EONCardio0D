"""Audit-only pressure comparator vs archived original pressure reference.

Do not change original volume-vs-source thresholds or rerun any successful
or already exhausted fixed-grid protocol. Separate engineering receipt
from the unresolved conservative volume/tilt waveform criterion.
"""
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from verify import call,read,compare,peak,cols,sha
from refine import diagnostic
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
def blob(data):return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ("native","baseline","refinement","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    lock=json.loads((HERE/"pressure_audit_lock.json").read_text())
    for dep in lock["dependencies"]:
        data=(ROOT/dep["path"]).read_bytes()
        if dep["path"].endswith("/cvsim21.hpp"):
            patch=lock["friend_line"].encode();assert data.count(patch)==1;data=data.replace(patch,b"",1)
        assert blob(data)==dep["blob"],"Stale archived calculation "+dep["path"]
    base=a.baseline.resolve();fine=a.refinement.resolve();out=a.out.resolve()
    report=json.loads((fine/"report.json").read_text())
    assert report["clock"]["max_error"]==0
    assert all(x["within_limits"] for k in ("off","both","tilt-off") for x in report["cases"][k].values())
    assert not any(x["within_limits"] for x in report["cases"]["tilt-both"].values())
    assert report["return_diagnostic"]["recovery"]["max_mass_error_ml"]<1e-7
    assert sha(base/"parameters.txt")==report["parameter_sha256"]
    assert sha(base/"initial.txt")==report["initial_sha256"]
    limits=report["engineering_limits"]
    P=["P"+str(i) for i in range(21)];V=["V"+str(i) for i in range(21)];Q=["Q"+str(i) for i in range(24)]
    result={}
    for n,folder in [(4096,base),(8192,fine)]:
        d=out/("pressure_"+str(n));d.mkdir()
        src=folder/("tilt-both_"+str(n))
        m=json.loads(call([a.native.resolve(),base/"parameters.txt",base/"initial.txt",n],d/"native.csv"))
        ref=read(src/"author.csv");got=read(d/"native.csv");vol=read(src/"native.csv")
        e=compare(ref,got)
        scores={"pressure_rms_mmHg":peak(e,P,"rms"),"volume_rms_ml":peak(e,V,"rms"),
                "flow_rms_ml_s":peak(e,Q,"rms"),"HR_signal_rms_bpm":e["hr_signal"]["rms"],
                "pressure_max_mmHg":peak(e,P,"max"),"volume_max_ml":peak(e,V,"max"),
                "flow_max_ml_s":peak(e,Q,"max"),"HR_signal_max_bpm":e["hr_signal"]["max"]}
        refmass=cols(ref,V).sum(axis=1)+ref["loss_ml"]
        gotmass=cols(got,V).sum(axis=1)+got["loss_ml"]
        v_mass=cols(vol,V).sum(axis=1)+vol["loss_ml"]
        result[str(n)]=dict(scores=scores,within_original_limits=all(scores[k]<=v for k,v in limits.items()),
            pressure_summary=m,source_sample_inventory_drift_ml=float(np.max(abs(refmass-refmass[0]))),
            pressure_sample_inventory_drift_ml=float(np.max(abs(gotmass-gotmass[0]))),
            conservative_sample_inventory_drift_ml=float(np.max(abs(v_mass-v_mass[0]))),
            clock_diagnostic=diagnostic(ref,got),all_channel_errors=e)
        print(json.dumps({"grid":n,"scores":scores,"diagnostic":result[str(n)]["clock_diagnostic"],
            "pressure_summary":m,"pass":result[str(n)]["within_original_limits"]}),flush=True)
    report["pressure_coordinate_comparator"]=result
    report["strict_volume_tilt_status"]="FAILED_ALL_FIVE_RESOLUTIONS"
    report["engineering_scope"]="Conservative full volume network, exact source clock, three validated protocols, continuous return conservation, pressure-coordinate source diagnostic. No full volume tilt waveform acceptance."
    report["pressure_comparator_pass"]=all(z["within_original_limits"] for z in result.values())
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    summary=json.loads(json.dumps(report));del summary["clock"]["errors"]
    for modes in summary["cases"].values():
        for z in modes.values():del z["errors"]
    for z in summary["pressure_coordinate_comparator"].values():del z["all_channel_errors"]
    print("EON_FINAL_REPORT "+json.dumps(summary,allow_nan=False))
    if not report["pressure_comparator_pass"]:raise SystemExit("Pressure comparator still fails")
if __name__=="__main__":main()
