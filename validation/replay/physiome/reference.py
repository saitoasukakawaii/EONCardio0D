"""Identify the published CellML exposure and the workspace revision it points to."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import re
import urllib.request

EXPOSURE = 'c49d416ae3a5132882e6ea7479ba50f5'
SOURCE = '9886c6abed5ad7a503aed5bb8ee3f3f39733e9f1'


def inspect(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = r.read(2000000)
        html = data.decode('utf-8')
        lines = [x.strip()[:350] for x in html.splitlines()
                 if any(t in x for t in ('<title>', 'rawfile/', '/workspace/shi_hose_2009/',
                                        'xmlns=', 'xlink:href=', 'cellml_codegen/',
                                        'Revision', 'exposure/' + EXPOSURE + '/ModelMain.cellml/@@'))]
        print(url, len(data), hashlib.sha256(data).hexdigest(), '\n', '\n'.join(lines[:26]), flush=True)
        return True
    except Exception as e:
        print(url, repr(e), flush=True)
        return False


if __name__ == '__main__':
    urls = ['https://models.'+site+path for site in ('physiomeproject.org', 'cellml.org')
            for path in (f'/exposure/{EXPOSURE}/ModelMain.cellml/view',
                         f'/exposure/{EXPOSURE}/ModelMain.cellml/@@cellml_codegen/Python',
                         f'/workspace/shi_hose_2009/rawfile/{SOURCE}/ModelMain.cellml')]
    with ThreadPoolExecutor(6) as pool:
        if not any(list(pool.map(inspect, urls))):
            raise RuntimeError('PMR unavailable')
