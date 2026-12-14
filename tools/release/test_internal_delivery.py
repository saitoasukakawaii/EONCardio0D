"""Real OpenSSL CMS delivery tests. No solver, network, or persistent keys."""
import copy
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile

import internal_delivery as delivery


class InternalDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("EON_TEST_OPENSSL")
        cls.program = configured or shutil.which("openssl")
        if cls.program is None:
            raise unittest.SkipTest("OpenSSL is not installed")
        if configured and not Path(configured).is_file():
            raise RuntimeError("EON_TEST_OPENSSL is not an executable file")
        cls.keys_directory = tempfile.TemporaryDirectory(prefix="eon-cms-test-keys-")
        cls.addClassCleanup(cls.keys_directory.cleanup)
        cls.keys = Path(cls.keys_directory.name)
        for name in ("recipient", "wrong"):
            cls.openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=Temporary EON test",
                        "-keyout", cls.keys / (name + ".key"), "-out", cls.keys / (name + ".pem"))
        cls.openssl("pkey", "-in", cls.keys / "recipient.key", "-aes-256-cbc", "-passout", "pass:temporary-test-only",
                    "-out", cls.keys / "encrypted.key")

    @classmethod
    def openssl(cls, *args):
        result = subprocess.run([cls.program, *map(str, args)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if result.returncode:
            # Never put private material, arguments, or subprocess stderr into a
            # unittest assertion/CI traceback.
            raise RuntimeError("temporary OpenSSL test operation failed")
        return result.stdout

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="eon-internal-delivery-test-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.archive = self.work / "candidate.zip"
        self.receipt = self.work / "smoke.json"
        self.source = self.work / "source-lock.json"
        self.cert = self.keys / "recipient.pem"
        self.key = self.keys / "recipient.key"
        self.packet = self.work / "sealed"
        self.output = self.work / "restored.zip"
        self.make_candidate()

    def make_candidate(self, windows=False, extras=()):
        self.pins = {name: str(i) * 40 for i, name in enumerate(sorted(delivery.PINS), 1)}
        files = {"multiscale/multiscale_graph.py": b"synthetic compiler; never execute\n",
                 "multiscale/eon-multiscale" + (".exe" if windows else ""): b"synthetic runner\x00\r\n",
                 "build-environment.txt": b"synthetic package bytes\n",
                 "binary-preservation.dat": bytes(range(256)) + b"\x00\r\n\n\r\x1a"}
        if windows:
            files["runtime/python.exe"] = b"synthetic packaged interpreter\x00"
            files["EONCardio0D-GUI.exe"] = b"synthetic GUI; never execute"
            files["multiscale/NOTICE.txt"] = delivery.encode({"source_revisions": {
                "EONCardioCoupling": self.pins["coupling"], "EONCardio0D": self.pins["coupled_cardio0d"],
                "EONCardio1D": self.pins["coupled_cardio1d"]}}) + b"\nInternal test notice.\n"
        else:
            files["candidate-manifest.json"] = delivery.encode({"schema": "eon-linux-candidate.v1",
                "platform": "linux-x86_64-ubuntu-24.04", "source_revisions": self.pins,
                "redistribution": "not_reviewed_no_binary_publication",
                "files": {name: delivery.digest(raw) for name, raw in files.items()}})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in files.items():
                    archive.writestr("EONCardio0D/" + name, raw)
                for info, raw in extras:
                    archive.writestr(info, raw)
        provenance = {name: "a" * 64 for name in ("source_graph_sha256", "manifest_sha256", "completion_sha256")}
        provenance["runtime"] = {"compiler_sha256": delivery.digest(files["multiscale/multiscale_graph.py"])["sha256"],
            "runner_sha256": delivery.digest(files["multiscale/eon-multiscale" + (".exe" if windows else "")])["sha256"],
            "python_sha256": delivery.digest(files["runtime/python.exe"])["sha256"] if windows else "f" * 64}
        native = {"job_id": "a" * 32, "accepted_steps": 10, "max_interface_residual_m3": 1e-17,
                  "provenance": provenance}
        standalone = {name: {"completed": True, "samples": 8 if name == "zero_d" else 129,
                            "periodic_converged": True if name == "zero_d" else None,
                            "api_implied_native_exit_code": 0, "native_exit_code_observed": None}
                      for name in ("zero_d", "transient")}
        self.smoke = {"source_revisions": self.pins, "package": delivery.identity(self.archive), "standalone": standalone}
        if windows:
            self.smoke.update(format="eon-windows-mixed-smoke-receipt", schema_version=2, raw_fields_rows=220, **native)
            self.smoke["package"]["method"] = "extracted_from_hashed_private_snapshot"
        else:
            native["offline_reopen"] = "original_identity_and_independent_audit_matched_no_live_job_request"
            self.smoke.update(format="eon-linux-gui-candidate-smoke", schema_version=1,
                              platform="linux-x86_64-ubuntu-24.04", native=native,
                              candidate_manifest=delivery.digest(files["candidate-manifest.json"]),
                              redistribution="not_reviewed_no_binary_publication")
        self.lock = {"schema_version": 1, "scope": "native-candidate", "release_qualified": False, "source_revisions": self.pins}
        self.write_receipts()

    def write_receipts(self):
        self.receipt.write_bytes(delivery.encode(self.smoke))
        self.source.write_bytes(delivery.encode(self.lock))

    def seal(self, **kwargs):
        return delivery.seal(self.archive, self.receipt, self.source, self.cert, self.packet,
                             openssl=self.program, **kwargs)

    def unseal(self, **kwargs):
        return delivery.unseal(self.packet, self.key, self.output, openssl=self.program, **kwargs)

    def envelope(self):
        return delivery.parse((self.packet / "envelope.json").read_bytes())

    def write_envelope(self, value):
        (self.packet / "envelope.json").write_bytes(delivery.encode(value))

    def reject_seal(self):
        with self.assertRaises((delivery.DeliveryError, OSError, zipfile.BadZipFile)):
            self.seal()
        self.assertFalse(self.packet.exists())
        self.assertEqual(list(self.work.glob(".eon-seal-*")), [])

    def reject_unseal(self, regex=None, **kwargs):
        with self.assertRaisesRegex(delivery.DeliveryError, regex or "."):
            self.unseal(**kwargs)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.work.glob(".eon-unseal-*")), [])

    def test_real_cms_roundtrip_preserves_every_original_zip_byte(self):
        result = self.seal()
        self.assertEqual({p.name for p in self.packet.iterdir()}, delivery.FILES)
        envelope = self.envelope()
        self.assertEqual(envelope["algorithm"], delivery.ALGORITHM)
        self.assertFalse(envelope["release_qualified"])
        self.assertFalse(envelope["publisher_authenticated"])
        self.assertEqual(delivery.unembed(envelope["smoke_receipt"]), self.receipt.read_bytes())
        self.assertEqual(delivery.unembed(envelope["source_lock_receipt"]), self.source.read_bytes())
        for path in self.packet.iterdir():
            self.assertNotIn(b"PRIVATE KEY", path.read_bytes())
        unsealed = self.unseal(envelope_sha256=result["envelope"]["sha256"])
        self.assertEqual(unsealed["package"], result["package"])
        self.assertEqual(self.output.read_bytes(), self.archive.read_bytes())
        self.assertEqual(list(self.work.glob(".eon-*-*")), [])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)

    def test_real_windows_format_roundtrip_checks_embedded_native_pins_and_python(self):
        self.make_candidate(windows=True)
        self.seal()
        self.unseal()
        self.assertEqual(self.output.read_bytes(), self.archive.read_bytes())
        self.assertEqual(self.envelope()["platform"], "windows-x64")

    def test_encrypted_local_private_key_and_file_passphrase(self):
        self.seal()
        self.key = self.keys / "encrypted.key"
        password = self.work / "local-password"
        password.write_bytes(b"temporary-test-only\n")
        self.unseal(passphrase_file=password)
        self.assertEqual(self.output.read_bytes(), self.archive.read_bytes())

    def test_wrong_private_key_leaves_no_plaintext_or_output(self):
        self.seal()
        self.key = self.keys / "wrong.key"
        self.reject_unseal("decryption/authentication")

    def test_ciphertext_digest_tamper_is_rejected(self):
        self.seal()
        path = self.packet / "candidate.cms"
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
        self.reject_unseal("ciphertext identity")

    def test_changed_ciphertext_and_recomputed_outer_hash_still_fails_gcm(self):
        self.seal()
        envelope = self.envelope()
        path = self.packet / "candidate.cms"
        offset = delivery.cms_profile(path, envelope["package"]["bytes"])["ciphertext_offset"]
        raw = bytearray(path.read_bytes())
        raw[offset + 9] ^= 1
        path.write_bytes(raw)
        envelope["ciphertext"].update(delivery.identity(path))
        self.write_envelope(envelope)
        self.reject_unseal("decryption/authentication")

    def test_changed_authentication_tag_and_recomputed_outer_hash_still_fails_gcm(self):
        self.seal()
        envelope = self.envelope()
        path = self.packet / "candidate.cms"
        offset = delivery.cms_profile(path, envelope["package"]["bytes"])["tag_offset"]
        raw = bytearray(path.read_bytes())
        raw[offset] ^= 1
        path.write_bytes(raw)
        envelope["ciphertext"].update(delivery.identity(path))
        self.write_envelope(envelope)
        self.reject_unseal("decryption/authentication")

    def test_valid_but_unauthenticated_cbc_cms_cannot_replace_gcm(self):
        self.seal()
        path = self.packet / "candidate.cms"
        self.openssl("cms", "-encrypt", "-binary", "-aes-256-cbc", "-in", self.archive, "-out", path,
                     "-outform", "DER", "-recip", self.cert, "-keyopt", "rsa_padding_mode:oaep",
                     "-keyopt", "rsa_oaep_md:sha256", "-keyopt", "rsa_mgf1_md:sha256")
        envelope = self.envelope()
        envelope["ciphertext"].update(delivery.identity(path))
        self.write_envelope(envelope)
        self.reject_unseal("algorithm profile")

    def test_valid_gcm_with_oaep_sha1_cannot_replace_sha256_profile(self):
        self.seal()
        path = self.packet / "candidate.cms"
        self.openssl("cms", "-encrypt", "-binary", "-aes-256-gcm", "-in", self.archive, "-out", path,
                     "-outform", "DER", "-recip", self.cert, "-keyopt", "rsa_padding_mode:oaep")
        envelope = self.envelope()
        envelope["ciphertext"].update(delivery.identity(path))
        self.write_envelope(envelope)
        self.reject_unseal("OAEP")

    def test_authenticated_wrong_plaintext_identity_is_never_published(self):
        self.seal()
        envelope = self.envelope()
        self.smoke["package"]["sha256"] = "b" * 64
        envelope["package"]["sha256"] = "b" * 64
        envelope["smoke_receipt"] = delivery.embedded(delivery.encode(self.smoke))
        self.write_envelope(envelope)
        self.reject_unseal("decrypted candidate identity")

    def test_trusted_envelope_hash_is_checked_before_decryption(self):
        self.seal()
        self.reject_unseal("trusted envelope hash", envelope_sha256="0" * 64)

    def test_receipt_hash_size_or_runtime_mismatch_blocks_seal(self):
        original = copy.deepcopy(self.smoke)
        for mutation in ("sha", "bytes", "runtime"):
            with self.subTest(mutation=mutation):
                self.smoke = copy.deepcopy(original)
                if mutation == "sha":
                    self.smoke["package"]["sha256"] = "c" * 64
                elif mutation == "bytes":
                    self.smoke["package"]["bytes"] += 1
                else:
                    self.smoke["native"]["provenance"]["runtime"]["runner_sha256"] = "c" * 64
                self.write_receipts()
                self.reject_seal()

    def test_source_lock_mismatch_and_package_source_mismatch_block_seal(self):
        self.lock["source_revisions"] = dict(self.pins, coupling="a" * 40)
        self.write_receipts()
        self.reject_seal()
        self.smoke["source_revisions"] = dict(self.lock["source_revisions"])
        self.write_receipts()
        self.reject_seal()

    def test_failed_or_unconverged_standalone_is_not_success(self):
        original = copy.deepcopy(self.smoke)
        for kind, field, value in (("zero_d", "completed", False), ("zero_d", "periodic_converged", False),
                                  ("zero_d", "api_implied_native_exit_code", 2), ("transient", "periodic_converged", True)):
            with self.subTest(kind=kind, field=field):
                self.smoke = copy.deepcopy(original)
                self.smoke["standalone"][kind][field] = value
                self.write_receipts()
                self.reject_seal()

    def test_duplicate_keys_nonfinite_and_invalid_hash_types_are_rejected(self):
        original = self.receipt.read_bytes()
        for raw in (b'{"format":1,"format":2}', b'{"number":NaN}', b'{"number":1e999}'):
            with self.subTest(raw=raw):
                self.receipt.write_bytes(raw)
                self.reject_seal()
        self.receipt.write_bytes(original)
        for value in (True, -1, 0, 1.5, "123"):
            with self.subTest(size=value):
                self.smoke["package"]["bytes"] = value
                self.write_receipts()
                self.reject_seal()

    def test_private_key_appended_to_certificate_is_never_copied(self):
        self.cert = self.work / "bad-certificate.pem"
        self.cert.write_bytes((self.keys / "recipient.pem").read_bytes() + self.key.read_bytes())
        self.reject_seal()

    def test_seal_never_overwrites_existing_directory_or_file(self):
        self.packet.mkdir()
        sentinel = self.packet / "preserved"
        sentinel.write_bytes(b"untouched")
        with self.assertRaisesRegex(delivery.DeliveryError, "already exists"):
            self.seal()
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        sentinel.unlink()
        self.packet.rmdir()
        self.packet.write_bytes(b"untouched file")
        with self.assertRaisesRegex(delivery.DeliveryError, "already exists"):
            self.seal()
        self.assertEqual(self.packet.read_bytes(), b"untouched file")

    def test_unseal_never_overwrites_existing_output(self):
        self.seal()
        self.output.write_bytes(b"preserve this file")
        with self.assertRaisesRegex(delivery.DeliveryError, "already exists"):
            self.unseal()
        self.assertEqual(self.output.read_bytes(), b"preserve this file")

    def test_atomic_publication_refuses_output_created_during_decryption(self):
        self.seal()
        original = delivery.run
        def raced_run(program, args, purpose, **kwargs):
            result = original(program, args, purpose, **kwargs)
            if purpose == "CMS decryption/authentication":
                self.output.write_bytes(b"concurrent destination")
            return result
        with mock.patch.object(delivery, "run", side_effect=raced_run):
            with self.assertRaises(FileExistsError):
                self.unseal()
        self.assertEqual(self.output.read_bytes(), b"concurrent destination")
        self.assertEqual(list(self.work.glob(".eon-unseal-*")), [])

    def test_malicious_envelope_file_name_and_extra_file_are_rejected(self):
        self.seal()
        envelope = self.envelope()
        envelope["ciphertext"]["file"] = "../candidate.zip"
        self.write_envelope(envelope)
        self.reject_unseal("fixed envelope members")
        envelope["ciphertext"]["file"] = "candidate.cms"
        self.write_envelope(envelope)
        (self.packet / "unexpected").write_bytes(b"not part of delivery")
        self.reject_unseal("exactly three")

    def test_zip_traversal_duplicate_alias_and_nonregular_members_are_rejected(self):
        link = zipfile.ZipInfo("EONCardio0D/symlink")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in ("EONCardio0D/../escape", "EONCardio0D/CON.txt", "EONCardio0D/MULTISCALE/other",
                     "EONCardio0D/multiscale/multiscale_graph.py", link):
            with self.subTest(name=str(name)):
                self.make_candidate(extras=[(name, b"bad")])
                self.reject_seal()

    def test_symlink_input_and_output_parent_are_rejected(self):
        link = self.work / "linked-input.zip"
        try:
            link.symlink_to(self.archive)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable on this runner")
        self.archive = link
        self.reject_seal()
        self.archive = self.work / "candidate.zip"
        self.make_candidate()
        linked_dir = self.work / "linked-parent"
        linked_dir.symlink_to(self.work, target_is_directory=True)
        self.packet = linked_dir / "output"
        self.reject_seal()

    @unittest.skipIf(os.name == "nt", "POSIX FIFO type guard")
    def test_nonregular_input_rejected_without_blocking(self):
        fifo = self.work / "fifo"
        os.mkfifo(fifo)
        self.archive = fifo
        self.reject_seal()

    def test_package_budget_is_enforced_before_openssl(self):
        with mock.patch.object(delivery, "PACKAGE_LIMIT", 32):
            self.reject_seal()

    def test_relative_parent_traversal_output_is_rejected(self):
        self.packet = self.work / "unused" / ".." / "escaped"
        self.reject_seal()

    def test_cli_explicit_openssl_and_machine_readable_receipt(self):
        script = Path(delivery.__file__)
        command = [sys.executable, "-B", str(script), "--openssl", self.program]
        seal = subprocess.run([*command, "--seal", str(self.archive), "--receipt", str(self.receipt),
                               "--source-lock-receipt", str(self.source), "--certificate", str(self.cert),
                               "--output", str(self.packet)], capture_output=True, timeout=30)
        self.assertEqual(seal.returncode, 0, seal.stderr.decode())
        result = json.loads(seal.stdout)
        unseal = subprocess.run([*command, "--unseal", str(self.packet), "--private-key", str(self.key),
                                 "--envelope-sha256", result["envelope"]["sha256"], "--output", str(self.output)],
                                capture_output=True, timeout=30)
        self.assertEqual(unseal.returncode, 0, unseal.stderr.decode())
        self.assertEqual(self.output.read_bytes(), self.archive.read_bytes())
        self.assertNotIn(b"PRIVATE KEY", seal.stdout + seal.stderr + unseal.stdout + unseal.stderr)

if __name__ == "__main__":
    unittest.main()
