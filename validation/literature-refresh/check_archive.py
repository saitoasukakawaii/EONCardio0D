"""Audit metadata only; do not execute archived calculations."""
import json
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parent.parent
archive = json.loads((here / "archive.json").read_text())
def read_at(path):
    return subprocess.check_output(
        ["git", "show", archive["archive_commit"] + ":" + path], cwd=root, text=True)
registry = json.loads(read_at(archive["historical_registry"]))
by_doi = {x["doi"]: x for x in registry["studies"]}
assert len({x["doi"] for x in archive["cases"]}) == len(archive["cases"]) == 9
for item in archive["cases"]:
    original = by_doi[item["doi"]]
    assert item["disposition"] == "ARCHIVED_UNRESOLVED_SCOPE"
    for a, b in (("historical_status","status"), ("passed","passed"), ("failed","failed"),
                 ("blocker","blocker"), ("historical_source_hashes","source_git_blob_sha1"),
                 ("historical_input_hashes","input_git_blob_sha1"),
                 ("historical_evidence_hashes","reference_evidence_git_blob_sha1")):
        assert item[a] == original[b], (item["doi"], a)
    for p in (item["latest_report"], item["supplemental_report"]):
        assert read_at(p)
print("9 scoped archive records verified against frozen registry; no numerical reruns")
