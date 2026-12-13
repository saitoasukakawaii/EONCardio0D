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
    assert all(r["feedback_r_command"]==r["feedback_r_applied"] for r in rows)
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
    for label,bad in [("bad_hr_bounds",dict(b,kind="heart_rate",target="heart_rate")),
                      ("bad_v0",dict(b,kind="unstressed_volume",target="S")),
                      ("bad_target",dict(b,target="missing"))]:
        solve(label,dict(c,model=dict(c["model"],bindings=[bad])),False)
    solve("budget",dict(c,controls=dict(c["controls"],attempt_budget=1)),False)
    generic=dict(c,model={"network":{"hr":60,"modules":[
       {"type":"Pressure","name":"S","P":80},{"type":"C","name":"A","C":2,"Vinit":10,"V0":5},
       {"type":"Chamber","name":"LV","Vinit":50,"V0":5,"Ep":.1,"Ea":1.,"activation":"cosine",
        "start":0,"rise":.3,"fall":.2},{"type":"R","name":"feed","from":"S","to":"A","R":3},
       {"type":"R","name":"ret","from":"A","to":"LV","R":5}]},
       "bindings":[dict(b,name="e",kind="elastance_scale",target="LV"),
                   dict(b,name="v",kind="unstressed_volume",target="A",gain=-.1,lower=0,upper=10)]})
    mg,rg=solve("multi",generic)
    units={q["name"]:q["unit"] for q in mg["channels"]}
    assert units["feedback_v_applied"]=="mL" and units["feedback_e_command"]=="1"
    assert abs(float(rg[7]["feedback_e_applied"])-1)<1e-14
    assert abs(float(rg[8]["feedback_e_applied"])-(2-math.exp(-1)))<1e-12
    assert abs(float(rg[8]["feedback_e_command"])-(2-math.exp(-1.25)))<1e-12
    assert max(abs(float(r["V_A"])-10-float(r["I_feed"])+float(r["I_ret"])) for r in rg)<1e-7
    assert max(abs(float(r["V_LV"])-50-float(r["I_ret"])) for r in rg)<1e-7
    with (a.out/"multi/events.csv").open(newline="") as f:ev=list(csv.DictReader(f))
    assert [(e["subject"],e["kind"],float(e["time_s"])) for e in ev]==[
       ("feedback_e","elastance_latch",1.),("feedback_e","elastance_latch",2.)]
    rate=dict(generic,duration_s=3,model=dict(generic["model"],bindings=[
        dict(b,name="hr",kind="heart_rate",target="heart_rate",gain=1.,lower=40,upper=120)]))
    mr,rr=solve("rate",rate)
    cycles=0.;old_hr=60.;roots=[];phase_error=0.;rate_error=0.
    for i,row in enumerate(rr):
        t=float(row["time_s"])
        if i:
            nxt=cycles+.125*old_hr/60
            k=math.floor(cycles)+1
            if k<=nxt:roots.append(t-.125+(k-cycles)*60/old_hr)
            cycles=nxt
        phase=cycles-math.floor(cycles)
        expected_hr=60+20*(-math.expm1(-max(0,t-.375)/.5))
        phase_error=max(phase_error,abs(float(row["cardiac_phase"])-phase))
        rate_error=max(rate_error,abs(float(row["HR_signal"])-expected_hr))
        assert int(float(row["beat_count"]))==len(roots)
        assert int(float(row["control_tick_count"]))==i
        assert abs(float(row["feedback_hr_applied"])-expected_hr)<1e-11
        activation=(1-math.cos(math.pi*phase/.3))/2 if phase<.3 else (1+math.cos(math.pi*(phase-.3)/.2))/2 if phase<.5 else 0
        assert abs(float(row["P_LV"])-(.1+activation)*(float(row["V_LV"])-5))<1e-7
        old_hr=expected_hr
    assert phase_error<1e-11 and rate_error<1e-11
    with (a.out/"rate/events.csv").open(newline="") as f:actual=[float(e["time_s"]) for e in csv.DictReader(f) if e["kind"]=="phase_reset"]
    assert len(actual)==len(roots) and max(abs(x-y) for x,y in zip(actual,roots))<1e-10
    assert {q["name"]:q["unit"] for q in mr["channels"]}["feedback_hr_command"]=="bpm"
    ac=dict(c,backend="hybrid_feedback_bdf",controls=dict(c["controls"],max_dt=.125,
        min_dt=1e-8,relative=1e-6,absolute_factor=1e-8))
    ma,ra=solve("adaptive",ac)
    last=ra[-1]
    assert ma["backend"]=="hybrid_feedback_bdf" and float(last["integration_bdf2_steps"])>0
    assert float(last["integration_be_steps"])>0 and float(last["integration_restarts"])>=16
    assert 0<=float(last["integration_max_defect"])<=1
    assert float(last["integration_rejected"])==ma["rejected_steps"]
    assert float(last["integration_be_steps"])+float(last["integration_bdf2_steps"])==ma["accepted_steps"]
    # Exact independent piecewise-held resistance integration for linear RC.
    exact=10.;err=0.;old_r=1.
    for i,row in enumerate(ra):
        t=float(row["time_s"])
        if i:exact=160+(exact-160)*math.exp(-.125/(6*old_r))
        err=max(err,abs(float(row["V_A"])-exact))
        old_r=2-math.exp(-max(0,t-.375)/.5)
        assert abs(float(row["feedback_r_applied"])-old_r)<1e-12
        assert int(float(row["control_tick_count"]))==i
    assert err<.005,err
    # The variable-HR activation knots use nominal age, not physical time.
    ar=dict(rate,backend="hybrid_feedback_bdf",controls=dict(rate["controls"],
        min_dt=1e-8,relative=1e-4,absolute_factor=1e-6))
    mm,rows_rate=solve("adaptive_rate",ar)
    assert float(rows_rate[-1]["integration_bdf2_steps"])>0
    assert max(abs(float(a["cardiac_phase"])-float(b0["cardiac_phase"])) for a,b0 in zip(rows_rate,rr))<1e-11
    assert max(abs(float(a["HR_signal"])-float(b0["HR_signal"])) for a,b0 in zip(rows_rate,rr))<1e-11
    with (a.out/"adaptive_rate/events.csv").open(newline="") as f:events_rate=[float(e["time_s"]) for e in csv.DictReader(f) if e["kind"]=="phase_reset"]
    assert len(events_rate)==len(roots) and max(abs(a-b0) for a,b0 in zip(events_rate,roots))<1e-10
    solve("adaptive_bad_min",dict(ac,controls=dict(ac["controls"],min_dt=.25)),False)
    solve("adaptive_budget",dict(ac,controls=dict(ac["controls"],attempt_budget=1)),False)
    report={"scope":"hybrid feedback transient API","adaptive_rc_error_ml":err,
        "adaptive_bdf2_steps":int(float(last["integration_bdf2_steps"])),
        "adaptive_rejected_steps":ma["rejected_steps"],"variable_rate_phase_error":phase_error,"variable_rate_hr_error_bpm":rate_error, "control_error":ctrl,"rc_incidence_ml":ledger,
            "leaf_events":ml["event_count"],"leaf_balance_ml":ml["max_balance_error_ml"]}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_HYBRID_INTERFACE_REPORT "+json.dumps(report))
if __name__=="__main__":main()
