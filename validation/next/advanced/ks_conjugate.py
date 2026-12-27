"""Isolated one-line KS pressure-work perturbation. Never alter production RK4."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import yaml

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
SOURCE=ROOT/"src/rk4.cpp"
ORIGINAL="(y.p[b]-y.p[a])*pa_per_mmhg*d.area"
VARIANT="(y.p[a]-y.p[b])*pa_per_mmhg*d.area"
# Rechecked the pressure and sweep directions after adding prescribed
# boundary stages, two-terminal transfers, optional valve coordinates,
# coronary stage elastance, absolute inputs and mixed chamber offsets.
# The diaphragm retains its original pressure direction and +/- sweep.
EXPECTED_BLOB="2ac80472130f80dbcadbbb78279fb6d41215f892"
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def csv_rows(path):
    with path.open(newline="",encoding="utf-8") as f: return list(csv.DictReader(f))
def build(out):
    raw=SOURCE.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    source=raw.decode("utf-8")
    if blob!=EXPECTED_BLOB or source.count(ORIGINAL)!=1:
        raise RuntimeError("Production source changed; re-review pressure convention")
    changed=out/"rk4_conjugate.cpp"
    changed.write_text(source.replace(ORIGINAL,VARIANT),encoding="utf-8",newline="\n")
    flags=subprocess.check_output(["pkg-config","--cflags","--libs","jsoncpp","yaml-cpp"],text=True).split()
    exe=out/"ks-conjugate"
    cmd=["c++","-std=c++17","-O3","-I"+str(ROOT/"include"),"-I"+str(ROOT/"src"),
         *[str(path) for path in sorted(SOURCE.parent.glob("*.cpp")) if path != SOURCE],
         str(changed),*flags,"-o",str(exe)]
    subprocess.run(cmd,check=True)
    return exe,cmd,sha(changed)
def test_case(exe,out,source,archive,tag):
    dest=out/tag;dest.mkdir(parents=True,exist_ok=True)
    cmd=[str(exe),str(source),"--out",str(dest),"--diagnostics"]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8")
    (dest/"stdout.txt").write_text(p.stdout,encoding="utf-8")
    (dest/"stderr.txt").write_text(p.stderr,encoding="utf-8")
    result=dict(case=tag,command=cmd,source_sha256=sha(source),returncode=p.returncode)
    if p.returncode not in (0,2):
        return dict(result,status="SOLVER_ERROR",stderr=p.stderr)
    meta=json.loads(p.stdout)
    rows=csv_rows(dest/(source.stem+".csv"))
    x=lambda k:[float(r[k]) for r in rows]
    cfg=yaml.safe_load(source.read_bytes())
    dt=meta["dt_s"]
    if len(rows)!=cfg["steps_per_cycle"] or meta["cycles"]!=11:
        raise ValueError("Historical fixed-window protocol changed")
    if meta["volume_max_drift_ml"]>1e-7: raise RuntimeError("Volume drift")
    if any(not math.isfinite(float(z)) for row in rows for z in row.values()):
        raise ValueError("Nonfinite waveforms")
    vals={k+"_max":max(x(k)) for k in ("P_LV","Q_AV","Q_MV","Q_PValve","Q_TV")}
    vals["KG_left_min_mm"]=1000*min(x("KG_m_Left"))
    criteria=yaml.safe_load((ROOT/"validation/val/criteria.yaml").read_text())["literature"]
    metrics=[]
    for k,target in criteria["ks_full"].items():
        old=float(archive[k]);new=vals[k]
        metrics.append(dict(metric=k,target=target,archived_original=old,conjugate_experiment=new,
                            old_relative_error=old/target-1,new_relative_error=new/target-1,
                            within_unchanged_peak_limit=abs(new/target-1)*100<=criteria["peak_error_pct"]))
    # Endpoint-only pressure-work quadrature on observed window. It is a
    # diagnostic, not a claim about exact RK work integration.
    work=[]
    for module in cfg["modules"]:
        if module["type"]!="Diaphragm": continue
        k=module["name"]
        pa,pv,w=x("P_"+module["atrium"]),x("P_"+module["ventricle"]),x("KG_m_s_"+k)
        power=[133.322*module["area"]*(b-a)*v for a,b,v in zip(pa,pv,w)]
        fluid=dt*sum((a+b)/2 for a,b in zip(power[:-1],power[1:]))
        work.append(dict(side=k,fluid_sweep_work_J=fluid,conjugate_mechanical_pressure_work_J=-fluid,
                         observed_time_s=dt*(len(power)-1)))
    return dict(result,status="DIAGNOSTIC_ONLY",cycles=meta["cycles"],periodic=meta["converged"],
                periodic_error=meta["beat_error"],drift_ml=meta["volume_max_drift_ml"],
                net_AV_ml=meta["AV_ml_per_beat"],metrics=metrics,work=work)
def main(out):
    out=out.resolve();out.mkdir(parents=True,exist_ok=True)
    exe,cmd,patched_hash=build(out)
    original=next(r for r in csv_rows(ROOT/"validation/val/evidence/literature/metrics.csv") if r["case"]=="ks_full")
    fitted=next(r for r in csv_rows(ROOT/"validation/replay/ks-motion/predictions.csv") if r["case"]=="simple_transfer_both_20000_subcritical")
    report={"scope":"Opposite pressure-force sign only, both sides. Alternative passive-work convention is a hypothesis, not an erratum. Existing production code, initial states, active coefficients and historical criteria remain unchanged.",
            "production_blob":EXPECTED_BLOB,"patched_sha256":patched_hash,"compile_command":cmd,
            "cases":[test_case(exe,out,ROOT/"examples/ks_full.yaml",original,"paper_input"),
                     test_case(exe,out,ROOT/"validation/replay/ks-motion/diagnostic.yaml",fitted,"fitted_input")]}
    s=json.dumps(report,indent=2,allow_nan=False)+"\n"
    (out/"conjugate.json").write_text(s,encoding="utf-8")
    print(s)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();main(a.out)
