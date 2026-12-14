# PROD-01: frozen native mixed GUI candidate

This is a qualification baseline, not a release. The GUI/standalone 0D
checkout is recorded at execution; the three embedded native sources are
pinned in tools/release/native-source-lock.json. The two native upstream
pins are intentionally retained from the existing GUI and VAL-10b evidence,
rather than silently switching to their independent main branches. Coupling
advances from 4939a2fa170addaf97d9bc0c73c735c7d6893346 to 037dcd3105e715445d6b9128f54950d2eefe4f8d to include VAL-09h7 and merged VAL-10c2.
New package/browser runs are required; the earlier GUI ZIP receipts cannot
qualify this candidate.

The three GUI workflows check the actual clean tracked checkout and compare
full SHAs to the lock. Linux compares the smoke's source revisions to the
actual checkout receipt; Windows compares the native notice inside the
same package that was smoke-tested and archives the checkout receipt. This
is source/build provenance, not a proof of compiler authenticity, numeric
correctness, signed packages or redistribution permission. Untracked build
outputs are not treated as tracked source changes.

## Candidate release gates (open until actual evidence)

- PROD-01: merged, version-locked candidate and matching browser/Windows/Linux CI.
- PROD-02: targeted Boileau B3 recovery (Coupling #74), review original B4
  evidence; retain B2 and independently reviewed VAL-10b archives without
  rerunning unchanged accepted cases. Distinguish synthetic and literature results.
- PROD-03: exact-candidate native browser tests, short relocated package smokes,
  result export/reopen, periodic and cancellation/invalid-input behavior.
- PROD-04: bounded resource, failure/recovery and supported model scope review.
- PROD-05: dependency inventory, clean target environment, licenses,
  package digest and artifact retention; no public binary yet.
- PROD-06: versioned user guide, acceptance ledger and independent sign-off.

Optional MONO solvers, native inverse and external imaging/mesh handoffs are
not part of the initial stable mixed calculation claim unless separately
qualified. This change does not alter solver equations or tolerances.

Run the lightweight checks with:
```sh
python3 -B tools/release/test_source_lock.py
python3 -B tools/release/verify_source_lock.py
```
The second command requires the exact three sibling checkouts under the
GUI repository root as in CI. Use --compiler-only for a compiler-only job.
No prior accepted numerical benchmark is re-executed by the checks.
