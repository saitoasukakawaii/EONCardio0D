# Independent closed-loop CVSim-21 continuous timing verification

This is a separate verifier of the new continuous event policy, not a new
clinical or original discrete-source reproduction. The independent Python
DOP853 reference uses its own 21 volume trajectory and independently
implemented phase/refractory scheduling, advances the original unmodified
MIT-LCP C queue_ptr through a thin ctypes bridge at 256 Hz, and computes
every effector from its own sensed pressures. It never reads native clock
or feedback histories to drive integration. Existing native 70 s tight
trajectory is used only for scoring. Same author initial pressures/volumes
and 153 parameters, pinned hashes. No EON native residual, C++ time driver,
clock or feedback library linked to the reference. Independent graph law
is the Python graph already checked in the event PR, with a new independent
integration/controller loop. Compare all 21 pressures, 21 volumes, 24 flows,
HR and both event sequences at original physical timestamps. Prospective
numerical acceptance limits in verify_closed.py. No parameter fit or phase
shift. Original strict discrete volume-tilt FAILED remains unchanged.

Linux reference only (uses C shared library and SciPy); native solver was
built/tested on Windows in PR #21. CI uses already archived native output
and source parameter files, not re-running validated native cases. Raw
archive links may expire; report and producing dependency hashes persist.
