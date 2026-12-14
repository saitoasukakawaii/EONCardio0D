# NEXT-EXT-27 — hybrid derivative chain and reverse accumulation

Opt-in fixed-phase differential-coordinate building blocks for later
cardiovascular parameter estimation and periodic stability. Given
local smooth maps (A,G) and transverse saltation maps (S,H) evaluated on
one matched trajectory, compose the terminal initial-state and parameter
Jacobians. Each event time derivative is recorded from the incoming
fixed-time tangent, before its jump. Reverse accumulation of a terminal
objective and weighted event times applies transposes, including the
direct parameter derivative, without inverting a reset.

The two-event test uses independent closed-form nonautonomous moving
guards, time- and parameter-dependent resets, and different vector
fields. Compare both terminal coordinates and both event times against
centered differences at two increments; independently compare the
objective gradient and forward/reverse contraction. Check zero parameter
dimension, rank-deficient reset, smooth-only chain, malformed inputs and
overflow rejection. No historical replay or dependency on legacy
Network. Linux/Windows CI is required before qualification.

This is NOT an automatic HybridNetwork derivative, arbitrary DAE
adjoint, native finite-step BE tangent, hybrid Floquet or clinical
parameter-identification result. Local derivatives, event sequence and
transversality must be qualified upstream. No production solver change.
