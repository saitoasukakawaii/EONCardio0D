"""Synthetic signed-budget and mutation tests; no native executable is run."""
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from runtime_evidence import SCHEMAS, audit_native_zip


def encoded(name, rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=SCHEMAS[name].split(","), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def fixture():
    domains = [
        {"dimension": "0d", "ports": ["left"], "config": {"modules": [
            {"type": "Pressure", "name": "source"}, {"type": "Pressure", "name": "left"},
            {"type": "R", "name": "feed"}]}},
        {"dimension": "1d", "ports": [1, 2], "config": {
            "solver": {"couplingConservativeJunctions": True},
            "network": [{"label": "tube", "L": .1, "M": 2}]}},
        {"dimension": "0d", "ports": ["right"], "config": {"modules": [
            {"type": "Pressure", "name": "sink"}, {"type": "Pressure", "name": "right"},
            {"type": "R", "name": "drain"}]}}
    ]
    manifest = {"version": 1, "settings": {"duration_s": .2, "macro_dt_s": .1, "field_stride": 1},
                "domains": domains, "junctions": [
                    {"name": "J0", "ports": [{"model": 0, "port": 0}, {"model": 1, "port": 0}]},
                    {"name": "J1", "ports": [{"model": 1, "port": 1}, {"model": 2, "port": 0}]}]}
    report = {"mode": "transient", "manifest": manifest,
              "native_completion": {"status": "completed", "accepted_steps": 2}}
    rows = {name: [] for name in SCHEMAS}
    for time in (0., .1, .2):
        for cell in range(2):
            rows["fields.csv"].append(dict(time_s=time, domain=1, vessel="tube", cell=cell,
                x_m=(cell+.5)*.05, area_m2=.0001, flow_m3_s=2e-6, pressure_pa=10000))
        for domain, names, branch in ((0, ("source", "left"), "feed"), (2, ("sink", "right"), "drain")):
            for name in names:
                for quantity, value in (("pressure_pa", 10000), ("volume_m3", 0)):
                    rows["lumped.csv"].append(dict(time_s=time, domain=domain, name=name, quantity=quantity, value_si=value))
            rows["lumped.csv"].append(dict(time_s=time, domain=domain, name=branch, quantity="flow_m3_s", value_si=2e-6))
    for start, end in ((0., .1), (.1, .2)):
        for domain, inward, other in ((0, -2e-7, 2e-7), (1, 0., 0.), (2, 2e-7, -2e-7)):
            rows["ledger.csv"].append(dict(t0_s=start, t1_s=end, domain=domain,
                delta_storage_m3=0., port_inward_m3=inward, other_inward_m3=other, residual_m3=0.))
        for junction, domain, port, value in (("J0", 0, 0, -2e-7), ("J0", 1, 0, 2e-7),
                                              ("J1", 1, 1, -2e-7), ("J1", 2, 0, 2e-7)):
            rows["exchanges.csv"].append(dict(t0_s=start, t1_s=end, junction=junction, domain=domain,
                                              port=port, inward_volume_m3=value))
        for junction in ("J0", "J1"):
            rows["interfaces.csv"].append(dict(time_s=end, junction=junction, pressure_pa=10000,
                                               residual_m3=0., iterations=1, rejected_steps=0))
    return report, rows


class RuntimeEvidenceControls(unittest.TestCase):
    def audit(self, report, rows, override=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"native.zip"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
                archive.writestr("manifest.json", json.dumps(report["manifest"]))
                archive.writestr("complete.json", json.dumps(report["native_completion"]))
                for name, values in rows.items():
                    archive.writestr(name, override[name] if override and name in override else encoded(name, values))
            return audit_native_zip(path, report)

    def test_signed_complete_fixture(self):
        report, rows = fixture()
        result = self.audit(report, rows)
        self.assertEqual((result["accepted_steps"], result["sample_frames"], result["field_rows"]), (2, 3, 6))
        self.assertEqual(result["max_interface_residual_m3"], 0.)
        self.assertEqual(result["max_inventory_residual_m3"], 0.)

    def test_sampling_stride_is_respected(self):
        report, rows = fixture()
        report["manifest"]["settings"]["field_stride"] = 2
        for name in ("fields.csv", "lumped.csv"):
            rows[name] = [row for row in rows[name] if row["time_s"] != .1]
        self.assertEqual(self.audit(report, rows)["sample_frames"], 2)

    def test_pure_resistive_domain_has_explicit_zero_inventory(self):
        report, rows = fixture()
        report["manifest"]["domains"][0]["config"]["modules"] = [{"type": "R", "name": "feed"}]
        rows["lumped.csv"] = [row for row in rows["lumped.csv"] if row["domain"] != 0 or row["name"] == "feed"]
        result = self.audit(report, rows)
        self.assertEqual(result["max_sampled_inventory_difference_m3"], 0.)

    def test_stateful_domain_cannot_replace_missing_volume_with_zero(self):
        report, rows = fixture()
        report["manifest"]["domains"][0]["config"]["modules"][0]["type"] = "C"
        for row in rows["lumped.csv"]:
            if row["domain"] == 0 and row["name"] == "source" and row["quantity"] == "volume_m3":
                row["value_si"] = .001
        self.assertEqual(self.audit(report, rows)["accepted_steps"], 2)
        rows["lumped.csv"] = [row for row in rows["lumped.csv"] if not
                              (row["domain"] == 0 and row["name"] == "source" and row["quantity"] == "volume_m3")]
        with self.assertRaisesRegex(ValueError, "missing native lumped fields"):
            self.audit(report, rows)

    def test_original_partial_schema_false_positive_is_rejected(self):
        for raw in (b"area_m2\n0.001\n", b"area_m2,flow_m3_s,pressure_pa\n0.001,nan,inf\n"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "schema"):
                self.audit(*fixture(), override={"fields.csv": raw})

    def test_all_tables_require_full_schema_and_rows(self):
        for name in SCHEMAS:
            for raw in (b"", (SCHEMAS[name]+"\n").encode(), b"residual_m3\n0\n"):
                with self.subTest(name=name, raw=raw), self.assertRaises(ValueError):
                    self.audit(*fixture(), override={name: raw})

    def test_each_numeric_field_must_be_finite(self):
        for name, keys in {
            "fields.csv": ("time_s", "x_m", "area_m2", "flow_m3_s", "pressure_pa"),
            "lumped.csv": ("time_s", "value_si"),
            "ledger.csv": ("t0_s", "t1_s", "delta_storage_m3", "port_inward_m3", "other_inward_m3", "residual_m3"),
            "exchanges.csv": ("t0_s", "t1_s", "inward_volume_m3"),
            "interfaces.csv": ("time_s", "pressure_pa", "residual_m3")}.items():
            for key in keys:
                report, rows = fixture();rows[name][0][key] = "nan"
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    self.audit(report, rows)

    def test_missing_or_duplicate_identity_is_rejected(self):
        for name in SCHEMAS:
            for duplicate in (False, True):
                report, rows = fixture()
                if duplicate:rows[name].append(copy.deepcopy(rows[name][0]))
                else:rows[name].pop()
                with self.subTest(name=name, duplicate=duplicate), self.assertRaises(ValueError):
                    self.audit(report, rows)

    def test_cell_coordinate_domain_port_and_junction_mutations(self):
        for name, key, value in (("fields.csv", "cell", 2), ("fields.csv", "domain", 0),
            ("fields.csv", "vessel", "other"), ("fields.csv", "x_m", .1),
            ("fields.csv", "area_m2", 0), ("lumped.csv", "name", "unknown"),
            ("lumped.csv", "quantity", "wrong_unit"), ("exchanges.csv", "port", 2),
            ("exchanges.csv", "junction", "J1"), ("interfaces.csv", "junction", "unknown")):
            report, rows = fixture();rows[name][0][key] = value
            with self.subTest(name=name, key=key), self.assertRaises(ValueError):self.audit(report, rows)

    def test_clock_completion_count_and_missing_final_frame(self):
        report, rows = fixture();report["native_completion"]["accepted_steps"] = 1
        with self.assertRaisesRegex(ValueError, "clock gap or count"):self.audit(report, rows)
        report, rows = fixture();rows["ledger.csv"][3]["t0_s"] = .11
        with self.assertRaises(ValueError):self.audit(report, rows)
        report, rows = fixture()
        for name in ("fields.csv", "lumped.csv"):
            rows[name] = [row for row in rows[name] if row["time_s"] != .2]
        with self.assertRaises(ValueError):self.audit(report, rows)

    def test_signed_flow_reported_residual_and_inventory_mutations(self):
        for name, index, key, value in (("exchanges.csv", 1, "inward_volume_m3", -2e-7),
            ("interfaces.csv", 0, "residual_m3", 1e-6), ("ledger.csv", 0, "port_inward_m3", 2e-7),
            ("fields.csv", -1, "area_m2", .0002), ("lumped.csv", -2, "value_si", .001)):
            report, rows = fixture();rows[name][index][key] = value
            with self.subTest(name=name, key=key), self.assertRaises(ValueError):self.audit(report, rows)

    def test_disabled_junction_policy_and_unsupported_module(self):
        for value in (False, None, 1, "true"):
            report, rows = fixture();report["manifest"]["domains"][1]["config"]["solver"]["couplingConservativeJunctions"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):self.audit(report, rows)
        report, rows = fixture();report["manifest"]["domains"][0]["config"]["modules"][0]["type"] = "Unmapped"
        with self.assertRaisesRegex(ValueError, "unsupported"):self.audit(report, rows)

    def cli_fixture(self, root):
        report, rows = fixture()
        raw = {name: encoded(name, values) for name, values in rows.items()}
        raw.update({"graph.json": b'{"version":2}', "manifest.json": json.dumps(report["manifest"]).encode(),
                    "complete.json": json.dumps(report["native_completion"]).encode()})
        inventory = {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in raw.items()}
        report.update(format="eon-native-computation-report", schema_version=1, job_id="a"*32,
                      converged=None, periodic_metadata=None, retained_native_files=sorted(raw), native_file_inventory=inventory,
                      provenance={key: inventory[name]["sha256"] for name, key in
                                  (("graph.json", "source_graph_sha256"), ("manifest.json", "manifest_sha256"),
                                   ("complete.json", "completion_sha256"))})
        raw["native-computation-report.json"] = json.dumps(report).encode()
        archive, report_path, receipt = root/"raw.zip", root/"report.json", root/"receipt.json"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as zipped:
            for name, data in raw.items():zipped.writestr(name, data)
        report_path.write_bytes(raw["native-computation-report.json"])
        command = [sys.executable, "-B", str(Path(__file__).with_name("runtime_evidence.py")),
                   "--archive", str(archive), "--report", str(report_path), "--receipt", str(receipt)]
        return command, archive, report_path, receipt, raw

    def test_cli_binds_bytes_and_refuses_existing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            command, archive, report_path, receipt, _ = self.cli_fixture(Path(tmp))
            done = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertLess(len(done.stdout), 1000)
            result = json.loads(receipt.read_text())
            for key, path in (("archive", archive), ("report", report_path),
                              ("verifier", Path(__file__).with_name("runtime_evidence.py"))):
                raw = path.read_bytes()
                self.assertEqual(result[key], {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
            self.assertEqual(result["numeric"]["accepted_steps"], 2)
            original = receipt.read_bytes()
            rejected = subprocess.run(command, text=True, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("receipt already exists", rejected.stderr)
            self.assertEqual(receipt.read_bytes(), original)

    def test_cli_rejects_unverified_bytes_before_writing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            command, archive, _, receipt, raw = self.cli_fixture(Path(tmp))
            raw["fields.csv"] = raw["fields.csv"].replace(b"10000", b"10001", 1)
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as zipped:
                for name, data in raw.items():zipped.writestr(name, data)
            rejected = subprocess.run(command, text=True, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("file digest mismatch", rejected.stderr)
            self.assertFalse(receipt.exists())


if __name__ == "__main__":
    unittest.main()
