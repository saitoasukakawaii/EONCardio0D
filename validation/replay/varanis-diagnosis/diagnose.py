"""Varanis 2026. Independent Fig. 11 challenges and two reflux conventions."""
import csv
import json
from pathlib import Path
import subprocess

import numpy as np
import yaml

NATIVE = Path(__file__).resolve().parents[1] / 'arteries' / 'native'
OUT = Path('results/varanis-diagnosis')
FIELDS = ['SBP', 'DBP', 'MAP', 'PP', 'SV', 'CO']
# Only explicit approximate values in section 3.4. No invented values for "close".
CHANGES = {'afterload': {'SBP': 13, 'MAP': 13}, 'rate': {'SBP': 9, 'MAP': 10, 'SV': -10},
           'contractility': {'SV': 5}}
TABLE3 = {'nominal': [113.79,68.63,86.24,45.16,61.92,4.64],
          'reflux': [111.73,57.91,78.85,53.82,75.40,5.66]}
CASES = ['nominal','afterload','rate','contractility','pool_pressure','pool_volume',
         'reflux_reduced','reflux_nominal']


def require(ok, label):
    if not ok:
        raise ValueError(label)


def deck(source, case):
    prefix = 'source_' if source == '1988' else ''
    base = 'reflux' if case.startswith('reflux') else 'nominal'
    cfg = yaml.safe_load((NATIVE / (prefix+base+'.yaml')).read_text(encoding='utf-8'))
    m = {b['name']: b for b in cfg['modules']}
    branches = ['AV','Qsa','Qsv','TV','PValve','Qpa','Qpv','MV']
    require(list(m) == ['AO','SYS','RA','RV','PA','PUL','LA','LV'] + branches
            + (['reflux'] if base=='reflux' else []), 'native order changed')
    require(m['Qpa']['R'] == (.03376 if source=='1988' else .003761), 'R6')
    if case == 'afterload':
        m['Qsv']['R'] *= 1.4
    elif case == 'rate':
        cfg['hr'] = 100
        cfg['min_cycles'] = cfg['max_cycles'] = 50
        for chamber in ('LV','RV'):
            m[chamber]['rise'] = m[chamber]['fall'] = (.16+.30*60/cfg['hr'])/2
    elif case == 'contractility':
        m['LV']['Ea'] = 1.8
    elif case.startswith('pool_'):
        m['RA']['C'] *= 2.5
        if case == 'pool_pressure':
            m['RA']['Vinit'] *= 2.5  # preserve x5(0) per Table 2
    elif base == 'reflux':
        require(abs(m['AV']['R']-(.08+.4*.003751))<1e-12, 'forward R')
        require(abs(m['reflux']['R']-m['AV']['R']/.05)<1e-12, 'existing convention')
        if case == 'reflux_nominal':
            m['reflux']['R'] = (.08+.003751)/.05
    cfg['title'] = 'Varanis diagnostics '+source+' '+case
    path = OUT / (source+'_'+case+'.yaml')
    path.write_text(yaml.safe_dump(cfg,sort_keys=False), encoding='utf-8')
    return path, cfg['hr'], sum(m[k]['Vinit'] for k in list(m)[:8])


def measure(path, hr, stride):
    file = path.with_name(path.stem+'_'+str(stride)+'.csv')
    errors = subprocess.check_output(['build/varanis-verify',path,file,str(stride)],text=True)
    y = np.loadtxt(file,delimiter=',',skiprows=1)
    require(y.shape==(30000,9) and np.isfinite(y).all(), 'trace')
    t,p,lv,rv,ao,fwd,rev,mv,sa = y.T
    T = 60/hr
    edges = np.arange(int(30*hr//60)-10,int(30*hr//60)+1)*T
    values = []
    for a,b in zip(edges[:-1],edges[1:]):
        ok = (t>=a) & (t<b)
        sbp,dbp,sv = max(p[ok]), min(p[ok]), np.ptp(lv[ok])
        peak = np.argmax(p[ok])
        # Fig 10: first pressure minimum after systolic maximum within 0.18 s.
        wave = p[ok]
        mins = np.flatnonzero((wave[1:-1]<wave[:-2]) & (wave[1:-1]<=wave[2:]))+1
        notch = mins[(mins>peak)&(mins-peak<180)]
        index = notch[0] if len(notch) else None
        values.append([sbp,dbp,np.mean(wave),sbp-dbp,sv,sv*hr/1000,
                       min(lv[ok]),max(lv[ok]),min(rv[ok]),max(rv[ok]),
                       float(wave[index]) if index is not None else np.nan,
                       (t[ok][index]-t[ok][peak]) if index is not None else np.nan])
    z = dict(zip(FIELDS+['LVmin','LVmax','RVmin','RVmax','notch','notch_dt'],
                 np.mean(values,axis=0)))
    # Interpolate cumulative RK4 integrals at exact activation boundaries.
    def per_beat(x):
        start,end = np.interp(edges[[0,-1]], t, x)
        return (end-start)/10
    vf,vr,vm,vs = map(per_beat,(fwd,rev,mv,sa))
    require(abs(vf-vr-vs-per_beat(ao))<1e-7 and
            abs(vm-vf+vr-per_beat(lv))<1e-7, 'observed window balance')
    z.update(forward=vf, reverse=vr, net=vf-vr, systemic=vs,
             net_CO=(vf-vr)*hr/1000, reverse_percent=100*vr/vf,
             dLV=per_beat(lv), dAO=per_beat(ao))
    z.update(zip(['mass_err','LV_err','AO_err'],map(float,errors.split())))
    return z


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'metrics.csv').open('w',newline='') as f:
        writer = None
        for source in ('2026','1988'):
            for case in CASES:
                path,hr,v0 = deck(source,case)
                z = measure(path,hr,4)
                fine = measure(path,hr,8)
                diff = max(abs(z[k]-fine[k]) for k in FIELDS+['forward','reverse','net','systemic'])
                require(diff<.01, 'step refinement')
                if case=='nominal':
                    ref = z.copy()
                z.update(R6_source=source,case=case,volume0=v0,max_step_diff=diff)
                delta = {k:z[k]-ref[k] for k in FIELDS}
                z.update({'delta_'+k:v for k,v in delta.items()})
                targets = CHANGES.get(case,{})
                z['max_delta_error'] = max((abs(delta[k]-v) for k,v in targets.items()),default='')
                if case=='nominal' or case.startswith('reflux'):
                    paper = TABLE3['nominal' if case=='nominal' else 'reflux']
                    z['max_table3_error'] = max(abs(z[k]-v) for k,v in zip(FIELDS,paper))
                else:
                    z['max_table3_error'] = ''
                for key in ('notch','notch_dt'):
                    if not np.isfinite(z[key]):
                        z[key] = ''
                if writer is None:
                    writer = csv.DictWriter(f,fieldnames=list(z))
                    writer.writeheader()
                writer.writerow(z)
                print('RESULT',json.dumps(z,allow_nan=False))


if __name__ == '__main__':
    main()
