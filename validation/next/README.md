# VALIDATION-NEXT — first implementation slice

Baseline: 3329fa094dbba0f915df2b59367bf9c9a48dc289. Original 29-paper scope is unchanged. Liang 2014 is tracked separately from Liang & Liu 2005 (different publication); Shi & Hose 2009 is also separate.

- registry.json imports existing historical results conservatively, preserving original thresholds and failures. No paper is promoted by this commit. External source/solver receipts that are not available remain explicit limitations. Per-case machine-readable thresholds still require transcription from existing scripts.
- check_registry.py compares Git blob IDs with actual checked-out content using Git's path-aware filters. A difference requests impact review; it does not automatically rerun or revalidate a case. CLI and build files change in this slice, so affected historical hash groups deliberately remain stale rather than silently rewriting provenance.
- Native optional CLI flag `--diagnostics` exports accepted-sample crossing estimates, opening threshold transitions, maximum opening and signed transport. No integrator change; default JSON/CSV remain unchanged. No event or collision root is claimed. Initial interval absent from waveform is excluded from timing; transport covers all accepted steps using existing discrete fluxes.
- C++ synthetic tests cover signed zero plateaus, crossings, opening thresholds, stage mean flux accounting, BE fallback, and mixed state offsets. No paper validation threshold is introduced.
- Existing strict paper checks remain unchanged. No CircAdapt executable is run.
- No multi-agent dispatch is available in this session. Separate source inspection and synthetic check roles are not independent human/agent approval.

Commands: `make test`, `python3 validation/next/check_registry.py`. The latter intentionally returns 2 for stale evidence paths; inspect the changed list before deciding which historical cases require rerun.
