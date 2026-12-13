"""KS J Biomech 2006, section 3.3.2. Compare Fig. 12 and prose separately."""
import argparse
import csv
import json
from pathlib import Path
import runpy
import subprocess

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'ks2006b'
REF = runpy.run_path(str(BASE / 'compare.py'))['TARGETS']
# Original Fig. 12 raster, 1601 x 1466. Two pairs of rising edges.
# x in px at common y, plus a separate 5-degree lift from each floor.
# Axis x(10)=412.5 x(11)=1392. y(0)=1174.5 y(75)=314.
EDGES = [
    ('lift5', 1120, 830, 514.5, 491, 1490.5, 1471.5),
    ('low', 820, 820, 522, 491, 1498.5, 1471.5),
    ('middle', 600, 600, 526, 495, 1502, 1475),
    ('high', 370, 370, 533.5, 502.5, 1510, 1479),
]


def require(ok, text):
    if not ok:
        raise ValueError(text)


def cross(t, y, value):
    i = np.flatnonzero((y[:-1] <= value) & (y[1:] > value) & (t[1:] < .25))
    require(len(i) > 0, 'Missing early rising edge')
    j = i[0]
    return t[j] + (value-y[j])*(t[j+1]-t[j])/(y[j+1]-y[j])


def angle(y):
    return 75*(1174.5-y)/(1174.5-314)


def run(exe, out, source, n, case, zero):
    cfg = yaml.safe_load(source.read_text(encoding='utf-8'))
    cfg['steps_per_cycle'] = n
    m = {v['name']: v for v in cfg['modules']}
    av = m['AV']
    if case == 'AR':
        av['min_deg'] = 25
    elif zero:
        av['min_deg'] = 0
    base = source.parent.name
    name = f'{base}_{n}_{case}' + ('_AV0' if zero else '')
    cfg['title'] = name
    path = out/(name+'.yaml')
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding='utf-8')
    r = subprocess.run([exe, path, '--out', out], stdout=subprocess.PIPE, text=True)
    require(r.returncode in (0, 2), name)
    meta = json.loads(r.stdout)
    require(meta['cycles'] == 11 and meta['volume_max_drift_ml'] < 1e-7, 'Window or drift')
    a = np.genfromtxt(path.with_suffix('.csv'), delimiter=',', names=True)
    t, p, v, q = (a[k] for k in ('phase_s','P_AO','V_LV','Q_AV'))
    require(len(t) == n and np.allclose(t, np.arange(1,n+1)/n, rtol=0, atol=1e-10), 'Grid')
    require(all(np.isfinite(a[k]).all() for k in a.dtype.names), 'Non-finite output')
    th = np.degrees(a['Theta_rad_AV'])
    dp = a['P_LV'] - p
    floor = av['min_deg']
    i = np.flatnonzero((t < .25) & (th > floor+.01))[0]
    j = (t >= .5) & (t <= .9)
    require(i > 0 and max(abs(th[j]-floor)) < 1e-7 and max(dp[j]) < 0, 'Contact')
    # Reconstruct signed plateau flux using only the specified stop and pressure.
    area = ((1-np.cos(np.radians(floor)))/(1-np.cos(np.radians(av['ref_deg']))))**2
    gain = area*av['CQ']
    err = max(abs(q[j]+gain*np.sqrt(-dp[j])))
    require(err < 1e-7, 'Leakage law')
    # Independent balance over [0.5,0.9] with RK step means, not endpoint flows.
    k = (t > .5) & (t <= .9)
    dv = v[j][-1]-v[j][0]
    bal = abs(dv-np.sum(a['Mean_Q_MV'][k]-a['Mean_Q_AV'][k])/n)
    require(bal < 1e-7, 'Diastolic LV balance')
    row = dict(source=base, steps=n, case=case, floor_deg=floor,
               converged=int(meta['converged']), drift_ml=meta['volume_max_drift_ml'],
               AV_onset=t[i], pressure_cross_s=cross(t,dp,0),
               AO_ED=p[i-1], LV_ED=v[i-1], AV_peak=max(q), AV_dias_reverse=-min(q[j]),
               AO_at_11s=p[-1], LV_at_11s=v[-1], LV_peak=max(a['P_LV']),
               mean_reverse=-np.mean(a['Mean_Q_AV'][k]), min_reverse=-max(q[j]),
               area_fraction=area, pressure_gap_at_peak=max(-dp[j]),
               gap_for_paper_flow=(REF['AR']['AV_dias_reverse']/gain)**2 if case=='AR' else '',
               leakage_error=err, balance_error_ml=bal)
    for label, yh, ya, *_ in EDGES:
        target = floor+5 if label == 'lift5' else angle(ya if case=='AR' else yh)
        row[label] = cross(t,th,target)
    return row


def save(path, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def main(exe, out):
    out.mkdir(parents=True, exist_ok=True)
    traces, tests, edges = [], [], []
    for source in [BASE/'healthy.yaml', HERE.parent/'ks-followup'/'b_image_10000_kv7_healthy.yaml']:
        for n in (10000, 20000):
            ar = run(exe, out, source, n, 'AR', False)
            traces.append(ar)
            for zero in (False, True):
                h = run(exe, out, source, n, 'healthy', zero)
                traces.append(h)
                key = dict(source=ar['source'], steps=n, healthy_AV_deg=h['floor_deg'])
                for metric, target in REF['AR'].items():
                    tol = .01 if metric=='AV_advance' else target*(.05 if metric in ('AO_ED','LV_ED') else .10)
                    x = h['AV_onset']-ar['AV_onset'] if metric=='AV_advance' else ar[metric]
                    tests.append(dict(**key, metric=metric, target=target, limit=tol,
                                      computed=x, passed=int(abs(x-target)<=tol)))
                for label, yh, ya, h1, a1, h2, a2 in EDGES:
                    dt = 1000*(h[label]-ar[label])
                    scale = 1000/(1392-412.5)
                    edges.append(dict(**key, event=label, y_normal=yh, y_AR=ya,
                                      x_H1=h1, x_AR1=a1, x_H2=h2, x_AR2=a2,
                                      figure_1_ms=(h1-a1)*scale, figure_2_ms=(h2-a2)*scale,
                                      computed_ms=dt, pressure_lead_ms=1000*(h['pressure_cross_s']-ar['pressure_cross_s'])))
    save(out/'traces.csv', traces)
    save(out/'tests.csv', tests)
    save(out/'edges.csv', edges)
    print('12 waveforms checked. Literature results, including misses, in', out)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--exe', type=Path, default=Path('build/eon-cardio0d'))
    p.add_argument('--out', type=Path, default=Path('results/ks-regurgitation'))
    args = p.parse_args()
    main(args.exe.resolve(), args.out)
