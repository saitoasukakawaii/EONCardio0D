# PROD-01: frozen native mixed GUI candidate

This is a qualification baseline, not a public release. The first delivery
target, selected by the owner on 2026-12-14, is internal research production
use. Complete tested packages must be retained privately; public binary
redistribution approval is a separate future decision. The GUI/standalone 0D
checkout is recorded at execution; the three embedded native sources are
pinned in tools/release/native-source-lock.json. The embedded 0D and 1D pins
remain at the established GUI/VAL-10b baseline. Coupling advances from
037dcd3105e715445d6b9128f54950d2eefe4f8d to
be54ad768ef8e9fbf027c253bf4fe74c5f212427 to explicitly compile conservative
internal 1D junctions. This uses the existing frozen 1D implementation;
the corresponding compiler migration and short raw-field audit are recorded
in [Coupling PR #88](https://github.com/saitoasukakawaii/EONCardioCoupling/pull/88).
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
- PROD-02: original B3 recovery and B4 raw archives have independent numerical
  reviews, recorded in [Coupling PR #86](https://github.com/saitoasukakawaii/EONCardioCoupling/pull/86)
  and a separate [CI archive review](https://github.com/saitoasukakawaii/EONCardioCoupling/commit/c1dac9c0fce8ab10ef0ee2d855ff63eb929c8118).
  Retain B2 and VAL-10b archives without repeating unchanged accepted solves.
  Their actual driver/source/configuration scope stays separate from the new
  GUI candidate. The targeted compiler-path test does not turn component
  evidence into an exact literature reproduction by the GUI.
- PROD-03: exact-candidate native browser tests, short relocated package smokes,
  result export/reopen, periodic and cancellation/invalid-input behavior.
- PROD-04: bounded resource, failure/recovery and supported model scope review.
- PROD-05: dependency inventory, clean target environment, package digest and
  private retention of the complete tested package and evidence. Public binary
  licenses and redistribution approval remain separate; no public binary yet.
- PROD-06: versioned user guide, acceptance ledger and independent sign-off.

Optional MONO solvers, native inverse and external imaging/mesh handoffs are
not part of the initial stable mixed calculation claim unless separately
qualified. This change does not alter solver equations or tolerances.

## PROD-04/06: bounded execution and operating guide

The synchronous standalone 0D and transient GUI calls now supervise their
native child while it runs. Each console stream is limited to 1 MiB before
it is read into memory; the work directory has a 65 MiB aggregate budget
(64 MiB result allowance plus input overhead) and a 4,096-entry limit.
The existing 90-second timeout, exact stdout/stderr bytes and exit-code
meaning are retained, including legacy 0D exit 2 for a nonconverged last
beat. Limits are monitored at short intervals; they are not hard OS memory
or disk quotas, descendant-process isolation, or checkpoint restart.

Fault-injection checks cover fast and running output overflow, timeout and
child reaping, launch failure, excessive directory entries, output links,
shared-slot release, unchanged earlier results, and failed campaign
submission rollback. They exercise process/service behavior without a
new numerical solve. Windows and Linux run them in the transient GUI
workflow; new candidate package smokes remain required for changed code.

The three native candidate workflows now cover actual GUI, staging,
native compilation and curated model inputs. A source-only regression
derives staged paths from CMake and the Linux packager, so those changes
cannot silently bypass candidate qualification. Unrelated historical
evidence edits do not trigger new native campaigns.

See the versioned [user and failure-recovery guide](production-user-guide.md)
for supported workflows, durable result export and remaining release gates.
This work does not change the historical `release_qualified=false` receipt
or declare all PROD-01–06 gates complete.

## Further candidate delivery checks

PR #167 merged the bounded runtime and tracked staging after all six affected
workflows passed at head `302454bc701fb1ec73897ed74fa3e1c1305934e2`.
That evidence predates the conservative compiler migration and is not the
acceptance of the new candidate.

The new Linux gate also extracts the same ZIP inside a separate Ubuntu 24.04
runtime-only container, with no source tree, compiler or inherited development
loader/Python environment. It runs without root privileges or external network,
checks all three native executables' actual shared libraries, and performs a
short native HTTP calculation. It preserves the original native ZIP, package
manifest, runtime package inventory, image identity and a source/package-bound
receipt. This is a container installation check; desktop/browser behavior is
covered by the separate browser gate, and physical target-host acceptance
remains distinct. Actual success is required before marking this gate passed.

The precise evidence-retention and installation boundaries are documented in
[candidate delivery verification](production-delivery.md). The new pipeline
does not publish a plaintext executable archive or change the project's license.
The [internal delivery procedure](internal-delivery.md) adds authenticated
encryption for complete tested packages and private retrieval, without treating
encryption or storage alone as acceptance of numerical or operating behavior.

Run the lightweight checks with:
```sh
python3 -B tools/release/test_source_lock.py
python3 -B tools/release/verify_source_lock.py
```
The second command requires the exact three sibling checkouts under the
GUI repository root as in CI. Use --compiler-only for a compiler-only job.
No prior accepted numerical benchmark is re-executed by the checks.
