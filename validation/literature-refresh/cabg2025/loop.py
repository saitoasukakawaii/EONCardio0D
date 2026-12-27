"""Conditional Fig. 5 topology, not the Drost OpenModelica source."""
from dataclasses import dataclass
import math

from common import BASE, T, check

LAYERS = ("Epi", "Middle", "Endo")
TARGET = .0254
SHARE = (1., 1.12, 1.24)
TISSUE = (1., 1.07, 1.14)


@dataclass(frozen=True)
class Assumptions:
    # Numerical choices separated from Table 4.
    diameter_m: float = .0045
    length_m: float = .0121
    wave_speed_m_s: float = 7.49
    vascular_fraction: float = .10
    reference: str = "initial"
    fixed: bool = False
    source_drop: bool = True

    @property
    def zpa(self):
        return 1060*self.wave_speed_m_s/(math.pi*self.diameter_m**2/4)/133.322e6

    @property
    def zpv(self):
        return .5*self.zpa

    def bed(self):
        q = TARGET*60/.8
        pa, pv = 71.132-self.zpa*q, 3.3268+self.zpv*q
        check(pa > pv > 0, "invalid starting pressures")
        return pa, pv


def basal(period=T):
    import yaml
    cfg = yaml.safe_load(BASE.read_text(encoding="utf-8"))
    del cfg["total_steps"], cfg["duration_s"]
    cfg.update(hr=60/period, steps_per_cycle=1780, max_cycles=320, tol=1.e-7,
               title="Avanzolini 1988 with adjusted period")
    for m in cfg["modules"]:
        if m["type"] == "Chamber":
            m["rise"] = m["fall"] = (.16+.3*period)/2
    return cfg


def model(level, rm, hyp=Assumptions(), steps=1780):
    cfg = basal()
    cfg.update(title=f"Conditional 0D coronary circuit, diameter reduction {level}%",
               steps_per_cycle=steps)
    modules = cfg["modules"]
    pa, pv = hyp.bed()
    for name, p, c in (("PenA", pa, .013), ("PenV", pv, .254)):
        c *= 1.04*hyp.vascular_fraction
        modules.append(dict(name=name, type="C", C=c, Vinit=p*c))
    arterial = {"name": "Zpa", "from": "AO", "to": "PenA"}
    if level == 0:
        arterial.update(type="R", R=hyp.zpa)
    else:
        r, k, _ = loss(level, hyp)
        head = 71.132-pa
        start = 2*head/(r+math.sqrt(r*r+4*k*head))
        arterial.update(type="Stenosis", R_series=hyp.zpa, Qinit=start,
                        diameter_m=hyp.diameter_m, length_m=hyp.length_m,
                        diameter_reduction=level/100, density_kg_m3=1060, viscosity_pa_s=.0035)
    modules += [arterial, {"type": "R", "name": "Zpv", "from": "PenV", "to": "SV", "R": hyp.zpv}]
    for i, (name, r) in enumerate(zip(LAYERS, rm, strict=True)):
        depth = (2*i+1)/6
        weight = 1.04*TISSUE[i]/sum(TISSUE)
        pim = depth*11.276 + .7
        if hyp.reference == "initial":
            ptm1 = pa-1.2/2.7*(pa-pv)-pim
            ptm2 = pv+.5/2.7*(pa-pv)-pim
        elif hyp.reference == "example":
            ptm1, ptm2 = 48., 12.
        elif hyp.reference == "zero":
            ptm1 = ptm2 = 0.
        else:
            raise ValueError(hyp.reference)
        layer = {"name": name, "type": "CoronaryLayer", "from": "PenA", "to": "PenV",
                 "ventricle": "LV", "depth": depth, "alpha": 7.,
                 "C1": .013*weight, "C2": .254*weight,
                 "V1": 2.5*weight, "V2": 8*weight, "Ptm1": ptm1, "Ptm2": ptm2,
                 "R1": 1.2*r, "Rm": r, "R2": .5*r}
        if hyp.source_drop:
            layer.update(outlet="AV", R_source=.08)
        if hyp.fixed:
            layer.update(resistance="fixed")
        modules.append(layer)
    return cfg


def loss(level, hyp):
    # Independent CGS evaluation of Eq. (3), for the initial equilibrium
    # and pressure-coordinate reference. Include Zpa exactly once.
    if level == 0:
        return hyp.zpa, 0., 0.
    d0 = hyp.diameter_m*100
    ds = d0*(100-level)/100
    length = hyp.length_m*100
    a, b = math.pi*d0*d0/4, math.pi*ds*ds/4
    kv = 32*(.83*length+1.64*ds)/d0*(a/b)**2
    r = 4*kv*.035/(math.pi*d0**3)/1333.22
    k = 1.06*1.52*.5*((a/b-1)/a)**2/1333.22
    l = 1.06*1.2*length/a/1333.22
    return r+hyp.zpa, k, l

class CycleLimit(ValueError):
    def __init__(self, report):
        super().__init__(f"Cycle limit after {report['cycles']} beats, error {report['beat_error']}")
        self.report = report


def solve(exe, temp, cfg, wave=True):
    """Standard solver and its stage-integrated branch transport."""
    import csv
    import json
    import subprocess
    from common import save_case
    case = save_case(temp, "circuit", cfg)
    dest = temp/"out"
    options = ["--energy"] if wave else []
    proc = subprocess.run([exe, case, "--out", dest, "--diagnostics", *options],
                          text=True, capture_output=True, timeout=240)
    if proc.returncode == 2:
        raise CycleLimit(json.loads(proc.stdout))
    check(proc.returncode == 0, f"exit {proc.returncode} {proc.stderr} {proc.stdout[:360]}")
    out = json.loads(proc.stdout)
    check(out["converged"] and out["volume_max_drift_ml"] < 1.e-7, "cycle or volume")
    n = cfg["steps_per_cycle"]
    transport = {r["branch"]: r["net_ml"]/T for r in out["diagnostics"]["branch_transport"]}
    if wave:
        fields = ("phase_s", "P_AO", "P_SV", "Q_AV", "Q_Zpa", "P_LV", "P_PenA", "P_PenV",
                  *(f"{field}_{key}.{end}" for key in LAYERS
                    for field, end in (("V", "a"), ("V", "v"), ("Q", "mid"))))
        # Use the attained periodic endpoint at phase zero. Its seam
        # uncertainty is controlled by the solver's phase-matched test.
        wave = {k: [0.] for k in fields}
        with (dest/"circuit.csv").open(encoding="utf-8", newline="") as src:
            stream = csv.reader(src)
            header = next(stream)
            columns = [(wave[k], header.index(k)) for k in fields]
            for row in stream:
                for dest_column, i in columns:
                    dest_column.append(float(row[i]))
        check(len(wave["phase_s"]) == n+1, "solver grid")
        for key in fields[1:]:
            wave[key][0] = wave[key][-1]
        wave["phase_s"][-1] = T
    return out, transport, wave


def calibrate(exe, temp, hyp, history, label, start=(40., 30., 24.)):
    rm = list(start)
    for iteration in range(1, 31):
        out, flux, _ = solve(exe, temp, model(0, rm, hyp), False)
        q = [flux[k+".in"] for k in LAYERS]
        targets = [TARGET*flux["AV"]*w/sum(SHARE) for w in SHARE]
        ratios = [a/b for a, b in zip(q, targets)]
        delta = max(abs(v-1) for v in ratios)
        history.append(dict(scenario=label, iteration=iteration, cycles=out["cycles"],
                            rm_epi=rm[0], rm_middle=rm[1], rm_endo=rm[2], co_ml_s=flux["AV"],
                            epi_ml_s=q[0], middle_ml_s=q[1], endo_ml_s=q[2],
                            fraction=flux["Zpa"]/flux["AV"], endo_epi=q[2]/q[0],
                            max_relative=delta))
        if delta < .00001:
            return rm
        check(min(ratios) > 0, "nonpositive net layer flow")
        rm = [r*a for r, a in zip(rm, ratios)]
    raise ValueError(f"insufficient resistance convergence {history[-1]}")
