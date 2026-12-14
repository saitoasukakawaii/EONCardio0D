"""Exercise the offline verifier against a retained authentic Ubuntu ZIP."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

from audit import audit_archive, RECEIPTS


def main(path):
    audit_archive(path, RECEIPTS["ubuntu-24.04"])
    with tempfile.TemporaryDirectory() as tmp:
        changed = Path(tmp) / "bad.zip"
        with zipfile.ZipFile(path) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}

        def reject(file, digest, message):
            try:
                audit_archive(file, digest)
            except ValueError as exc:
                if message not in str(exc):
                    raise
                print("PASS rejected: " + message)
            else:
                raise AssertionError("invalid archive accepted: " + message)

        def mutate(change, message):
            data = entries.copy()
            change(data)
            with zipfile.ZipFile(changed, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in data.items():
                    archive.writestr(name, raw)
            # Rebind the digest deliberately to exercise content checks
            # in isolation. The public CLI only accepts the pinned hashes.
            reject(changed, hashlib.sha256(changed.read_bytes()).hexdigest(), message)

        reject(path, RECEIPTS["windows-2022"], "SHA-256")
        mutate(lambda data: data.pop("metrics.json"), "archive members")

        def bad_row(data):
            name = "tau-0.5-steps-100/native/case.csv"
            lines = data[name].decode().splitlines()
            row = lines[1].split(",")
            row[2] = str(float(row[2]) + .01)
            lines[1] = ",".join(row)
            data[name] = ("\n".join(lines) + "\n").encode()

        def bad_config(data):
            name = "tau-0.5-steps-100/case.json"
            obj = json.loads(data[name])
            obj["modules"][1]["Rp"] = .3
            data[name] = json.dumps(obj).encode()

        def bad_metrics(data):
            name = "metrics.json"
            obj = json.loads(data[name])
            obj["results"][0]["max_discrete_error_mmHg"] = 1e-5
            data[name] = json.dumps(obj).encode()

        def bad_balance(data):
            name = "tau-0.5-steps-100/native/case.json"
            obj = json.loads(data[name])
            obj["boundary_net_ml"] += 1
            data[name] = json.dumps(obj).encode()

        mutate(bad_row, "discrete equation")
        mutate(bad_config, "input differs")
        mutate(bad_metrics, "reported metric mismatch")
        mutate(bad_balance, "global balance")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -B test_audit.py ORIGINAL_UBUNTU_ZIP")
    main(Path(sys.argv[1]))
