# VALIDATION-NEXT — first implementation slice

Baseline: 3329fa094dbba0f915df2b59367bf9c9a48dc289. Original 29-paper scope is unchanged. Liang 2014 is tracked separately from Liang & Liu 2005 (different publication); Shi & Hose 2009 is also separate.

- registry.json imports existing historical results conservatively, preserving original thresholds and failures. No paper is promoted by this commit. External source/solver receipts that are not available remain explicit limitations. Per-case machine-readable thresholds still require transcription from existing scripts.
- check_registry.py compares Git blob IDs with actual checked-out content using Git's path-aware filters. A difference requests impact review; it does not automatically rerun or revalidate a case. CLI and build files change in this slice, so affected historical hash groups deliberately remain stale rather than silently rewriting provenance.
- Native optional CLI flag `--diagnostics` exports accepted-sample crossing estimates, opening threshold transitions, maximum opening and signed transport. No integrator change; default JSON/CSV remain unchanged. No event or collision root is claimed. Initial interval absent from waveform is excluded from timing; transport covers all accepted steps using existing discrete fluxes.
- C++ synthetic tests cover signed zero plateaus, crossings, opening thresholds, stage mean flux accounting, BE fallback, and mixed state offsets. No paper validation threshold is introduced.
- Existing strict paper checks remain unchanged. No CircAdapt executable is run.
- No multi-agent dispatch is available in this session. Separate source inspection and synthetic check roles are not independent human/agent approval.

Commands: `make test`, `python3 validation/next/check_registry.py`. The latter intentionally returns 2 for stale evidence paths; inspect the changed list before deciding which historical cases require rerun.

## Second implementation slice

- `transient.hpp`: opt-in absolute-time, piecewise-constant pressure and signed junction-supply protocol. No periodic convergence gate, no blood volume reset, no artificial alignment. Dynamic states persist between segments; integrate the signed boundary transport and audit total inventory. Existing solver kernels are untouched. This is an API only, not yet a YAML or GUI module, and it does not implement variable HR, pumps or feedback.
- `identification.py`: bounded multistart least-squares and scaled Jacobian/SVD, explicit calibration and holdout separation. Retains unsuccessful starts. Synthetic RC example is an algorithm test, not patient or literature validation.
- `diagnose_archives.py`: calculates local KS eigenvalues, opening advances, Mynard extra momentum term, Varanis same-time residual decomposition and Sharma passive modes from pinned evidence. No changes to original thresholds or source inputs.
- KS energy caveat: with xdot defined by the existing sweep, dVa/dt=-1e6 A xdot and dVv/dt=+1e6 A xdot. The change in storage pressure work (in W) is 133.322 A (Pv-Pa) xdot. The mechanical pressure-force power in the implemented motion equation has the SAME sign. For a passive internal energy exchange one would expect opposite signs if v denotes physical storage and p its conjugate. This is a coordinate/work-convention discrepancy to resolve against the paper; active elasticity, external drives and a different definition of storage may alter the interpretation. No sign is silently reversed.
- Mynard: L=rho*l/A, d(LQ)/dt=L*dQ/dt - rho*l*Q/A^2*dA/dt. A changing control-volume momentum balance also includes advective and moving boundary terms. The computed extra term is not a derivation justifying replacement; retain the published formulation pending full source and measurement reconciliation.
- CI: the strict job now runs only when explicitly selected in Archived 0D comparisons. The [archive check](../replay/ARCHIVE.md) tracks individual verdicts and limits. New Windows package is a PR artifact, not a release unless explicitly accepted. UTF-8 JSON reporting uses ASCII escapes on Windows; numerical checks remain identical.

Commands: `cmake --build build-next --target test_transient`; `ctest --test-dir build-next -R cardio_transient --output-on-failure`; `python -m unittest discover -s validation/next -p 'test_identification.py' -v`; `python validation/next/diagnose_archives.py results.json`.
