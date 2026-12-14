# Candidate delivery verification

The supported Linux target is Ubuntu 24.04 x86_64 with host Python and PyYAML.
The candidate remains a host-dependent research bundle. A successful build
on a development runner alone cannot establish the declared runtime dependency
set, so the Linux workflow tests the same ZIP in two different environments.

## Two checks of one candidate

1. `smoke_candidate.py` extracts a private verified snapshot and exercises the
   actual browser: home capability display, mixed calculation, original evidence
   download, and offline reopening without another job request.
2. `smoke_clean_runtime.py` validates the same private ZIP snapshot, then
   installs it with ordinary `unzip` in a separate Ubuntu 24.04 container.
   Every extracted file must retain its recorded bytes and Unix permissions;
   the launcher and three native executables must already be executable.
   The check never repairs installation permissions before running them.
   Only runtime packages are installed. No checkout, build directory,
   compiler, Git, development headers, browser or hosted Python installation is
   mounted into the container. Only the candidate ZIP, the read-only verifier
   scripts and a fresh evidence output directory are available.

The container uses a non-root UID, a read-only root filesystem, writable `/tmp`,
no external network, dropped capabilities and no privilege escalation. The
service and its native children run in that container. Loopback HTTP remains
available to the verifier. The actual runtime package versions, base/image
identity, native loader output and Python version are recorded. The package
and candidate-manifest SHA-256 and all four source revisions must match the
browser check; each calculation keeps its own job, Python and output identity.
The clean-runtime receipt records `installation.method = "Info-ZIP unzip"`
and `installation.permissions_repaired = false`. A historical ZIP whose four
executable members have mode `0644` is rejected by the candidate reopener and
does not qualify for the documented ordinary installation path, even if an
older smoke repaired those permissions before execution.

The runtime-only check verifies the loader for standalone 0D, transient and
mixed executables. It actually runs the same two short standalone HTTP checks
used by the Windows and Linux host smokes: a two-beat steady 0D pressure/flow
case with eight steps per beat, and a one-second RC transient with 129 samples.
The former is compared with its exact steady solution; the latter with
`V(t) = 20 - 19 exp(-t/6)` mL and its independent volume balance. Completion
and periodic convergence remain separate states. Original requests, responses,
CSV downloads and the same candidate's executable/GUI file hashes are retained.
The HTTP API does not expose the actual process exit code; the record reports
the API-implied exit semantics and does not claim to have observed CLI stdout.

The check then actually compiles and executes the bundled short
mixed graph, requires the explicit conservative 1D policy, and downloads the
original evidence ZIP. Raw hashes, graph/manifest/completion identity, actual
compiler/runner/Python hashes and all raw CSV schemas are checked. Complete
cell/port/module identities, finite pressures/flows/areas, actual clock coverage,
signed exchanges and sampled inventory are reconstructed, using the existing
short interface budget. This provides installation and native
execution evidence. It does not substitute for an independent full-field
numerical campaign, full browser testing in a physical desktop environment,
or restart/checkpoint qualification.

## Evidence retention

The workflow retains the clean-runtime original ZIP and its report, candidate
manifest, runtime inventory and verifier identities. It also retains the
browser and Windows smoke evidence as explicitly enumerated evidence files.
Outputs are written into new directories; a previous result is never silently
overwritten. The original raw ZIP is copied byte-for-byte, not reconstructed
from a report or re-serialized browser state.

These evidence artifacts have a 90-day CI retention request. They are not a
permanent release archive. The ordinary qualification artifact does not
contain the candidate executable ZIP. Historical runs that retained only
these receipts cannot establish a later reinstall of their lost binaries.
Internal delivery branches can now retain the complete qualified ZIP in a
separate authenticated encrypted artifact, with the decryption key kept
outside GitHub Actions. After private retrieval the original complete ZIP
and evidence must be preserved durably. See [internal delivery](internal-delivery.md).
A successful encrypted upload alone is not proof that the private recipient
has retrieved and retained it.

## Distribution and host boundaries

The mixed native notice records pins and actual imported DLL names. It does
not establish distribution rights for every native dependency. Existing
JsonCpp, yaml-cpp, Drawflow, Python and PyYAML notices and the project's own
license decision must be considered together with the actual FFTW/GNU runtime
dependencies. No new license or copyright permission is asserted by these
checks. The owner's initial target is internal research use, with no public
plaintext binary publication. Public redistribution approval remains a
separate future gate. The repository has a separate historical standalone Windows packaging
workflow; its artifact availability is not approval of the mixed candidate.

Windows qualification relocates the exact ZIP into a path containing spaces
and non-ASCII characters and removes development tools from `PATH`. It proves
that path's actual native execution on the hosted Windows 2022 runner. It does
not establish all supported Windows desktop editions, SmartScreen/signing
behavior or every clean physical host configuration. Those acceptance records
must retain their actual host and package identities.

## Local source checks

```sh
python3 -B tools/linux/test_candidate.py
python3 -B tools/linux/test_clean_runtime.py
python3 -B tools/release/test_candidate_ci_coverage.py
```

These commands use synthetic archive, permission and environment negative
controls and do not launch a numerical solver. The actual clean-runtime result comes only
from the container workflow; passing these source checks is not a substitute.
