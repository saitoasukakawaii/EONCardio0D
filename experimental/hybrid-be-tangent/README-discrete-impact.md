# NEXT-EXT-30A — native discrete upper-impact derivative

For the actual constant-pressure isolated undamped leaflet, the
finite-step BE upper guard is theta0 + tau*omega0 + tau^2*Kp*dp*cos(stop)
- stop = 0. Its implicit derivative uses omega0 + 2*tau*acc, not the
continuous preimpact angular velocity omega0 + tau*acc. This distinction
matters at finite h. Check the native localized event, preimpact velocity,
postimpact reset, steady upper contact and two-substep transport against
the ideal discrete root. Differentiate initial theta/omega, Kp, pressure
difference and upper stop, including movement of the stop and direct
flow parameter dependence. Both accepted endpoint flows equal the stop
flow, so the root-time contributions cancel in signed net volume.

Independent scalar bisection reference and real native BE perturbations
at two increments; reject unsupported damping and missing event horizon.
No claim of differentiability of floating-point bisection itself. No
general coupled DAE event root, moving time grid, lower impact, release,
multiple events, or complete hybrid trajectory tangent; these remain
NEXT-EXT-30B and beyond. No production solver changes. CI pending.
