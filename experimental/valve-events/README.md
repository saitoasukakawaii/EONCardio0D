# Experimental event-aware leaflet contact

Separate one-coordinate prescribed-drive C++ API. No change to legacy Network, default RK4 or paper inputs. The API locates a lower/upper impact by bisection on free trial trajectories, integrates signed transport to impact, sets angular velocity to zero (inelastic reset), holds at contact until the acceleration is inward, locates release and restarts free integration. It exports event brackets and pre/post-impact speed. At a nonzero closing angle the KS pressure-driven leakage remains present. Forward and reverse transport use RK stage quadrature, not endpoint absolute flow.

The scan interval is bounded by max_step_s. Multiple crossings or a release and recontact fully inside a scan interval may be missed; this is not certified continuous event detection, LTE-adaptive integration or a coupled DAE/whole-heart event solver. No clinical or published-waveform acceptance claim. Default historical modes are untouched.

Analytic tests fix a constant-acceleration impact followed by time-varying torque release at 2 s, check both mirrored stops, angular velocity reset, event bracket and exact integrated sign-changing transport. An independent SciPy DOP853 reference transcribes a synthetic sinusoidal pressure forcing with a 5-degree leak and 75-degree upper stop, without calling the C++ production or experimental code. The reference uses analytically known force reversal times and opposite-stop event roots; time grid and error tolerances are fixed before execution. All raw waveforms and event records are archived.

~~~sh
cmake -S experimental/valve-events -B build-events -DCMAKE_BUILD_TYPE=Release
cmake --build build-events --config Release
ctest --test-dir build-events -C Release --output-on-failure
python experimental/valve-events/verify_independent.py --exe build-events/valve_event_replay --out results/events
~~~

The next step is an event-aware coupled network advance with rollback, state-consistent pressure recomputation and shared flux quadrature; this component does not replace the production cardiac integrator.
