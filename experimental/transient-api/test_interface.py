"""End-to-end adapter checks. Reuse native full 70-second case, run only 1 s prefix."""
import argparse,csv,hashlib,json,math,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def run(exe,case,out,*extra,success=True):
    p=subprocess.run([str(exe.resolve()),str(case), "--out",str(out),*extra],capture_output=True,text=True)
    if not success:
        assert p.returncode!=0 and not (out/"summary.json").exists(),p.stdout
        return
    assert p.returncode==0,p.stderr
    m=json.loads((out/"summary.json").read_text())
    assert m==json.loads(p.stdout) and m["status"]=="completed_transient"
    with (out/"waveform.csv").open(newline="") as f:
        rows=list(csv.DictReader(f))
    assert list(rows[0])==[x["name"] for x in m["channels"]]
    assert all(math.isfinite(float(v)) for row in rows for v in row.values())
    assert max(abs(float(row["balance_residual_ml"])) for row in rows)<1e-7
    assert m["max_balance_error_ml"]<=1e-7
    return m,rows
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True);p.add_argument("--native",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    m,rows=run(a.exe,ROOT/"cases/rc.yaml",a.out/"rc")
    assert len(rows)==129 and m["backend"]=="hybrid_bdf"
    err=max(abs(float(r["V_A"])-(20-19*math.exp(-float(r["time_s"])/6))) for r in rows)
    assert err<.001,err
    assert max(abs(float(r["V_A"])-1-float(r["I_feed"])) for r in rows)<1e-7
    profile=json.loads((ROOT/"cases/cvsim21.json").read_text())
    params=(a.source/"parameters.txt").read_bytes();initial=(a.source/"initial.txt").read_bytes()
    assert hashlib.sha256(params).hexdigest()=="0967931cc52d458d1c552759f15819d657aa830cc7f90d0d49618e96bcf6f85f"
    assert hashlib.sha256(initial).hexdigest()=="3b51d3cb67264bc5d603acfab374b98f672acc4cd0cf604e313df53c2ec59e14"
    assert profile["model"]["parameters"]==[float(r.split()[1]) for r in params.decode().splitlines()]
    assert profile["model"]["initial_pressure_mmHg"]==[float(r.split()[0]) for r in initial.decode().splitlines()]
    m2,rows2=run(a.exe,ROOT/"cases/cvsim21.json",a.out/"cv","--duration","1")
    with (a.native/"tight/waveform.csv").open(newline="") as f:
        old=[r for r in csv.DictReader(f) if float(r["time_s"])<=1]
    assert len(old)==len(rows2)==257 and len(m2["nodes"])==21 and len(m2["branches"])==24
    assert m2["backend"]=="cvsim21_events"
    max_error=0.
    for r,s in zip(rows2,old):
        assert float(r["time_s"])==float(s["time_s"])
        for i,n in enumerate(m2["nodes"]):
            for pfx in ("P","V"):max_error=max(max_error,abs(float(r[pfx+"_"+n["name"]])-float(s[pfx+str(i)])))
        for i,b in enumerate(m2["branches"]):
            for pfx in ("Q","I"):max_error=max(max_error,abs(float(r[pfx+"_"+b["name"]])-float(s[pfx+str(i)])))
        max_error=max(max_error,abs(float(r["HR_signal"])-float(s["hr"])))
    assert max_error<1e-7,max_error
    with (a.out/"cv/events.csv").open() as f:events=list(csv.DictReader(f))
    assert any(r["subject"]=="atria" for r in events) and any(r["subject"]=="ventricles" for r in events)
    bad=a.out/"invalid.json";bad.write_text(json.dumps({**profile,"unknown":1}))
    run(a.exe,bad,a.out/"bad",success=False)
    bad.write_text(json.dumps({**profile,"sample_hz":255}))
    run(a.exe,bad,a.out/"bad_rate",success=False)
    bad.write_text((ROOT/"cases/rc.yaml").read_text()+"\nschema_version: 1\n")
    run(a.exe,bad,a.out/"bad_duplicate",success=False)
    run(a.exe,ROOT/"cases/rc.yaml",a.out/"bad_fraction","--duration","0.123",success=False)
    bad.write_text((ROOT/"cases/rc.yaml").read_text().replace("  hr: 60","  hr: 60\n  hr: 75"))
    run(a.exe,bad,a.out/"bad_nested_duplicate",success=False)
    bad.write_text((ROOT/"cases/rc.yaml").read_text().replace("model:","model: &loop").replace("  hr: 60","  recursive: *loop\n  hr: 60"))
    run(a.exe,bad,a.out/"bad_cycle",success=False)
    previous=(a.out/"rc/summary.json").read_bytes()
    failed=subprocess.run([str(a.exe.resolve()),str(ROOT/"cases/rc.yaml"),"--out",str(a.out/"rc")],capture_output=True)
    assert failed.returncode!=0 and (a.out/"rc/summary.json").read_bytes()==previous
    report={"scope":"Unified interface only; no new 70 s reproduction","rc_analytic_max_volume_error_ml":err,
            "cvsim_prefix_max_channel_difference":max_error,"rc_samples":len(rows),"cvsim_samples":len(rows2),
            "cv_summary":{k:v for k,v in m2.items() if k not in ("channels","nodes","branches")},
            "invalid_requests_rejected":7}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_INTERFACE_REPORT "+json.dumps(report))
if __name__=="__main__":main()
