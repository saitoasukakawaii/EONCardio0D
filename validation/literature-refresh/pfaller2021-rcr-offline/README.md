# DOYLE-QUAL-09 — Pfaller RCR offline evidence audit

This is a new, independent audit of the accepted synthetic equation-level
RCR qualification from [PR #140](https://github.com/saitoasukakawaii/EONCardio0D/pull/140),
not a new patient-specific validation or a replay of the production solver.
It uses only the Python standard library.

## Original evidence

[Actions run 49272997056](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49272997056);
producing head `659099742bc8ca2b4fc57ab39aabefbf27518308`;
accepted merge `bdebd3eebfca6765432d53e6b880420370ed59df`.
Both native build, independent RCR audit and artifact upload steps passed.

| Platform | Job ID | Artifact ID | ZIP SHA-256 |
|---|---:|---:|---|
| Ubuntu 24.04 | 151595800270 | 16743303959 | af36c964dbd07c767eee346556dda6a2439a01e1c07bcafb3140f41b49848085 |
| Windows 2022 | 151595799869 | 16744768305 | ba1054f4774b8c617ee238f3433e409cc5bc49a80b3c19a57c977f750d85a6c3 |

Download the original ZIP bytes from the run before artifact expiration
(2027-03-14 as recorded by Actions). Save them privately if long-term
reverification is required. Do not extract and recompress the ZIP for this
audit. The pinned hashes are GitHub artifact metadata, not signatures.

```sh
python -B validation/literature-refresh/pfaller2021-rcr-offline/audit.py ubuntu.zip --platform ubuntu-24.04
python -B validation/literature-refresh/pfaller2021-rcr-offline/audit.py windows.zip --platform windows-2022
python -B validation/literature-refresh/pfaller2021-rcr-offline/test_audit.py ubuntu.zip
```

## Independent verification

The verifier checks whole-archive SHA-256, the exact 46-member layout,
bounded expansion and CRCs. It checks every synthetic case configuration,
native summary and original last-beat CSV. A separate scalar backward Euler
recurrence advances from the initial capacitor pressure through both beats;
it does not import the original oracle or production code. The pressure,
signed flows, storage, discrete local conservation (including the
independently reconstructed first sample's predecessor), global endpoint
balance, nonzero asymptotic endpoint residual, original reported metrics and
first-order continuum refinement are checked. The native run intentionally
ends unconverged at two beats; this is not a periodic steady-state pass.

Actual downloaded archives were rehashed and re-audited locally on
2026-12-14: 9/9 cases per platform; no new numerical simulation.

| Maximum or range across the 18 retained case records | Result |
|---|---:|
| Discrete pressure error (mmHg) | 3.8547e-13 |
| Flow error (mL/s) | 2.6645e-15 |
| Storage error (mL) | 3.5528e-15 |
| Local balance residual (mL) | 1.7473e-13 |
| Reported global volume drift (mL) | 9.5036e-14 |
| Continuum refinement order | 0.99042958–0.99964951 |

Six targeted negative checks rejected wrong platform hash, missing member,
changed pressure, altered input, changed metrics, and inconsistent global
balance. Rebound hashes are used only inside tests to isolate content
validation; the CLI always uses pinned platform hashes. The test requires
the retained archive and intentionally does not trigger a new simulation.

Limitations: this checks retained artifacts, not a new native build,
whole-tree equivalence to current main, original clinical cohort, or
cryptographic authenticity. Global maximum drift is the native reported
value; the available last-beat samples allow independent local and endpoint
balance but not an independent reconstruction of every first-beat native
sample. CI artifact expiration remains an external dependency.
