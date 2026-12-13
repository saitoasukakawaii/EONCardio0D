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


if __name__ == '__main__':
    functions = source()
    for name in ('computeRates', 'residualSN_0','computeAlgebraic'):
        fun = functions[name]
        print('CALLS', name, [ast.unparse(a.func) for a in ast.walk(fun) if isinstance(a,ast.Call)])
        if name == 'residualSN_0':
            for expr in fun.body:
                print('OPS', type(expr).__name__, [type(a.op).__name__ if isinstance(a,ast.BinOp) else ast.unparse(a) if isinstance(a,ast.Subscript) else type(a).__name__ for a in ast.walk(expr) if isinstance(a,(ast.BinOp,ast.Subscript,ast.UnaryOp))])
        if name == 'computeRates':
            for expr in fun.body:
                if isinstance(expr,ast.Assign) and ast.unparse(expr.targets[0]) in ('rates[3]','algebraic[0]'):
                    print('TESTS',ast.unparse(expr.targets[0]), [ast.unparse(a) for a in ast.walk(expr) if isinstance(a,ast.Constant)])
    for a in ast.walk(functions['createLegends']):
        if isinstance(a,ast.Assign) and ast.unparse(a.targets[0]) in ('legend_states[0]','legend_algebraic[10]','legend_constants[0]','legend_constants[19]','legend_constants[10]','legend_states[2]'):
            print('UNITS',ast.unparse(a.value))
