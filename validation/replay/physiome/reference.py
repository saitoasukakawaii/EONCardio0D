"""Load Shi & Hose from the exact, hash-pinned Physiome model generator export."""
import ast
import hashlib
import urllib.request

EXPOSURE = 'c49d416ae3a5132882e6ea7479ba50f5'
REVISION = 'a679cdc2e97429fb5280af8132c119758626c1f2'
MODEL = f'https://models.physiomeproject.org/exposure/{EXPOSURE}/ModelMain.cellml'
URL = MODEL + '/@@cellml_codegen/Python/raw'
SHA = '0ae89df12130d0a8027f4b700c17478b886ca2219866a651b410bb2b1e74e718'


def load():
    with urllib.request.urlopen(URL, timeout=45) as r:
        source = r.read(1000000)
    if hashlib.sha256(source).hexdigest() != SHA:
        raise ValueError('PMR source revision changed. Audit before updating SHA.')
    print('Physiome', EXPOSURE, 'source SHA-256', SHA)
    tree = ast.parse(source)
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def load_model():
    """Only the three PMR arithmetic functions are used, not its driver or I/O.

    The original PMR source contains NumPy calls in the scalar RHS. Bind the
    same operations to scalar equivalents for LSODA. Keep NumPy for the
    published vectorized output routine.
    """
    import math
    import operator
    import numpy as np
    functions = load()

    def scalar_select(cases):
        for test, value in zip(cases[::2], cases[1::2]):
            if test:
                return value
        raise ArithmeticError("Undefined PMR piecewise expression")

    scalar = dict(cos=math.cos, floor=math.floor, fabs=math.fabs,
                  power=math.pow, less=operator.lt, greater=operator.gt,
                  less_equal=operator.le, greater_equal=operator.ge,
                  custom_piecewise=scalar_select)
    vector = {name: getattr(np, name) for name in scalar if name != 'custom_piecewise'}
    vector.update(array=np.array, len=len,
                  custom_piecewise=lambda cases: np.select(cases[::2], cases[1::2]))

    def build(name, functions_ns):
        node = functions[name]
        ns = dict(functions_ns, __builtins__={}, sizeConstants=88, sizeStates=14,
                  sizeAlgebraic=34, float=float)
        allowed = set(ns) | {'constants', 'rates', 'algebraic', 'states', 'voi'}
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and part.id not in allowed:
                raise ValueError('Unrecognized PMR symbol '+part.id)
            if isinstance(part, ast.Call) and (not isinstance(part.func, ast.Name)
                                              or part.func.id not in ns):
                raise ValueError('Unrecognized PMR operation')
            if isinstance(part, (ast.Attribute, ast.Import, ast.ImportFrom)):
                raise ValueError('Unexpected PMR expression')
        module = ast.Module(body=[node], type_ignores=[])
        exec(compile(module, 'PMR_ModelMain', 'exec'), ns)
        return ns[name]

    y0, constants = build('initConsts', {})()
    return y0, constants, build('computeRates', scalar), build('computeAlgebraic', vector)
