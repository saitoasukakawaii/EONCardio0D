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
