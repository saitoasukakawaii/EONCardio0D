"""Check independent and C++ calculations, separately preserve paper misses."""
import json
import numpy as np
from pathlib import Path

p=Path(__file__).resolve().parent
report=json.loads((p/'doyle_results.json').read_text())
scores={}
limits={'volume_L':1e-8,'pressure_mmHg':1e-5,'flow_L_min':1e-5,'inventory_L':1e-8}
passed=True
for case, rec in report.items():
    diag=rec['diagnostics']
    passed &= 0<=diag['spectral_radius']<1
    passed &= diag['initial_100beat_error_L']<=1e-8 and diag['independent_trajectory_max_error_L']<=1e-8 and diag['volume_drift_L']<=1e-8 and diag['cycle_residual_L']<=1e-8
    ref=np.loadtxt(p/f'{case}_waveform.csv',delimiter=',',skiprows=1)
    n=5 if case=='biv' else 4
    scores[case]={}
    for key in ['native','fine']:
        a=np.loadtxt(p/f'{case}-{key}.csv',delimiter=',',skiprows=1)
        assert a.shape==ref.shape==(2002,n+10)
        assert np.isfinite(a).all() and np.allclose(a[:,:2],ref[:,:2],atol=1e-12,rtol=0)
        d=abs(a-ref)
        result={'volume_L':float(d[:,2:2+n].max()),'pressure_mmHg':float(d[:,2+n:5+n].max()),'flow_L_min':float(d[:,5+n:].max()),'inventory_L':float(abs(a[:,2:2+n].sum(axis=1)-5).max())}
        scores[case][key]=result
        passed &= all(value<=limits[key] for key,value in result.items())
    # Distinguish engineering verification and reproduction of rounded table.
    rec['paper_misses']=[k for k,v in rec['relative_error'].items() if v>.05]
out={'numerical_passed':bool(passed),'paper_all_passed':all(not x['paper_misses'] for x in report.values()),'paper_pass_5pct':sum(x['pass_5pct'] for x in report.values()),'paper_count':sum(x['count'] for x in report.values()),'limits':limits,'native':scores,'paper':report}
(p/'receipt.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
if not passed: raise SystemExit(1)
