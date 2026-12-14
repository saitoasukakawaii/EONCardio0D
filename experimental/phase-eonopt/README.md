# DOYLE-04G6B: opt-in EONOpt bounded search adapter

This standalone C++17 integration links the actual EONOpt::core API.
The qualified dependency revision for CI is
`315722993c8b3865cdbdc69cbdb9a19514d5d5e7` of EONOpt.

The adapter supplies EONOpt's native pattern_search with the already
dimensionless, bounded inverse coordinates z in a linear ParameterSpace.
The existing PhaseInverseProblem handles log R/C and additive reference
volume transformations, exact periodic solves, adjoint derivatives and
regularization. No second logarithmic scaling is applied.

Every EONOpt objective evaluation invokes PhaseInverseProblem::evaluate
exactly once; this includes its native adjoint evaluation. The best
accepted evaluation is retained and matched to the returned coordinates,
cost and evaluation count without a terminal extra solve. Invalid trial
states fail closed by exception. This is not an implementation of
infeasible-trial recovery in EONOpt.

EONOpt mesh-size convergence and the independent projected adjoint
gradient test are reported separately. accepted() requires both mesh
convergence and the KKT tolerance. Budget termination remains
non-accepted even when the KKT measure happens to be small.
No global uniqueness or data-identifiability claim follows from this
adapter. Pattern search does not use the adjoint gradient to choose
directions; it is an optional reference backend rather than a claim
of faster optimization.

## Build

Provide the exact local EONOpt checkout explicitly; this project does not
fetch source implicitly and does not change the primary Cardio0D build.

    cmake -S experimental/phase-eonopt -B build-phase-eonopt -DCMAKE_BUILD_TYPE=Release -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-phase-eonopt --config Release
    ctest --test-dir build-phase-eonopt -C Release -V --output-on-failure

CI pins the EONOpt source, disables its optional third-party backends and
unrelated tests, and qualifies only the new adapter on Linux and Windows.
The synthetic equilibrium fixture tests both integration schemes, agreement
with the existing adjoint optimizer, coarse-mesh rejection, active-bound
stationarity, and budget preservation. No historical literature solve is
rerun. EONOpt installation/distribution licensing, gradient-driven EONOpt
backends and wiring into the YAML/CLI/GUI are separate work.
