"""New unified hybrid feedback interface; short analytical and leaflet tests."""
import argparse,csv,json,math
from pathlib import Path
from test_interface import run

def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);case=a.out/"case.json"
    def solve(name,c,success=True):
        case.write_text(json.dumps(c));return run(a.exe,case,a.out/name,success=success)
    b={"name":"r","sensor":"S","target":"feed","kind":"resistance_scale","setpoint":100,
       "filter_tau":.1,"gain":.05,"tau":.5,"delay":.25,"lower":.5,"upper":3}
    c={"schema_version":1,"backend":"hybrid_feedback_be","duration_s":2,"sample_hz":8,
       "controls":{"control_dt":.125,"max_dt":.01},"model":{"network":{"hr":60,"modules":[
       {"type":"Pressure","name":"S","P":80},{"type":"C","name":"A","C":2,"Vinit":10},
       {"type":"R","name":"feed","from":"S","to":"A","R":3}]},"bindings":[b]}}
    m,rows=solve("rc",c)
    assert m["backend"]=="hybrid_feedback_be" and m["event_count"]==0 and len(rows)==17
    assert "feedback_r_command" not in rows[0]
    ctrl=ledger=0.
    for i,r in enumerate(rows):
        t=float(r["time_s"])
        ctrl=max(ctrl,abs(float(r["feedback_r_applied"])-(2-math.exp(-max(0,t-.375)/.5))))
        ledger=max(ledger,abs(float(r["V_A"])-10-float(r["I_feed"])))
        assert float(r["control_tick_count"])==i and float(r["HR_signal"])==60
        assert abs(float(r["feedback_r_observed"])-80)<1e-9
    assert ctrl<1e-12 and ledger<1e-7
    leaf=dict(c,sample_hz=100,controls={"control_dt":.01,"max_dt":.001},
      model={"network":{"hr":60,"integrator":"rk4","modules":[
        {"type":"Chamber","name":"LV","Vinit":50,"Ep":.1,"Ea":1.,"activation":"cosine","start":0,"rise":.3,"fall":.2},
        {"type":"C","name":"A","Vinit":100,"C":4},
        {"type":"Leaflet","name":"AV","from":"LV","to":"A","CQ":25,"Kp":150,"Kf":20,"Kb":0,"Kv":0,"max_deg":75,"ref_deg":75},
        {"type":"R","name":"ret","from":"A","to":"LV","R":2}]},
        "bindings":[dict(b,sensor="A",target="ret",setpoint=30,gain=.01,tau=.15,delay=.03,upper=2)]})
    ml,rl=solve("leaf",leaf)
    assert ml["event_count"]>=4 and len(rl)==201 and int(float(rl[-1]["control_tick_count"]))==200
    assert abs(float(rl[-1]["feedback_r_applied"])-1)>1e-4
    assert max(abs(float(r["V_A"])-100-float(r["I_AV"])+float(r["I_ret"])) for r in rl)<1e-7
    with (a.out/"leaf/events.csv").open(newline="") as f:events=list(csv.DictReader(f))
    assert len(events)==ml["event_count"] and all(e["subject"]=="AV" for e in events)
    for label,bad in [("hr",dict(b,kind="heart_rate",target="heart_rate")),
                      ("v0",dict(b,kind="unstressed_volume",target="A")),
                      ("bad_target",dict(b,target="missing"))]:
        solve(label,dict(c,model=dict(c["model"],bindings=[bad])),False)
    solve("budget",dict(c,controls=dict(c["controls"],attempt_budget=1)),False)
    report={"scope":"hybrid feedback transient API", "control_error":ctrl,"rc_incidence_ml":ledger,
            "leaf_events":ml["event_count"],"leaf_balance_ml":ml["max_balance_error_ml"]}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_HYBRID_INTERFACE_REPORT "+json.dumps(report))
if __name__=="__main__":main()
