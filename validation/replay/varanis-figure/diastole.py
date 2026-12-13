"""Test the aortic pressure scale against measured outflow with the valve shut."""
from pathlib import Path
from math import exp, log
import runpy

HERE=Path(__file__).resolve().parent
base=runpy.run_path(str(HERE/"compare.py"))
A,B,T=1.47,.023,base["T"]


def drop(p0,p1):
    return A/B*(exp(-B*p1)-exp(-B*p0))


def test():
    fig=base["readings"]()
    sim={(r["panel"],r["source"],int(r["x"])):float(r["value"])
         for r in base["load"](HERE/"samples.csv")}
    rows=[]
    for source in ["figure","table","history"]:
        def series(panel):
            return [(t,v if source=="figure" else sim[panel,source,x])
                    for x,(t,v) in sorted(fig[panel,40].items())]
        pressure=series("b")
        flow=series("d")
        for beat in range(2):
            # After ventricular activation and before end of beat. Both
            # systemic panels use exactly the same columns on the page.
            pair=[(t,p,q) for (t,p),(u,q) in zip(pressure,flow)
                  if beat*T+.41<=t<=beat*T+.79 and t==u]
            start,p0,_=pair[0]
            end,p1,_=pair[-1]
            flux=sum((t1-t0)*(q1+q0)/2 for (t0,_,q0),(t1,_,q1) in zip(pair,pair[1:]))
            vol=drop(p0,p1)
            dp,dq=[abs(base["scale"](p)[0]) for p in "bd"]
            # A one-pixel coherent flow error and one pixel on each pressure
            # endpoint. Neither bound is a statistical confidence interval.
            lo=drop(p0-dp,p1+dp)-flux-dq*(end-start)
            hi=drop(p0+dp,p1-dp)-flux+dq*(end-start)
            rows.append([source,beat+1,len(pair),start-beat*T,end-beat*T,p0,p1,flux,vol,
                         vol-flux,log(vol/flux)/B,lo,hi])
    return rows


if __name__=="__main__":
    out=base["ROOT"]/"results/varanis-figure"
    out.mkdir(parents=True,exist_ok=True)
    rows=test()
    base["save"](out/"diastole.csv","source beat n start end P0 P1 Qdt Vdrop residual equivalent_offset low high",rows)
    for r in rows:
        print(*(round(x,5) if isinstance(x,float) else x for x in r))
