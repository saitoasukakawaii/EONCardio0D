# Advanced experimental modules — scope and acceptance

This slice does not change the legacy Network, RK4, backward Euler, configurations, historical evidence or paper thresholds.

- `implicit.hpp` implements a dense residual-based index-1 DAE building block: explicit differential mask, row scales, mixed consistent initialization, optional combined analytic Jacobian, finite-difference fallback, pivoted Newton solve and backtracking, BE and variable-step BDF2 (ratio <= 2), transactional bisection on failed steps.
- Recovery is **not** an LTE-based adaptive integrator. No root localization, general high-index DAE solver, sparse algebra, complementarity, integration into Network, YAML or GUI. Invalid or singular constraints fail rather than being regularized.
- `feedback.hpp` separates sampled delayed effector dynamics from a physiological phase clock. The response is exact between piecewise-constant targets, with explicit prehistory and no future observation interpolation. The new rate affects subsequent time only. It is not an implementation of the full Ursino or Heldt reflex network. No default fixed-HR waveform changes.
- Synthetic C++ tests use independent analytic RC/RCR solutions, a manufactured time-varying nonlinear inertial system, singular residual and recovery tests, exact delayed first-order responses and piecewise heart rates. Thresholds are fixed in the tests before running. These are software-level tests, not paper acceptance.

Build independently from the repository root:

~~~sh
cmake -S validation/next/advanced -B build-advanced -DCMAKE_BUILD_TYPE=Release
cmake --build build-advanced --config Release
ctest --test-dir build-advanced -C Release --output-on-failure
~~~
