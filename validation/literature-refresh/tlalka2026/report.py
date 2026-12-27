"""Build the standalone pressure-feedback inspection page."""
import argparse
import json
from pathlib import Path
import sys

import audit_tlalka
from spec import BEAT_KEYS,GAIN,HERE,LIMIT,LOSSES,NAMES,PRINTED,TARGET,require
sys.path.insert(0,str(HERE/"figures"))
import audit_plates


def build(path,output,archive,plates=HERE/"figures"/"evidence"):
    info = audit_tlalka.check(path,archive=archive)
    study = audit_plates.check(plates,archive=archive,series_root=path)
    info["plates"] = study
    # The compact version works with the repository's own evidence.
    # Adding a local source ZIP enables the optional 15-point overlay.
    info["reference"] = study["waves"].get("archive")
    info["pulses"] = [[[b[k] for k in BEAT_KEYS] for b in group] for group in info["pulses"]]
    info["beatKeys"] = BEAT_KEYS
    info.update(gains=GAIN,limit=LIMIT,printed=PRINTED,targets=TARGET,losses=LOSSES,names=NAMES)
    payload = json.dumps(info,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    template = (HERE/"report.html").read_text(encoding="utf8")
    script = (HERE/"report.js").read_text(encoding="utf8")
    script += "\n"+(HERE/"figures"/"plates.js").read_text(encoding="utf8")
    require(template.count("__EON_DATA__")==1 and template.count("__REPORT_SCRIPT__")==1 and
            "</script" not in script.lower(),"invalid report template")
    with output.open("x",encoding="utf8") as f:
        f.write(template.replace("__REPORT_SCRIPT__",script).replace("__EON_DATA__",payload))
    print(output,output.stat().st_size,"bytes")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--evidence",type=Path,default=HERE/"evidence")
    p.add_argument("--plates",type=Path,default=HERE/"figures"/"evidence")
    p.add_argument("--archive",type=Path)
    args = p.parse_args()
    build(args.evidence,args.output,args.archive,args.plates)
