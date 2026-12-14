# NEXT-EXT-30C — coupled native lower-contact release tangent

Differentiate one actual autonomous native BE request that starts in a sustained
zero-area lower leaflet contact, crosses the pressure-torque release guard, and
continues in free mode. Scope is exactly one lower-release event and two accepted
native BE substeps. The event guard is the native lower-contact acceleration;
its duration derivative is reconstructed from the held-contact BE residual.
Compose event-time sensitivity, continuous differential history at release,
and the free-mode remainder step. Include named Kp, prescribed-pressure and
resistance parameter columns and signed branch-integral derivatives.

The flow graph is locally regular at this restricted lower release because
the lower stop is exactly zero-area. Upper release and nonzero-area release are
not supported: their square-root orifice law is not differentiable at zero
pressure difference. Also reject cosine/time-dependent activation, additional
events, retries, grazing, multiple leaflets, nonpositive storage, constitutive
kinks, and unsupported DAE laws. No production stepper changes.

The test uses an independently eliminated scalar reservoir/leaflet BE system:
the contact-release time is solved analytically, then the free-mode remainder
is solved by nested scalar bisection. It compares event time, endpoint states,
rates and signed branch transport with both the independent reference and
actual native HybridNetwork::advance central differences at two increments.
Linux and Windows CTest are required. No clinical or general hybrid-trajectory
sensitivity claim.
