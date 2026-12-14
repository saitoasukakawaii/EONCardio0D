# NEXT-EXT-20: smooth affine discrete monodromy and orbit stability

Standalone opt-in tool for connected fixed-HR affine storage/R/RL
networks, including prescribed cosine elastance and regular algebraic
junctions. Rejects nonlinear or nonsmooth branches, feedback bindings,
variable HR, coupled mechanics, nonzero injection and disconnected graphs.
No legacy solver or historical paper thresholds changed.

For the exact fixed-grid BE update, propagate the physical sensitivity
columns through (F_x + F_xdot/h) S_new = F_xdot S_old/h. The external
volume ledger and algebraic coordinates are not independent perturbations.
For a closed connected network, eliminate one storage coordinate using
the fixed-total-volume constraint, and audit the full tangent inventory.
This avoids counting a known conserved-volume neutral direction as an
instability. An open network retains all physical coordinates.

Because the admitted map is affine, solve (I-M) delta = P(y0)-y0 and
verify the reconstructed periodic solution with the actual native BE
trajectory, including the eliminated volume coordinate and positivity.
If no verified orbit exists, the derivative alone is NOT labelled stable.
The companion NumPy spectrum tool reports complex discrete multipliers,
eigenpair residuals and eigenvector conditioning, with an explicit
near-unit-circle/inconclusive classification. These are discrete
return-map results. Continuous Floquet multipliers require a time-grid
convergence study; feedback, valve events, saltation and variable-rate
return-time derivatives are not handled here.

Build and run:

    cmake -S experimental/periodic-stability -B build-stability
    cmake --build build-stability --config Release --target eon-periodic-stability
    ./build-stability/eon-periodic-stability case.yaml 400 stability-result
    python experimental/periodic-stability/spectrum.py stability-result

On Windows use the corresponding Release executable. The output folder
must be new. The tests independently check scalar RC, a closed
two-compartment invariant leaf, an RL 2x2 BE matrix and a cosine-activated
time-periodic scalar against its exact continuous multiplier across
three step sizes. No long previously qualified literature case is run.
