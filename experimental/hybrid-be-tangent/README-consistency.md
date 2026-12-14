# NEXT-EXT-29 — consistent DAE history tangents

Extend the native event-free BE tangent to the actual mixed
consistent_initial solve at a fixed time. For the supported diagonal
rate-mass subset, use algebraic columns of F_x and differential
columns of F_rate in the same mixed system as native initialization.
Return full state and rate derivatives with respect to independent
differential history and named R, prescribed pressure, Kp parameters.
Algebraic history columns are identically zero. No initialization
time derivative, parameterized initial volumes, contact chart, or
zero-area initialization claim. Interior leaflets may be remapped;
the default lower-stop leaflet state is rejected. The production
stepper and initializer are unchanged.

Focused independent RLC equations, native Config parameter
perturbations, conservation and composition into the next BE step;
interior leaflet torque checks and explicit lower-stop rejection.
CI pending. No historical replay.
