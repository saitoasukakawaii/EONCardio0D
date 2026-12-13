"""Independent scalar/2x2 BE products, continuous limits and native return."""
import argparse,csv,json,math,subprocess
from pathlib import Path
import numpy as np
from spectrum import spectrum

def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    def run(name,modules,steps,ok=True):
        case=a.out/(name+".json");case.write_text(json.dumps({"hr":60,"modules":modules}))
        d=a.out/name;z=subprocess.run([str(a.exe.resolve()),str(case),str(steps),str(d)],capture_output=True,text=True)
        if not ok:
            assert z.returncode and not (d/"summary.json").exists()
            return
        assert z.returncode==0,z.stderr
        m=json.loads((d/"summary.json").read_text());assert m["fixed_point_verified"]
        assert m["return_error"]<=1e-8 and m["inventory_error_ml"]<1e-7 and m["tangent_inventory_error"]<1e-8
        with (d/"monodromy.csv").open(newline="") as f:rows=list(csv.reader(f))
        M=np.array([r[1:] for r in rows[1:]],float)
        q=spectrum(d);assert q["classification"]=="attracting_discrete",q
        (d/"spectrum.json").write_text(json.dumps(q,indent=2)+"\n")
        return m,M,q
    S={"type":"Pressure","name":"S","P":10}
    C={"type":"C","name":"A","C":2,"Vinit":1}
    R={"type":"R","name":"feed","from":"S","to":"A","R":3}
    rc=[S,C,R]
    m,M,q=run("rc",rc,100)
    expected=(1+1/600)**-100
    assert abs(M[0,0]-expected)<1e-12 and m["removed_inventory_modes"]==0
    with (a.out/"rc"/"states.csv").open(newline="") as f:state=list(csv.DictReader(f))
    assert abs(float(state[0]["periodic_initial"])-20)<1e-7
    closed=[dict(C,Vinit=10),{"type":"C","name":"B","C":4,"Vinit":50},
            {"type":"R","name":"link","from":"A","to":"B","R":3}]
    c,MC,qc=run("closed",closed,100)
    exact_closed=(1+.01*(.5+.25)/3)**-100
    assert c["removed_inventory_modes"]==1 and MC.shape==(1,1) and abs(MC[0,0]-exact_closed)<1e-12
    with (a.out/"closed"/"states.csv").open(newline="") as f:row=next(csv.DictReader(f))
    assert abs(float(row["periodic_initial"])-20)<1e-7
    rl=[S,C,dict(R,type="RL",L=.2)]
    _,ML,ql=run("rl",rl,100)
    A=np.array([[0.,1.],[-.5/.2,-3/.2]])
    independent=np.linalg.matrix_power(np.linalg.inv(np.eye(2)-.01*A),100)
    assert np.max(abs(ML-independent))<1e-11
    # Independent time-periodic active elastance: the scalar continuous
    # multiplier uses the exact integral of the two cosine half-waves.
    chamber={"type":"Chamber","name":"A","Vinit":10,"Ep":.5,"Ea":.8,"activation":"cosine","start":0,"rise":.3,"fall":.2}
    wave=[S,chamber,R]
    errors=[]
    continuous=math.exp(-(.5+.8*(.3+.2)/2)/3)
    for steps in [100,200,400]:
        _,MM,qq=run("cosine_"+str(steps),wave,steps)
        def E(t):
            ph=t%1
            act=(1-math.cos(math.pi*ph/.3))/2 if ph<.3 else (1+math.cos(math.pi*(ph-.3)/.2))/2 if ph<.5 else 0
            return .5+.8*act
        product=math.prod(1/(1+E(i/steps)/(3*steps)) for i in range(1,steps+1))
        assert abs(MM[0,0]-product)<1e-12
        errors.append(abs(MM[0,0]-continuous))
    ratios=[errors[i]/errors[i+1] for i in range(2)]
    assert all(1.9<q0<2.1 for q0 in ratios)
    run("unsupported_valve",[S,C,dict(R,type="Valve")],100,False)
    run("disconnected",rc+[{"type":"C","name":"B","C":4,"Vinit":10}],100,False)
    report={"scope":"affine discrete monodromy only","rc_multiplier":float(M[0,0]),
      "rc_analytic_error":abs(float(M[0,0])-expected),"closed_multiplier":float(MC[0,0]),
      "closed_removed_inventory_modes":c["removed_inventory_modes"],
      "rl_matrix_error":float(np.max(abs(ML-independent))),
      "cosine_continuous_multiplier":continuous,"cosine_errors":errors,"be_refinement_ratios":ratios}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_STABILITY_REPORT "+json.dumps(report))
if __name__=="__main__":main()
