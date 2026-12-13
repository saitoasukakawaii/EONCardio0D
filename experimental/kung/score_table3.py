"""Full original Table 3 from archived A/B raw waveforms. No numerical rerun."""
import argparse,hashlib,json,zipfile
from pathlib import Path
from io import BytesIO
import numpy as np
HERE=Path(__file__).resolve().parent
TABLE=json.loads((HERE/"table3_original.json").read_text())
KEYS=TABLE["columns"][1:]
PIN="feb51bd97be04fd31534bab9cf890ed53af0ca73c0b076e4fbea850bd467aa94"
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def summarize(x,hr,met,weight):
    # PlotResults.m, literal MATLAB int16 rounding and last-four-cycle slice.
    # MATLAB / between row vectors is least-squares right division; retain
    # that literal EF and additionally report mean of per-cycle ratios.
    n=int(np.floor(4*60*1000/hr+.5))
    cycle=int(np.floor(60*1000/hr+.5))
    w=x[-n-1:];parts=[w[i*cycle:(i+1)*cycle] for i in range(3)]+[w[3*cycle:]]
    vmax=np.array([max(z[:,15]) for z in parts]);vmin=np.array([min(z[:,15]) for z in parts])
    sv=vmax-vmin
    ef=float(sv@vmax/(vmax@vmax));ef_mean=float(np.mean(sv/vmax))
    co=.06*float(np.mean(w[:,25]))
    values=[hr,co,float(np.mean(sv)),ef,float(np.mean(w[:,3])),float(np.mean(w[:,22])),
        float(np.mean(w[:,28])),.06*float(np.mean(w[:,24])),.06*float(np.mean(w[:,21])),met*weight*.0035/co]
    return dict(zip(KEYS,values)),ef_mean
def main():
    p=argparse.ArgumentParser();p.add_argument("--a",type=Path,required=True);p.add_argument("--b",type=Path,required=True);p.add_argument("--out",type=Path,required=True);args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    cases=[]
    for label,folder in [("A",args.a),("B",args.b)]:
        receipt=json.loads((HERE/("receipt_"+label+".json")).read_text())
        assert len(receipt["reports"])==6
        archive=(folder/"source/download_00.bin").read_bytes()
        assert hashlib.sha256(archive).hexdigest()==PIN
        with zipfile.ZipFile(BytesIO(archive)) as z:
            assert hashlib.sha256(z.read("Fontan_Exercise_Sim/2014_Exercise_LPN.pdf")).hexdigest()==TABLE["source"]["pdf_sha256"]
        for target,old in zip(TABLE["patients"][label]["rows"],receipt["reports"]):
            met=target[0];d=folder/("MET"+str(met))
            assert old["MET"]==met and old["numerical_pass"]
            assert sha(d/"parameters.f90")==old["source_params_sha256"]
            assert sha(d/"initVals.f90")==old["source_initial_sha256"]
            ref=np.loadtxt(d/"AllData");native=np.loadtxt(d/"independent.csv",delimiter=",")
            assert ref.shape==(12000,33) and native.shape==(12000,34)
            assert np.isfinite(ref).all() and np.isfinite(native).all()
            err=np.max(abs(native[:,:33]-ref),axis=0)
            np.testing.assert_allclose(err,old["waveform_max_abs_errors"],rtol=0,atol=1e-12)
            assert np.all(err<=np.array(old["waveform_limits"]))
            hr=old["independent_summary"]["HR"];weight=TABLE["patients"][label]["weight_kg"]
            computed,ef_mean=summarize(native,hr,met,weight)
            author,author_ef_mean=summarize(ref,hr,met,weight)
            metrics={k:{"paper":v,"computed":computed[k],"author":author[k],
                "relative_error":computed[k]/v-1,"within_5pct":bool(abs(computed[k]/v-1)<=.05)}
                for k,v in zip(KEYS,target[1:])}
            cases.append(dict(patient=label,MET=met,producing_run=receipt["run"],
                producing_artifact=receipt["artifact"],numerical_pass=True,
                stressed_volume_drift_ml=old["independent_stressed_volume_drift_ml"],
                EF_mean_of_per_cycle_ratios=ef_mean,author_EF_mean_of_per_cycle_ratios=author_ef_mean,
                metrics=metrics))
    passed=sum(m["within_5pct"] for case in cases for m in case["metrics"].values())
    total=sum(len(case["metrics"]) for case in cases)
    assert len(cases)==12 and total==120
    report=dict(scope="Original public source and table3, archived waveform postprocessing only",
        source=TABLE["source"],cases=cases,passed=passed,total=total,
        max_abs_relative_error=max(abs(m["relative_error"]) for case in cases for m in case["metrics"].values()))
    (args.out/"table3.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps(report,indent=2,allow_nan=False))
    # Publication misses remain visible, not an engineering failure.
if __name__=="__main__":main()
