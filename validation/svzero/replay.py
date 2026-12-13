"""Recompute the two vascular beds of the Sharma beat with native svZeroDSolver."""
import argparse
import csv
import json
import math
import subprocess
from pathlib import Path

from compare_sv import error, load_eon

# Input boundary traces come from the closed-loop EON run. The reference
# solves the six vascular segments, not the cardiac or leaflet equations.
CIRCUITS = {"systemic": ("AV", ("AO", "SA", "SV"), "RA"),
            "pulmonary": ("PValve", ("PA", "PAT", "PV"), "LA")}


def deck(circuit, t, wave, modules):
    valve, chain, atrium = CIRCUITS[circuit]
    edges = ["IN", "J0", "J1", "OUT"]
    settings = dict(number_of_cardiac_cycles=1, cardiac_period=1.0,
                    number_of_time_pts_per_cardiac_cycle=len(t)+1,
                    output_variable_based=True, output_all_cycles=True,
                    steady_initial=False, absolute_tolerance=1e-8, rho_infty=0.)
    boundaries = []
    for name, kind, key, node in [("IN", "FLOW", "Q", valve),
                                   ("OUT", "PRESSURE", "P", atrium)]:
        values = wave[key+"_"+node]
        boundaries.append(dict(bc_name=name, bc_type=kind,
                               bc_values={"t": [0., *t], key: [values[-1], *values]}))
    ic, vessels, junctions, outputs = {}, [], [], {}
    for i, name in enumerate(chain):
        block = modules[name]
        if block["type"] not in ("RCL", "RC") or block.get("K", 0) != 0:
            raise ValueError("Expected a linear RCL or RC")
        vessel = dict(vessel_name=name, vessel_id=i+1, vessel_length=1.,
                      zero_d_element_type="BloodVesselCRL",
                      zero_d_element_values=dict(C=block["C"], R_poiseuille=block["R"],
                                                 L=block.get("L", 0.)))
        if i == 0:
            vessel["boundary_conditions"] = {"inlet": "IN"}
        if i == 2:
            vessel["boundary_conditions"] = {"outlet": "OUT"}
        else:
            junctions.append(dict(junction_name=edges[i+1], junction_type="NORMAL_JUNCTION",
                                  inlet_blocks=[name], outlet_blocks=[chain[i+1]]))
        vessels.append(vessel)
        left, right = edges[i]+":"+name, name+":"+edges[i+1]
        outputs["pressure:"+left] = "P_"+name
        outputs["flow:"+right] = "Q_"+name
        ic["pressure:"+left] = wave["P_"+name][-1]
        ic["pressure:"+right] = wave["P_"+block["to"]][-1]
        ic["flow:"+left] = wave["Q_"+(chain[i-1] if i else valve)][-1]
        ic["flow:"+right] = wave["Q_"+name][-1]
    return dict(simulation_parameters=settings, boundary_conditions=boundaries,
                vessels=vessels, junctions=junctions, initial_condition=ic), outputs


def compare(path, t, wave, outputs):
    grid = [0., *t]
    data = {key: [] for key in outputs}
    with path.open(newline="") as src:
        for row in csv.DictReader(src):
            if row["name"] not in data:
                continue
            series = data[row["name"]]
            if not math.isclose(float(row["time"]), grid[len(series)], rel_tol=0, abs_tol=1e-10):
                raise ValueError("Inconsistent reference grid")
            series.append(float(row["y"]))
    if any(len(y) != len(grid) for y in data.values()):
        raise ValueError("Incomplete reference waveform")
    return {key: error(wave[key], data[name][1:]) for name, key in outputs.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sv_exe")
    parser.add_argument("eon_csv", type=Path)
    parser.add_argument("--out", type=Path, default=Path("results/replay"))
    args = parser.parse_args()
    case = Path(__file__).resolve().parents[2]/"examples/sharma.json"
    modules = {m["name"]: m for m in json.loads(case.read_text())["modules"]}
    summary = json.loads(args.eon_csv.with_suffix(".json").read_text())
    if not summary["converged"] or summary["beat_error"] >= 1e-5:
        raise ValueError("A periodic Sharma beat is required to initialize the replay")
    t, wave = load_eon(args.eon_csv)
    args.out.mkdir(exist_ok=True, parents=True)
    result = {"samples": len(t), "dt_s": t[0]}
    for circuit in CIRCUITS:
        model, outputs = deck(circuit, t, wave, modules)
        inp = args.out/(circuit+".json")
        out = args.out/(circuit+".csv")
        inp.write_text(json.dumps(model, allow_nan=False))
        subprocess.run([args.sv_exe, inp, out], stdout=subprocess.DEVNULL, check=True)
        result[circuit] = compare(out, t, wave, outputs)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
