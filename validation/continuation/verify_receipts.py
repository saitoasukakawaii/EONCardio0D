"""Re-use the exact archived runs only for an identical dependency closure."""
import json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
lock=json.loads((HERE/"receipts/dependencies.json").read_text())
ok=True
for x in lock:
    try: actual=subprocess.check_output(["git","hash-object",x["path"]],cwd=ROOT,text=True).strip()
    except subprocess.CalledProcessError:actual=None
    if actual!=x["blob"]:print("Changed:",x["path"]);ok=False
for f in ("varanis_inventory.json","sharma_frozen.json"):
    x=json.loads((HERE/"receipts"/f).read_text())
    if not x["report"]["engineering_pass"]:raise ValueError("unverified receipt")
if ok:
    out=ROOT/"results/continuation";out.mkdir(parents=True,exist_ok=True)
    for f in ("varanis_inventory.json","sharma_frozen.json"):
        (out/f).write_bytes((HERE/"receipts"/f).read_bytes())
    print("Reused archived independent numerical results, no recalculation.")
if os.environ.get("GITHUB_OUTPUT"):
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("reuse="+str(ok).lower()+"\n")
