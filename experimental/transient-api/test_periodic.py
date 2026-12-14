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
        if m.get("event_phase"):
            assert all(float(a["time_s"])<float(b["time_s"]) for a,b in zip(rows,rows[1:]))
            assert all(abs(float(r["cardiac_phase"])-(i%16)/16)<1e-10 for i,r in enumerate(rows))
            assert all(int(float(r["beat_count"]))==i//16 for i,r in enumerate(rows))
        else:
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
    def feedback(delay=.25,gain=0.,adaptive=False):
        x=case(20);network=x["model"]
        x["backend"]="hybrid_feedback_bdf" if adaptive else "hybrid_feedback_be"
        x["controls"]={"control_dt":.125,"max_dt":.01}
        if adaptive:x["controls"].update(relative=1e-5,absolute_factor=1e-7,min_dt=1e-8)
        x["model"]={"network":network,"bindings":[{"name":"r","sensor":"S","target":"feed",
            "kind":"resistance_scale","setpoint":12,"filter_tau":.1,"gain":gain,"tau":.2,
            "delay":delay,"lower":.5,"upper":2}]}
        return x
    f,fr=run("feedback_steady",feedback())
    assert f["converged"] and f["cycles"]==4 and f["stable_cycles"]==2
    assert f["feedback_history_match"] and f["events_match"] and f["modes_match"]
    assert all(abs(float(r["V_A"])-20)<1e-8 for r in fr)
    # The hydraulic state is exactly stationary even as the controller
    # has not yet received its delayed command. It must not pass.
    slow,sr=run("feedback_prehistory",feedback(delay=8.,gain=.2))
    assert not slow["converged"] and not slow["feedback_history_match"] and slow["stable_cycles"]==0
    assert all(abs(float(r["V_A"])-20)<1e-8 for r in sr)
    assert all(float(r["feedback_r_applied"])==1. for r in sr)
    live=feedback(delay=.25,gain=.2,adaptive=True);live["periodic"]["max_cycles"]=10
    q,qr=run("feedback_adaptive",live)
    assert q["converged"] and q["feedback_history_match"] and q["events_match"]
    assert abs(float(qr[-1]["feedback_r_applied"])-1.4)<1e-5
    x=feedback();x["controls"]["control_dt"]=.13;run("incommensurate",x,False)
    x=feedback();x["controls"]["control_dt"]=.2;run("missing_tick_samples",x,False)
    x=feedback();x["model"]["bindings"][0].update(kind="heart_rate",target="heart_rate",lower=40,upper=120)
    run("variable_hr_unsupported",x,False)
    def event_rate(hr=60,gain=0.,delay=.25,cycles=4,adaptive=False):
        x=feedback(delay=delay,adaptive=adaptive)
        x["model"]["network"]["hr"]=hr
        x["model"]["bindings"][0].update(kind="heart_rate",target="heart_rate",gain=gain,lower=40,upper=120)
        x["periodic"].update(event_phase=True,max_cycles=cycles)
        return x
    srate,srows=run("event_rate_steady",event_rate())
    assert srate["converged"] and srate["cycles"]==4 and srate["clock_match"]
    assert srate["controller_ticks_match"] and srate["controller_ticks_per_cycle"]==8
    assert abs(srate["beat_period_s"]-1.)<1e-12
    drift,drows=run("event_rate_incommensurate",event_rate(hr=75,cycles=6))
    assert not drift["converged"] and not drift["clock_match"]
    assert abs(drift["beat_period_s"]-.8)<1e-10
    assert all(abs(float(row["HR_signal"])-75)<1e-12 for row in drows)
    assert all(abs(float(row["V_A"])-20)<1e-8 for row in drows)
    # 75 bpm -> 0.8 s; controller period .125 s. The complete clock
    # returns after 5 beats / 32 ticks, not after one beat.
    multi=event_rate(hr=75,cycles=24);multi["periodic"]["max_orbit_beats"]=5
    m5,r5=run("event_rate_five_beat",multi)
    assert m5["converged"] and m5["orbit_beats"]==5 and m5["clock_match"]
    assert m5["orbit_controller_ticks"]==32 and abs(m5["orbit_period_s"]-4.)<1e-10
    assert m5["stable_cycles"]>=2 and m5["orbit_match_streaks"][4]>=10
    assert all(k==0 for k in m5["orbit_match_streaks"][:4])
    assert max(abs(float(row["time_s"])-i*.8/16) for i,row in enumerate(r5))<1e-10
    too_short=event_rate(hr=75,cycles=24);too_short["periodic"]["max_orbit_beats"]=4
    m4,_=run("event_rate_lag_cap",too_short)
    assert not m4["converged"] and m4["orbit_beats"]==0
    single=event_rate(cycles=12);single["periodic"]["max_orbit_beats"]=4
    m1,_=run("event_rate_minimal_lag",single)
    assert m1["converged"] and m1["orbit_beats"]==1
    invalid=event_rate(cycles=4);invalid["periodic"]["max_orbit_beats"]=3
    run("event_insufficient_repeat_budget",invalid,False)
    invalid=feedback();invalid["periodic"]["max_orbit_beats"]=2
    run("fixed_rate_multilag_unsupported",invalid,False)
    # A changing HR approaches a rate of 80 bpm (six controller
    # intervals per beat) from below. Verify each phase sample in actual
    # seconds against independently integrated left-held analytic HR.
    changing=event_rate(gain=10.,cycles=24,adaptive=True)
    v,vr=run("event_rate_changing",changing)
    assert v["converged"] and v["clock_match"] and v["controller_ticks_match"]
    assert v["feedback_history_match"] and v["events_match"] and v["controller_ticks_per_cycle"]==6
    assert abs(v["beat_period_s"]-.75)<1e-5
    def hr_at_tick(k):
        return 60.+20.*(-math.expm1(-max(0.,k*.125-.375)/.2))
    def phase_at(t):
        k=int(math.floor((t+1e-12)/.125))
        return sum(hr_at_tick(j)*.125/60 for j in range(k)) + hr_at_tick(k)*(t-k*.125)/60
    phase_error=max(abs(phase_at(float(row["time_s"]))-i/16) for i,row in enumerate(vr))
    assert phase_error<1e-10,phase_error
    assert max(abs(float(row["HR_signal"])-hr_at_tick(int(float(row["control_tick_count"])))) for row in vr)<1e-10
    # Check event CSV contains exactly the beat-reset timestamps, including
    # irregular intervals during the transient.
    with (a.out/"event_rate_changing"/"events.csv").open(newline="") as f0:
        ev=list(csv.DictReader(f0))
    resets=[float(e["time_s"]) for e in ev if e["kind"]=="phase_reset"]
    assert len(resets)==v["cycles"]
    assert all(abs(t-float(vr[16*(i+1)]["time_s"]))<1e-12 for i,t in enumerate(resets))
    assert abs(resets[0]-1.)>.01
    cold,_=run("event_rate_prehistory",event_rate(delay=8.,gain=10.))
    assert not cold["converged"] and not cold["feedback_history_match"]
    x=feedback();x["periodic"]["event_phase"]=True;run("event_requires_hr",x,False)
    x=case(20);x["periodic"]["event_phase"]=True;run("event_requires_feedback",x,False)
    x=event_rate(cycles=81);run("event_time_budget",x,False)
    report={"five_beat_return":m5["orbit_beats"],"five_beat_period_s":m5["orbit_period_s"],
      "five_beat_controller_ticks":m5["orbit_controller_ticks"],"five_beat_detection_cycle":m5["cycles"],
      "lag_cap_converged":m4["converged"],"minimal_lag":m1["orbit_beats"],
      "event_rate_steady_cycles":srate["cycles"],"event_rate_changing_cycles":v["cycles"],
      "event_rate_rr_s":v["beat_period_s"],"event_rate_phase_error":phase_error,
      "event_rate_incommensurate_converged":drift["converged"],"event_rate_clock_error":v["clock_scaled_error"],
      "feedback_steady_cycles":f["cycles"],"feedback_adaptive_cycles":q["cycles"],
      "feedback_adaptive_scaled_error":q["scaled_periodic_error"],"prehistory_converged":slow["converged"],
      "scope":"fixed-HR hybrid and sampled-feedback periodic convergence and nonconvergence","steady":steady["cycles"],
      "unsteady":unsteady["cycles"],"unsteady_scaled_error":unsteady["scaled_periodic_error"]}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_PERIODIC_REPORT "+json.dumps(report))
if __name__=="__main__":main()
