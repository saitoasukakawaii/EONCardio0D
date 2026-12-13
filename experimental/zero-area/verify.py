"""Original Fig.4/5 inputs and thresholds; new exact-opening/implicit-flow path."""
import argparse,csv,json,subprocess,bisect,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HERE=ROOT/"validation/replay/mynard2012"
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    reports={}
    groups={}
    for n in (64,128):
        with (HERE/"fig4.csv").open() as f:
            proc=subprocess.run([str(a.exe.resolve()),str(n)],stdin=f,text=True,capture_output=True,check=True)
        (a.out/f"replay_{n}.csv").write_text(proc.stdout)
        groups[n]=list(csv.DictReader(proc.stdout.splitlines()))
    observed=list(csv.DictReader((HERE/"fig5.csv").read_text().splitlines()))
    for name,count,amax in [("normal",59,6.8),("mild",162,3.4),("severe",204,1.02)]:
        a64=[r for r in groups[64] if r["case"]==name];a128=[r for r in groups[128] if r["case"]==name]
        assert len(a64)==len(a128)==count
        val=lambda row,key:float(row[key])
        model=[val(r,"eon_cm2") for r in a64];ref=[val(r,"fig4_cm2") for r in a64]
        exact=max(abs(val(r,"eon_cm2")-val(r,"exact_cm2")) for r in a64)
        area_change=max(abs(val(r,"eon_cm2")-val(s,"eon_cm2")) for r,s in zip(a64,a128))
        flow_change=max(abs(val(r,"flow_ml_s")-val(s,"flow_ml_s")) for r,s in zip(a64,a128))
        normalized=sum(abs(x-y) for x,y in zip(model,ref))/count/amax
        assert exact<=1e-7, (name,exact)
        assert area_change<=1e-3,(name,area_change)
        assert all(math.isfinite(float(r["flow_ml_s"])) for r in a64)
        screen=normalized<=.05
        if name!="severe":assert screen
        report=dict(samples=count,amax_cm2=amax,normalized_area_MAE=normalized,original_area_screen=screen,
                    exact_opening_error_cm2=exact,substep_area_change_cm2=area_change,
                    substep_flow_change_ml_s=flow_change,flow_scope="Not scored against paper; no published flow targets in Fig.4")
        if name!="normal":
            times=[val(r,"time_s") for r in a64];errors=[]
            for r in observed:
                if r["case"]!=name:continue
                t=float(r["time_s"])
                if t>times[-1]:continue
                i=max(1,bisect.bisect_left(times,t));w=(t-times[i-1])/(times[i]-times[i-1])
                errors.append(abs((model[i-1]*(1-w)+model[i]*w)/amax-float(r["zeta"])))
            assert len(errors)>=140 and sum(errors)/len(errors)<=.05
            report["fig5_zeta_MAE"]=sum(errors)/len(errors)
        reports[name]=report
    result={"scope":"Original prescribed-gradient component; no new full-circulation validation; severe discrepancy preserved","cases":reports}
    (a.out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
