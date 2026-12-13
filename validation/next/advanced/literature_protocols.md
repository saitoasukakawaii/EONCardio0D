# Frozen diagnostic protocols

## Liang

The paper describes jointly optimizing initial blood inventory and vascular resistances, but the exact initial volume distribution is still not known. The archived 1650 mL examples are untouched. The prospective one-factor study uses CI only to select a biventricular inventory within the fixed 1750–2200 mL bracket, initially distributing the extra blood by compliance of two systemic venous reservoirs. All original chamber properties and branch parameters are frozen. The other seven Table 2 quantities are not used in selecting the candidate; they are not independent clinical validation. The same final inventory is also tested under a different initial allocation and on the existing Fontan topology, without further parameter fitting. A failed transfer remains a failure of this hypothesis, not proof of what the authors used. The original 5% screen remains fixed.

Source: https://doi.org/10.1152/ajpheart.00245.2014, methods and Table 2. Previous baseline results are transcribed from the exact archived CI run 49094881388, job 151019488970, without repeating its native calculations in this diagnostic.

## KS

The pressure-work audit showed same-sign fluid sweep work and pressure-force work under the current storage convention. To test the consequences without changing any historical solver, build a separate experimental executable by replacing the single pressure-force sign in the pinned RK4 source. The original force equation is left untouched. Keep all inputs, coefficients, cycle windows and original 5% peak thresholds fixed. Compare against previous archived peak metrics. This is a sign-hypothesis sensitivity study, not an independent reference solver and not a paper correction. Endpoint-integrated work is only a diagnostic, not exact stage-integrated energy. The energy sign condition applies to a passive internal exchange, not total active cardiac work.

Kung source metadata now confirms CC BY 4.0 for the author's dataset version 1 (https://data.mendeley.com/datasets/r654xpb8n2/1). It has not yet been downloaded, hashed or executed.
