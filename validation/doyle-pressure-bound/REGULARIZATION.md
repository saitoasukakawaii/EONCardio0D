# DOYLE-QUAL-DYN-06J · Bounded regularization and interval checks

Use the same minimax truth, two starts, parameter box and 20 matched
standard-normal draws as [06I](DESIGN.md). Reuse its unpenalized fits
for six summaries and for the same summaries plus LVEDP. Check the
06H input digest, coordinates, design labels, noise and baseline RMS.
For each log noise SD σ, minimize

    ||log(prediction) − log(data)||² + (σ/τ)² ||z||²

where z contains seven shifts relative to source parameters and τ is
0.10 or 0.20. The penalty favors the source values. The lower scale
imposes stronger shrinkage. Both choices are exploratory. No tuning on
the same 20 draws is used to select a production default.

## Matched synthetic results

Entries give RMS shift error across seven coordinates and 20 draws in
percent, followed by the count of fits within 1e−6 of any parameter limit.

| Signals | σ | No penalty | τ = 0.20 | τ = 0.10 |
|---|---:|---:|---:|---:|
| Six | 0.005 | 4.13 (9) | 1.65 (9) | 1.62 (8) |
| Six + LVEDP | 0.005 | 1.83 (9) | 1.76 (9) | 1.62 (8) |
| Six | 0.020 | 7.14 (17) | 4.08 (14) | 3.19 (5) |
| Six + LVEDP | 0.020 | 5.75 (17) | 4.35 (13) | 3.37 (5) |

At σ = 0.020, τ = 0.10 improved the norm of the parameter error in
19/20 and 20/20 paired draws respectively. At σ = 0.005 these counts
were 10/20 and 16/20. RMS can improve by reducing a few large errors.
The six-summary case remains structurally underdetermined. Shrinkage
can favor this particular truth and does not establish identifiability.

## Two different uncertainty calculations

1. At each estimate use the local log sensitivity J. The Gaussian
   approximation uses the inverse of JᵀJ/σ² + I/τ² for covariance,
   omitting the second term for flat fits. No finite interval is
   returned for rank-deficient flat fits. Marginal 95% half widths
   ignore boundaries, nonlinearities and shrinkage bias. In the LVEDP
   case the Cd intervals contained the truth in only 16/20 draws at
   each noise level for both penalties.
2. For the LVEDP design, construct simultaneous log observation bands
   using the standard normal quantile at 1 − 0.05/12 for six signals.
   Propagate the corners through the following identities in L, min,
   mmHg, using positive flow, the fixed series split, source volume
   offset and the systolic peak at the switch.

       Cls = (LVEDV + 0.5) / PAs
       Rv + Rpa = (29/15) × 0.013 × (Ppa − Pp) / SVl
       Cd = LVEDV / LVEDP

   Bonferroni gives at least 95% simultaneous coverage under the
   assumed Gaussian log errors with known SD and exact identities.
   Both slices covered all three simulated values in 20/20 draws.
   These conservative intervals do not constrain all seven parameters.
   Small synthetic samples cannot establish clinical calibration.

Run after the 06H and 06I steps with the same pinned dependencies.

    python regularization_checks.py
    OPENBLAS_NUM_THREADS=1 python regularization.py perturbation.json design.json > regularization.json

The receipt keeps per-draw estimates, paired improvements, optimizer
start differences, parameter bias and errors, interval widths and counts.
Historical reproduction remains 26/27.
