# DOYLE-04E2 — native observable and signed transport tangents

Opt-in header and CMake target EON::PhaseTangent. The already qualified
phase_network.hpp is unchanged. The discrete periodic-volume derivative
seeds a new tangent sweep over the accepted base trajectory; both one-sided
scheduled event samples retain identical dV and cumulative dI. The new
method differentiates theta state balance in volume coordinates:
(I-theta*h*M) dV_new = (I+(1-theta)*h*M) dV_old +
h*((1-theta)*g_old+theta*g_new), where g is the direct parameter forcing
at fixed physical volume. Pressure derivatives include explicit compliance
and reference-volume terms; open branch Q includes explicit resistance
dependence, closed branch dQ=0 exactly. Signed branch dI uses the same
theta quadrature as the base state, with local and full-cycle incidence
balance and fixed-total-volume tangent audits.

Supported parameters: global relative R, global or phase-specific relative C,
and additive reference volume in mL. Fixed phase durations only. A formal
derivative at an active nonnegative-volume or forward-flow boundary is not a
guarantee of a feasible two-sided perturbation. No pressure-driven valves,
event-time derivative, adjoint, YAML or GUI claims.

New tests: twelve synthetic discrete parameter/scheme protocols with
independent full perturbed periodic re-solves and FD for V/P/Q and cumulative
transport, including both switch limits. Source-mapped Doyle biventricular,
healthy and failing Fontan each check Cv, Cls and Rc against continuous
fixed-inventory DOP853 and two FD step sizes at 101 points per phase, two
native time resolutions. No old 100-beat washout or full 260-coefficient
sensitivity replay. Acceptance tolerances are new engineering criteria only;
prior paper discrepancies and all earlier receipts stay unchanged.

Run:
    cmake -S experimental/phase-tangent -B build-phase-tangent
    cmake --build build-phase-tangent --config Release
    ctest --test-dir build-phase-tangent -C Release --output-on-failure
    python experimental/phase-tangent/verify.py --exe build-phase-tangent/doyle_observable_tangent --out results/phase-tangent

Windows executable is under Release. Model is opt-in, not yet a general
production CLI/GUI backend. Do not claim clinical verification.
