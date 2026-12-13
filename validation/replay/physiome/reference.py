"""Inspect the published Shi & Hose CellML exposure without executing network code."""
import ast
import hashlib
import urllib.request

EXPOSURE = 'c49d416ae3a5132882e6ea7479ba50f5'
REVISION = 'a679cdc2e97429fb5280af8132c119758626c1f2'
MODEL = f'https://models.physiomeproject.org/exposure/{EXPOSURE}/ModelMain.cellml'
URL = MODEL + '/@@cellml_codegen/Python/raw'


def digest(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        data = r.read(1000000)
    print('PMR', url, len(data), hashlib.sha256(data).hexdigest(), flush=True)
    return data


def inventory(source):
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            print('PMR function', node.name, [x.arg for x in node.args.args])
            if node.name not in ('createLegends', 'initConsts', 'computeRates', 'residualSN_0'):
                continue
            for assignment in ast.walk(node):
                if not isinstance(assignment, ast.Assign):
                    continue
                target = assignment.targets[0]
                if not isinstance(target, ast.Subscript):
                    continue
                lhs = ast.unparse(target).replace('legend_', '')
                if node.name == 'createLegends':
                    print('PMR symbol', lhs, ast.unparse(assignment.value).split(' in component ')[0])
                elif node.name == 'initConsts':
                    print('PMR initial', lhs, ast.unparse(assignment.value))
                else:
                    graph = [ast.unparse(x) for x in ast.walk(assignment.value) if isinstance(x, ast.Subscript)]
                    ops = [type(x.op).__name__ for x in ast.walk(assignment.value) if isinstance(x, ast.BinOp)]
                    print('PMR depends', lhs, ' '.join(ops), ' '.join(graph))


if __name__ == '__main__':
    assert REVISION.encode() in digest(MODEL + '/view')
    inventory(digest(URL))
