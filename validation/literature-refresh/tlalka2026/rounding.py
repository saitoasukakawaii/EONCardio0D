"""Compare losses at printed centers and over rounding intervals (Eq. 14)."""
from spec import LOSSES,PRINTED,ROUND,TARGET,require,within_printed


def term(x,y,dx,dy):
    """Range of (a/b - 1)^2 over |a-x|<=dx, |b-y|<=dy, a,b positive."""
    require(x>dx>=0 and y>dy>=0,"positive endpoints required")
    low,high = (x-dx)/(y+dy)-1,(x+dx)/(y-dy)-1
    return (0. if low<=0<=high else min(low*low,high*high),max(low*low,high*high))


def bounds(values,targets,dx,dy):
    require(len(values)==len(targets)==len(dx)==len(dy),"interval dimensions")
    results = [term(*args) for args in zip(values,targets,dx,dy)]
    return [sum(x) for x in zip(*results)]


def analyze(groups):
    widths = [ROUND]*3+[.5,.5]
    exact = [0.]*5
    rows = []
    for i,(g,published) in enumerate(zip(groups,PRINTED)):
        lo,hi = bounds(published,TARGET,widths,exact)
        dual = bounds(published,TARGET,widths,widths)
        data = bounds(g["amplitude"],TARGET[:3],exact[:3],widths[:3])
        point = g.get("objective",LOSSES[i])
        rows.append(dict(value=point,fixed=[lo,hi],both=dual,csv_amplitude=data))
        if i==0:
            require(hi<=dual[1]<point-.00005,"baseline upper bound")
        else:
            require(abs(lo-within_printed(published[:3]))<1e-16,"amplitude lower bound")
            require(data[0]>point and lo>point and dual[0]<point<dual[1],
                    "optimized objective sensitivity")
    return rows
