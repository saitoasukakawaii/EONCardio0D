"""KS 2006b one-factor checks. No optimisation, no changes to production EON."""
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ks2006b"))
import compare as ks

OUT = Path("results/ks-diagnosis")
NATIVE = Path("build/eon-cardio0d")
EQ14 = Path("build/ks-eq14")
# All values in mmHg s/mL. The three middle resistances are in series.
FIXED = .002 + .01 + .05 + .006
RSYS = .003 + .05 + .50 + .52 + .075
# (capillary R, pulmonary valve Kv, all vortex forces off, literal Eq 14, extend)
PROBES = {
    'printed': (.25, 3.5, False, False, False),
    'r070': (.07, 3.5, False, False, False),
    'decimal': (.025, 3.5, False, False, False),
    'kv7': (.25, 7., False, False, False),
    'r070_kv7': (.07, 7., False, False, False),
    'no_vortex': (.25, 3.5, True, False, False),
    'eq14': (.25, 3.5, False, True, False),
    'printed_long': (.25, 3.5, False, False, True),
    'r070_long': (.07, 3.5, False, False, True),
    'decimal_long': (.025, 3.5, False, False, True),
    'r070_kv7_long': (.07, 7., False, False, True),
    'ms45': (.25, 3.5, False, False, False),
    'ms45_zero': (.25, 3.5, False, False, False),
    'ms45_r070': (.07, 3.5, False, False, False),
    'ms45_r070_kv7': (.07, 7., False, False, False),
    'ms24': (.25, 3.5, False, False, False),
}


def build_eq14():
    # Leave both the production file and archive unchanged. Link the isolated
    # translation unit first so the archive does not extract the original one.
    src = Path('src/rk4.cpp').read_bytes()
    old = b'std::sin(2*geometry)'
    ks.need(src.count(old) == 1, 'unexpected vortex code')
    alt = src.replace(old, b'std::sin(geometry)')
    path = OUT / 'rk4_eq14.cpp'
    path.write_bytes(alt)
    print('RK4 source / alternative', hashlib.sha256(src).hexdigest(), hashlib.sha256(alt).hexdigest())
    subprocess.run(['c++', '-std=c++17', '-O3', '-Isrc', '-Iinclude', 'build/main.o', 'build/cli_output.o', path,
                    'build/libeoncardio0d.a', '-ljsoncpp', '-lyaml-cpp', '-o', EQ14], check=True)


def bounds():
    # At t=10.5 s in Fig. 11(c), atrial and ventricular activation are both zero.
    for margin in [0, 2]:
        dp = .15*(67-margin-4)-.10*(63+margin-5)
        for angle in [45., 50.]:
            ratio = ((1-math.cos(math.radians(angle)))/(1-math.cos(math.radians(75))))**2
            print('MSBOUND', dict(padding_ml=margin, angle=angle, area=ratio,
                                  dp_min=dp, q_min=400*ratio*math.sqrt(dp)))
    # Conservative rectangles read manually from dynamic healthy traces, Fig 9.
    ao_lower = 80 + (103-80)*.25 + (93-80)*.25
    pa_upper = 27 - (27-16)*.20 - (27-19)*.20 - (27-22)*.15 - (27-25)*.10
    for margin in [0, 1]:
        qsys = (ao_lower - 11 - 2*margin)/RSYS
        dp = pa_upper - 6 + 2*margin
        print('BOUND', dict(padding=margin, qsys_min=qsys, qpul_max=dp/(FIXED+.25),
                            rpcp_max=dp/qsys-FIXED))


def evaluate(name, case):
    rpcp, kv, no_vortex, eq14, extend = PROBES[name]
    cfg, m = ks.configure(case, 'extended' if extend else 'baseline')
    m['PAT']['R'] = .01 + .05 + rpcp
    m['PValve']['Kv'] = kv
    if no_vortex:
        for b in m.values():
            if b['type'] == 'Leaflet':
                b['Kv'] = 0.
    if name.startswith('ms45'):
        # Fig. 10: stenosis plateau reads 45 degrees despite 50 in section 3.3.1.
        m['MV']['max_deg'] = 45.
        if name == 'ms45_zero':
            m['MV']['min_deg'] = 0.
    if name == 'ms24':
        m['MV']['max_deg'] = math.degrees(math.acos(1-(1-math.cos(math.radians(75)))*math.sqrt(.24)))
    # Reuse the original extraction and numerical checks, overriding only the
    # input factory for this call. The existing replay and all its files stay intact.
    with patch.object(ks, 'configure', return_value=(cfg, m)):
        z = ks.measure(EQ14 if eq14 else NATIVE, OUT, name, case)
    y = np.genfromtxt(OUT / (name+'_'+case+'.csv'), names=True, delimiter=',')
    t = y['phase_s']
    dt = 1./cfg['steps_per_cycle']
    # Exact RK4 step quadrature for flow. Exclude the first interval because
    # its starting pressure and momentum are outside the saved waveform.
    residual = 0.
    for node, inlet in [('PA','PValve'), ('PAT','PA'), ('PV','PAT')]:
        change = m[node]['C'] * np.diff(y['P_'+node])
        net = dt*(y['Mean_Q_'+inlet][1:] - y['Mean_Q_'+node][1:])
        residual = max(residual, float(max(abs(change-net))))
    ks.need(residual < 1e-8, 'pulmonary capacitor balance')
    pressure = y['P_PA'] - y['P_LA']
    mean_dp = np.mean((pressure[:-1]+pressure[1:])*.5)
    resistive = sum(m[node]['R']*np.mean(y['Mean_Q_'+node][1:]) for node in ('PA','PAT','PV'))
    inertial = sum(m[node]['L']*(y['Q_'+node][-1]-y['Q_'+node][0])/(1-dt) for node in ('PA','PAT'))
    mismatch = abs(mean_dp-resistive-inertial)
    ks.need(mismatch < 1e-3, 'pulmonary momentum balance')
    early = (t >= .37) & (t < .85)
    i = np.flatnonzero(early)[np.argmax(y['Q_MV'][early])]
    dp = y['P_LA'][i]-y['P_LV'][i]
    ratio = ((1-math.cos(y['Theta_rad_MV'][i]))/(1-math.cos(math.radians(75))))**2
    z.update(rpcp=rpcp, Rpul=FIXED+rpcp, LA_mean=np.mean(y['P_LA']),
             dp_mean=mean_dp, dp_R=resistive, dp_L=inertial, momentum_error=mismatch,
             capacitor_error_ml=residual, MV_E_angle=np.degrees(y['Theta_rad_MV'][i]),
             MV_E_ratio=ratio, MV_E_dp=dp, MV_E_t=t[i], MV_E_required_dp=(161.6/(400*ratio))**2
             if case == 'MS' else '')
    return z


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    build_eq14()
    bounds()
    with (OUT / 'metrics.csv').open('w', newline='') as f:
        writer = None
        for name in PROBES:
            for case in (['MS'] if name.startswith('ms') else ks.TARGETS):
                z = evaluate(name, case)
                if case == 'healthy':
                    onset = z['AV_onset']
                z['AV_advance'] = onset-z['AV_onset'] if case == 'AR' else ''
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(z))
                    writer.writeheader()
                writer.writerow(z)
                print('RESULT', json.dumps(z, allow_nan=False))


if __name__ == '__main__':
    main()
