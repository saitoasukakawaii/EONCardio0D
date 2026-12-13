"""Fixed protocol for Scarsoglio et al. 2014, Table 2, all three arms."""
import argparse
import csv
from pathlib import Path
import subprocess
import numpy as np

ROOT = Path(__file__).resolve().parent
# Technical screens chosen before simulation. Always publish the 37 means
# and SDs including values outside the screen and low-variance endpoints.
PRIMARY = {"SV","CO","EF","Vlved","Vlves","Psas","Ppas","Pla","Pra","Pp","SW"}
MEAN_TOL = .05
SD_TOL = .20
SEED = 14092814


def intervals(mode, seed=SEED, n=5020):
    rng = np.random.default_rng(seed)
    noise = np.fft.rfft(rng.normal(size=n))
    noise[0] = 0
    noise[1:] /= np.sqrt(np.arange(1,len(noise)))
    pink = np.fft.irfft(noise,n)
    pink = (pink-pink.mean())/pink.std()
    if mode=="nsr":
        return .8+.06*pink
    return .5+.05*pink+rng.exponential(scale=1/6,size=n)


def simulate(exe, mode, out, rr, dt, label):
    base = out/label
    np.savetxt(base.with_suffix(".txt"),rr)
    subprocess.run([exe, ROOT/"scarsoglio.yaml",mode,str(dt),base.with_suffix(".txt"),
                    base.with_suffix(".csv")], check=True)
    x = np.genfromtxt(base.with_suffix(".csv"),delimiter=",",names=True)
    if len(x)!=len(rr) or not all(np.isfinite(x[m]).all() for m in x.dtype.names):
        raise ValueError("nonfinite or missing beats")
    np.testing.assert_allclose(x["RR"],rr,atol=1e-14,rtol=0)
    np.testing.assert_array_equal(x["beat"],np.arange(1,len(x)+1))
    if mode=="af":
        np.testing.assert_allclose(x["Emax"][2:], .59*rr[1:-1]/rr[:-2]+.91)
    np.testing.assert_allclose(x["CO"], .06*x["SV"]/rr)
    np.testing.assert_allclose(x["SV"], x["Vlved"]-x["Vlves"],atol=1e-10)
    np.testing.assert_allclose(x["EF"],100*x["SV"]/x["Vlved"],atol=1e-10)
    return x[20:]


def stats(x,m):
    if m+"_m2" in x.dtype.names:
        avg = np.average(x[m],weights=x["RR"])
        return avg,np.sqrt(np.average(x[m+"_m2"],weights=x["RR"])-avg**2)
    return x[m].mean(),x[m].std()


def run(a):
    mode,out=a.mode,a.out
    out.mkdir(parents=True,exist_ok=True)
    rr=intervals(mode)
    x=simulate(a.exe,mode,out,rr,.0001,mode)
    f=simulate(a.exe,mode,out,rr[:120],.00005,mode+"_fine")
    print("STUDY",mode,"n",len(x),"RR",*stats(x,"RR"),"closure_fallbacks",int(x["unresolved"].sum()),
          "drift",x["drift"].max())
    bad, changes=[],[]
    with (ROOT/"table2.csv").open() as ref, (out/"comparison.csv").open("w",newline="") as dst:
        w=csv.writer(dst)
        w.writerow("mode metric mean paper_mean mean_pct sd paper_sd sd_pct half_step_pct primary".split())
        for row in csv.DictReader(ref):
            m=row["metric"]
            mean,sd=stats(x,m)
            refmean,refsd=float(row[mode+"_mean"]),float(row[mode+"_sd"])
            d=(mean-refmean)/refmean
            ds=(sd-refsd)/refsd
            change=abs(stats(x[:100],m)[0]-stats(f,m)[0])/refmean
            record=[mode,m,mean,refmean,d*100,sd,refsd,ds*100,change*100,int(m in PRIMARY)]
            w.writerow(record)
            print("T2",",".join(map(str,record)))
            if m in PRIMARY:
                changes.append(change)
                if abs(d)>MEAN_TOL or abs(ds)>SD_TOL:
                    bad.append(m)
    print("SCREEN",mode,"missed",bad,"max_primary_step_change",max(changes),flush=True)
    # Publication disagreement is reported separately from integration failure.
    if len(x)!=5000 or x["drift"].max()>1e-6 or max(changes)>.01:
        raise RuntimeError("technical check failed")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--mode",choices=["nsr","af","control"],required=True)
    parser.add_argument("--out",type=Path,required=True)
    run(parser.parse_args())
