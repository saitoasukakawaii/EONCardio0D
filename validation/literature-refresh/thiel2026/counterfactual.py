"""Diagnostic variants defined after the primary run. See followup.md."""
import argparse
import dataclasses
from pathlib import Path

from thiel_model import Case, GRID, CENTRE, CHALLENGE
from run_study import write


@dataclasses.dataclass(frozen=True)
class Alternative(Case):
    origin_ml: int = 0
    factor: int = 1

    def model(self):
        model = super().model()
        if self.origin_ml:
            for module in model["modules"]:
                if module["name"] in ("RA","SVN"):
                    shift = self.origin_ml*(1 if module["name"]=="RA" else -1)
                    module["V0"] = module.get("V0",0)+shift
                    module["Vinit"] += shift
        if self.factor != 1:
            wave = model["boundaries"][0]
            wave["samples"] = [[self.onset+dt*self.factor, q/self.factor]
                               for dt,(_,q) in zip((0,.001,.009,.01),wave["samples"])]
        return model


NEGATIVE = [x for x in GRID if x[2] < 0] + [CENTRE] + CHALLENGE


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--exe",type=Path,required=True)
    arg.add_argument("--out",type=Path,required=True)
    arg.add_argument("--jobs",type=int,default=2)
    args = arg.parse_args()
    for label, kwargs in (("origin",dict(origin_ml=100)),("slow",dict(factor=1000))):
        write(args.out/(label+".csv"),[Alternative(*x,**kwargs) for x in NEGATIVE],
              args.exe,args.jobs,("origin_ml","factor"))
    phases = [Case(dv=-150,onset=(58+i/4)*60/70) for i in range(4)]
    write(args.out/"timing.csv",phases,args.exe,args.jobs,("onset",))


if __name__ == "__main__":
    main()
