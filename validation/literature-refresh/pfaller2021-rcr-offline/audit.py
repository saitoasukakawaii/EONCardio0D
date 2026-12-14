"""Offline re-audit of the two accepted Pfaller RCR CI archives; no solver."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

RECEIPTS = {
    "ubuntu-24.04": "af36c964dbd07c767eee346556dda6a2439a01e1c07bcafb3140f41b49848085",
    "windows-2022": "ba1054f4774b8c617ee238f3433e409cc5bc49a80b3c19a57c977f750d85a6c3",
}
TAUS = (0.5, 3.0, 6.0)
GRIDS = (100, 200, 400)
FIELDS = ("phase_s", "P_inlet", "P_wk", "P_outlet", "V_inlet", "V_wk",
          "V_outlet", "Q_wk.in", "Q_wk.out")
LIMIT = 16 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(a, b, tol):
    return (type(a) in (float, int) and type(b) in (float, int)
            and math.isfinite(a) and math.isfinite(b) and abs(a-b) <= tol)


def unique(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "duplicate JSON key: " + key)
        out[key] = value
    return out


def parse(raw):
    def reject(value):
        raise ValueError("nonfinite JSON constant: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def case_path(tau, steps):
    return f"tau-{tau:g}-steps-{steps}/"


def expected_config(tau, steps):
    return {"title": "Pfaller 2021 Eq 15 controlled RCR", "hr": 60,
            "integrator": "backward_euler", "steps_per_cycle": steps,
            "min_cycles": 2, "max_cycles": 2, "tol": 1e-12,
            "modules": [
                {"type": "Junction", "name": "inlet", "Qsource": 5},
                {"type": "RCR", "name": "wk", "from": "inlet", "to": "outlet",
                 "Rp": .2, "Rd": 2, "C": tau/2, "Vinit": tau},
                {"type": "Pressure", "name": "outlet", "P": 0}]}


def audit_case(z, tau, steps):
    prefix = case_path(tau, steps)
    require(parse(z.read(prefix+"case.json")) == expected_config(tau, steps),
            prefix+"input differs from qualified synthetic case")
    summary = parse(z.read(prefix+"native/case.json"))
    h, c = 1/steps, tau/2
    require(summary["cycles"] == 2 and summary["converged"] is False
            and summary["integrator"] == "backward_euler"
            and close(summary["dt_s"], h, 1e-15), prefix+"native metadata mismatch")
    reader = csv.DictReader(io.StringIO(z.read(prefix+"native/case.csv").decode("utf-8")))
    require(tuple(reader.fieldnames or ()) == FIELDS, prefix+"unexpected columns")
    rows = list(reader)
    require(len(rows) == steps, prefix+"unexpected sample count")
    # Independent recurrence, not the production kernel or verify.py oracle.
    previous = 2.0
    for _ in range(steps):
        previous = (previous + 10*h/tau)/(1+h/tau)
    errors = dict(pc=0., pin=0., discrete=0., flow=0., volume=0., balance=0.)
    previous_volume = c*previous
    for i, row in enumerate(rows, 1):
        require(None not in row and all(row[k] is not None for k in FIELDS), prefix+"malformed row")
        t, pin, pc, pout, vin, vol, vout, qi, qo = (float(row[k]) for k in FIELDS)
        require(all(math.isfinite(x) for x in (t,pin,pc,pout,vin,vol,vout,qi,qo))
                and close(t, i*h, 1e-12) and max(abs(pout),abs(vin),abs(vout)) < 1e-10,
                prefix+"invalid time or boundary state")
        previous = (previous + 10*h/tau)/(1+h/tau)
        continuum = 10-8*math.exp(-(1+i*h)/tau)
        errors["pc"] = max(errors["pc"], abs(pc-continuum))
        errors["pin"] = max(errors["pin"], abs(pin-(continuum+1)))
        errors["discrete"] = max(errors["discrete"], abs(pc-previous), abs(pin-(previous+1)))
        errors["flow"] = max(errors["flow"], abs(qi-5), abs(qo-pc/2))
        errors["volume"] = max(errors["volume"], abs(vol-c*pc))
        errors["balance"] = max(errors["balance"], abs(vol-previous_volume-h*(qi-qo)))
        previous_volume = vol
    require(errors["discrete"] < 2e-7 and errors["flow"] < 2e-8
            and errors["volume"] < 2e-7 and errors["balance"] < 2e-7,
            prefix+"discrete equation or local conservation failure")
    drift = summary["volume_max_drift_ml"]
    require(type(drift) in (int,float) and 0 <= drift < 2e-7
            and close(summary["volume_initial_ml"], tau, 2e-7)
            and close(summary["boundary_net_ml"], vol-tau, 2e-7), prefix+"global balance failure")
    endpoint = abs(pin-11)/11
    require(close(endpoint, abs(previous-10)/11, 2e-8), prefix+"asymptotic endpoint mismatch")
    return {"tau_over_T": tau, "steps": steps,
            "max_continuum_pc_error_mmHg": errors["pc"],
            "max_continuum_pin_error_mmHg": errors["pin"],
            "max_discrete_error_mmHg": errors["discrete"],
            "max_flow_error_ml_s": errors["flow"],
            "max_volume_error_ml": errors["volume"],
            "asymptotic_endpoint_relative_error": endpoint,
            "volume_drift_ml": drift, "max_local_balance_ml": errors["balance"]}


def audit_archive(path, expected_digest):
    with path.open("rb") as stream:
        raw = stream.read(LIMIT+1)
    require(len(raw) <= LIMIT, "archive exceeds size cap")
    sha = hashlib.sha256(raw).hexdigest()
    require(sha == expected_digest, "archive SHA-256 differs from receipt")
    expected = {"metrics.json"}
    for tau in TAUS:
        for steps in GRIDS:
            expected.update(case_path(tau, steps)+p for p in
                            ("case.json", "native/case.csv", "native/case.json", "stdout.log", "stderr.log"))
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        require(len(entries) == len(expected) and {e.filename for e in entries} == expected
                and sum(e.file_size for e in entries) <= LIMIT, "archive members differ from expected layout")
        require(z.testzip() is None, "archive CRC failure")
        report = parse(z.read("metrics.json"))
        require(report["schema_version"] == 1 and report["source"] == "https://doi.org/10.1007/s10439-021-02796-x"
                and report["scope"] == "equation-level RCR constant-flow response, controlled synthetic parameters",
                "metrics source or scope mismatch")
        results = [audit_case(z, t, n) for t in TAUS for n in GRIDS]
        recorded = report["results"]
        require(len(recorded) == len(results), "metrics case count mismatch")
        for row, actual in zip(recorded, results):
            require(set(row) == set(actual)-{"max_local_balance_ml"}, "unexpected metric fields")
            for key, value in row.items():
                require(close(value, actual[key], 1e-10), "reported metric mismatch: "+key)
    orders = []
    for offset in range(0, len(results), len(GRIDS)):
        errors = [r["max_continuum_pin_error_mmHg"] for r in results[offset:offset+len(GRIDS)]]
        require(all(e > 0 for e in errors), "invalid refinement errors")
        group = [math.log2(a/b) for a,b in zip(errors, errors[1:])]
        require(all(.90 < n < 1.10 for n in group), "unexpected continuum order")
        orders.extend(group)
    return {"archive_sha256": sha, "cases": results, "refinement_orders": orders}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--platform", choices=RECEIPTS, required=True)
    args = p.parse_args()
    result = audit_archive(args.archive, RECEIPTS[args.platform])
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
