# NEXT-EXT-31B — native fixed-phase shooting

Optional dense reference for a single fixed-HR beat with an explicit
affine independent-history chart. The supplied basis B and left inverse L
must exclude algebraic variables and the accumulated external-volume ledger.
Choose a fixed-inventory chart for a closed system. The solver starts at
the seed phase, preserves its fixed differential history outside the chart,
re-establishes algebraic consistency for each trial, and differentiates the
actual native BE request grid. It computes the reduced Newton correction
(I-L D Phi B) delta = L(Phi(x)-x), with checked linear solve and backtracking.
All trial trajectories are scratch objects; failure does not mutate the
caller seed. Requires full physical and algebraic closure, an invariant
chart and a nonsingular reduced map. Reports closure history, iterations,
trial count, period map, reduced fixed-point parameter derivatives and
full consistent initial-state parameter derivatives.

Restrictions: passive/cosine affine storage, smooth native BE requests,
constant HR, one supplied beat (<=1000 requests), <=32 reduced coordinates.
Existing native tangent topology constraints apply. Does not change native
stepper, automatically find constraints, solve variable-period/autonomous
phase conditions, or differentiate an event sequence. No claim of a
clinical or general hybrid periodic orbit.

New tests exercise an actually time-dependent cosine storage RC circuit
from nonperiodic initial volume 4 mL, compared with the independent
affine scalar discrete recurrence. Independent reference (separately
evaluated): phase volume 10.07552291789928 mL, multiplier 0.6134050139373537,
dV/dR -2.094384945, dV/dP 1.007552292.
A closed two-compliance circuit must preserve 10 mL total inventory and
find 4/6 mL; bad charts and neutral inventory direction are rejected.
Check algebraic initial pressure and flow parameter derivatives.
Native C++ Linux/Windows CI pending; no old paper cases rerun.

```sh
cmake -S experimental/native-shooting -B build-shooting -DCMAKE_BUILD_TYPE=Release
cmake --build build-shooting --config Release --target test_native_shooting --parallel 2
ctest --test-dir build-shooting -C Release -R '^test_native_shooting$' --output-on-failure -V
```
