"""Check numerical diagnostics and original acceptance definitions offline."""
import csv
from itertools import product
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def require(ok, where):
    if not ok:
        raise ValueError(where)


def close(x, y):
    return math.isclose(float(x), float(y), abs_tol=1e-9, rel_tol=1e-9)


def check(root):
    groups = list(product(['ks2006b', 'ks-followup'], [10000, 20000]))
    traces = {}
    for r in rows(root/'traces.csv'):
        key = r['source'], int(r['steps']), int(r['floor_deg'])
        require(key not in traces and r['case'] == ('AR' if key[2]==25 else 'healthy'), key)
        t = {k: float(v) for k, v in r.items() if k not in ('case', 'source') and v}
        require(all(math.isfinite(x) for x in t.values()), key)
        for field in ('balance_error_ml','drift_ml','leakage_error'):
            require(0 <= t[field] < 1e-7, (key, field))
        ratio = (math.sin(math.radians(key[2]/2))/math.sin(math.radians(75/2)))**4
        require(close(t['area_fraction'], ratio), key)
        require(close(t['AV_dias_reverse'], 350*ratio*math.sqrt(t['pressure_gap_at_peak'])), key)
        require(t['min_reverse'] <= t['mean_reverse'] <= t['AV_dias_reverse'], key)
        require(t['pressure_cross_s'] < t['AV_onset'] < t['lift5'] < t['low'] <
                t['middle'] < t['high'] < .25, key)
        traces[key] = t
    require(set(traces)=={(*g,angle) for g in groups for angle in [0,5,25]}, 'trace coverage')
    ref = {r['metric']:r for r in rows(HERE.parent/'ks2006b'/'targets.csv') if r['case']=='AR'}
    for table, field, expected in [('tests','metric',set(ref)), ('edges','event',{'lift5','low','middle','high'})]:
        seen = set()
        for r in rows(root/(table+'.csv')):
            g = r['source'], int(r['steps'])
            stop, label = int(r['healthy_AV_deg']), r[field]
            key = (*g, stop, label)
            require(key not in seen, key)
            seen.add(key)
            h, ar = traces[(*g,stop)], traces[(*g,25)]
            if field == 'metric':
                x = h['AV_onset']-ar['AV_onset'] if label=='AV_advance' else ar[label]
                paper, tol = float(ref[label]['paper']), float(ref[label]['limit'])
                require(close(r['target'],paper) and close(r['limit'],tol) and close(r['computed'],x), key)
                require(int(r['passed'])==int(abs(x-paper)<=tol), key)
            else:
                require(close(r['computed_ms'], 1000*(h[label]-ar[label])), key)
                require(close(r['pressure_lead_ms'], 1000*(h['pressure_cross_s']-ar['pressure_cross_s'])),key)
                for beat in ['1','2']:
                    delta = float(r['x_H'+beat])-float(r['x_AR'+beat])
                    require(close(r['figure_'+beat+'_ms'],1000*delta/979.5),key)
        require(seen=={(*g,a,k) for g in groups for a in [0,5] for k in expected},table+' coverage')
    print('KS AR: 12 traces, 40 metric comparisons, 32 figure comparisons consistent.')


if __name__ == '__main__':
    check(Path(sys.argv[1]) if len(sys.argv)>1 else HERE)
