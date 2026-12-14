# NEXT-EXT-30B1/B2/B4 — coupled native discrete impact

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
Named R, pressure and Kp parameter partials, plus an explicit moving upper-stop parameter. The upper-stop derivative enters the discrete guard, event time and reset angle; it is not treated as a fixed-stop sensitivity. Full history matrices.

Independent coupled pressure-storage-R/leaflet scalar elimination and
bisection reference, two native parameter/history increments, invariant
derivative and no-event rejection. Tests exercise damped upper and lower impacts with coupled downstream
pressure, including an exactly sealed lower stop and nonzero pressure
reversal. Both tests remain subject to CI qualification. Reject release, additional events, retries,
grazing, constitutive kinks, nonpositive storage and time-dependent
activation. No general DAE reset, release, event chain or Floquet
claim. No production stepper changes. CI pending.

## NEXT-EXT-30B4 — moving nonzero lower stop

The opt-in `leaflet_lower_stop` parameter is the named active leaflet's
lower angle in radians. It is restricted to an isolated lower impact
at a strictly positive lower bound with an unchanged smooth event sequence.
At fixed angle the interior-side residual has no direct bound partial.
For the guard `g = theta(h,p) - min_angle = 0`,
`dh/dp = (1 - partial(theta)/partial(p)) / partial(theta)/partial(h)`.
The reset contributes `dtheta/dp = 1`, `domega/dp = 0`, and the
remaining duration contributes `-dh/dp`. Signed transport includes
the duration derivative `(Q_pre - Q_post) * dh/dp`. The one-sided
geometry Jacobian is evaluated at the exact contact bound.

The new coupled test exercises a 30-degree lower bound with reverse flow,
two central-difference increments, independent scalar elimination,
native event replay, volume and signed transport derivative balances.
Unknown leaflet names and two-sided differentiation at the zero lower
bound are rejected. Moving lower-bound release and event-free derivative
APIs are not supported. No production stepper changes. C++ CI pending.
