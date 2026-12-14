# NEXT-EXT-28 — native event-free BE tangent

Opt-in tangent of one actual HybridNetwork accepted backward Euler step.
Use its existing residual Jacobian at alpha=0, exact diagonal rate mass
for the qualified subset, and rate-coordinate differentiation, avoiding
division by the step size in the tangent matrix. For a prior differential
history direction u, solve J dz=-Fx u; for direct physical parameter p,
solve J dz=-Fp. Reconstruct differential dx=u+h dz and algebraic dx=dz.
Full endpoint state/rate matrices and signed BE branch transport
derivatives are returned. Algebraic history columns are zero; callers
must not interpret them as independent consistent-initialization
directions. Parameters supported: expanded branch resistance,
prescribed pressure and leaflet pressure-torque coefficient Kp.

Scope: affine independent storage (passive/cosine), pressure/junction
nodes, ordinary resistive/inertial branches and free interior leaflets
with Kb=Kv=0. Reject nonpositive volume, contact, near-zero pressure
drop, near area graph boundary, diodes, area valves, coupled mechanics,
unrecognized rate rows, retries and event-crossing steps. This checks the
same endpoint/scan semantics as native advance; it does not certify
absence of hidden continuous events. No event-root, contact/reset,
zero-area history, parameter-dependent initial consistency, adaptive
schedule or clinical sensitivity claim. Production stepping unchanged
apart from a friend declaration for read-only residual access.

Focused tests compare a pressure-storage-RL-R network with a separate
two-by-two closed-form BE solution, including pressure, rate, integrated
flow and inventory tangents, and compare interior leaflet derivatives
with the independently differentiated scalar discrete equation.
Both cases compare two increments of actual native parameter
perturbations. Reject unsupported active sets and event crossings.
Linux/Windows CTest qualification is required; no historical replay.
