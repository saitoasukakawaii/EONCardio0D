"""Seal an accepted internal candidate using OpenSSL CMS; never publish a release.

The public envelope is an audit binding, not a publisher signature. CMS authenticates
the encrypted content for its recipient; anyone holding that public certificate can
create another envelope. Keep the envelope hash from the trusted CI handoff separately.
All cryptographic operations are delegated to OpenSSL. No solver or network is used.
"""
import argparse
import base64
import binascii
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile


PACKAGE_LIMIT = 256 * 1024 * 1024
CMS_LIMIT = PACKAGE_LIMIT + 1024 * 1024
EXPANDED_LIMIT = 1024 * 1024 * 1024
JSON_LIMIT = 4 * 1024 * 1024
RECEIPT_LIMIT = 1024 * 1024
CERT_LIMIT = 65536
PINS = {"gui_cardio0d", "coupling", "coupled_cardio0d", "coupled_cardio1d"}
FILES = {"candidate.cms", "recipient.pem", "envelope.json"}
ALGORITHM = {"container": "CMS AuthEnvelopedData", "encoding": "DER",
             "content_encryption": "AES-256-GCM", "tag_bytes": 16,
             "key_transport": "RSA-OAEP", "oaep_digest": "SHA256", "mgf1_digest": "SHA256"}


class DeliveryError(ValueError):
    """An invalid candidate, envelope, or delivery operation."""


def require(ok, message):
    if not ok:
        raise DeliveryError(message)


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "duplicate JSON key")
        value[key] = item
    return value


def finite(value):
    result = float(value)
    require(math.isfinite(result), "nonfinite JSON number")
    return result


def decoder():
    def invalid(_):
        raise DeliveryError("nonfinite JSON constant")
    return json.JSONDecoder(object_pairs_hook=unique, parse_float=finite, parse_constant=invalid)


def parse(raw):
    try:
        return decoder().decode(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise DeliveryError("invalid UTF-8 JSON") from error


def checked_path(value, *, new=False, directory=False):
    path = Path(value)
    require(".." not in path.parts, "parent traversal is not allowed")
    path = path.absolute()
    for item in reversed((path, *path.parents)):
        try:
            info = item.lstat()
        except FileNotFoundError:
            require(new and item == path, "path or parent does not exist")
            continue
        require(not stat.S_ISLNK(info.st_mode) and
                not (getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)),
                "symlinks and reparse points are not allowed")
        if item == path:
            require(not new, "output already exists")
            require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
                    "regular file or directory required")
        else:
            require(stat.S_ISDIR(info.st_mode), "non-directory path component")
    return path


def open_regular(path):
    path = checked_path(path)
    before = path.stat()
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                 getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        after = os.fstat(fd)
        require(stat.S_ISREG(after.st_mode) and (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino),
                "input changed while opening")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read(path, limit):
    with open_regular(path) as stream:
        require(os.fstat(stream.fileno()).st_size <= limit, "file exceeds byte budget")
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, "empty or oversized file")
    return raw


def digest(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def identity(path, limit=CMS_LIMIT):
    h, size = hashlib.sha256(), 0
    with open_regular(path) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            require(size <= limit, "file exceeds byte budget")
            h.update(block)
    require(size > 0, "empty file")
    return {"sha256": h.hexdigest(), "bytes": size}


def snapshot(source, target, limit):
    h, size = hashlib.sha256(), 0
    with open_regular(source) as src, target.open("xb") as dst:
        os.chmod(target, 0o600)
        for block in iter(lambda: src.read(1024 * 1024), b""):
            size += len(block)
            require(size <= limit, "file exceeds byte budget")
            h.update(block)
            dst.write(block)
    require(size > 0, "empty file")
    return {"sha256": h.hexdigest(), "bytes": size}


def check_identity(value, limit, *, empty=False):
    require(isinstance(value, dict) and set(value) == {"sha256", "bytes"} and
            isinstance(value["sha256"], str) and re.fullmatch("[0-9a-f]{64}", value["sha256"]) and
            type(value["bytes"]) is int and (0 if empty else 1) <= value["bytes"] <= limit,
            "invalid file identity")
    return value


def pins(value):
    require(isinstance(value, dict) and set(value) == PINS and all(
        isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha) for sha in value.values()),
        "four full source revisions required")
    return value


def receipts(smoke_raw, lock_raw, package):
    smoke, lock = parse(smoke_raw), parse(lock_raw)
    require(isinstance(lock, dict) and type(lock.get("schema_version")) is int and lock["schema_version"] == 1 and
            lock.get("scope") == "native-candidate" and lock.get("release_qualified") is False,
            "full source-lock receipt required; release qualification remains false")
    sources = pins(lock.get("source_revisions"))
    require(isinstance(smoke, dict) and smoke.get("source_revisions") == sources, "smoke/source-lock revision mismatch")
    declared = smoke.get("package")
    require(isinstance(declared, dict), "smoke package identity required")
    check_identity({key: declared.get(key) for key in ("sha256", "bytes")}, PACKAGE_LIMIT)
    require({key: declared[key] for key in ("sha256", "bytes")} == package, "smoke package identity mismatch")
    if smoke.get("format") == "eon-linux-gui-candidate-smoke":
        require(type(smoke.get("schema_version")) is int and smoke["schema_version"] == 1 and
                smoke.get("platform") == "linux-x86_64-ubuntu-24.04" and
                smoke.get("redistribution") == "not_reviewed_no_binary_publication", "invalid Linux smoke receipt")
        platform, native = smoke["platform"], smoke.get("native")
        require(isinstance(native, dict) and native.get("offline_reopen") ==
                "original_identity_and_independent_audit_matched_no_live_job_request", "successful Linux offline smoke required")
        check_identity(smoke.get("candidate_manifest"), JSON_LIMIT)
    else:
        require(smoke.get("format") == "eon-windows-mixed-smoke-receipt" and
                type(smoke.get("schema_version")) is int and smoke["schema_version"] == 2 and
                declared.get("method") == "extracted_from_hashed_private_snapshot", "unsupported smoke receipt")
        platform, native = "windows-x64", smoke
        require(type(native.get("raw_fields_rows")) is int and native["raw_fields_rows"] > 0, "Windows raw-field smoke required")
    require(isinstance(native.get("job_id"), str) and re.fullmatch("[0-9a-f]{32}", native["job_id"]) and
            type(native.get("accepted_steps")) is int and native["accepted_steps"] > 0 and
            type(native.get("max_interface_residual_m3")) in (int, float) and
            math.isfinite(native["max_interface_residual_m3"]) and native["max_interface_residual_m3"] >= 0,
            "successful native smoke required")
    provenance = native.get("provenance")
    require(isinstance(provenance, dict), "native provenance required")
    for key in ("source_graph_sha256", "manifest_sha256", "completion_sha256"):
        require(isinstance(provenance.get(key), str) and re.fullmatch("[0-9a-f]{64}", provenance[key]), "invalid native provenance")
    runtime = provenance.get("runtime")
    require(isinstance(runtime, dict) and set(runtime) == {"compiler_sha256", "runner_sha256", "python_sha256"} and
            all(isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha) for sha in runtime.values()), "invalid runtime provenance")
    standalone = smoke.get("standalone")
    require(isinstance(standalone, dict), "standalone smoke required")
    for name in ("zero_d", "transient"):
        item = standalone.get(name)
        require(isinstance(item, dict) and item.get("completed") is True and
                type(item.get("samples")) is int and item["samples"] > 0 and
                type(item.get("api_implied_native_exit_code")) is int and item["api_implied_native_exit_code"] == 0 and
                (item.get("native_exit_code_observed") is None or
                 (type(item["native_exit_code_observed"]) is int and item["native_exit_code_observed"] == 0)),
                "successful standalone smoke required")
    require(standalone["zero_d"].get("periodic_converged") is True and
            standalone["transient"].get("periodic_converged") is None,
            "standalone completion/convergence semantics mismatch")
    return platform, sources, smoke, runtime


def zip_inventory(path):
    """Read all members with bounded streaming; never extract executable files."""
    inventory, metadata, tree, explicit = {}, {}, {}, set()
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        require(0 < len(entries) <= 20000 and sum(item.file_size for item in entries) <= EXPANDED_LIMIT,
                "candidate expanded/member budget exceeded")
        for item in entries:
            name = item.filename
            parts = name.rstrip("/").split("/")
            require(name == item.orig_filename and "\\" not in name and parts[0] == "EONCardio0D" and
                    len(parts) <= 32 and len(name) <= 240 and (len(parts) > 1 or item.is_dir()), "invalid ZIP member path")
            for part in parts:
                require(part not in ("", ".", "..") and not part.endswith((" ", ".")) and
                        not any(ord(c) < 32 or c in '<>:"|?*' for c in part) and
                        not re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])", part.split(".", 1)[0].upper()),
                        "unsafe ZIP member path")
            for count in range(1, len(parts) + 1):
                prefix = tuple(parts[:count])
                key = tuple(unicodedata.normalize("NFC", p).casefold() for p in prefix)
                current = (prefix, count < len(parts) or item.is_dir())
                require(tree.setdefault(key, current) == current, "ZIP alias or file/directory conflict")
            require(key not in explicit, "duplicate ZIP member")
            explicit.add(key)
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(mode in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG) and not (item.external_attr & 0x400) and
                    not item.flag_bits & 1 and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), "nonregular or unsupported ZIP member")
            if item.is_dir():
                require(item.file_size == 0, "ZIP directory contains data")
                continue
            relative, h, size = "/".join(parts[1:]), hashlib.sha256(), 0
            keep = relative in {"candidate-manifest.json", "multiscale/NOTICE.txt"}
            require(not keep or item.file_size <= JSON_LIMIT, "candidate metadata exceeds byte budget")
            raw = bytearray()
            with archive.open(item) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(block)
                    require(size <= item.file_size, "ZIP member exceeded declared size")
                    h.update(block)
                    if keep:
                        raw.extend(block)
            require(size == item.file_size, "ZIP member size mismatch")
            inventory[relative] = {"sha256": h.hexdigest(), "bytes": size}
            if keep:
                metadata[relative] = bytes(raw)
    return inventory, metadata


def candidate(path, smoke_raw, lock_raw, package):
    platform, sources, smoke, runtime = receipts(smoke_raw, lock_raw, package)
    files, metadata = zip_inventory(path)
    if platform == "windows-x64":
        require("EONCardio0D-GUI.exe" in files and "multiscale/NOTICE.txt" in metadata, "Windows candidate members missing")
        try:
            notice, _ = decoder().raw_decode(metadata["multiscale/NOTICE.txt"].decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise DeliveryError("invalid Windows source notice") from error
        require(isinstance(notice, dict) and notice.get("source_revisions") == {
            "EONCardioCoupling": sources["coupling"], "EONCardio0D": sources["coupled_cardio0d"],
            "EONCardio1D": sources["coupled_cardio1d"]}, "Windows package/source revision mismatch")
    else:
        raw = metadata.get("candidate-manifest.json")
        require(raw is not None and digest(raw) == smoke["candidate_manifest"], "Linux candidate manifest identity mismatch")
        manifest = parse(raw)
        require(isinstance(manifest, dict) and isinstance(manifest.get("files"), dict), "Linux candidate file inventory required")
        for item in manifest["files"].values():
            check_identity(item, EXPANDED_LIMIT, empty=True)
        require(isinstance(manifest, dict) and manifest.get("schema") == "eon-linux-candidate.v1" and
                manifest.get("platform") == platform and manifest.get("source_revisions") == sources and
                manifest.get("redistribution") == "not_reviewed_no_binary_publication" and
                manifest.get("files") == {name: item for name, item in files.items() if name != "candidate-manifest.json"},
                "Linux package manifest/source mismatch")
    expected = {"compiler_sha256": "multiscale/multiscale_graph.py",
                "runner_sha256": "multiscale/eon-multiscale" + (".exe" if platform == "windows-x64" else "")}
    if platform == "windows-x64":
        expected["python_sha256"] = "runtime/python.exe"
    for key, member in expected.items():
        require(member in files and files[member]["bytes"] > 0 and files[member]["sha256"] == runtime[key],
                "candidate/smoke runtime identity mismatch")
    return platform, sources


def openssl_program(value=None):
    program = str(value) if value is not None else shutil.which("openssl")
    require(program is not None, "OpenSSL is required (use --openssl)")
    return str(checked_path(program))


def run(program, args, purpose, *, input_bytes=None):
    try:
        result = subprocess.run([program, *map(str, args)], input=input_bytes, capture_output=True, timeout=120,
                                stdin=subprocess.DEVNULL if input_bytes is None else None)
    except (OSError, subprocess.SubprocessError):
        raise DeliveryError("OpenSSL " + purpose + " failed") from None
    # Never echo OpenSSL input, private paths, passphrases, arguments, or stderr.
    require(result.returncode == 0, "OpenSSL " + purpose + " failed")
    require(len(result.stdout) <= CERT_LIMIT, "unexpected OpenSSL output size")
    return result.stdout


def certificate(raw, work, program):
    require(len(raw) <= CERT_LIMIT and re.fullmatch(
        rb"\s*-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*", raw),
        "one public X.509 PEM certificate required; extra material is forbidden")
    original, canonical, der = work / "public-input.pem", work / "recipient.pem", work / "certificate.der"
    original.write_bytes(raw)
    run(program, ["x509", "-in", original, "-out", canonical, "-outform", "PEM"], "certificate validation")
    run(program, ["x509", "-in", canonical, "-out", der, "-outform", "DER"], "certificate conversion")
    public = run(program, ["x509", "-in", canonical, "-pubkey", "-noout"], "public-key extraction")
    description = run(program, ["rsa", "-pubin", "-text", "-noout"], "RSA recipient validation", input_bytes=public)
    match = re.search(rb"Public-Key: \((\d+) bit\)", description)
    require(match is not None and 2048 <= int(match[1]) <= 8192, "RSA recipient must have 2048 to 8192 bits")
    return canonical, identity(der, CERT_LIMIT)


def cms_profile(path, plaintext_bytes):
    """Inspect DER framing/algorithm identifiers only; OpenSSL does all crypto.

    Accept the deliberately narrow non-streaming, single RSA recipient profile
    emitted below. Skip encrypted bytes by seeking, so inspecting a 256 MiB CMS
    cannot print, decode, or allocate its content as an ASN.1 text dump.
    """
    with open_regular(path) as stream:
        total = os.fstat(stream.fileno()).st_size
        require(0 < total <= CMS_LIMIT, "CMS byte budget exceeded")

        def tlv(offset, bound):
            stream.seek(offset)
            header = stream.read(2)
            require(len(header) == 2 and header[0] & 31 != 31, "invalid CMS DER header")
            length = header[1]
            if length & 128:
                count = length & 127
                require(1 <= count <= 4, "indefinite or excessive CMS DER length")
                raw = stream.read(count)
                require(len(raw) == count and raw[0] != 0, "noncanonical CMS DER length")
                length = int.from_bytes(raw, "big")
                require(length >= 128, "noncanonical CMS DER length")
            start = stream.tell()
            require(start + length <= bound, "truncated CMS DER value")
            return header[0], start, start + length

        def children(node, tag=0x30):
            require(node[0] == tag, "unexpected CMS DER structure")
            result, offset = [], node[1]
            while offset < node[2]:
                require(len(result) < 16, "excessive CMS DER fields")
                item = tlv(offset, node[2])
                result.append(item)
                offset = item[2]
            return result

        def value(node, tag):
            require(node[0] == tag and node[2] - node[1] <= CERT_LIMIT, "unexpected CMS DER value")
            stream.seek(node[1])
            return stream.read(node[2] - node[1])

        def oid(node, expected):
            require(value(node, 6) == bytes.fromhex(expected), "CMS algorithm profile mismatch")

        def sha256(node):
            fields = children(node)
            require(len(fields) in (1, 2), "invalid OAEP digest parameters")
            oid(fields[0], "608648016503040201")
            require(len(fields) == 1 or value(fields[1], 5) == b"", "invalid OAEP digest parameters")

        top = tlv(0, total)
        require(top[2] == total, "trailing CMS DER bytes")
        content = children(top)
        require(len(content) == 2, "invalid CMS ContentInfo")
        oid(content[0], "2a864886f70d0109100117")  # id-ct-authEnvelopedData
        explicit = children(content[1], 0xa0)
        require(len(explicit) == 1, "invalid CMS explicit content")
        body = children(explicit[0])
        require(len(body) == 4 and value(body[0], 2) == b"\x00", "unsupported CMS AuthEnvelopedData")
        recipients = children(body[1], 0x31)
        require(len(recipients) == 1, "one CMS recipient required")
        ktri = children(recipients[0])
        require(len(ktri) == 4 and value(ktri[0], 2) == b"\x00" and ktri[1][0] == 0x30 and
                ktri[3][0] == 4 and 256 <= ktri[3][2] - ktri[3][1] <= 1024, "unsupported CMS recipient")
        key_algorithm = children(ktri[2])
        require(len(key_algorithm) == 2, "RSA-OAEP parameters required")
        oid(key_algorithm[0], "2a864886f70d010107")
        oaep = children(key_algorithm[1])
        require(len(oaep) in (2, 3), "explicit OAEP SHA256/MGF1 parameters required")
        hash_arg, mgf_arg = children(oaep[0], 0xa0), children(oaep[1], 0xa1)
        require(len(hash_arg) == len(mgf_arg) == 1, "invalid OAEP parameters")
        sha256(hash_arg[0])
        mgf = children(mgf_arg[0])
        require(len(mgf) == 2, "invalid OAEP MGF1 parameters")
        oid(mgf[0], "2a864886f70d010108")
        sha256(mgf[1])
        if len(oaep) == 3:
            source_arg = children(oaep[2], 0xa2)
            require(len(source_arg) == 1, "invalid OAEP source")
            source = children(source_arg[0])
            require(len(source) == 2, "invalid OAEP source")
            oid(source[0], "2a864886f70d010109")
            require(value(source[1], 4) == b"", "nonempty OAEP source")
        encrypted = children(body[2])
        require(len(encrypted) == 3, "invalid CMS encrypted content")
        oid(encrypted[0], "2a864886f70d010701")
        algorithm = children(encrypted[1])
        require(len(algorithm) == 2, "GCM parameters required")
        oid(algorithm[0], "60864801650304012e")
        params = children(algorithm[1])
        require(len(params) == 2 and len(value(params[0], 4)) == 12 and value(params[1], 2) == b"\x10",
                "GCM requires a 12-byte nonce and 16-byte authentication tag")
        require(encrypted[2][0] == 0x80 and encrypted[2][2] - encrypted[2][1] == plaintext_bytes and
                len(value(body[3], 4)) == 16, "CMS encrypted content/tag size mismatch")
        return {"ciphertext_offset": encrypted[2][1], "tag_offset": body[3][1]}


def embedded(raw):
    return dict(digest(raw), content_base64=base64.b64encode(raw).decode("ascii"))


def unembed(value):
    require(isinstance(value, dict) and set(value) == {"sha256", "bytes", "content_base64"} and
            isinstance(value["content_base64"], str) and len(value["content_base64"]) <= 4 * ((RECEIPT_LIMIT + 2) // 3),
            "invalid embedded receipt")
    expected = check_identity({key: value[key] for key in ("sha256", "bytes")}, RECEIPT_LIMIT)
    try:
        raw = base64.b64decode(value["content_base64"], validate=True)
    except (ValueError, binascii.Error):
        raise DeliveryError("invalid embedded receipt encoding") from None
    require(digest(raw) == expected, "embedded receipt identity mismatch")
    return raw


def seal(archive, receipt, source_lock_receipt, certificate_path, output, *, openssl=None):
    destination = checked_path(output, new=True)
    program = openssl_program(openssl)
    smoke_raw, lock_raw = read(receipt, RECEIPT_LIMIT), read(source_lock_receipt, RECEIPT_LIMIT)
    cert_raw = read(certificate_path, CERT_LIMIT)
    with tempfile.TemporaryDirectory(prefix=".eon-seal-", dir=destination.parent) as directory:
        work = Path(directory)
        package_path = work / "candidate.zip"
        package = snapshot(archive, package_path, PACKAGE_LIMIT)
        platform, sources = candidate(package_path, smoke_raw, lock_raw, package)
        cert, cert_der = certificate(cert_raw, work, program)
        cms = work / "candidate.cms"
        version = run(program, ["version"], "version query").decode("ascii").strip()
        require(re.match(r"OpenSSL [3-9]\.", version), "OpenSSL 3 or later required")
        run(program, ["cms", "-encrypt", "-binary", "-aes-256-gcm", "-in", package_path,
                      "-out", cms, "-outform", "DER", "-recip", cert,
                      "-keyopt", "rsa_padding_mode:oaep", "-keyopt", "rsa_oaep_md:sha256",
                      "-keyopt", "rsa_mgf1_md:sha256"], "CMS encryption")
        cms_profile(cms, package["bytes"])
        envelope = {"format": "eon-internal-candidate-envelope", "schema_version": 1,
                    "scope": "internal_research_candidate", "release_qualified": False, "publisher_authenticated": False,
                    "algorithm": dict(ALGORITHM), "platform": platform, "source_revisions": sources, "package": package,
                    "ciphertext": dict(identity(cms), file="candidate.cms"),
                    "recipient": dict(identity(cert, CERT_LIMIT), file="recipient.pem", certificate_der_sha256=cert_der["sha256"]),
                    "smoke_receipt": embedded(smoke_raw), "source_lock_receipt": embedded(lock_raw),
                    "openssl_version": version, "tool": identity(__file__, RECEIPT_LIMIT)}
        envelope_raw = encode(envelope)
        require(len(envelope_raw) <= JSON_LIMIT, "envelope exceeds byte budget")
        (work / "envelope.json").write_bytes(envelope_raw)
        # mkdir reserves a previously absent path. Publish only the fixed public
        # files; neither private snapshots nor partial plaintext can be uploaded.
        destination.mkdir(mode=0o700)
        try:
            for name in ("candidate.cms", "recipient.pem", "envelope.json"):
                os.link(work / name, destination / name)
        except BaseException:
            for name in FILES:
                (destination / name).unlink(missing_ok=True)
            destination.rmdir()
            raise
    return {"envelope": digest(envelope_raw), "package": package, "ciphertext": envelope["ciphertext"],
            "source_revisions": sources, "release_qualified": False, "publisher_authenticated": False}


def unseal(sealed_directory, private_key, output, *, passphrase_file=None, openssl=None, envelope_sha256=None):
    source = checked_path(sealed_directory, directory=True)
    destination = checked_path(output, new=True)
    require({item.name for item in source.iterdir()} == FILES, "sealed directory must contain exactly three fixed files")
    raw = read(source / "envelope.json", JSON_LIMIT)
    if envelope_sha256 is not None:
        require(isinstance(envelope_sha256, str) and re.fullmatch("[0-9a-f]{64}", envelope_sha256) and
                hashlib.sha256(raw).hexdigest() == envelope_sha256, "trusted envelope hash mismatch")
    envelope = parse(raw)
    expected_fields = {"format", "schema_version", "scope", "release_qualified", "publisher_authenticated", "algorithm",
                       "platform", "source_revisions", "package", "ciphertext", "recipient", "smoke_receipt",
                       "source_lock_receipt", "openssl_version", "tool"}
    require(isinstance(envelope, dict) and set(envelope) == expected_fields and
            envelope["format"] == "eon-internal-candidate-envelope" and type(envelope["schema_version"]) is int and
            envelope["schema_version"] == 1 and envelope["scope"] == "internal_research_candidate" and
            envelope["release_qualified"] is False and envelope["publisher_authenticated"] is False and
            envelope["algorithm"] == ALGORITHM and isinstance(envelope["openssl_version"], str), "invalid internal envelope")
    check_identity(envelope["tool"], RECEIPT_LIMIT)
    package = check_identity(envelope["package"], PACKAGE_LIMIT)
    ciphertext, recipient = envelope["ciphertext"], envelope["recipient"]
    require(isinstance(ciphertext, dict) and set(ciphertext) == {"file", "sha256", "bytes"} and ciphertext["file"] == "candidate.cms" and
            isinstance(recipient, dict) and set(recipient) == {"file", "sha256", "bytes", "certificate_der_sha256"} and
            recipient["file"] == "recipient.pem" and isinstance(recipient["certificate_der_sha256"], str) and
            re.fullmatch("[0-9a-f]{64}", recipient["certificate_der_sha256"]), "invalid fixed envelope members")
    cms_id = check_identity({key: ciphertext[key] for key in ("sha256", "bytes")}, CMS_LIMIT)
    cert_id = check_identity({key: recipient[key] for key in ("sha256", "bytes")}, CERT_LIMIT)
    smoke_raw, lock_raw = unembed(envelope["smoke_receipt"]), unembed(envelope["source_lock_receipt"])
    platform, sources, _, _ = receipts(smoke_raw, lock_raw, package)
    require(platform == envelope["platform"] and sources == envelope["source_revisions"], "envelope/source binding mismatch")
    cert_raw = read(source / "recipient.pem", CERT_LIMIT)
    require(digest(cert_raw) == cert_id, "public certificate identity mismatch")
    program = openssl_program(openssl)
    with tempfile.TemporaryDirectory(prefix=".eon-unseal-", dir=destination.parent) as directory:
        work = Path(directory)
        cms = work / "candidate.cms"
        require(snapshot(source / "candidate.cms", cms, CMS_LIMIT) == cms_id, "ciphertext identity mismatch")
        cms_profile(cms, package["bytes"])
        cert, cert_der = certificate(cert_raw, work, program)
        require(cert_der["sha256"] == recipient["certificate_der_sha256"], "certificate DER identity mismatch")
        key = work / "private-key.pem"
        snapshot(private_key, key, RECEIPT_LIMIT)
        passin = "pass:"
        if passphrase_file is not None:
            password = work / "passphrase"
            snapshot(passphrase_file, password, CERT_LIMIT)
            passin = "file:" + str(password)
        plaintext = work / "candidate.zip"
        with plaintext.open("xb"):
            os.chmod(plaintext, 0o600)
        run(program, ["cms", "-decrypt", "-binary", "-inform", "DER", "-in", cms,
                      "-recip", cert, "-inkey", key, "-passin", passin, "-out", plaintext], "CMS decryption/authentication")
        require(identity(plaintext, PACKAGE_LIMIT) == package, "decrypted candidate identity mismatch")
        candidate(plaintext, smoke_raw, lock_raw, package)
        # Atomic no-replace publication on the same filesystem, after GCM auth,
        # original byte identity, source pins and runtime receipt all pass.
        os.link(plaintext, destination)
    return {"package": package, "envelope": digest(raw), "source_revisions": sources,
            "release_qualified": False, "publisher_authenticated": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--seal", type=Path, metavar="CANDIDATE_ZIP")
    operation.add_argument("--unseal", type=Path, metavar="SEALED_DIRECTORY")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--source-lock-receipt", type=Path)
    parser.add_argument("--certificate", type=Path)
    parser.add_argument("--private-key", type=Path)
    parser.add_argument("--passphrase-file", type=Path, help="Local file read by OpenSSL; never use in CI")
    parser.add_argument("--envelope-sha256", help="Expected envelope hash from the trusted CI handoff")
    parser.add_argument("--output", type=Path, required=True, help="New directory for seal; new ZIP file for unseal")
    parser.add_argument("--openssl", type=Path, help="Explicit OpenSSL 3+ executable (otherwise PATH)")
    args = parser.parse_args(argv)
    if args.seal is not None:
        if any(value is None for value in (args.receipt, args.source_lock_receipt, args.certificate)) or any(
                value is not None for value in (args.private_key, args.passphrase_file, args.envelope_sha256)):
            parser.error("seal requires receipt, source-lock-receipt and public certificate only")
    elif args.private_key is None or any(value is not None for value in (args.receipt, args.source_lock_receipt, args.certificate)):
        parser.error("unseal requires local private-key; seal-only arguments are forbidden")
    try:
        if args.seal is not None:
            result = seal(args.seal, args.receipt, args.source_lock_receipt, args.certificate, args.output, openssl=args.openssl)
        else:
            result = unseal(args.unseal, args.private_key, args.output, passphrase_file=args.passphrase_file,
                            openssl=args.openssl, envelope_sha256=args.envelope_sha256)
        print(encode(result).decode("utf-8"), end="")
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError):
        # CLI failure is intentionally generic: untrusted paths/crypto errors
        # must not echo a private key or passphrase into CI or a shared console.
        print("internal delivery rejected; no new candidate was published", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
