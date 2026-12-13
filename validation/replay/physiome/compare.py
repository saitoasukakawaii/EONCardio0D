"""Replay the published PMR ODEs independently, then compare every common variable."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.integrate import solve_ivp

from reference import load_model, SHA

# PMR indices come from the original variable legends and the circuit connections.
STATES = ('P_AO', 'P_PA', 'V_LV', 'V_LA', 'V_RV', 'V_RA', 'P_SA', 'Q_AO',
          'Q_SA', 'P_SV', 'P_PAT', 'Q_PA', 'Q_PAT', 'P_PV')
ALG = {6: 'P_LV', 7: 'P_RV', 10: 'Q_AV', 11: 'Q_PValve', 18: 'P_LA',
       19: 'P_RA', 22: 'Q_MV', 23: 'Q_TV', 30: 'Q_PV', 31: 'Q_SV'}
# Absolute MAE and maximum pointwise error limits in mmHg, mL, mL/s.
# Sharp orifice transitions require a separate maximum-flow tolerance.
LIMITS = {'P': (.02, .15), 'V': (.02, .10), 'Q': (.2, 10.)}


def reference(t):
    initial, constants, rates, algebraic = load_model()
    if len(initial) != 14 or len(constants) != 88 or constants[10] != 1:
        raise ValueError('Unexpected PMR dimensions / heart period')
    print('PMR starting states', initial, flush=True)
    sol = solve_ivp(lambda x, y: rates(x, y, constants), (0, t[-1]), initial,
                    method='LSODA', rtol=1e-8, atol=1e-8, max_step=.002, t_eval=t)
    if not sol.success or sol.t.size != len(t) or not np.array_equal(sol.t, t):
        raise RuntimeError(sol.message)
    print('LSODA evaluations', sol.nfev, flush=True)
    ar = algebraic(constants, sol.y, t)
    result = dict(zip(STATES, sol.y))
    result.update({k: ar[i] for i, k in ALG.items()})
    return result


def run(exe, cfg, out):
    out.mkdir(exist_ok=True, parents=True)
    p = subprocess.run([exe, cfg, '--out', out], stdout=subprocess.PIPE, text=True)
    print('EON', p.stdout, flush=True)
    p.check_returncode()
    report = json.loads(p.stdout)
    (out/'summary.json').write_text(p.stdout)
    if not report['converged'] or not report['beat_error'] < 1e-4 or not report['volume_max_drift_ml'] < 1e-7:
        raise ValueError('Convergence or mass balance failure')
    eon = np.genfromtxt(out/(cfg.stem+'.csv'), delimiter=',', names=True)
    n = len(eon)
    phase = eon['phase_s']
    if n != 40000 or not np.allclose(phase, np.arange(1, n+1)/n, rtol=0, atol=1e-12):
        raise ValueError('Sampling changed')
    cycles = report['cycles']
    t = cycles - 1 + phase
    ref = reference(t)
    violations = []
    with (out/'metrics.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['variable', 'eon_mean', 'pmr_mean', 'mae', 'max_error',
                         'mae_limit', 'max_limit', 'pass'])
        for name, z in ref.items():
            d = np.abs(eon[name]-z)
            a, b = LIMITS[name[0]]
            ok = np.isfinite(d).all() and np.mean(d) <= a and np.max(d) <= b
            row = [name, np.mean(eon[name]), np.mean(z), np.mean(d), np.max(d), a, b, int(ok)]
            writer.writerow(row)
            print('CHECK', *row)
            if not ok:
                violations.append(name)
    np.savez_compressed(out/'reference.npz', time_s=t, **ref)
    # Compare net valve volumes independently of the instantaneous-flow test.
    metrics = {'cycles': cycles, 'reference_sha256': SHA}
    for key in ['AV', 'PValve', 'TV', 'MV']:
        # PMR right endpoints are offset by half a step from a midpoint quadrature.
        s = float(np.mean(eon['Mean_Q_'+key]))
        val = float(np.mean(ref['Q_'+key]))
        metrics[key] = {'EON_mL': s, 'PMR_mL': val}
        if not abs(s-val) <= .05:
            violations.append(key+' net volume')
    print('NET', json.dumps(metrics))
    (out/'valves.json').write_text(json.dumps(metrics, indent=2)+'\n')
    if violations:
        raise ValueError('Outside preregistered error limits: '+', '.join(violations))
    print('PASS all', len(ref), 'waveforms and 4 valve integrals')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--cfg', type=Path, default=Path(__file__).with_name('shi_hose_2009.yaml'))
    parser.add_argument('--out', type=Path, default=Path('results/physiome'))
    args = parser.parse_args()
    run(args.exe.resolve(), args.cfg, args.out)
