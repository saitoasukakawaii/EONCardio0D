"""Build the offline Zenker parameter and figure comparison from audited evidence."""
import argparse
import json
from pathlib import Path

from audit_inference import check
from design import HERE, crosscheck, require


def build(root):
    base,local,dense,extra,saturation = check(root)
    return dict(target=crosscheck(),
                direct=crosscheck(root/"computed.csv",base["computed_sha256"]),
                local=crosscheck(root/"smoothed.csv",local["computed_sha256"]),
                axes=base["display_ranges"],criteria=base["limits"],
                unsmoothed=base["panels"],smoothed=local["scenarios"],fine=dense["quadrature"],
                main=base["quadrature"],tails=extra["quadrature"],saturation=saturation)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--evidence",type=Path,default=HERE/"evidence")
    args = parser.parse_args()
    data = json.dumps(build(args.evidence),separators=(",",":"),allow_nan=False).replace("<",r"\u003c")
    template = (HERE/"report.html").read_text(encoding="utf8")
    require(template.count("__INFERENCE_DATA__")==1,"Template placeholder")
    with args.output.open("x",encoding="utf8") as f:
        f.write(template.replace("__INFERENCE_DATA__",data))
    print(args.output,args.output.stat().st_size)
