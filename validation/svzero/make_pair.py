#!/usr/bin/env python3
"""Create equivalent EONCardio0D and svZeroDSolver input decks (s, mL, mmHg)."""
import json
import math
from pathlib import Path

# Korakianitis & Shi, Med Eng Phys 28 (2006), Tables 1, 2, 5.
# Atrial contraction extends 10 ms into the next beat by periodic continuation.
# Reference pressure is shifted down 1 mmHg in the entire common model.
# Initial volumes/pressures and ideal linear valve resistance are test inputs.
#          node  Ep    Ea    V0 Vinit
CHAMBERS = (("LA", .15, .10,  4,  70),
            ("LV", .10, 2.4,  5, 125),
            ("RA", .15, .10,  4,  65),
            ("RV", .10, 1.05, 10, 125))
#         inlet  target   C      R       L      initial inlet pressure
VESSELS = (("AO", "SA",   .08, .003, .000062, 80),
           ("SA", "SV",  1.60, 1.07, .001700, 80),  # R = .05 + .50 + .52
           ("SV", "RA", 20.50, .075,       0, 12),
           ("PA", "PAT",  .18, .002, .000052, 20),
           ("PAT", "PV", 3.80,  .31, .001700, 20),  # R = .01 + .05 + .25
           ("PV", "LA", 20.50, .006,       0, 12))
VALVES = (("MV", "LA", "LV"), ("AV", "LV", "AO"),
          ("TV", "RA", "RV"), ("PValve", "RV", "PA"))
R_VALVE = .005


def make_pair(steps=10000, cycles=37):
    eon = dict(title="Four-chamber closed loop for cross-solver comparison",
               hr=60, steps_per_cycle=steps, max_cycles=cycles, tol=1e-8, modules=[])
    sv = dict(simulation_parameters=dict(
        cardiac_period=1.0, number_of_cardiac_cycles=cycles,
        number_of_time_pts_per_cardiac_cycle=steps+1, output_variable_based=True,
        output_all_cycles=False, steady_initial=False, absolute_tolerance=1e-8,
        rho_infty=0.0), boundary_conditions=[], chambers=[], valves=[],
        vessels=[], junctions=[], initial_condition={})
    ic = sv["initial_condition"]
    pressure = {name: p for name, _, _, _, _, p in VESSELS}
    for name, ep, ea, v0, volume in CHAMBERS:
        if name in ("LA", "RA"):
            start, rise, fall = .92, .045, .045
            # sv defines width = T*Tsa and end time = T/tpwave.
            activation = dict(type="wrapping_cosine", Tsa=.09, tpwave=100)
            phi0 = .5 * (1 - math.cos(2 * math.pi * .08 / .09))
        else:
            start, rise, fall = 0, .30, .15
            activation = dict(type="piecewise_cosine", contract_start=start,
                              relax_start=rise, contract_duration=rise, relax_duration=fall)
            phi0 = 0
        eon["modules"].append(dict(type="Chamber", name=name, activation="cosine",
                                   Ep=ep, Ea=ea, V0=v0, Vinit=volume,
                                   start=start, rise=rise, fall=fall))
        sv["chambers"].append(dict(type="LinearElastanceChamber", name=name,
                                   values=dict(Epass=ep, Emax=ea, Vrest=v0),
                                   activation_function=activation))
        ic["Vc:" + name] = volume
        pressure[name] = (ep + phi0 * ea) * (volume - v0)
    for name, src, dst in VALVES:
        eon["modules"].append({"type": "Valve", "name": name,
                               "from": src, "to": dst, "R": R_VALVE})
        sv["valves"].append(dict(type="ValveDiode", name=name,
                                 params=dict(upstream_block=src, downstream_block=dst,
                                             R_forward=R_VALVE, eps=0)))
        q = max(pressure[src] - pressure[dst], 0.) / R_VALVE
        ic[f"pressure:{src}:{name}"] = pressure[src]
        ic[f"pressure:{name}:{dst}"] = pressure[dst]
        ic[f"flow:{src}:{name}"] = ic[f"flow:{name}:{dst}"] = q
    for i, (src, dst, c, r, l, p) in enumerate(VESSELS):
        module = {"type": "RCL" if l else "RC", "name": "Q_" + src, "from": src,
                  "to": dst, "C": c, "R": r, "Vinit": c * p}
        if l:
            module.update(L=l, Qinit=0.)
        eon["modules"].append(module)
        sv["vessels"].append(dict(vessel_name=src, vessel_id=i+1, vessel_length=1.,
                                  zero_d_element_type="BloodVesselCRL",
                                  zero_d_element_values=dict(C=c, R_poiseuille=r, L=l)))
        j = f"J{i}"
        sv["junctions"].append(dict(junction_name=j, junction_type="NORMAL_JUNCTION",
                                    inlet_blocks=[src], outlet_blocks=[dst]))
        q = 0. if l else (p - pressure[dst]) / r
        ic[f"pressure:{src}:{j}"] = ic[f"pressure:{j}:{dst}"] = pressure[dst]
        ic[f"flow:{src}:{j}"] = ic[f"flow:{j}:{dst}"] = q
    return eon, sv


if __name__ == "__main__":
    for label, deck in zip(("eon", "sv"), make_pair()):
        Path(label + "_closed_loop.json").write_text(json.dumps(deck, indent=2) + "\n")
