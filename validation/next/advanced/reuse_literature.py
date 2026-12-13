"""Reuse archived diagnostic results only while pinned inputs and code match."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
receipt=HERE/"literature_receipt.json"
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    data=json.loads(receipt.read_text(encoding="utf-8"))
    changed=[]
    for relative,expected in data["git_blob_sha1"].items():
        path=ROOT/relative
        if not path.is_file(): changed.append(relative);continue
        raw=path.read_bytes()
        actual=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        if actual!=expected: changed.append(relative)
    if changed:
        print("Changed diagnostic dependencies; fresh run required:",changed)
        return 2
    # Confirm the previously reported failures and selections without rerunning.
    inv=data["results"]["inventory"];ks=data["results"]["ks"]
    assert inv["status"]=="CALIBRATED_ONLY" and len(inv["trials"])==10
    assert sum(row["within"] for row in inv["selected"]["comparison"])==7
    assert sum(row["within"] for row in inv["frozen_transfer"]["comparison"])==0
    assert len(ks["cases"])==2 and all(not c["periodic"] for c in ks["cases"])
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"reused_receipt.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print("Pinned diagnostic evidence reused, not a fresh computation:",data["artifact"]["url"])
    return 0
if __name__=="__main__": sys.exit(main())
