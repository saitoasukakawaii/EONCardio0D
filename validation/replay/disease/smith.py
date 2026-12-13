"""Audit generated Smith 2004 CellML equation topology and units."""
import ast
import hashlib
import urllib.request

EXPOSURE = '9d046663ba5cac5c8a61ac146183614b'
URL = f'https://models.physiomeproject.org/exposure/{EXPOSURE}/smith_chase_nokes_shaw_wake_2004.cellml/@@cellml_codegen/Python/raw'
SHA = '97f98fa86f4d52fc27c1a6ce1a82e4678e83caf8b44ef8c95bea02cf349cf98b'


def source():
    data = urllib.request.urlopen(URL, timeout=25).read(100000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError('Inspect new PMR version before continuing')
    return {n.name: n for n in ast.parse(data).body if isinstance(n, ast.FunctionDef)}


import math
import operator
from pathlib import Path
import numpy as np
from scipy.optimize import brentq
from scipy.integrate import solve_ivp


def published_model():
    functions = source()

    def select(cases):
        for test, value in zip(cases[::2], cases[1::2]):
            if test:
                return value
        raise RuntimeError('Undefined expression')

    # The generated call includes 'rates' although PMR's root wrapper omits
    # that argument. Bind by the actual call names in this pinned export.
    calls=[x for x in ast.walk(functions['computeRates']) if isinstance(x,ast.Call)
           and isinstance(x.func,ast.Name) and x.func.id=='rootfind_0']
    names=[x.id for x in calls[0].args]
    print('PMR root arguments',names)

    def solve(*args):
        fields=dict(zip(names,args))
        t,c,s,a=(fields[key] for key in ('voi','constants','states','algebraic'))
        # Bracket the single septal root using PMR's own residual function.
        def fn(x):
            return env['residualSN_0'](x,a,t,c,fields.get('rates'),s)
        a[5]=brentq(fn,-50,50,xtol=1e-11)

    env = dict(__builtins__={}, exp=math.exp, power=math.pow, float=float,
               sizeConstants=43, sizeStates=10, sizeAlgebraic=22,
               less=operator.lt, less_equal=operator.le, custom_piecewise=select,
               rootfind_0=solve)
    for key in ('initConsts','residualSN_0','computeRates'):
        n = functions[key]
        for x in ast.walk(n):
            if isinstance(x,(ast.Import,ast.ImportFrom,ast.Attribute)):
                raise ValueError('Unexpected source')
            if isinstance(x,ast.Call) and (not isinstance(x.func,ast.Name)
                                            or x.func.id not in env):
                raise ValueError('Unexpected operation')
        if key=='computeRates':
            # Preserve the algebraic variables used by the derivative, including
            # V_spt. The separate vector postprocessor omits this root solve.
            if not isinstance(n.body[-1],ast.Return):
                raise ValueError('Changed return signature')
            n.body[-1]=ast.parse('return rates, algebraic').body[0]
        exec(compile(ast.Module(body=[n],type_ignores=[]),'PMR-Smith','exec'),env)
    y0, constants=env['initConsts']()
    return y0, lambda t,y: env['computeRates'](t,y,constants)


def main():
    output=Path('results/smith')
    y0, rhs = published_model()
    print('PMR',SHA,'initial state',y0,'initial derivative',rhs(0,y0))
    data=np.genfromtxt(output/'eon.csv',names=True,delimiter=',')
    t=data['t']
    if not np.allclose(t, np.arange(1,12001)*0.00025, rtol=0,atol=1e-12):
        raise AssertionError('Sampling changed')
    sol=solve_ivp(lambda t,y:rhs(t,y)[0],(0,3),y0,rtol=2e-8,atol=1e-8,
                  method='RK45',max_step=.0005,t_eval=t)
    if not sol.success or sol.t.size!=12000:
        raise RuntimeError(sol.message)
    names=['V_LV','V_RV','Q_MV','Q_AV','Q_TV','Q_PV','V_PA','V_PU','V_AO','V_VC']
    ref=dict(zip(names,sol.y))
    algebraic=np.array([rhs(x,y)[1] for x,y in zip(t,sol.y.T)]).T
    for i,key in {5:'V_spt',10:'P_LV',15:'P_RV',16:'P_PA',17:'P_AO',18:'P_PU',
                  19:'P_VC',20:'Q_pul',21:'Q_sys'}.items():
        ref[key]=algebraic[i]
    np.savez_compressed(output/'pmr.npz',t=t,**ref)
    checks=['variable,eon_mean,pmr_mean,mae,max_error,limit_mean,limit_max,passed']
    failures=[]
    for key, r in ref.items():
        values=data[key]
        diff=np.abs(r-values)
        a,b={'V':(.1,.3),'P':(.15,.5),'Q':(1,8)}[key[0]]
        ok=np.isfinite(diff).all() and np.mean(diff)<a and np.max(diff)<b
        row=','.join(map(str,[key,np.mean(values),np.mean(r),np.mean(diff),np.max(diff),a,b,int(ok)]))
        print('CHECK',row)
        checks.append(row)
        if not ok:
            failures.append(key)
    (output/'metrics.csv').write_text('\n'.join(checks)+'\n')
    for key in ['Q_MV','Q_AV','Q_TV','Q_PV']:
        def volume(x):
            return np.sum(x[-3000:])*.00025
        p,q=volume(data[key]),volume(ref[key])
        print('VALVE',key,p,q)
        if abs(p-q)>.1:
            failures.append(key+'_net')
    if failures:
        raise ValueError('Outside predeclared bounds '+str(failures))
    print('PASS Smith PMR 19 waveforms and fourth-beat valve integrals')


if __name__=='__main__':
    main()
