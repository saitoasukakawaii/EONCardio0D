"""Compare the published window, first periodic beat and beat 80. No calibration."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
INPUTS = {'ks2006b': ('healthy.yaml', 'aortic_regurgitation.yaml'),
          'ks-followup': ('b_image_10000_kv7_healthy.yaml', 'b_image_10000_kv7_AR.yaml')}
CASES = ('healthy','AR')
STAGES = ('snapshot','first','last')
PAIRS = list(product(INPUTS, (10000, 20000)))


def rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def gates(samples):
    targets = [r for r in rows(HERE.parent/'ks2006b'/'targets.csv') if r['case']=='AR']
    data = {(r['source'],int(r['steps']),r['stage'],r['case']):r for r in samples}
    require(len(data)==len(samples)==24 and len(targets)==5, 'Coverage')
    tests = []
    for source, n in PAIRS:
        for stage in STAGES:
            h, ar = (data[source,n,stage,c] for c in CASES)
            for ref in targets:
                metric = ref['metric']
                x = (float(h['AV_onset'])-float(ar['AV_onset']) if metric=='AV_advance'
                     else float(ar[metric]))
                target, tol = float(ref['paper']), float(ref['limit'])
                tests.append(dict(source=source,steps=n,stage=stage,healthy_beat=h['beat'],
                                  AR_beat=ar['beat'],metric=metric,target=target,limit=tol,
                                  computed=x,passed=int(abs(x-target)<=tol)))
    return tests


def track(exe, out, task):
    import numpy as np
    from events import cross
    (source, n), case = task
    path = HERE.parent/source/INPUTS[source][CASES.index(case)]
    d = out/f'{source}_{n}_{case}'
    p = subprocess.run([exe,path,str(n),'80',d])
    require(p.returncode in (0,2), path)
    history = rows(d/'history.csv')
    require([int(r['beat']) for r in history]==list(range(2,81)), 'Incomplete run')
    first = next((r for r in history if int(r['pass_streak'])),None)
    require(first is not None, f'{d}: no crossing by beat 80, see history.csv')
    result = []
    for stage, row in zip(STAGES, (history[9],first,history[-1])):
        y = np.genfromtxt(d/(stage+'.csv'), delimiter=',', names=True,
                          usecols=(0,2,5,12,21,31,39))
        t,p,v,q = (y[k] for k in ('phase_s','P_AO','V_LV','Q_AV'))
        require(len(t)==n and np.allclose(t,np.arange(1,n+1)/n,rtol=0,atol=1e-10),'Grid')
        th = np.degrees(y['Theta_rad_AV'])
        floor = 5 if case=='healthy' else 25
        i = np.flatnonzero((t<.25) & (th>floor+.01))[0]
        j = (t>=.5) & (t<=.9)
        require(i>0 and max(abs(th[j]-floor))<1e-7 and max(q[j])<0,'Contact')
        mean = y['Mean_Q_AV']
        require(abs(mean.mean()-float(row['AV_net_ml']))<1e-7,'AV integral')
        result.append(dict(source=source,steps=n,case=case,stage=stage,
                           **{k:v for k,v in row.items() if not k.startswith('dV_')},
                           AV_onset=t[i],pressure_cross_s=cross(t,y['P_LV']-p,0),
                           AO_ED=p[i-1],LV_ED=v[i-1],AO_end=p[-1],LV_end=v[-1],
                           AV_peak=max(q),AV_dias_reverse=-min(q[j]),
                           mean_reverse=-mean[(t>.5)&j].mean(),
                           later_misses=sum(int(a['beat'])>int(first['beat']) and
                                            int(a['pass_streak'])==0 for a in history)))
    return result


def check(out):
    import math
    ref = {(r['source'],r['steps'],r['case']):r for r in rows(HERE/'traces.csv')
           if int(r['floor_deg'])!=0}
    samples = rows(out/'periods.csv')
    for r in samples:
        require(all(math.isfinite(float(v)) for k,v in r.items()
                    if k not in ('source','case','stage','worst')), r)
        require(all(0<=float(r[k])<1e-7 for k in ('drift_ml','node_balance_ml')),r)
        require(abs(float(r['AV_net_ml'])-float(r['PV_net_ml']))<=float(r['flow_spread_ml'])+1e-10,r)
        require((int(r['pass_streak'])>0)==(float(r['beat_error'])<.001),r)
        expected = {'snapshot':11, 'last':80}.get(r['stage'])
        if expected:
            require(int(r['beat'])==expected,r)
        else:
            require(int(r['pass_streak'])==1 and 11<=int(r['beat'])<=80,r)
        if r['stage']=='snapshot':
            t = ref[r['source'],r['steps'],r['case']]
            for k in ('AV_onset','pressure_cross_s','AO_ED','LV_ED','AV_peak','AV_dias_reverse',
                      'mean_reverse','AO_end','LV_end'):
                require(math.isclose(float(r[k]),float(t[k.replace('_end','_at_11s')]),
                                     abs_tol=1e-7,rel_tol=1e-6),k)
    expected = gates(samples)
    observed = rows(out/'period_tests.csv')
    require(len(observed)==len(expected),'Missing comparisons')
    for r,e in zip(observed,expected):
        require(all(str(v)==r[k] for k,v in e.items()),r)
    print('24 snapshots and 60 comparisons consistent with the original gates.')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--exe', type=Path, default=Path('build/ks-ar-track'))
    p.add_argument('--out', type=Path, default=Path('results/ks-ar-periods'))
    p.add_argument('--jobs', type=int, default=2)
    p.add_argument('--check', nargs='?', type=Path, const=HERE)
    args=p.parse_args()
    if args.check:
        check(args.check)
    else:
        from events import save
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            groups=pool.map(lambda task:track(args.exe.resolve(), args.out,task), product(PAIRS,CASES))
            samples=[row for group in groups for row in group]
        save(args.out/'periods.csv', samples)
        save(args.out/'period_tests.csv', gates(samples))
        check(args.out)
