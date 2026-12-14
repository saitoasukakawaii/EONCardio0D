# DOYLE-04A–E1 — Native fixed-clock phase network

Opt-in C++17 public header eoncardio0d/phase_network.hpp and independent CMake
target EON::PhaseNetwork. Not a replacement for Network or HybridNetwork; not
yet wired into the general YAML/CLI/GUI.

Admitted model: 2–32 physical storage compartments, 1–256 signed resistive
branches, 1–32 fixed-duration phases. Every phase supplies (C,V0) for every node
and explicit open/closed branches. Units mmHg, mL, seconds. P=(V-V0)/C.
Negative reference volume is admitted, negative physical volume rejected.
Closed branches have zero flow; an open forward-only scheduled valve rejects
reverse flow rather than acting as a pressure diode. No inertance, external
pressure boundary, variable HR, detected event or leakage.

At a scheduled switch V+ = V-, P and Q are recomputed with the new law.
The observer records both limits with identical time and volume. BE or
trapezoidal theta integration uses (I-theta*h*A) Xnew =
(I+(1-theta)*h*A) Xold with augmented affine coordinate 1. Signed branch
transport uses the same theta quadrature; audit inventory, local balance,
nonnegative volumes and finite values. Compose maps by exponentiation by
squaring; solve periodic fixed point on fixed total-volume chart, rejecting
singular neutral directions. Integrate the new orbit once to require closure.
Reduced discrete monodromy eliminates one volume; no general stability verdict.

Fixed-time event volume tangent is I (no saltation-time derivative).
Differentiate discrete maps by linear solves and product rules; solve
fixed-point derivatives subject to sum(dV)=0. Global relative R, phase-specific
or global relative C, and additive V0 shifts are supported. Tangent API
checks algebraic closure, not full physical trajectory; qualify base orbit
with periodic(). No state-triggered valve/event-time derivatives.

Tests: analytic two-node BE relaxation/multiplier, scheduled pressure jump,
four synthetic finite-difference tangents, disconnected neutral mode, invalid
storage/grid, reverse-flow and negative-volume rejection. Doyle source mapping
compares new native solver at two resolutions with independent continuous
matrix exponential at 101 points per phase, preserving both event limits.
Two selected periodic initial-state derivatives per case (Cv, Rc) compared
to perturbed continuous fixed points. No 100-beat old washout or 260-coefficient
rerun. New engineering limits in verify_doyle.py; prior paper misses unchanged.

Run:
    cmake -S experimental/phase-network -B build-phase
    cmake --build build-phase --config Release
    ctest --test-dir build-phase -C Release --output-on-failure
    python experimental/phase-network/verify_doyle.py --exe build-phase/doyle_native_phase --out results/phase
On Windows use Release executable. Mapping driver is not general parser or
clinical simulation product.
