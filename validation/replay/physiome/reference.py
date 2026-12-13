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


if __name__ == '__main__':
    funcs = load()
    for key in ['computeRates', 'initConsts', 'computeAlgebraic']:
        n = funcs[key]
        print(key, sorted({t.id for t in ast.walk(n) if isinstance(t,ast.Name)}))
        print(key, sorted({type(t).__name__ for t in ast.walk(n)}))
        print(key, 'calls', sorted({ast.unparse(t.func) for t in ast.walk(n) if isinstance(t, ast.Call)}))
