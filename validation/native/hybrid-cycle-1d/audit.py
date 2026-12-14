"""Independent complete-cycle ledger and coarse/fine waveform screens."""
import csv,json,math,sys
from pathlib import Path
prefix=Path(sys.argv[1])
def read(label):
    with Path(str(prefix)+"."+label+".csv").open(newline="") as f:
        rows=[{k:float(v) for k,v in r.items()} for r in csv.DictReader(f)]
    assert rows and rows[0]["t0"]==0 and rows[-1]["t1"]==1
    local=glob=inter=law=inc=0.
    last=0.
    for r in rows:
        assert all(math.isfinite(v) for v in r.values())
        assert r["t0"]==last and r["t1"]>last
        last=r["t1"]
        local=max(local,abs(r["v0_after"]-r["v0_before"]-r["q0_p_m3"]-r["q0_d_m3"]),
                        abs(r["v1_after"]-r["v1_before"]-r["q1_in_m3"]-r["q1_out_m3"]))
        glob=max(glob,abs(r["v0_after"]+r["v1_after"]))
        inter=max(inter,abs(r["q0_p_m3"]+r["q1_in_m3"]),abs(r["q0_d_m3"]+r["q1_out_m3"]))
        phase=r["t1"]%1
        act=(1-math.cos(math.pi*phase/.3))/2 if phase<.3 else (1+math.cos(math.pi*(phase-.3)/.2))/2 if phase<.5 else 0
        law=max(law,abs(r["P_LV"]-(.5+.25*act)*(r["V_LV"]-10)),abs(r["P_A"]-r["V_A"]/2))
        inc=max(inc,abs(r["V_LV"]-150+r["I_AV"]-r["I_MV"]),
                    abs(r["V_A"]-150-r["I_bed"]+r["I_MV"]))
        assert r["Q_AV"]>=-1e-8 and r["Q_MV"]>=-1e-8
    assert local<1e-11 and glob<1e-10 and inter<1e-12 and law<1e-7 and inc<1e-7
    assert rows[-1]["control_ticks"]==100 and rows[-1]["I_AV"]>1 and rows[-1]["I_MV"]>1
    p=[r["p_prox_pa"] for r in rows]
    assert max(p)-min(p)>100 and abs(rows[-1]["r_scale"]-1)>1e-5
    return rows,dict(steps=len(rows),mass_m3=glob,local_m3=local,interface_m3=inter,
        pressure_law_mmHg=law,incidence_ml=inc,ejected_ml=rows[-1]["I_AV"],filled_ml=rows[-1]["I_MV"],
        proximal_pulse_pa=max(p)-min(p))
coarse,c=read("coarse")
fine,f=read("fine")
# Independent interpolation to common physical timestamps (not phase
# fitting). Only a bounded engineering grid screen, not a paper threshold.
from bisect import bisect_left
times=[r["t1"] for r in fine]
def value(t,key):
    j=bisect_left(times,t)
    if j==0:return fine[0][key]
    if j==len(times):return fine[-1][key]
    if times[j]==t:return fine[j][key]
    u=(t-times[j-1])/(times[j]-times[j-1])
    return fine[j-1][key]*(1-u)+fine[j][key]*u
errors={}
for key in ("P_LV","p_prox_pa","p_dist_pa","V_LV"):
    delta=[r[key]-value(r["t1"],key) for r in coarse if r["t1"]>=times[0]]
    rms=math.sqrt(sum(x*x for x in delta)/len(delta))
    span=max(r[key] for r in fine)-min(r[key] for r in fine)
    errors[key]=rms/max(span,1e-12)
    assert errors[key]<.1,(key,errors[key])
assert abs(c["ejected_ml"]-f["ejected_ml"])/f["ejected_ml"]<.1
report={"scope":"synthetic active full first beat, not periodic convergence or clinical validation",
        "coarse":c,"fine":f,"waveform_nrmse":errors}
Path(str(prefix)+".report.json").write_text(json.dumps(report,indent=2)+"\n")
print("EON_NATIVE_ACTIVE_CYCLE_REPORT "+json.dumps(report))
