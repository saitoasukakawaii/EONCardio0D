"""Same session, bounded phase-matched cycle convergence, no legacy replay."""
import argparse,csv,json,subprocess,math
from pathlib import Path

def case(v):
    return {"schema_version":1,"backend":"hybrid_bdf",
        "periodic":{"samples_per_cycle":16,"max_cycles":4,"stable_cycles":2,"relative":1e-5,"absolute":1e-7},
        "controls":{"adaptive":False,"initial_dt":.01,"max_dt":.01},
        "model":{"hr":60,"modules":[{"type":"Pressure","name":"S","P":10},
          {"type":"C","name":"A","C":2,"Vinit":v},{"type":"R","name":"feed","from":"S","to":"A","R":3}]}}

def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);src=a.out/"case.json"
    def run(name,c,success=True):
        src.write_text(json.dumps(c));out=a.out/name
        result=subprocess.run([str(a.exe.resolve()),str(src),"--out",str(out)],capture_output=True,text=True)
        if not success:
            assert result.returncode!=0 and not (out/"summary.json").exists(),result.stdout
            return
        assert result.returncode==0,result.stderr
        m=json.loads((out/"summary.json").read_text());assert m==json.loads(result.stdout)
        assert m["status"]=="completed_periodic"
        with (out/"waveform.csv").open(newline="") as f:rows=list(csv.DictReader(f))
        assert len(rows)==1+16*m["cycles"]
        assert all(abs(float(r["time_s"])-i/16)<1e-12 for i,r in enumerate(rows))
        assert all(math.isfinite(float(v)) for r in rows for v in r.values())
        assert m["max_balance_error_ml"]<1e-7
        return m,rows
    steady,s=run("steady",case(20))
    assert steady["converged"] and steady["cycles"]==3 and steady["stable_cycles"]==2
    assert all(abs(float(r["V_A"])-20)<1e-8 for r in s)
    unsteady,u=run("unsteady",case(1))
    assert not unsteady["converged"] and unsteady["cycles"]==4
    assert unsteady["scaled_periodic_error"]>1
    assert max(abs(float(r["V_A"])-1-float(r["I_feed"])) for r in u)<1e-7
    x=case(20);x["duration_s"]=1;run("mixed_mode",x,False)
    x=case(20);x["backend"]="bound_feedback_be";run("unsupported",x,False)
    x=case(20);x["periodic"]["stable_cycles"]=4;run("bad_streak",x,False)
    report={"scope":"fixed-HR hybrid periodic convergence and nonconvergence","steady":steady["cycles"],
      "unsteady":unsteady["cycles"],"unsteady_scaled_error":unsteady["scaled_periodic_error"]}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_PERIODIC_REPORT "+json.dumps(report))
if __name__=="__main__":main()
