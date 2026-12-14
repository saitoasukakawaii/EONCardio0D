# NEXT-EXT-30D / 31 / 32 / 33 / 34 — native trajectory foundation

Opt-in fixed-grid backward Euler composition using the native smooth, single
impact and zero-area lower release tangent APIs. Every accepted native endpoint
becomes the next request's history. Request endpoints are fixed absolute times;
event branch and kind must be specified and matched. Initial charts must be
free, and resistance, prescribed pressure and Kp are the supported named
parameters. No interpolation, retries, moving-bound trajectory parameters,
contact-only requests, adaptive grid differentiation or multiple events inside
a single native request. Unsupported cases fail closed.

For each request x_next=A*x+B*p (linearization), signed transport derivative
I=C*x+D*p. Compose state and parameter maps by the chain rule and accumulate
transport derivatives. Event times are differentiated at their own request.
The reverse sweep uses the same accepted local matrices, with cotangents for
each endpoint, transport increment and optional event time. This is a dense
discrete adjoint reference, not a scalable transpose linear solver.

The fixed-phase period map checks period, mode closure, physical state closure
and an explicitly supplied invariant tangent basis with a left inverse. It
excludes algebraic coordinates and the external exchange ledger from independent
phase coordinates. The caller must supply a genuinely periodic forcing and
phase; the API does not certify forcing periodicity or search for a periodic
orbit. The fixed-point parameter tangent solves (I-M) S = Phi_p and rejects
singular or poorly conditioned reduced maps. Analytic multipliers for one and
two dimensions; higher dimensions only an infinity-norm upper bound, with no
invented spectral radius or unstable verdict. No general Floquet qualification.

Weighted least-squares adapter supplies residuals, Jacobian and gradient in
the specified physical parameter order, with an explicit diagonal optimizer
coordinate transformation. Observations may be final state, signed integrated
transport or event times. Fixed initial history; no EONOpt linkage, optimizer
driver, parameter estimation of a closed periodic orbit or clinical claim.

Tests: a native two-request lower-impact/lower-release sequence against independent
scalar elimination and two perturbation sizes, adjoint and log-parameter
gradient checks; a steady RC network with analytic period map and fixed-point
sensitivities; two-dimensional complex/unstable multiplier and invalid-orbit
checks. Linux and Windows CTest are the gate. No historical replay or change to
the production time integrator.
