"""Pinned original MATLAB/Fortran and independent C++ stressed-volume solver.
No fitting, no phase shifts; score the exact same 12 s / 20 us protocol.
The public archive is CC BY 4.0. Review and pin before any source execution.
"""
import argparse,csv,hashlib,io,json,re,subprocess,sys,zipfile
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/"validation/continuation"))
from acquire_kung import main as acquire
PIN="feb51bd97be04fd31534bab9cf890ed53af0ca73c0b076e4fbea850bd467aa94"
FILES=("calcPatient.m","calcPatient1.m","calcresis.m","ref_params.csv","rk4.f90")
# Table 3, source publication DOI 10.1115/1.4027271; B1 is absent
# in the machine-readable online table and is not silently invented.
TARGETS={
"A":[[80,3.54,89.7,8.,12.3,1.48,2.07],[98,4.64,94.3,7.8,12.8,1.56,3.08],
[111,5.40,95.7,8.5,14.,1.56,3.84],[121,6.08,96.6,9.4,15.2,1.56,4.51],
[130,6.98,100.,9.3,15.6,1.62,5.38],[137,7.91,103.,9.3,16.1,1.66,6.24]],
"B":[None,[89,6.22,93.3,6.8,11.9,2.09,4.13],[101,7.31,95.1,7.3,12.8,2.11,5.19],
[110,8.10,95.2,8.2,14.,2.09,6.03],[117,8.78,94.6,9.5,15.4,2.04,6.74],
[124,9.62,95.5,10.2,16.3,2.04,7.61]]}
METRICS=["HR","CO_L_min","Pao_mmHg","Psa_mmHg","Ppul_mmHg","Qsvc_L_min","Qivc_L_min"]
def logrun(cmd,folder,name):
    p=subprocess.run(cmd,cwd=folder,capture_output=True,text=True)
    (folder/(name+".stdout")).write_text(p.stdout)
    (folder/(name+".stderr")).write_text(p.stderr)
    if p.returncode:raise RuntimeError(str(cmd)+": "+p.stderr[-2000:])
    return p.stdout
def parse_parameters(text):
    # Parse the literal author-generated Fortran include, not execute it.
    text=re.sub(r"!.*","",text).replace("&","")
    numeric=r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[dDeE][+-]?\d+)?"
    result={}
    def literal(s):
        return float(s.lower().replace("d","e")) if "d" in s.lower() else float(np.float32(s))
    for m in re.finditer(r"(\w+)\(\s*2\s*\)\s*=\s*\(/\s*("+numeric+r")\s*,\s*("+numeric+r")\s*/\)",text):
        for j in (1,2):result[m[1]+str(j)]=literal(m[j+1])
    for m in re.finditer(r"\b([A-Za-z]\w*)\s*=\s*("+numeric+r")",text):result[m[1]]=literal(m[2])
    return result
def summarize(x,hr):
    # Use the last four complete nominal periods, same physical sample window.
    end=x[-1,32]; y=x[x[:,32]>=end-4*60/hr]
    return dict(zip(METRICS,map(float,[hr,.06*y[:,25].mean(),y[:,3].mean(),y[:,22].mean(),y[:,28].mean(),.06*y[:,24].mean(),.06*y[:,21].mean()])))
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--patient",choices=["A","B"],required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--source-archive",type=Path);a=p.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    if a.source_archive is None:
        acquire(out/"source")
        raw=(out/"source/download_00.bin").read_bytes()
    else:
        raw=a.source_archive.read_bytes()
        (out/"source").mkdir()
        (out/"source/download_00.bin").write_bytes(raw)
    if hashlib.sha256(raw).hexdigest()!=PIN:raise ValueError("unreviewed source archive changed")
    z=zipfile.ZipFile(io.BytesIO(raw));reports={}
    weight,height=(50,150) if a.patient=="A" else (75,180)
    for met in range(1,7):
        d=out/("MET"+str(met));d.mkdir()
        for name in FILES:(d/name).write_bytes(z.read("Fontan_Exercise_Sim/"+name))
        (d/"zMet").write_text(f"{weight}\n{height}\n{met*weight*.0035:.17g}\n0\n0\n")
        logrun(["octave","--no-gui","--quiet","--eval","calcPatient"],d,"author_parameters")
        original=(d/"rk4.f90").read_text()
        # Deterministic engineering repairs only: file unit and undefined
        # derivative slots of auxiliary outputs. No physical equations,
        # timestep, initial conditions, output format or coefficients changed.
        patched=original.replace("      x=xref   !initialize x as well","      x=xref   !initialize x as well")
        anchor="      INQUIRE(FILE=initialization_file,EXIST=flag)"
        if patched.count(anchor)!=1:raise ValueError("source patch anchor")
        patched=patched.replace(anchor,"      fid=10\n"+anchor)
        anchor="      t = x(31+nbr)"
        if patched.count(anchor)!=1:raise ValueError("source patch anchor")
        patched=patched.replace(anchor,"      f=0D0\n"+anchor)
        (d/"rk4_defined.f90").write_text(patched)
        logrun(["gfortran","-O2","-ffree-line-length-none","-fcheck=all","rk4_defined.f90","-o","author-rk4"],d,"compile")
        logrun([str(d/"author-rk4")],d,"author_run")
        params=parse_parameters((d/"parameters.f90").read_text())
        (d/"params.txt").write_text("".join(f"{k} {v:.17g}\n" for k,v in params.items()))
        drift=float(logrun([str(a.exe.resolve()),"params.txt","initVals.f90","independent.csv"],d,"independent_run").strip())
        raw_ref=np.loadtxt(d/"AllData");native=np.loadtxt(d/"independent.csv",delimiter=",")
        if raw_ref.shape!=(12000,33) or native.shape!=(12000,34):raise ValueError("unexpected waveform dimensions")
        if not np.isfinite(raw_ref).all() or not np.isfinite(native).all():raise ValueError("nonfinite waveform")
        # Source's ES12.4 output rounds to five significant digits. Absolute
        # tolerance accounts for that published file format, not paper error.
        err=np.max(abs(native[:,:33]-raw_ref),axis=0)
        limit=np.maximum(.001, np.max(abs(raw_ref),axis=0)*.00012)
        # Across the 12 s original time grid no phase/pressure adjustment.
        numerical_pass=bool(np.all(err<=limit) and drift<=1e-7)
        ref=summarize(raw_ref,params["fc"]);got=summarize(native,params["fc"])
        target=TARGETS[a.patient][met-1]
        screen={} if target is None else {k:{"paper":v,"computed":got[k],"source":ref[k],"relative_error":got[k]/v-1,"within_5pct":bool(abs(got[k]/v-1)<=.05)} for k,v in zip(METRICS,target)}
        reports[str(met)]={"input":{"weight_kg":weight,"height_cm":height,"MET":met},"source_params_sha256":hashlib.sha256((d/"parameters.f90").read_bytes()).hexdigest(),"source_initial_sha256":hashlib.sha256((d/"initVals.f90").read_bytes()).hexdigest(),"independent_stressed_volume_drift_ml":drift,"waveform_max_abs_errors":err.tolist(),"waveform_limits":limit.tolist(),"numerical_pass":numerical_pass,"author_summary":ref,"independent_summary":got,"paper_screen":screen}
        (out/"report.json").write_text(json.dumps({"patient":a.patient,"archive_sha256":PIN,"cases":reports},indent=2)+"\n")
        print(json.dumps({"patient":a.patient,"MET":met,**reports[str(met)]}),flush=True)
    if not all(x["numerical_pass"] for x in reports.values()):raise ValueError("source comparison failed")
if __name__=="__main__":main()
