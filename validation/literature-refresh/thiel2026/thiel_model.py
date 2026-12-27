"""Synthetic model translation and study coordinates. See protocol.md for assumptions."""
import dataclasses
import itertools
import json
import math
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
E = (.5, .9, 1.3, 1.7, 2.1, 2.5, 2.9)
R = (.175, .3, .425, .55, .675, .8, .925)
V = (-450, -300, -150, 0, 150, 300, 450)
CENTRE = (1.7, .55, 0)
BASE = (1.8, .5, 0)
CHALLENGE = [(1.7, .55, x) for x in (-500, -333, 500)]
# Table S-1 in Thiel et al. 109668, mmHg, mL, s. Fluid properties have
# their own original units and do not enter the isolated loop.
P = dict(ηB=.003, ρB=.00106,
         Rao=.003, Rsart=.05, Rmc=.5, Rsvn=.01, Rpas=.002, Rpart=.01, Rpmc=.05, Rpvn=.006,
         Cao=.08, Csart=.9, Csvn=20.5, Cpas=.18, Cpart=3.8, Cpvn=20.5,
         Lao=.000062, Lsart=.0017, Lpas=.000052, Lpart=.0017,
         CQtri=400, CQpa=350, CQmi=400, CQao=350, Emaxra=.225, Edra=.1575,
         Emaxrv=.45, RV_Pd_beta=2.5, RV_Pd_kappa=.028, RV_Pd_alpha=.047,
         Emaxla=.45, Edla=.2125, Emaxlv=1.8, LV_Pd_beta=2.5, LV_Pd_kappa=.033, LV_Pd_alpha=.064)
OFFSETS = dict(AO=50, SART=450, SVN=2000, PAS=50, PART=200, PVN=600)
INITIAL = dict(RA=25, RV=90, LA=28, LV=96)


def panels():
    for i, fixed in enumerate((2, 1, 0)):
        axes = [(x,) if j == fixed else states for j, (x, states) in
                enumerate(zip(CENTRE, (E, R, V)))]
        for triple in itertools.product(*axes):
            yield i, triple


GRID = sorted({triple for _, triple in panels()})
PROBES = [CENTRE] + [CENTRE[:i] + (x,) + CENTRE[i+1:]
                     for i, axis in enumerate((E, R, V)) for x in (axis[0], axis[-1])] + [BASE]


@dataclasses.dataclass(frozen=True)
class Case:
    e: float = CENTRE[0]
    r: float = CENTRE[1]
    dv: float = 0
    hr: float = 70
    stressed: float = 550
    step_us: int = 100
    onset: float = 50
    duration: float = 100
    ramp_ms: float = 1

    def model(self):
        t = 60/self.hr
        if not 0 < self.ramp_ms < 5:
            raise ValueError("Use a trapezoid with nonzero ramps and plateau")
        height = self.dv / (.01 - .001*self.ramp_ms)
        steps = round(self.duration*1e6/self.step_us)
        if not math.isclose(steps*self.step_us, self.duration*1e6, abs_tol=1e-8, rel_tol=0):
            raise ValueError("Step does not divide duration")
        a = self.onset
        ramp = self.ramp_ms*.001
        wave = dict(name="SVN", kind="injection", clock="absolute",
                    samples=[[a, 0], [a+ramp, height], [a+.01-ramp, height], [a+.01, 0]])
        modules = []
        for name, v in INITIAL.items():
            c = dict(type="Chamber", name=name, Vinit=v)
            if name.endswith("A"):
                ep = P["Ed"+name.lower()]
                c.update(activation="cosine", start=.92*t, rise=.045*t, fall=.045*t, Ep=ep,
                         Ea=P["Emax"+name.lower()]-ep)
            else:
                alpha = P[name+"_Pd_alpha"]
                c.update(activation="mixed_cosine", start=0, rise=.30*t, fall=.15*t,
                         Ees=self.e if name == "LV" else P["Emaxrv"], A=alpha, B=P[name+"_Pd_kappa"],
                         Pdiastolic=alpha+P[name+"_Pd_beta"])
            modules.append(c)
        for name, valve, start, end in (("TV","tri","RA","RV"), ("PV","pa","RV","PAS"),
                                        ("MV","mi","LA","LV"), ("AV","ao","LV","AO")):
            modules.append({"type": "Orifice", "name": name, "from": start, "to": end, "CQ": P["CQ"+valve]})
        cp = {n: p*P["C"+n.lower()] for n, p in
              dict(AO=80, SART=80, PAS=14, PART=14, PVN=5).items()}
        cp["SVN"] = self.stressed-sum(INITIAL.values())-sum(cp.values())
        for name, end in zip(OFFSETS, ("SART", "SVN", "RA", "PART", "PVN", "LA")):
            key = name.lower()
            extra = {"SART": self.r, "PART": P["Rpmc"]}.get(name, 0)
            # Keep 3900 mL total if testing an alternative stressed fraction.
            v0 = OFFSETS[name] + (550-self.stressed if name == "SVN" else 0)
            c = {"type": "RC", "name": name, "from": name, "to": end, "C": P["C"+key],
                 "V0": v0, "Vinit": v0+cp[name], "R": P["R"+key]+extra}
            if "L"+key in P:
                c.update(type="RCL", L=P["L"+key], Qinit=0)
            modules.append(c)
        return dict(title="Thiel 2026 conditional reconstruction - synthetic transient",
                    hr=self.hr, integrator="rk4", duration_s=self.duration, total_steps=steps,
                    sample_every=min(steps, max(1, round(10000/self.step_us))),
                    modules=modules, boundaries=[wave])

    def run(self, exe):
        data = json.dumps(self.model(), allow_nan=False)
        proc = subprocess.run([str(Path(exe).resolve())], input=data, text=True, capture_output=True)
        if proc.returncode:
            raise RuntimeError(f"{self} exited {proc.returncode}: {proc.stderr.strip()}")
        return json.loads(proc.stdout)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Print a transient input for eon-cardio0d.")
    for field in dataclasses.fields(Case):
        ap.add_argument("--"+field.name.replace("_", "-"), type=field.type, default=field.default)
    print(json.dumps(Case(**vars(ap.parse_args())).model(), indent=2, allow_nan=False))
