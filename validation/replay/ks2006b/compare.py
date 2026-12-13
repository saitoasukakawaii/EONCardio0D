"""Korakianitis & Shi, J Biomech 39 (2006) 1964–82. Unfitted 10–11 s replay."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess

import numpy as np
import yaml

# Quantitative targets in ``3.2–3.3. Flow peaks and timing use distinct
# windows to separate valve-closing transients from diastolic regurgitation.
TARGETS = {
    'healthy': dict(LV_peak=117.8, RV_peak=26.1, AV_rev=134.3, PValve_rev=77.3,
                    MV_rev=298.7, TV_rev=306.9, MV_E=826., TV_E=861., AV_peak=1128.3,
                    AO_ED=86.5, LV_ED=123.4),
    'MS': dict(LV_peak=110.4, MV_E=161.6, MV_A=132.7),
    'AR': dict(AO_ED=69.3, AV_peak=1270.2, AV_dias_reverse=47.9, LV_ED=149.,
               AV_advance=.04)
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def configure(condition, variation):
    cfg = yaml.safe_load(Path(__file__).with_name('healthy.yaml').read_text(encoding='utf-8'))
    m = {v['name']: v for v in cfg['modules']}
    cfg['title'] = 'KS J Biomech 2006 - '+variation+' '+condition
    if variation == 'zero':
        for v in m.values():
            if v['type'] == 'Leaflet':
                v['min_deg'] = 0.
    if variation == 'extended':
        cfg['max_cycles'] = 80
    if variation == 'half':
        cfg['steps_per_cycle'] *= 2
    if variation == 'sharma':
        # Earlier EON KS sensitivity fixture, tables in Sharma et al. 2026.
        init = dict(LA=60, LV=130, RA=39, RV=110, AO=8, SA=160, SV=205, PA=3.6, PAT=76, PV=205)
        for name, v in init.items():
            m[name]['Vinit'] = v + (100 if name in ('SV','PV') else 0)
    if variation == 'table2':
        # Ambiguous ventricular volume rows, not substituted for equation (4) offsets.
        m['LV']['Vinit'] = 800
        m['RV']['Vinit'] = 500
    if condition == 'MS':
        m['MV']['max_deg'] = 50.
    if condition == 'AR':
        m['AV']['min_deg'] = 25.
    return cfg, m


def measure(exe, out, variation, condition):
    cfg, modules = configure(condition, variation)
    path = out/(variation+'_'+condition+'.yaml')
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding='utf-8')
    p = subprocess.run([exe, path, '--out', out], stdout=subprocess.PIPE, text=True)
    need(p.returncode in (0, 2), str(path))
    r = json.loads(p.stdout)
    need(11 <= r['cycles'] <= cfg['max_cycles'] and r['volume_max_drift_ml'] < 1e-7, 'Time window or mass error')
    y = np.genfromtxt(path.with_suffix('.csv'), names=True, delimiter=',')
    n = cfg['steps_per_cycle']
    t = y['phase_s']
    need(len(y) == n and np.allclose(t, np.arange(1,n+1)/n, rtol=0, atol=1e-10), 'Grid')
    need(all(np.isfinite(y[k]).all() for k in y.dtype.names), 'Non-finite trace')
    error = 0.
    for name in ('AV','MV','PValve','TV'):
        b = modules[name]
        angle = y['Theta_rad_'+name]
        need(np.min(angle) >= math.radians(b['min_deg'])-1e-10 and
             np.max(angle) <= math.radians(b['max_deg'])+1e-10, 'Valve stop '+name)
        dp = y['P_'+b['from']]-y['P_'+b['to']]
        ar = ((1-np.cos(angle))/(1-math.cos(math.radians(b['ref_deg']))))**2
        flow = b['CQ']*ar*np.sign(dp)*np.sqrt(abs(dp))
        error = max(error, float(np.max(abs(flow-y['Q_'+name]))))
    need(error < 1e-7, 'Orifice law')
    # Definition in Fig. 13: just before ejection, after late-diastolic mitral backflow.
    onset = np.flatnonzero((t < .25) & (np.degrees(y['Theta_rad_AV']) > modules['AV']['min_deg']+.01))[0]
    early = (t >= .37) & (t < .85)
    late = t >= .92
    middle = (t >= .50) & (t <= .90)
    z = dict(variant=variation, case=condition, cycles=r['cycles'], converged=int(r['converged']),
             worst=r['beat_error_channel'], PA_mean=float(np.mean(y['P_PA'])),
             PV_mean=float(np.mean(y['P_PV'])), PA_peak=float(np.max(y['P_PA'])),
             pulmonary_net=r['pulmonic_ml_per_beat'],
             periodic_error=r['beat_error'], drift_ml=r['volume_max_drift_ml'], orifice_error=error,
             AV_net=r['AV_ml_per_beat'], AV_reverse_ml=r['AV_reverse_ml_per_beat'],
             LV_peak=max(y['P_LV']), RV_peak=max(y['P_RV']), AV_peak=max(y['Q_AV']),
             MV_E=max(y['Q_MV'][early]), TV_E=max(y['Q_TV'][early]), MV_A=max(y['Q_MV'][late]),
             AV_onset=t[onset], AO_ED=y['P_AO'][onset-1], LV_ED=y['V_LV'][onset-1],
             AV_dias_reverse=-min(y['Q_AV'][middle]),
             MV_max_deg=np.degrees(max(y['Theta_rad_MV'])), AV_min_deg=np.degrees(min(y['Theta_rad_AV'])))
    z.update({s+'_rev': -min(y['Q_'+s]) for s in ('AV','MV','PValve','TV')})
    return z


def main(exe, out):
    out.mkdir(parents=True, exist_ok=True)
    with (out/'metrics.csv').open('w', newline='') as f, (out/'targets.csv').open('w', newline='') as g:
        summary = None
        targets = csv.writer(g)
        targets.writerow(['case','metric','paper','computed','abs_diff','limit','passed'])
        passed, total = 0, 0
        for variant in ['baseline', 'half', 'zero', 'sharma', 'table2', 'extended']:
            onset = None
            for case, ref in TARGETS.items():
                z = measure(exe, out, variant, case)
                if case=='healthy':
                    onset=z['AV_onset']
                z['AV_advance']=onset-z['AV_onset']
                if summary is None:
                    summary=csv.DictWriter(f, fieldnames=list(z))
                    summary.writeheader()
                summary.writerow(z)
                print('RESULT', json.dumps(z))
                if variant!='baseline':
                    continue
                for k,target in ref.items():
                    # Project acceptance limits. No rounding of the solver result.
                    tol = .01 if k=='AV_advance' else target*(.05 if k in ('LV_peak','RV_peak','AO_ED','LV_ED') else .10)
                    d = abs(z[k]-target)
                    row = [case,k,target,z[k],d,tol,int(d<=tol)]
                    print('TARGET', ','.join(map(str,row)))
                    targets.writerow(row)
                    passed += int(d<=tol)
                    total += 1
        print('Literature gates', passed, '/', total, 'fixed snapshots. Numerical checks passed.')
        # Workflow success reports the replay and numerical checks only.
        # Admission as an example also requires all targets AND periodicity.


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--exe',required=True,type=Path)
    p.add_argument('--out',type=Path,default=Path('results/ks2006b'))
    args=p.parse_args()
    main(args.exe.resolve(),args.out)
