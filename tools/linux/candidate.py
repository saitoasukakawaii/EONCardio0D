"""Build and re-open a Linux research candidate ZIP, not a distributable release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

ROOT = "EONCardio0D"
LIMIT = 256 * 1024 * 1024
EXPANDED = 1024 * 1024 * 1024
FILES_LIMIT = 20000
EXECUTABLES = {"START.sh", "bin/eon-plot", "bin/eon-cardio0d", "bin/eon-transient", "multiscale/eon-multiscale"}
GUI_MODULES = ("server.py","plot_bridge.py","transient_bridge.py","native_process.py","multiscale_bridge.py","parameter_study.py","suite_inverse.py","suite_medical.py")
REQUIRED = EXECUTABLES | {"gui/"+name for name in GUI_MODULES} | {
    "gui/static/home.html", "gui/static/index.html", "gui/static/transient.html",
    "gui/static/multiscale.html", "gui/static/suite.html", "gui/static/suite.js",
    "gui/static/suite_inverse.js", "gui/static/suite_medical.js",
    "gui/static/multiscale-catalog.json", "gui/static/multiscale-example.json",
    "multiscale/multiscale_graph.py", "examples/cvsim21-transient.json",
    "licenses/Matplot++.txt", "gui/static/research_plot.js", "gui/static/figure_formats.js", "build-environment.txt"
}
START = """#!/bin/sh
set -eu
APP=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY=${EON_GUI_PYTHON:-/usr/bin/python3}
case "$PY" in /*) ;; *) echo 'EON_GUI_PYTHON must be an absolute local interpreter' >&2; exit 2;; esac
export EON_MULTISCALE_COMPILER="$APP/multiscale/multiscale_graph.py"
export EON_MULTISCALE_EXE="$APP/multiscale/eon-multiscale"
export EON_MULTISCALE_PYTHON="$PY"
exec "$PY" -I "$APP/gui/server.py" --eon "$APP/bin/eon-cardio0d" --transient "$APP/bin/eon-transient" "$@"
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identity(path):
    h=hashlib.sha256()
    n=0
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            n+=len(chunk)
            h.update(chunk)
    return {"sha256":h.hexdigest(),"bytes":n}


def git_head(root):
    result=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    require(re.fullmatch("[0-9a-f]{40}",result),"invalid source revision")
    require(subprocess.run(["git","-C",str(root),"diff","--quiet","HEAD","--"],check=False).returncode==0,
            "tracked source files differ from recorded revision")
    return result


def tracked_paths(root):
    raw=subprocess.check_output(["git","-C",str(root),"ls-files","-z"])
    return {name.decode("utf-8") for name in raw.split(b"\0") if name}


def stage(source, coupling, cardio0d, cardio1d, legacy, transient, runner, dependency_receipt, plotter, plot_license, archive):
    source,coupling,archive=Path(source).resolve(),Path(coupling).resolve(),Path(archive).absolute()
    require(not archive.exists() and not archive.is_symlink(),"candidate archive exists")
    revisions={"gui_cardio0d":git_head(source),"coupling":git_head(coupling),
               "coupled_cardio0d":git_head(cardio0d),"coupled_cardio1d":git_head(cardio1d)}
    tracked={source:tracked_paths(source),coupling:tracked_paths(coupling)}
    with tempfile.TemporaryDirectory(prefix="eon-linux-stage-",dir=archive.parent) as work:
        root=Path(work)/ROOT
        root.mkdir()
        def copy(src,relative,tracked_root=None):
            src=Path(src);target=root/relative
            safe_name(ROOT+"/"+relative)
            if tracked_root is not None:
                require(src.relative_to(tracked_root).as_posix() in tracked[tracked_root],"staging source is not tracked: "+relative)
            require(src.is_file() and not src.is_symlink(),"nonregular or missing staging source: "+str(src))
            require(not target.exists(),"duplicate staging path: "+relative)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,target)
        def tree(src,destination,suffixes=None):
            src=Path(src)
            require(src.is_dir() and not src.is_symlink(),"missing staging tree")
            for p in sorted(src.rglob("*")):
                # Never include untracked local examples, screenshots, patient
                # data or generated files just because they sit under a source tree.
                if p.relative_to(source).as_posix() not in tracked[source]:
                    continue
                require(not p.is_symlink(),"symlink in staging tree")
                if p.is_file() and (suffixes is None or p.suffix.lower() in suffixes):
                    copy(p,destination+"/"+p.relative_to(src).as_posix(),source)
        for name in GUI_MODULES:
            copy(source/"gui"/name,"gui/"+name,source)
        tree(source/"gui/static","gui/static")
        tree(source/"examples","examples",{".yaml",".json",".csv"})
        for relative,dest in (
            ("validation/lechuga/cases","examples"),
            ("validation/mynard","examples/mynard"),
            ("validation/replay/arteries/native","examples/varanis_comparison"),
            ("validation/replay/ks2006b","examples/ks2006b_comparison")):
            # The server can also discover these curated examples in-source.
            tree(source/relative,dest,{".yaml"})
        for relative,dest in (
            ("validation/literature-refresh/periodic-boundaries/rcr.yaml","examples/periodic_rcr.yaml"),
            ("validation/literature-refresh/periodic-boundaries/vessel.yaml","examples/uniform_vessel.yaml"),
            ("validation/literature-refresh/ozturk2022/transfer/loop.yaml","examples/flow_transfer.yaml"),
            ("validation/literature-refresh/cabg2025/compact/level_75.json","examples/cabg_75.yaml"),
            ("validation/replay/sharma-sinus/fig2a.csv","examples/reference/fig2a.csv"),
            ("validation/replay/inverse/tonini.yaml","examples/tonini_driver/tonini.yaml"),
            ("experimental/transient-api/cases/cvsim21.json","examples/cvsim21-transient.json"),
            ("experimental/transient-api/cases/rc.yaml","examples/transient/rc.yaml"),
            ("experimental/transient-api/cases/bound_feedback.yaml","examples/transient/bound_feedback.yaml")):
            copy(source/relative,dest,source)
        for p,name in ((plotter,"bin/eon-plot"),(plot_license,"licenses/Matplot++.txt"),(legacy,"bin/eon-cardio0d"),(transient,"bin/eon-transient"),(runner,"multiscale/eon-multiscale"),
                       (dependency_receipt,"build-environment.txt")):
            copy(p,name)
        spdlog_license = Path(legacy).parent/"licenses/spdlog.txt"
        if spdlog_license.is_file():
            copy(spdlog_license,"licenses/spdlog.txt")
        copy(coupling/"tools/multiscale_graph.py","multiscale/multiscale_graph.py",coupling)
        (root/"START.sh").write_text(START,encoding="utf-8")
        # ZIP records the staged Unix modes. copyfile/write_text otherwise
        # leave the launcher and native binaries non-executable after unzip.
        for path in root.rglob("*"):
            if path.is_file():
                relative=path.relative_to(root).as_posix()
                path.chmod(0o755 if relative in EXECUTABLES else 0o644)
        inventory={p.relative_to(root).as_posix():identity(p) for p in sorted(root.rglob("*")) if p.is_file()}
        require(REQUIRED<=inventory.keys() and all(inventory[k]["bytes"]>0 for k in REQUIRED),"required candidate files missing or empty")
        require(len(inventory)<=FILES_LIMIT and sum(x["bytes"] for x in inventory.values())<=EXPANDED,"staging budget exceeded")
        manifest={"schema":"eon-linux-candidate.v1","platform":"linux-x86_64-ubuntu-24.04",
                  "source_revisions":revisions,"files":inventory,
                  "runtime":"host Python 3 + PyYAML and matching Linux shared libraries; not standalone",
                  "redistribution":"not_reviewed_no_binary_publication"}
        (root/"candidate-manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        (root/"candidate-manifest.json").chmod(0o644)
        temporary=Path(work)/"candidate.zip"
        with zipfile.ZipFile(temporary,"w",zipfile.ZIP_DEFLATED) as z:
            for p in sorted(root.rglob("*")):
                if p.is_file():
                    z.write(p,ROOT+"/"+p.relative_to(root).as_posix())
        require(temporary.stat().st_size<=LIMIT,"candidate archive exceeds byte budget")
        # Same-filesystem no-clobber publication.
        import os
        os.link(temporary,archive)
    return identity(archive)


def safe_name(value):
    parts=value.split("/")
    require(parts[0]==ROOT and len(parts)>1 and len(parts)<=32 and len(value)<=400 and
            all(p not in ("",".","..") and re.fullmatch(r"[A-Za-z0-9_.+ -]+",p) for p in parts),
            "unsafe or foreign package member")
    return "/".join(parts[1:])


def reopen(archive,destination):
    destination=Path(destination)
    destination.mkdir(exist_ok=False)
    private=destination/"candidate.zip"
    with Path(archive).open("rb") as src, private.open("xb") as dst:
        size=0
        for chunk in iter(lambda:src.read(1024*1024),b""):
            size+=len(chunk);require(size<=LIMIT,"compressed budget exceeded");dst.write(chunk)
    package=identity(private)
    root=destination/ROOT
    with zipfile.ZipFile(private) as z:
        members=z.infolist();require(0<len(members)<=FILES_LIMIT+1,"member budget exceeded")
        names={}
        for item in members:
            require(item.filename==item.orig_filename,"invalid ZIP member name")
            name=safe_name(item.filename)
            mode=stat.S_IFMT(item.external_attr>>16)
            require(name not in names and not item.is_dir() and mode in (0,stat.S_IFREG) and not item.flag_bits&1 and
                    item.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED),"duplicate or nonregular ZIP member")
            expected_mode=stat.S_IFREG | (0o755 if name in EXECUTABLES else 0o644)
            require(item.create_system==3 and item.external_attr>>16==expected_mode,
                    "candidate Unix permissions mismatch: "+name)
            names[name]=item
        require(sum(x.file_size for x in members)<=EXPANDED,"expanded budget exceeded")
        entry=names.get("candidate-manifest.json")
        require(entry is not None and entry.file_size<=4*1024*1024,"candidate manifest missing/oversize")
        def unique(pairs):
            out=dict(pairs)
            require(len(out)==len(pairs),"duplicate candidate manifest key")
            return out
        def invalid(value):
            raise ValueError("nonfinite candidate manifest value: "+value)
        raw=z.read(entry)
        manifest=json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)
        require(isinstance(manifest,dict),"invalid candidate manifest")
        inv=manifest.get("files")
        require(manifest.get("schema")=="eon-linux-candidate.v1" and manifest.get("platform")=="linux-x86_64-ubuntu-24.04" and
                manifest.get("redistribution")=="not_reviewed_no_binary_publication" and isinstance(inv,dict) and
                set(names)==set(inv)|{"candidate-manifest.json"} and REQUIRED<=inv.keys(),"manifest identity mismatch")
        for name,value in inv.items():
            require(isinstance(value,dict) and set(value)=={"sha256","bytes"} and
                    isinstance(value["sha256"],str) and re.fullmatch("[0-9a-f]{64}",value["sha256"]) and
                    type(value["bytes"]) is int and value["bytes"]==names[name].file_size and
                    (name not in REQUIRED or value["bytes"]>0),"invalid candidate file inventory: "+name)
        for name in names:
            parts=name.split("/")
            require(all("/".join(parts[:i]) not in names for i in range(1,len(parts))),"ZIP file/directory conflict")
        revisions=manifest.get("source_revisions")
        require(isinstance(revisions,dict) and set(revisions)=={"gui_cardio0d","coupling","coupled_cardio0d","coupled_cardio1d"} and all(isinstance(x,str) and re.fullmatch("[0-9a-f]{40}",x) for x in revisions.values()),"invalid candidate source revisions")
        root.mkdir()
        for name,item in names.items():
            target=root.joinpath(*name.split("/"))
            target.parent.mkdir(parents=True,exist_ok=True)
            count=0
            with z.open(item) as src,target.open("xb") as dst:
                for chunk in iter(lambda:src.read(1024*1024),b""):
                    count+=len(chunk);require(count<=item.file_size,"member length exceeded");dst.write(chunk)
            require(count==item.file_size,"member length mismatch")
            if name in inv:
                require(identity(target)==inv[name],"candidate file identity mismatch: "+name)
            # Reproduce validated archive metadata; never repair a malformed
            # package into a runnable installation inside the smoke test.
            target.chmod(stat.S_IMODE(item.external_attr>>16))
    return root,package,identity(root/"candidate-manifest.json"),manifest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","coupling","cardio0d","cardio1d","legacy","transient","runner","dependency-receipt","plotter","plot-license","archive"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(stage(a.source,a.coupling,a.cardio0d,a.cardio1d,a.legacy,a.transient,a.runner,a.dependency_receipt,a.plotter,a.plot_license,a.archive)))


if __name__=="__main__":main()
