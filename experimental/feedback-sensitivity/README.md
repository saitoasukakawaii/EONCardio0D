# NEXT-EXT-21: optional feedback sensitivity and EONOpt integration

Native C++ adapter for explicit named controller parameters (gain,
setpoint, sensor/actuator time constants and delay), ordered physical-time
observations, independently initialized Hybrid feedback trials, and
EONOpt ParameterSpace/Evaluator/Jacobian/pattern search. Includes
physical-coordinate derivative checks against an independent sampled
first-order response and a piecewise BE RC calculation, plus a synthetic
two-parameter inverse. No fitting of historical clinical data. Derivatives
are black-box finite differences, not certified derivatives at hybrid
events or an adjoint. Sensitivities/optimization are not silently enabled
in the solver or GUI.

The current EONOpt main is a README-only repository; the optional CI
pins the development commit 2b44ab6dabf559b2544a7ee85e9158df547ea632
from its open PR #1. Only its serial core source is built, without
vendoring, changing upstream, or making it a production dependency.
The user must supply that checkout; no implicit download by CMake.

    cmake -S experimental/feedback-sensitivity -B build-sensitivity -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-sensitivity --config Release --target test_feedback_sensitivity
    ctest --test-dir build-sensitivity -C Release -R '^feedback_sensitivity$' --output-on-failure -V

The synthetic inverse uses early (0.5 s) and late (2 s) actuator observations to separate gain from response time. The original derivative-study samples are held out from the calibration objective. The prior closely spaced observations exhausted the coordinate-search budget; the numerical derivative and physical fit thresholds are unchanged.
