"""Native adaptive feedback tests: independent analytic RC and causal controls."""
import argparse,json,math
from pathlib import Path
from test_interface import run

def rc(h,adaptive=True):
    return {"schema_version":1,"backend":"bound_feedback_trapezoid","duration_s":2,"sample_hz":8,
      "controls":{"control_dt":.25,"max_dt":h,"min_dt":1e-8,"relative":1e-2,"absolute":1e-2},
      "model":{"network":{"hr":60,"modules":[{"type":"Pressure","name":"S","P":10},
        {"type":"C","name":"A","C":2,"Vinit":1},{"type":"R","name":"feed","from":"S","to":"A","R":3}]},"bindings":[]}}

def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);case=a.out/"case.json"
    def solve(name,c):
        case.write_text(json.dumps(c));return run(a.exe,case,a.out/name)
    def error(rows):
        return max(abs(float(r["V_A"])-(20-19*math.exp(-float(r["time_s"])/6))) for r in rows)
    m1,r1=solve("coarse",rc(.125));m2,r2=solve("fine",rc(.0625))
    e1,e2=error(r1),error(r2)
    assert 3.8<e1/e2<4.2,(e1,e2)
    tight=rc(.125);tight["controls"].update(relative=1e-10,absolute=1e-10)
    mt,rt=solve("tight",tight);et=error(rt)
    assert mt["rejected_steps"]>0 and et<e2 and mt["accepted_steps"]>m1["accepted_steps"],(mt,et,e2)
    # Same verified controller, new hydraulic integrator; exact delay law.
    c=rc(.125);c["controls"].update(control_dt=.125,relative=1e-7,absolute=1e-8)
    net=c["model"]["network"];net["modules"][0]["P"]=80;net["modules"][1].update(Vinit=10,V0=5)
    c["model"]["bindings"]=[{"name":"r","sensor":"S","target":"feed","kind":"resistance_scale",
        "setpoint":100,"filter_tau":.1,"gain":.05,"tau":.5,"delay":.25,"lower":.5,"upper":3}]
    mb,rb=solve("feedback",c)
    ctrl=0.;ledger=0.
    for row in rb:
        t=float(row["time_s"])
        ctrl=max(ctrl,abs(float(row["feedback_r_applied"])-(2-math.exp(-max(0,t-.375)/.5))))
        ledger=max(ledger,abs(float(row["V_A"])-10-float(row["I_feed"])))
    assert ctrl<1e-12 and ledger<1e-7 and mb["event_count"]==2
    assert int(float(rb[-1]["control_tick_count"]))==16
    bad=rc(.125);bad["controls"].update(min_dt=.125,relative=1e-14,absolute=1e-14)
    case.write_text(json.dumps(bad));run(a.exe,case,a.out/"min_exhausted",success=False)
    bad["controls"].update(min_dt=.25)
    case.write_text(json.dumps(bad));run(a.exe,case,a.out/"invalid_min",success=False)
    bad=rc(.125);bad["controls"].update(attempt_budget=1,relative=1e-12,absolute=1e-12)
    case.write_text(json.dumps(bad));run(a.exe,case,a.out/"budget",success=False)
    report={"scope":"smooth RC order, adaptive rejection, fixed-cadence delayed controller and incidence",
      "coarse_error_ml":e1,"fine_error_ml":e2,"order_ratio":e1/e2,"tight_error_ml":et,
      "tight_rejected":mt["rejected_steps"],"control_error":ctrl,"incidence_error_ml":ledger}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_ADAPTIVE_FEEDBACK_REPORT "+json.dumps(report))
if __name__=="__main__":main()
