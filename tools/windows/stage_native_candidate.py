"""Build-candidate payload from a real UCRT64 native runner and its PE imports.

This stages only explicitly discovered non-system DLLs. It is not a license
approval or release publication. The candidate must pass relocated GUI smoke.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def imports(binary, objdump):
    result = subprocess.run([str(objdump), "-p", str(binary)], check=True,
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    require("pei-x86-64" in result.stdout, "Not a Windows x64 PE image: " + str(binary))
    # Only horizontal whitespace belongs to an import line. Preserve an
    # empty name so malformed output fails the same name validation.
    return re.findall(r"^[ \t]*DLL Name:[ \t]*([^\r\n]*?)[ \t]*\r?$",
                      result.stdout, re.MULTILINE)


def dependency_closure(runner, prefix, system, objdump):
    """System DLLs remain on the host; missing non-system imports are fatal."""
    local = {p.name.lower(): p for p in prefix.iterdir() if p.is_file() and p.suffix.lower() == ".dll"}
    system_names = {p.name.lower() for p in system.iterdir() if p.is_file() and p.suffix.lower() == ".dll"}
    binaries = [runner]
    found, system_imports = {}, set()
    for binary in binaries:
        for name in imports(binary, objdump):
            lower = name.lower()
            # UCRT64's libstdc++-6.dll is a legal basename. Keep the
            # alphabet narrow, with no directory separators, colons, or
            # whitespace, consistent with CMake and portable discovery.
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.dll", name,
                                 re.IGNORECASE | re.ASCII),
                    f"Invalid PE import name {name!r} in {binary.name}")
            if lower in system_names or lower.startswith(("api-ms-win-", "ext-ms-win-")):
                system_imports.add(lower)
            elif lower not in found:
                require(lower in local, "Unresolved non-system PE import: " + name)
                found[lower] = local[lower]
                binaries.append(local[lower])
    return sorted(found.values(), key=lambda p: p.name.lower()), sorted(system_imports)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def stage(args):
    require(os.name == "nt", "Windows native candidate must be staged on Windows")
    root = args.output.resolve()
    require(not root.exists(), "Output directory must be new")
    dlls, system = dependency_closure(args.runner.resolve(), args.prefix_bin.resolve(),
                                      Path(os.environ["SystemRoot"]) / "System32", args.objdump.resolve())
    root.mkdir(parents=True)
    for source, name in [(args.runner, "eon-multiscale.exe"),
                         (args.compiler, "multiscale_graph.py")] + [(p, p.name) for p in dlls]:
        shutil.copyfile(source, root / name)
    metadata = {"scope": "qualification candidate only; redistribution license review required",
                "source_revisions": {"EONCardioCoupling": args.coupling_revision,
                                     "EONCardio0D": args.cardio0d_revision,
                                     "EONCardio1D": args.cardio1d_revision},
                "build": "UCRT64 GCC/GFortran, Release, strict FP, native tuning and OpenMP disabled",
                "non_system_dlls": [p.name for p in dlls], "system_imports": system}
    (root / "NOTICE.txt").write_text(json.dumps(metadata, indent=2) +
        "\nNot a release or redistribution approval. Retain source revisions and review licenses before publishing.\n",
        encoding="utf-8")
    shutil.copyfile(args.package_receipt, root / "dependency-packages.txt")
    lines = [sha(p) + "  " + p.name + "\n" for p in sorted(root.iterdir())]
    (root / "SHA256SUMS").write_text("".join(lines), encoding="ascii")
    print(json.dumps(metadata, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("runner", "compiler", "prefix-bin", "objdump", "package-receipt", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    for arg in ("coupling-revision", "cardio0d-revision", "cardio1d-revision"):
        parser.add_argument("--" + arg, required=True)
    stage(parser.parse_args())
