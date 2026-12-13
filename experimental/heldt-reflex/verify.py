"""CVSim-21 original queue_ptr vs independent state-local controller.

Pinned source parameters only; imposed pressure signals are engineering
stimuli, not patient data or full orthostatic circulation reproduction.
"""
import argparse,csv,hashlib,json,math,subprocess
from pathlib import Path
import numpy as np
PIN="8ae91dd5e2626c3a08075fc719db1045a596757c"
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def protocol(p,mode):
    t=0.;rows=[]
    # Nonuniform binary-exact intervals, all shorter than a signal bin;
    # include startup, transient pressure fall, recovery, and history wrap.
    dt=(1/128,3/256,1/256,1/64)
    k=0
    while t<80:
        h=min(dt[k%4],80-t);t+=h;k+=1
        phase=2*math.pi*1.15*t
        offset=-8 if 12<=t<24 else 0
        ab=p[0]+4*math.sin(phase)-(12 if 20<=t<35 else 0)+(7 if 50<=t<60 else 0)
        th=-4+.4*math.sin(2*math.pi*.2*t)
        ra=th+p[15]+.6*math.sin(phase+.4)-(2 if 20<=t<35 else 0)
        ven=[8+.3*math.sin(phase),9+.4*math.cos(phase),12+.3*math.sin(phase),15+.3*math.cos(phase)]
        ext=[-2+.3*math.sin(2*math.pi*.2*t),-3+.2*math.cos(2*math.pi*.2*t)]
        flags={"off":(0,0),"arterial":(1,0),"cardiopulmonary":(0,1),"both":(1,1),
               "switch":(int(t<30 or t>=60),int(10<=t<50))}[mode]
        rows.append([t,h,ab,ra,th,offset,*ven,*ext,*flags])
    return np.array(rows)
def main():
    a=argparse.ArgumentParser();a.add_argument("--author",type=Path,required=True);a.add_argument("--native",type=Path,required=True);a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True);args=a.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    commit=subprocess.check_output(["git","-C",str(args.source),"rev-parse","HEAD"],text=True).strip()
    assert commit==PIN
    source=args.source/"cvsim/devel/C/21_comp_backend"
    params=args.out/"parameters.txt"
    params.write_text(subprocess.check_output([str(args.author.resolve()),"parameters"],text=True))
    table=np.loadtxt(params);assert table.shape==(153,2) and np.array_equal(table[:,0],np.arange(153))
    p=table[:,1];results={}
    for mode in ("off","arterial","cardiopulmonary","both","switch"):
        d=args.out/mode;d.mkdir()
        data=protocol(p,mode);inp=d/"input.txt";np.savetxt(inp,data,fmt="%.17g")
        ys=[]
        for tag,cmd in [("author",[str(args.author.resolve())]),("native",[str(args.native.resolve()),str(params.resolve())])]:
            with inp.open() as f,(d/(tag+".csv")).open("w") as out:
                subprocess.run(cmd,stdin=f,stdout=out,text=True,check=True)
            ys.append(np.genfromtxt(d/(tag+".csv"),delimiter=",",names=True))
        ref,got=ys
        assert ref.shape==got.shape==(len(data),)
        assert ref.dtype.names==got.dtype.names and all(np.isfinite(got[k]).all() for k in got.dtype.names)
        errors={k:float(np.max(abs(ref[k]-got[k]))) for k in got.dtype.names}
        assert max(errors.values())<1e-8,errors
        # Independent storage calculation before and after every V0 update.
        drift=0.
        for i in range(4):
            vnew=got["V0"+str(i)];vold=np.r_[p[77+i],vnew[:-1]]
            pb=data[:,6+i];pa=got["P"+str(i)];c=p[36+i]
            if i<2:before=vold+c*pb;after=vnew+c*pa
            else:
                vm=p[71+i-2];ext=data[:,10+i-2]
                before=vold+2*vm/np.pi*np.arctan(np.pi*c*(pb-ext)/(2*vm))
                after=vnew+2*vm/np.pi*np.arctan(np.pi*c*(pa-ext)/(2*vm))
            drift=max(drift,float(np.max(abs(before-after))))
        assert drift<1e-9
        if mode=="off":
            assert float(np.max(abs(got["hr"]-p[90])))<1e-12
        elif mode=="cardiopulmonary":
            assert float(np.max(abs(got["hr"]-p[90])))<1e-12
            assert np.ptp(got["R0"])>1e-3
        else:assert np.ptp(got["hr"])>1e-2
        results[mode]=dict(samples=len(data),duration_s=80.,max_errors=errors,venous_remap_error_ml=drift,
            HR_range_bpm=[float(min(got["hr"])),float(max(got["hr"]))],input_sha256=digest(inp))
    report=dict(scope="CVSim-21 controller queue and venous-volume remapping only; no full Heldt 2002 closed-loop or tilt validation",
        reference_commit=commit,reference_files={x:digest(source/x) for x in ["main/initial.c","main/main.h","sim/reflex.c","sim/simulator.h"]},
        parameters_sha256=digest(params),cases=results)
    (args.out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps(report,indent=2,allow_nan=False))
if __name__=="__main__":main()
