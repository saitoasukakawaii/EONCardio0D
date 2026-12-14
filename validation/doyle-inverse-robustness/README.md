# DOYLE-QUAL-DYN-05: deterministic noisy and missing observation qualification

This directory contains a small standard-library scenario preparation tool
and targeted native inverse tests. It is a synthetic qualification workflow,
not a statistical estimate of general noise robustness or clinical accuracy.

Given the original JSON-form inverse job and an explicit version-1 recipe:

```json
{
  "schema_version": 1,
  "sigma_scale": 0.01,
  "missing_training_ids": ["row_4", "row_17"],
  "standardized_errors": {"row_1": -0.8, "row_2": 0.5}
}
```

Prepare a new job and its deterministic byte receipt without modifying
the source:

```sh
python validation/doyle-inverse-robustness/prepare_scenario.py original.json recipe.json --emit job --output perturbed.json
python validation/doyle-inverse-robustness/prepare_scenario.py original.json recipe.json --emit receipt --output perturbation-receipt.json
```

The explicit standardized error e_i changes the native-unit target by
sigma*e_i/sqrt(weight_i). Only positive-weight training rows may receive
perturbations; only declared training IDs may be removed. Unspecified rows,
holdouts, weights, model parameters and optimizer options are preserved.
Missing data is omitted, never replaced by fabricated zero measurements.
Unknown or duplicate IDs, overlap between missing and perturbed rows,
nonfinite numbers and removal of all positive training weight are refused.
The tool does not randomly sample errors or infer their distribution.
If a relative inverse-variance weight interpretation is appropriate, sigma
is a prescribed common noise scale; no statistical model is automatically
validated. Original and prepared job hashes bind exact supplied bytes.
Native model validation still belongs to the CLI.

The new CI builds the existing inverse CLI with the already-qualified EONOpt
revision, then runs the standard-library recipe controls and three small
noisy dynamic inverse cases on Linux and Windows. The same independent
two-phase reference defines noiseless targets and verifies the perturbed
objective, gradient, projected stationarity, actual predictions, fitted
model transforms and local minimum. The explicit training layout retains
14 rows (11 positive) and nine holdouts, including the adversarial holdout.
The prescribed errors are not a random ensemble. The tests compare a native
SPG fit and an explicit trust fit on backward Euler, and a matrix-free trust
fit on trapezoidal; all three are executed from the EONOpt-enabled binary.
This is not a new native-only build qualification. A fourth small
diagnostic removes positive rows until the data rank is one and checks that
the independent SVD reviewer withholds full-coordinate covariance. It does
not run an optimizer in the rank-loss case.

No previous accepted literature case is replayed by the new targeted
workflow. There is no claim of general uncertainty coverage, nonlinear
confidence intervals, robust-loss estimation or patient-specific validity.
