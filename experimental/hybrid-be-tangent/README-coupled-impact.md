# NEXT-EXT-30B1 — coupled native discrete impact

One native BE request with exactly one transverse upper/lower impact of
one free leaflet and exactly two accepted substeps. Autonomous affine
independent storage, ordinary R/RL, pressure and junction nodes; existing
native Jacobian and rate mass. Reconstruct preimpact and remapped contact
states using native rate_step/consistent_initial; verify accepted state
and signed transport. Differentiate duration in rate coordinates,
eliminate the discrete angle guard, apply fixed-stop reset to differential
history, and propagate remaining duration with opposite sign. Include
both Q*d(h) terms in signed transport. At impact use the interior
one-sided free Jacobian at the stop, not the exterior clamp derivative.
Named R, pressure and Kp parameter partials, full history matrices.

Independent coupled pressure-storage-R/leaflet scalar elimination and
bisection reference, two native parameter/history increments, invariant
derivative and no-event rejection. Tests exercise damped upper and lower impacts with coupled downstream
pressure, including an exactly sealed lower stop and nonzero pressure
reversal. Both tests remain subject to CI qualification. Reject release, additional events, retries,
grazing, constitutive kinks, nonpositive storage and time-dependent
activation. No stop parameter, general DAE reset, event chain or Floquet
claim. No production stepper changes. CI pending.
