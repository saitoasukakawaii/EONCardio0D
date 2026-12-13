# Opt-in existing-config DAE backend

This is a separate experimental command, not a change to the verified legacy solver or GUI. It uses the existing Config parser and expanded module topology. Fixed-HR activation functions are reproduced explicitly, including Liang cosine/exponential, KS cosine and normalized double Hill. No source parameters are adjusted.

Supported: pressure reservoirs, static junction supply, linear and exponential compliance, time-varying elastance and viscosity, R/L/K, non-inertial resistance diodes, RC/RCL/RCR composites, compatible Pactive cosine sources. Unsupported models (including Liang's **inertial valves**, KS mechanical/leaflet coupling, Shi/Hose square-root orifices, Mynard valves/heart, beds, coronary layers) are rejected rather than converted to approximate physics. Variable HR, true valve collision/contact localization, state-dependent feedback, adaptive local-error control and GUI are still open.

Build and run from the repository root:

~~~sh
cmake -S experimental/dae -B build-dae -DCMAKE_BUILD_TYPE=Release
cmake --build build-dae --config Release --target eon-cardio0d-dae test_dae_adapter
ctest --test-dir build-dae -C Release -R '^experimental_config_adapter$' --output-on-failure
mkdir -p results
build-dae/eon-cardio0d-dae experimental/dae/synthetic_loop.json --duration 2 --steps 4000 --method bdf2 --out results/synthetic-dae
~~~

On MSVC the executable is under Release/. Explicit duration and number of requested steps are required; the old YAML integrator and periodic stopping fields do NOT select or control this backend. Output is absolute physical time, including t=0. Recovery accepts BE substeps if Newton fails and restarts history using accepted states; the exported fixed grid is not resampled. Outputs include order counts, retries, Newton count, maximum scaled residual and same-scheme inventory error. Existing output directories are rejected. No claim of local-truncation error control or clinical use.

CI compares the new BE equations to the old pressure-eliminated BE solver on new short time windows, not full historical periodic calculations. A separate SciPy Radau implementation of the synthetic circulation uses the identical original time grid, no production residual calls and prespecified limits. Raw waveforms, metrics, command, input SHA and failure receipts are archived. Existing paper thresholds and strict failure are untouched.
