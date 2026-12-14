# NEXT-EXT-25: event-time numerical sensitivity

Opt-in independent event-resolved trials around an explicit scalar
parameter. Match event identity, order and count, require isolated
localized brackets and non-grazing impact speed, and compare two
parameter increments and two physical step grids. Report the centered
discrete event-time sensitivity, bracket uncertainty, and the two
refinement defects. Reject changed event sequences, immediate/simultaneous
events, insufficient root resolution or inconsistent derivatives rather
than returning an unqualified Jacobian. This is not a proof of smoothness
or a derivative at a bifurcation. Releases are matched bracketed events;
their transversality is not independently certified by this check.

The test uses actual HybridNetwork BE event localization of a
pressure-driven leaflet; independent energy-integral quadrature gives
the continuous impact time and exact scaling derivatives with respect
to Kp and pressure difference. Also check a real horizon-crossing change
of event count and synthetic grazing/immediate/coincident rejection.
No historical replay or production solver modification.

## NEXT-EXT-26: continuous saltation and isolated leaflet variation

Implement the differential-coordinate saltation map for an isolated transverse guard g(t,x,p)=0 and reset R(t,x,p). With d=g_t+g_x f-, event-time variation is -(g_x S-+g_p)/d; the outgoing fixed-time derivative is R_x S-+R_p+(R_x f-+R_t-f+) times that event-time variation. Reject near-zero or cancellation-dominated guard rates. Include explicit time and parameter dependence; do not confuse this continuous jump with the derivative of a finite-step BE root algorithm. A separate variational RK4 reference integrates the actual constant-pressure isolated leaflet law and cumulative flow, localizes its upper impact and propagates sensitivities with the jump. Compare Kp, pressure drop and stop angle against independent energy/flow quadrature, two RK grids and real native BE centered differences. A moving-wall restitution example checks a nontrivial saltation, guard time, reset time and parameter terms. No arbitrary coupled DAE saltation, release/contact-sequence derivative, delayed feedback tangent or full Floquet claim; those require algebraic constraint and event-schedule differentiation. No production solver modification.
