"""Build the standalone CABG study from the checked archive (no web dependencies)."""
import argparse
import json
from pathlib import Path

from audit_cabg import DIGEST, archive, digest
from common import BASE, ROOT, LEVELS, check


def build(out):
    files = {}
    for key, expected in DIGEST.items():
        folder = ROOT / key
        check(digest(folder) == expected, f"changed archive {key}")
        for path in sorted(folder.rglob("*.csv")):
            # Pinned numeric tables contain simple unquoted cells only.
            text = path.read_text(encoding="utf-8")
            columns = text.splitlines()[0].count(",")
            check('"' not in text and all(line.count(",") == columns for line in text.splitlines()),
                  f"CSV format {path}")
            files[path.relative_to(ROOT).as_posix()] = text
    archive()
    for path in [BASE, ROOT/"clamp/multi_75.json",
                 *(ROOT/f"compact/level_{v}.json" for v in LEVELS)]:
        files[path.relative_to(ROOT).as_posix()] = path.read_text(encoding="utf-8")
    data = json.dumps(files, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    template = (ROOT/"report.html").read_text(encoding="utf-8")
    script = (ROOT/"report.js").read_text(encoding="utf-8")
    check(template.count("/*SCRIPT*/") == template.count("/*DATA*/") == 1, "report placeholders")
    html = template.replace("/*SCRIPT*/", script).replace("/*DATA*/", data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    build(parser.parse_args().out)
