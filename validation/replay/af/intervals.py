"""Scarsoglio 2014: post-hoc event audit with Figs 5, 6, 7, 8 as fixed checks."""
import csv
from pathlib import Path
import sys
import numpy as np

# Fixed published power curves a*x**p and reported R². Do not fit replacements.
FIG = {
    "5f": ("Vlved","RR",135,.15,.78), "5g": ("Vrved","RR",97,.40,.99),
    "6c": ("Pp","RR1",37,.83,.72), "7b": ("EF","RR1",45,.45,.46),
    "7c": ("EF","Vlved1",1.9e-5,3,.56), "7d": ("EF","RR2",33,-.25,.11),
    "8b": ("SW","RR1",.79,.82,.62), "8f": ("CO","RR1",5,.32,.28)
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(path):
    beats = np.genfromtxt(path, names=True, delimiter=",")
    check(len(beats)==5020 and np.all(beats["beat"]==np.arange(1,5021)),path)
    x = beats[20:]
    check(all(np.isfinite(x[k]).all() for k in x.dtype.names) and
          np.all(x["unresolved"]==0) and np.all(x["RR"]>0), "invalid beats")
    np.testing.assert_allclose(x["SV"], x["Vlved"]-x["Vlves"],rtol=0,atol=1e-10)
    return x


def series(x, convention):
    # All calculations use the same 4997 interior beats with actual neighbours.
    i = np.arange(2, len(x)-1)
    j = i+int(convention=="ending_ED")
    a = {k:x[k][i] for k in ("Pp","SW","Vlves","RR")}
    a.update(RR1=x["RR"][i-1], RR2=x["RR"][i-2], Vlved=x["Vlved"][j],
             Vrved=x["Vrved"][j], Vlved1=x["Vlved"][j-1])
    a["SV"] = a["Vlved"]-a["Vlves"]
    a["EF"] = 100*a["SV"]/a["Vlved"]
    a["CO"] = .06*a["SV"]/a["RR1" if convention=="prior_period" else "RR"]
    return a


def write(root, label, header, rows):
    with (root/(label+".csv")).open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split())
        for row in rows:
            w.writerow(row)
            print(label.upper(), ",".join(map(str,row)))


def analyze(root):
    with Path(__file__).with_name("table2.csv").open() as f:
        refs = {r["metric"]:r for r in csv.DictReader(f)}
    stats, fits, covs = [], [], []
    shared = read(root/"beats-af/af.csv")["RR"]
    for mode in ("nsr","af","control"):
        x = read(root/f"beats-{mode}"/(mode+".csv"))
        if mode!="nsr":
            np.testing.assert_array_equal(x["RR"], shared)
        sd = lambda k: float(refs[k][mode+"_sd"])
        expected = (sd("Vlved")**2+sd("Vlves")**2-sd("SV")**2)/(2*sd("Vlved")*sd("Vlves"))
        for convention in ("same_cycle","prior_period","ending_ED"):
            a = series(x, convention)
            n = len(a["SV"])
            # Identity var(ED-ES) = var(ED)+var(ES)-2*cov(ED,ES)
            ed, es = a["Vlved"], a["Vlves"]
            cov = np.mean((ed-ed.mean())*(es-es.mean()))
            np.testing.assert_allclose(a["SV"].var(),ed.var()+es.var()-2*cov,atol=1e-9)
            covs.append((mode,convention,n,expected,cov/(ed.std()*es.std())))
            for k in ("SV","EF","CO"):
                y = a[k]
                y0 = float(refs[k][mode+"_mean"])
                stats.append((mode,convention,k,n,y.mean(),y.std(),y0,sd(k),
                              int(abs(y.mean()/y0-1)<=.05),int(abs(y.std()/sd(k)-1)<=.2)))
            if mode!="af":
                continue
            for fig,(k,u,b,p,r2) in FIG.items():
                xx, yy = a[u], a[k]
                pred = b*xx**p
                fixed_r2 = 1 - np.mean((yy-pred)**2)/yy.var()
                corr = np.corrcoef(xx,yy)[0,1]
                fits.append((convention,fig,k,u,n,r2,fixed_r2,corr,np.sqrt(np.mean((yy-pred)**2))))
    write(root,"events","mode convention metric n mean sd paper_mean paper_sd mean_ok sd_ok",stats)
    write(root,"covariance","mode convention n paper_corr_implied eon_corr",covs)
    write(root,"relationships","convention figure y x n paper_r2 fixed_curve_r2 pearson_r rmse",fits)


if __name__=="__main__":
    analyze(Path(sys.argv[1]))
