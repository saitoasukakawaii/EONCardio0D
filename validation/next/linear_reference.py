"""Independent mathematics for passive 0D circuits and fixed-time waveform diagnostics.

No imports from EON's production solver. The linear circuit is a tangent
model: each storage node has constant differential C; each conducting
branch has constant differential R and optional inertance L.
"""
import math
import numpy as np
from scipy.linalg import expm


def linear_circuit(compliance, branches):
    """Return A, B, W, names for x'=Ax+Bu, stored energy x.T W x/2.

    compliance: positive node capacitances, None for prescribed pressures.
    branches: tuples (from_index, to_index, R, L); R>0, L>=0.
    States: storage pressures, then inertial flows in branch order.
    Inputs: prescribed pressures in node order. Units mmHg, mL, s.
    """
    if not compliance:
        raise ValueError("no nodes")
    if any(c is not None and (not math.isfinite(c) or c<=0) for c in compliance):
        raise ValueError("invalid compliance")
    dynamic=[i for i,c in enumerate(compliance) if c is not None]
    fixed=[i for i,c in enumerate(compliance) if c is None]
    if not dynamic:
        raise ValueError("no storage states")
    incidence=np.zeros((len(compliance),len(branches)))
    inertial=[]
    for j,(a,b,r,l) in enumerate(branches):
        if not (0<=a<len(compliance) and 0<=b<len(compliance) and a!=b
                and math.isfinite(r) and r>0 and math.isfinite(l) and l>=0):
            raise ValueError("invalid branch")
        incidence[a,j]=-1
        incidence[b,j]=1
        if l>0:
            inertial.append(j)
    d=len(dynamic)
    n=d+len(inertial)
    W=np.diag([compliance[i] for i in dynamic]+[branches[j][3] for j in inertial])
    A=np.zeros((n,n))
    B=np.zeros((n,len(fixed)))
    D=incidence[dynamic,:]
    F=incidence[fixed,:]
    C_inv=np.diag([1/compliance[i] for i in dynamic])
    lookup={j:d+k for k,j in enumerate(inertial)}
    for j,(_,_,r,l) in enumerate(branches):
        a,b=D[:,j],F[:,j]
        if l==0:
            A[:d,:d]-=C_inv@np.outer(a,a)/r
            B[:d,:]-=C_inv@np.outer(a,b)/r
        else:
            k=lookup[j]
            A[:d,k]=C_inv@a
            A[k,:d]=-a/l
            A[k,k]=-r/l
            B[k,:]=-b/l
    return A,B,W,[("P",i) for i in dynamic]+[("Q",j) for j in inertial]


def modes(A):
    rows=[]
    for eig in np.linalg.eigvals(A):
        if eig.imag<=0:
            continue
        omega=abs(eig)
        rows.append(dict(real_per_s=float(eig.real), imag_per_s=float(eig.imag),
                         natural_frequency_hz=float(omega/(2*np.pi)),
                         damped_frequency_hz=float(eig.imag/(2*np.pi)),
                         damping_ratio=float(-eig.real/omega),
                         period_s=float(2*np.pi/eig.imag),
                         decay_time_s=float(-1/eig.real) if eig.real<0 else None))
    return sorted(rows,key=lambda x:x["damped_frequency_hz"],reverse=True)


def propagate_linear(A,B,x,u0,u1,h):
    """Exact propagation for a linear interpolation of prescribed pressure."""
    if not np.isfinite(h) or h<=0:
        raise ValueError("invalid interval")
    n,m=B.shape
    if A.shape!=(n,n) or np.shape(x)!=(n,) or np.shape(u0)!=(m,) or np.shape(u1)!=(m,):
        raise ValueError("invalid dimensions")
    M=np.zeros((n+2*m,n+2*m))
    M[:n,:n]=A
    M[:n,n:n+m]=B
    M[n:n+m,n+m:]=np.eye(m)
    return (expm(h*M)@np.r_[x,u0,(np.asarray(u1)-u0)/h])[:n]


def waveform_metrics(reference, computed):
    """Equal-weight paired samples at pre-established identical physical times."""
    a,b=np.asarray(reference,dtype=float),np.asarray(computed,dtype=float)
    if a.ndim!=1 or a.shape!=b.shape or len(a)<2 or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("invalid waveform pairs")
    error=b-a
    bias=float(np.mean(error))
    rmse=float(np.sqrt(np.mean(error**2)))
    centered=float(np.sqrt(np.mean((error-bias)**2)))
    return dict(samples=len(a),bias=bias,rmse=rmse,centered_rmse=centered,
                reference_range=float(np.ptp(a)),computed_range=float(np.ptp(b)),
                pulse_range_error=float(np.ptp(b)-np.ptp(a)),
                bias_mse_fraction=(bias/rmse)**2 if rmse else 0.0)


def exponential_storage(p, c0, beta, pref=0.0, vref=0.0):
    """Integral of C(p)=c0 exp(-beta*(p-pref)); reference convention explicit."""
    if not all(map(math.isfinite,(p,c0,beta,pref,vref))) or c0<=0 or beta<0:
        raise ValueError("invalid compliance parameters")
    return vref+c0*(p-pref) if beta==0 else vref-c0*math.expm1(-beta*(p-pref))/beta


def inverse_exponential_storage(v,c0,beta,pref=0.0,vref=0.0):
    if not all(map(math.isfinite,(v,c0,beta,pref,vref))) or c0<=0 or beta<0:
        raise ValueError("invalid compliance parameters")
    z=beta*(v-vref)/c0
    if z>=1:
        raise ValueError("volume outside exponential law domain")
    return pref+(v-vref)/c0 if beta==0 else pref-math.log1p(-z)/beta
