"""Review Smith 2004 model versions in Physiome's registry."""
import ast
import hashlib
import urllib.request
import re


for exposure in ['9d046663ba5cac5c8a61ac146183614b', '120bb01d69ce3d31f0c2050d0daf2acf', 'f629920d520a0ea9f51dbde8754470da']:
    model = 'https://models.physiomeproject.org/exposure/'+exposure+'/smith_chase_nokes_shaw_wake_2004.cellml/'
    try:
        view = urllib.request.urlopen(model+'view', timeout=15).read().decode()
        data = urllib.request.urlopen(model+'@@cellml_codegen/Python/raw', timeout=15).read()
        print('MODEL', exposure, hashlib.sha256(data).hexdigest(), len(data), flush=True)
        print('REVISION', re.findall(r'file/([a-f0-9]{40})/', view)[:1])
        print('STATUS', re.findall(r'.{0,60}(?:validated|working|valid|correct|runs in|unavailable|problems).{0,110}', view)[:5])
        for n in ast.parse(data).body:
            if not isinstance(n, ast.FunctionDef):
                continue
            print('FUNCTION', n.name, [a.arg for a in n.args.args])
            for a in ast.walk(n):
                if not isinstance(a, ast.Assign) or not isinstance(a.targets[0], ast.Subscript):
                    continue
                lhs = ast.unparse(a.targets[0])
                if n.name == 'createLegends' and exposure.startswith('9'):
                    print('NAME', lhs, ast.unparse(a.value).split(' in component ')[0])
                elif n.name == 'initConsts':
                    print('VALUE', lhs, ast.unparse(a.value))
                elif n.name == 'computeRates' or 'residual' in n.name:
                    expr = a.value
                    calls = [ast.unparse(x.func) for x in ast.walk(expr) if isinstance(x, ast.Call)]
                    ops = [type(x.op).__name__ for x in ast.walk(expr) if isinstance(x, ast.BinOp)]
                    indices = [ast.unparse(x) for x in ast.walk(expr) if isinstance(x, ast.Subscript)]
                    print('DEPENDS', lhs, *calls, *ops, *indices)
    except Exception as e:
        print('Unavailable', repr(e))
