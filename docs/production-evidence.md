# PROD-03/05: exact candidate short-smoke evidence review

PR #162 was merged as 91a1a35090c036a5c95966fae09402599f9b6025. The three successful original runs used
synthetic PR merge checkout daa95e7c81336dd0cd0b79d3fc2210cef3c9c0fe;
its Git tree equals the merged main tree 18f82c63de8d95b857a413b881dd19584732c064.
This is historical evidence for that tree and the three locked native
revisions, not a qualification of arbitrary later source changes.

Original CI runs:
- Mixed workbench: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49301867278
- Windows: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49301867280
- Linux: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49301867311

The original metadata ZIPs (IDs 16759803122 and 16759968294) were downloaded
and checked against their API SHA-256 digests. Both reported 10 accepted
native steps and max interface volume residual 1.4914803048666567e-17 m3.
Windows package identity, payload manifest, notice/dependency bytes and
runtime digests were cross-checked; Linux dependency identity and native
offline reopen metadata were checked. The checked-in receipt was generated
from those exact archives. Eight tests passed locally, including seven
negative controls on modified copies.

The new lightweight workflow retrieves the immutable original archives,
checks API run/commit/artifact identity and independently replays the
metadata review; it does not build or run the solver. Expired or missing
artifacts block the replay, never silently substitute newer evidence.
Run offline with the original downloaded ZIPs:

    python3 -B tools/production/test_review.py tools/production/candidate.json windows.zip linux.zip
    python3 -B tools/production/review.py --registry tools/production/candidate.json --windows windows.zip --linux linux.zip --report new-receipt.json

## Production release remains blocked

The workflow retains metadata, not the original redistributable candidate
ZIPs or raw numerical field files. It does not independently reconstruct
numerical fields, certify a clean target installation, or approve licenses.
PROD-02 B3 recovery and broader numerical scope, PROD-04 failure/recovery
qualification, PROD-05 clean-host and redistribution review and PROD-06
independent sign-off remain separate gates. The receipt unconditionally
sets release_qualified=false. Do not use it as an installer or a clinical
or commercial release approval.
