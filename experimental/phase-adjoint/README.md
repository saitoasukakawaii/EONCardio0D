# DOYLE-04G1–G2 and G3 synthetic qualification: fixed-clock periodic adjoint

Opt-in C++17 EON::PhaseAdjoint. No changes to previously verified phase_network.hpp
or phase_tangent.hpp. Admit only fixed inventory, fixed time grids, fixed
scheduled topology, affine storage and resistive branches. Objectives are
explicit weighted linear or squared terms on V, P, Q or signed cumulative
branch transport at a chosen (phase, local step), including either one-sided
event sample. Positive or negative linear weights; nonnegative squared weights.
No hidden interpolation, peak derivative, time normalization, valve event-time
derivative or clinical objective.

Use one accepted periodic primal trajectory for all objectives. Each objective
has two reverse sweeps. First, with zero terminal covector, obtain its partial
initial-volume gradient. Use the fixed inventory chart B=[I;-1^T] and reduced
period map M_r; solve (I-M_r)^T mu=B^T J_x. Lift mu as [mu;0] at the cycle
end, and reverse again including all direct observable terms. The second
sweep contracts the parameter forcing with the discrete implicit adjoint.
The projected origin covector must equal mu. Cumulative transport is reset
only at the beginning of a cycle, so it is not part of the periodic constraint.

At a same-phase step, L=I-theta*h*M, R=I+(1-theta)*h*M. Given lambda_V and
lambda_I on the new state, solve a=L^(-T)(lambda_V+theta*h*Q_V^T*lambda_I).
Old volume covector is R^T*a+(1-theta)*h*Q_V^T*lambda_I. Parameter
contraction is a^T*h*B_inc*((1-theta)*Q_param_old+theta*Q_param_new)
plus the direct signed transport term. Scheduled reset has identity V/I
Jacobian and no time derivative; pressure and flow observation laws are
independently evaluated on both sides. Parameters have the same local
relative/additive scaling as the tangent module. At active admissibility
boundaries a formal gradient need not have a feasible two-sided perturbation.

Tests: five synthetic mixed objectives, six parameters, BE and trapezoid,
60 adjoint/independent central FD and forward-tangent duality checks; invalid
terms and duplicates rejected. Separate two-parameter synthetic recovery
using a bounded damped Newton iteration, local 2x2 determinant check and
one unused held-out pressure. This is a targeted inverse qualification, not
a general inverse optimizer or structural identifiability certificate.
No historical literature solve or archived sensitivity rerun. Dual-platform CI.
General YAML/CLI/GUI and arbitrary multi-parameter inverse optimizer pending.

    cmake -S experimental/phase-adjoint -B build-phase-adjoint
    cmake --build build-phase-adjoint --config Release
    ctest --test-dir build-phase-adjoint -C Release -V
