"""Post-closure reconstruction from the right atrium alone, and preview integrity."""
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import expm

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"gui"))
from server import chart_data


def propagate(path, selected=None):
    # Independent transcription of supplementary Eqs. 27-32. States:
    # Psas, Qsas, Psat, Qsat, Psvn. After the AV seats, Qao is zero.
    # The final two coordinates represent Pra(t) and its piecewise-linear slope.
    y = np.genfromtxt(path,names=True,delimiter=",")
    t = y["phase_s"]
    h = t[1]-t[0]
    np.testing.assert_allclose(np.diff(t),h,atol=1e-12,rtol=0)
    names = ["P_AO","Q_AO","P_SA","Q_SA","P_SV"]
    i = np.flatnonzero(y["Theta_rad_AV"]>0)[-1]+1
    if t[i]>.45 or t[i]<.28 or abs(y["Q_AV"][i:]).max()>1e-10 or abs(y["Mean_Q_AV"][i+1:]).max()>1e-10:
        raise ValueError("No sustained valve closure")
    a,b,c,r,l,R,L,v = .08,1.6,20.5,.003,.000062,1.07,.0017,.075
    if selected is not None:
        a,b,c,r,l,R,L,v = selected
    A = np.array([[0,-1/a,0,0,0,0,0],
                  [1/l,-r/l,-1/l,0,0,0,0],
                  [0,1/b,0,-1/b,0,0,0],
                  [0,0,1/L,-R/L,-1/L,0,0],
                  [0,0,0,1/c,-1/(v*c),1/(v*c),0],
                  [0,0,0,0,0,0,1],
                  [0,0,0,0,0,0,0]],dtype=float)
    F = expm(A*h)
    p = y["P_RA"]
    x = np.zeros((len(t)-i,5))
    x[0] = [y[k][i] for k in names]
    for j in range(i,len(t)-1):
        x[j-i+1] = F[:5,:5]@x[j-i] + F[:5,5]*p[j]+F[:5,6]*((p[j+1]-p[j])/h)
    errors = np.max(np.abs(x-np.stack([y[k][i:] for k in names],axis=1)),axis=0)
    mode = max(np.linalg.eigvals(A[:5,:5]),key=lambda z:z.imag)
    T = 2000*np.pi/mode.imag
    gui = chart_data(path.read_bytes(),len(t))
    display = np.interp(t,gui["phase_s"],gui["P_AO"])
    preview = np.max(np.abs(display[i:]-y["P_AO"][i:]))
    row = [path.stem,1000*t[i],len(x),T,-1000/mode.real,np.exp(mode.real*T/1000),*errors,preview]
    print("EXPM",",".join(map(str,row)))
    if not np.isfinite(row[1:]).all() or max(errors)>.001 or preview>.05:
        raise ValueError(row)
    return row


if __name__=="__main__":
    import csv
    with Path("matrix.csv").open("w") as stream:
        w = csv.writer(stream)
        w.writerow("case closed_ms samples T_ms decay_ms ratio Psas Qsas Psat Qsat Psvn display_max_mmHg".split())
        for path in sys.argv[1:]:
            w.writerow(propagate(Path(path)))
