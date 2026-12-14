"""Bind a Windows smoke receipt to the exact candidate ZIP used for execution."""
import hashlib
import json
from pathlib import Path
import re
import stat
import tempfile
import unicodedata
import zipfile

PACKAGE_LIMIT = 256 * 1024 * 1024
EXPANDED_LIMIT = 1024 * 1024 * 1024
MEMBER_LIMIT = 20000
ROOT = "EONCardio0D"
METHOD = "extracted_from_hashed_private_snapshot"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def snapshot_package(source, target, limit=PACKAGE_LIMIT):
    digest = hashlib.sha256()
    size = 0
    with Path(source).open("rb") as src, Path(target).open("xb") as dst:
        while chunk := src.read(1024 * 1024):
            size += len(chunk)
            require(size <= limit, "package exceeds compressed byte budget")
            digest.update(chunk)
            dst.write(chunk)
    require(size > 0, "empty package")
    return {"sha256": digest.hexdigest(), "bytes": size, "method": METHOD}


def member_parts(info):
    name = info.filename
    require(name == info.orig_filename and "\\" not in name, "invalid ZIP member name")
    parts = tuple(name.rstrip("/").split("/"))
    require(parts[0] == ROOT and len(parts) <= 32 and len(name) <= 240, "unexpected package root or path length")
    for p in parts:
        require(p not in ("", ".", "..") and not p.endswith((" ", ".")) and
                not any(ord(c) < 32 or c in '<>:"|?*' for c in p), "unsafe ZIP path")
        require(not re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])",
                                 p.split(".", 1)[0].rstrip().upper()), "reserved Windows device path")
    mode = stat.S_IFMT(info.external_attr >> 16)
    expected = stat.S_IFDIR if info.is_dir() else stat.S_IFREG
    require(mode in (0, expected) and not (info.external_attr & 0x400), "nonregular ZIP member")
    require(not (info.flag_bits & 1) and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            "encrypted or unsupported ZIP member")
    require(not info.is_dir() or info.file_size == 0, "directory with data")
    return parts


def extract_snapshot(archive, destination, expanded_limit=EXPANDED_LIMIT, member_limit=MEMBER_LIMIT):
    destination = Path(destination)
    destination.mkdir(exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        require(0 < len(infos) <= member_limit, "ZIP member count exceeds budget")
        require(sum(i.file_size for i in infos) <= expanded_limit, "ZIP exceeds expanded byte budget")
        tree, explicit, entries = {}, set(), []
        for info in infos:
            parts = member_parts(info)
            require(len(parts) > 1 or info.is_dir(), "package root must be a directory")
            for n in range(1, len(parts) + 1):
                prefix = parts[:n]
                key = tuple(unicodedata.normalize("NFC", p).casefold() for p in prefix)
                directory = n < len(parts) or info.is_dir()
                previous = tree.setdefault(key, (prefix, directory))
                require(previous == (prefix, directory), "ZIP path alias or file/directory conflict")
            require(key not in explicit, "duplicate ZIP member")
            explicit.add(key)
            entries.append((info, parts))
        executable = (ROOT, "EONCardio0D-GUI.exe")
        require(any(parts == executable and not info.is_dir() for info, parts in entries), "missing GUI executable")
        for info, parts in entries:
            target = destination.joinpath(*parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            count = 0
            with z.open(info) as src, target.open("xb") as dst:
                while chunk := src.read(1024 * 1024):
                    count += len(chunk)
                    require(count <= info.file_size, "ZIP member exceeded declared size")
                    dst.write(chunk)
            require(count == info.file_size, "ZIP member size mismatch")
    return destination / ROOT


def run_bound_smoke(package, smoke, evidence_path=None):
    """Execute only a trusted candidate, using a private copy of its exact bytes."""
    if evidence_path is not None:
        evidence_path = Path(evidence_path)
        require(not evidence_path.exists() and evidence_path.resolve() != Path(package).resolve(),
                "receipt destination already exists or aliases package")
    with tempfile.TemporaryDirectory(prefix="eon-package-") as directory:
        work = Path(directory)
        archive = work / "candidate.zip"
        identity = snapshot_package(package, archive)
        bundle = extract_snapshot(archive, work / "unpacked")
        report = smoke(bundle)
        require(isinstance(report, dict) and report.get("format") == "eon-windows-mixed-smoke-receipt" and
                "package" not in report and "schema_version" not in report, "invalid smoke callback receipt")
        bound = dict(report, schema_version=2, package=identity)
        if evidence_path is not None:
            with evidence_path.open("x", encoding="utf-8") as stream:
                json.dump(bound, stream, indent=2)
                stream.write("\n")
        return bound
