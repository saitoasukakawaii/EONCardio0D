"""Independent CSV completeness/budget audit for a transient installation smoke.

The caller first verifies the native ZIP member set, byte hashes and provenance.
This module does not import a solver, compiler, or its numerical audit routines.
It supports the GUI manifest-v1 module subset, accepted-step ledgers and the
runner's macro-window field_stride sampling. It is not a periodic, recurrence,
convergence or literature qualification.
"""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile


VOLUME_LIMIT = 1e-11
IDENTITY_TOLERANCE = 1e-16
SCHEMAS = {
    "fields.csv": "time_s,domain,vessel,cell,x_m,area_m2,flow_m3_s,pressure_pa",
    "lumped.csv": "time_s,domain,name,quantity,value_si",
    "ledger.csv": "t0_s,t1_s,domain,delta_storage_m3,port_inward_m3,other_inward_m3,residual_m3",
    "exchanges.csv": "t0_s,t1_s,junction,domain,port,inward_volume_m3",
    "interfaces.csv": "time_s,junction,pressure_pa,residual_m3,iterations,rejected_steps",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value):
    require(not isinstance(value, bool), "boolean is not a numeric field")
    result = float(value)
    require(math.isfinite(result), "nonfinite native CSV value")
    return result


def integer(value):
    require(not isinstance(value, bool), "boolean is not an integer field")
    result = int(value)
    require(str(result) == str(value), "nonintegral native identity")
    return result


def table(raw, name):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
    expected = SCHEMAS[name].split(",")
    require(reader.fieldnames == expected, "native CSV schema mismatch: " + name)
    rows = list(reader)
    require(rows and all(set(row) == set(expected) and all(value is not None and value != ""
                        for value in row.values()) for row in rows), "empty or malformed native CSV: " + name)
    return rows


def expected_lumped(domain):
    if domain["dimension"] == "storage":
        require(domain["config"]["type"] in ("C", "Chamber"), "unsupported storage module")
        name = domain["config"]["name"]
        return {(name, "pressure_pa"), (name, "volume_m3")}
    result = set()
    for module in domain["config"]["modules"]:
        name, kind = module["name"], module["type"]
        require(isinstance(name, str) and name, "missing native module identity")
        if kind in ("Pressure", "C", "Chamber", "RCR"):
            entries = {(name, "pressure_pa"), (name, "volume_m3")}
            if kind == "RCR":
                entries |= {(name + ".in", "flow_m3_s"), (name + ".out", "flow_m3_s")}
        else:
            require(kind in ("R", "RL", "Valve"), "unsupported smoke 0D module")
            entries = {(name, "flow_m3_s")}
        require(not result.intersection(entries), "duplicate native module identity")
        result.update(entries)
    require(result, "empty native lumped module set")
    return result


def audit_native_zip(path, report):
    """Audit an already hash-verified native transient ZIP; raise on any gap."""
    require(report.get("mode") == "transient", "runtime smoke requires transient evidence")
    manifest, complete = report["manifest"], report["native_completion"]
    require(type(manifest.get("version")) is int and manifest["version"] == 1 and complete.get("status") == "completed",
            "invalid runtime manifest or completion")
    require(type(complete.get("accepted_steps")) is int and 0 < complete["accepted_steps"] <= 200000,
            "invalid accepted step count")
    with zipfile.ZipFile(path) as archive:
        require(json.loads(archive.read("manifest.json")) == manifest and
                json.loads(archive.read("complete.json")) == complete, "runtime metadata differs from report")
        tables = {name: table(archive.read(name), name) for name in SCHEMAS}
    settings, domains = manifest["settings"], manifest["domains"]
    require(domains and {d["dimension"] for d in domains} <= {"0d", "1d", "storage"},
            "unsupported native domain")
    duration, macro = number(settings["duration_s"]), number(settings["macro_dt_s"])
    stride = integer(settings["field_stride"])
    require(duration > 0 and macro > 0 and stride > 0, "invalid smoke clock")
    macro_windows = math.ceil(duration / macro)
    require(macro_windows <= 100000, "smoke clock exceeds runner budget")
    sample_times = {0.} | {duration * (k / macro_windows) for k in range(1, macro_windows + 1)
                           if k % stride == 0 or k == macro_windows}
    port_junction = {}
    junctions = set()
    for junction in manifest["junctions"]:
        name = junction["name"]
        require(isinstance(name, str) and name and name not in junctions, "duplicate junction identity")
        junctions.add(name)
        for port in junction["ports"]:
            domain, index = integer(port["model"]), integer(port["port"])
            require(0 <= domain < len(domains) and 0 <= index < len(domains[domain]["ports"]),
                    "invalid manifest port identity")
            require((domain, index) not in port_junction, "duplicate manifest port")
            port_junction[domain, index] = name
    require(junctions and set(port_junction) == {(d, p) for d, domain in enumerate(domains)
                                                for p in range(len(domain["ports"]))}, "missing manifest port")
    ledger = {}
    for row in tables["ledger.csv"]:
        start, end = number(row["t0_s"]), number(row["t1_s"])
        domain = integer(row["domain"])
        key = start, end, domain
        require(0 <= domain < len(domains) and 0 <= start < end <= duration and key not in ledger,
                "duplicate or invalid native ledger identity")
        ledger[key] = tuple(number(row[k]) for k in
                            ("delta_storage_m3", "port_inward_m3", "other_inward_m3", "residual_m3"))
    windows = sorted({(start, end) for start, end, _ in ledger})
    require(len(windows) == complete["accepted_steps"] and windows[0][0] == 0. and windows[-1][1] == duration
            and all(a[1] == b[0] for a, b in zip(windows, windows[1:])), "accepted native clock gap or count mismatch")
    require(set(ledger) == {(a, b, d) for a, b in windows for d in range(len(domains))},
            "incomplete per-domain native ledger")
    window_set = set(windows)
    exchanges = {}
    for row in tables["exchanges.csv"]:
        start, end = number(row["t0_s"]), number(row["t1_s"])
        domain, port = integer(row["domain"]), integer(row["port"])
        key = start, end, domain, port
        require((start, end) in window_set and (domain, port) in port_junction and
                row["junction"] == port_junction[domain, port] and key not in exchanges,
                "duplicate or invalid signed native exchange identity")
        exchanges[key] = number(row["inward_volume_m3"])
    require(set(exchanges) == {(a, b, d, p) for a, b in windows for d, p in port_junction},
            "missing signed native port exchanges")
    maximum_inventory = 0.
    for (start, end, domain), (delta, reported, other, residual) in ledger.items():
        raw = math.fsum(exchanges[start, end, domain, p] for p in range(len(domains[domain]["ports"])))
        require(abs(raw - reported) <= IDENTITY_TOLERANCE and
                abs((delta - raw - other) - residual) <= IDENTITY_TOLERANCE,
                "native ledger disagrees with signed exchanges")
        require(domains[domain]["dimension"] != "1d" or other == 0., "unexpected 1D external source")
        maximum_inventory = max(maximum_inventory, abs(delta - raw - other))
    require(maximum_inventory < VOLUME_LIMIT, "native inventory residual exceeds short smoke budget")
    interfaces = set()
    maximum_interface = 0.
    by_end = {end: start for start, end in windows}
    for row in tables["interfaces.csv"]:
        end, name = number(row["time_s"]), row["junction"]
        key = end, name
        require(end in by_end and name in junctions and key not in interfaces, "invalid native interface identity")
        interfaces.add(key)
        number(row["pressure_pa"])
        require(integer(row["iterations"]) >= 0 and integer(row["rejected_steps"]) >= 0, "invalid native iteration count")
        raw = math.fsum(exchanges[by_end[end], end, d, p] for (d, p), j in port_junction.items() if j == name)
        require(abs(raw - number(row["residual_m3"])) <= IDENTITY_TOLERANCE,
                "reported interface residual differs from signed port sum")
        maximum_interface = max(maximum_interface, abs(raw))
    require(interfaces == {(end, name) for _, end in windows for name in junctions}, "missing native interface rows")
    require(maximum_interface < VOLUME_LIMIT, "native interface residual exceeds short smoke budget")
    cells = {}
    lumped_names = {}
    for domain, spec in enumerate(domains):
        if spec["dimension"] != "1d":
            lumped_names[domain] = expected_lumped(spec)
            continue
        require(spec["config"]["solver"].get("couplingConservativeJunctions") is True,
                "smoke requires explicit conservative junction policy")
        for vessel in spec["config"]["network"]:
            count, length = integer(vessel["M"]), number(vessel["L"])
            require(count > 0 and length > 0, "invalid native cell geometry")
            for cell in range(count):
                key = domain, vessel["label"], cell
                require(key not in cells, "duplicate native vessel identity")
                cells[key] = length / count
    require(cells and lumped_names, "mixed smoke requires native 1D and lumped fields")
    fields = set()
    inventory = {}
    maximum_flow = 0.
    for row in tables["fields.csv"]:
        time = number(row["time_s"])
        key = integer(row["domain"]), row["vessel"], integer(row["cell"])
        full = time, *key
        require(time in sample_times and key in cells and full not in fields, "invalid or duplicate native cell sample")
        fields.add(full)
        area, position, flow, pressure = (number(row[k]) for k in ("area_m2", "x_m", "flow_m3_s", "pressure_pa"))
        require(area > 0 and abs(position - (key[2] + .5) * cells[key]) < 1e-12,
                "nonpositive area or wrong native cell coordinate")
        inventory.setdefault((time, key[0]), []).append(area * cells[key])
        maximum_flow = max(maximum_flow, abs(flow))
    require(fields == {(time, *key) for time in sample_times for key in cells}, "missing native spatial fields")
    require(maximum_flow > 1e-12, "installation smoke has no nonzero native transport")
    lumped = set()
    for row in tables["lumped.csv"]:
        time, domain, value = number(row["time_s"]), integer(row["domain"]), number(row["value_si"])
        key = row["name"], row["quantity"]
        full = time, domain, *key
        require(time in sample_times and domain in lumped_names and key in lumped_names[domain] and full not in lumped,
                "invalid or duplicate native lumped sample")
        lumped.add(full)
        if row["quantity"] == "volume_m3":
            inventory.setdefault((time, domain), []).append(value)
    require(lumped == {(t, d, *key) for t in sample_times for d, names in lumped_names.items() for key in names},
            "missing native lumped fields")
    require(sample_times <= {0.} | set(by_end), "sample clock does not match accepted steps")
    totals = {key: math.fsum(values) for key, values in inventory.items()}
    # Pure resistive/inertial/valve domains have no storage rows. Only give
    # them zero inventory after the complete expected lumped schema passed.
    # A missing volume row in a domain that owns one remains an error above.
    for domain, names in lumped_names.items():
        if not any(quantity == "volume_m3" for _, quantity in names):
            for time in sample_times:
                totals[time, domain] = 0.
    maximum_sampled = 0.
    cursor = 0
    for a, b in zip(sorted(sample_times), sorted(sample_times)[1:]):
        first = cursor
        while cursor < len(windows) and windows[cursor][1] <= b:
            cursor += 1
        require(first < cursor and windows[first][0] == a and windows[cursor - 1][1] == b,
                "sample interval differs from accepted clock")
        for domain in range(len(domains)):
            delta = math.fsum(ledger[start, end, domain][0] for start, end in windows[first:cursor])
            error = abs((totals[b, domain] - totals[a, domain]) - delta)
            require(error <= IDENTITY_TOLERANCE, "sampled native inventory differs from accepted ledger")
            maximum_sampled = max(maximum_sampled, error)
    return {"field_rows": len(tables["fields.csv"]), "lumped_rows": len(tables["lumped.csv"]),
            "accepted_steps": len(windows), "sample_frames": len(sample_times), "duration_s": duration,
            "max_interface_residual_m3": maximum_interface, "max_inventory_residual_m3": maximum_inventory,
            "max_sampled_inventory_difference_m3": maximum_sampled, "max_flow_m3_s": maximum_flow,
            "volume_limit_m3": VOLUME_LIMIT, "identity_tolerance_m3": IDENTITY_TOLERANCE}


def identity(path):
    with Path(path).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        size = stream.tell()
    return {"sha256": digest, "bytes": size}


def main(argv=None):
    import argparse
    from native_download import JSON_LIMIT, parse, verify_native_download

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)
    require(not args.receipt.exists() and not args.receipt.is_symlink(), "receipt already exists")
    archive_id = identity(args.archive)
    with args.report.open("rb") as stream:
        raw_report = stream.read(JSON_LIMIT + 1)
    require(len(raw_report) <= JSON_LIMIT, "oversized native report")
    report_id = {"sha256": hashlib.sha256(raw_report).hexdigest(), "bytes": len(raw_report)}
    report = parse(raw_report)
    verify_native_download(args.archive, report)
    numeric = audit_native_zip(args.archive, report)
    require(identity(args.archive) == archive_id and identity(args.report) == report_id,
            "native evidence changed during audit")
    receipt = {"format": "eon-transient-runtime-evidence-audit", "schema_version": 1,
               "status": "passed", "archive": archive_id, "report": report_id,
               "verifier": identity(Path(__file__)),
               "byte_verifier": identity(Path(__file__).with_name("native_download.py")),
               "numeric": numeric,
               "scope": "short transient raw CSV completeness and signed budget; source/package binding is checked separately"}
    with args.receipt.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"status": "passed", "accepted_steps": numeric["accepted_steps"],
                      "duration_s": numeric["duration_s"], "receipt": identity(args.receipt)}))
    return receipt


if __name__ == "__main__":
    main()
