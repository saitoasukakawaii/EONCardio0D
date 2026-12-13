# NEXT-10: guarded BDF2 and local defect control

Opt-in time driver; no modification to the existing BE equations, original input files or legacy solvers. Smooth intervals use rate-coordinate variable-step BDF2 (step ratio <=2). Detected leaflet contact/release, sign change of flow or selected branch active sets triggers existing event-aware BE fallback. A clean accepted BE step rebuilds history; zero-Amin local exponential/BE valve graph deliberately stays BE. No artificial minimum area. Endpoint guards cannot certify hidden events, nor is this a fully second-order method at switching surfaces.

For BDF2, integrate a cumulative signed flow I using the same multistep equation as storage: a*(I_new-I_old)+c*(I_older-I_old)=h*Q_new. Positive and negative integrals use the identical coefficients. Opposite KG sweep displacement and all local storage changes are independently audited. This is not trapezoidal postprocessing.

Adaptive mode compares BDF2 to a BE trial, or one BE step to two half steps on restart. The normalized difference is a conservative local defect monitor (O(h^2) on smooth segments), not an exact LTE estimator or a certified global error bound. Accepted samples are not interpolated; rejected trials preserve physical state and flux history. Fixed and adaptive modes are explicit. Bounds, maximum attempt count and minimum step are enforced. Tests cover RC second order and adaptive refinement, analytic inertial diode transport, coupled leaflet events and zero-area fallback.

New original-input Liang normal/Fontan two-grid runs and KS fixed-window run are separate numerical diagnostics, retaining original paper limits. Existing BE results are reused wherever source is unchanged, and no paper status is promoted solely by this experiment.

Known activation knots also invalidate history; both halves of a rejected/failed adaptive trial are audited before committing transport. The step extrema in the CLI receipt describe accepted outer intervals (including any BE internal event subdivisions), not the minimum root-search trial step. Tests include a nonuniform-grid independent BDF2 recurrence and rejected-startup rollback.

After adaptive BE step doubling, constrain the next proposed interval using the actual last accepted history interval; this avoids repeated ratio-triggered fallback. New adaptive inertial diode test uses the exact transport integral. The five fixed-grid original-input runs are pinned in fixed_receipt.json and reused only for matching numerical dependencies (one exact adaptive-only reviewed change).
