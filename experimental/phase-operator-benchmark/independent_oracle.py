"""Independent finite-difference oracle for synthetic operator benchmark schema 2.

Only Python's standard library; no production solver or derivative call.
The fixture constants match benchmark.cpp, but the primal is reconstructed
from a full-space affine step and an inventory-constrained cycle equation.
"""
import argparse
import json
import math
import sys
from pathlib import Path

MODES = ("explicit_adjoint", "explicit_forward", "matrix_free")
FD_STEPS = (2e-5, 1e-5)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def eye(n):
    return [[float(i == j) for j in range(n)] for i in range(n)]


def multiply(a, b):
    columns = list(zip(*b))
    return [[sum(x*y for x, y in zip(row, col)) for col in columns] for row in a]


def apply(a, x):
    return [sum(v*w for v, w in zip(row, x)) for row in a]


def solve(a, b):
    """Partial-pivot elimination for one or multiple right-hand sides."""
    n = len(a)
    width = len(b[0])
    work = [list(row)+list(rhs) for row, rhs in zip(a, b)]
    scale = max(abs(v) for row in a for v in row)
    require(scale > 0, "Zero matrix")
    for j in range(n):
        pivot = max(range(j, n), key=lambda i: abs(work[i][j]))
        require(abs(work[pivot][j]) > 1e-13*scale, "Singular independent solve")
        work[j], work[pivot] = work[pivot], work[j]
        row = work[j]
        div = row[j]
        for k in range(j, n+width):
            row[k] /= div
        for i in range(n):
            if i != j:
                weight = work[i][j]
                for k in range(j+1, n+width):
                    work[i][k] -= weight*row[k]
                work[i][j] = 0.0
    result = [row[n:] for row in work]
    require(all(math.isfinite(v) for row in result for v in row), "Nonfinite independent solve")
    return result


def power(a, exponent):
    out = eye(len(a))
    while exponent:
        if exponent % 2:
            out = multiply(a, out)
        exponent //= 2
        if exponent:
            a = multiply(a, a)
    return out


def fixture(p):
    require(p in (4, 15, 64), "Unsupported fixture parameters")
    if p <= 15:
        n = 3
        resistance = [2., 3., 4.]
        compliance = [[2., 3., 4.], [1., 3., 4.]]
        reference = [[0., 0., 0.], [-1., 0., 0.]]
        opened = [[False, True, True], [True, True, False]]
        inventory = 20.
    else:
        n = 13
        resistance = [2.+.1*i for i in range(n)]
        compliance = [[2.+.08*i+.2*((i+k)%3) for i in range(n)] for k in range(2)]
        reference = [[.1*((i+2*k)%4) for i in range(n)] for k in range(2)]
        opened = [[i != k for i in range(n)] for k in range(2)]
        inventory = 8.*n
    if p == 4:
        coords = [("R", 0, None, .8), ("C", 1, None, .7),
                  ("C", 0, 1, 1.2), ("V", 0, 1, 2.)]
    else:
        coords = [("R", i, None, .8) for i in range(n)]
        coords += [(kind, i, k, scale) for kind, scale in (("C", 1.2), ("V", 2.))
                   for k in range(2) for i in range(n)]
        coords = coords[:p]
    return resistance, compliance, reference, opened, inventory, coords


def phase_step(r, c, v0, opened, dt, theta):
    # Each edge points from i to (i+1)%n. Assemble conservation law
    # dV/dt=A V+b directly from pressure differences.
    n = len(c)
    a = [[0.]*n for _ in range(n)]
    b = [0.]*n
    for i in range(n):
        if not opened[i]:
            continue
        j = (i+1)%n
        q_i, q_j = 1./(r[i]*c[i]), -1./(r[i]*c[j])
        q0 = -v0[i]*q_i-v0[j]*q_j
        a[i][i] -= q_i; a[i][j] -= q_j; b[i] -= q0
        a[j][i] += q_i; a[j][j] += q_j; b[j] += q0
    lhs = [[float(i == j)-theta*dt*a[i][j] for j in range(n)] for i in range(n)]
    rhs = [[float(i == j)+(1-theta)*dt*a[i][j] for j in range(n)]+[dt*b[i]]
           for i in range(n)]
    return solve(lhs, rhs)+[[0.]*n+[1.]]


def orbit(r, c, v0, opened, inventory, scheme, durations=(.7, .3), steps=40):
    require(scheme in ("be", "trapezoidal"), "Unsupported time scheme")
    theta = 1. if scheme == "be" else .5
    n = len(r)
    maps = [phase_step(r, c[k], v0[k], opened[k], duration/steps, theta)
            for k, duration in enumerate(durations)]
    cycle = eye(n+1)
    for a in maps:
        cycle = multiply(power(a, steps), cycle)
    # Full-space closure, replacing one redundant conservation equation
    # by total inventory rather than using the native reduced chart.
    lhs = [[float(i == j)-cycle[i][j] for j in range(n)] for i in range(n-1)]
    rhs = [[cycle[i][n]] for i in range(n-1)]
    lhs.append([1.]*n); rhs.append([inventory])
    x = [row[0] for row in solve(lhs, rhs)]+[1.]
    initial = x[:n]
    net = [0.]*n
    samples = []
    for k, duration in enumerate(durations):
        def observation():
            pressure = [(x[i]-v0[k][i])/c[k][i] for i in range(n)]
            flow = [(pressure[i]-pressure[(i+1)%n])/r[i] if opened[k][i] else 0.
                    for i in range(n)]
            return x[:n], pressure, flow, net.copy()
        old = observation()
        phase = [old]
        dt = duration/steps
        for _ in range(steps):
            x = apply(maps[k], x)
            current = observation()
            for i in range(n):
                net[i] += dt*((1-theta)*old[2][i]+theta*current[2][i])
            old = observation()
            require(abs(sum(x[:n])-inventory) < 2e-9*(1+inventory), "Inventory drift")
            phase.append(old)
        samples.append(phase)
    for i in range(n):
        require(abs(x[i]-initial[i]) < 2e-9*(1+abs(initial[i])), "Cycle closure failure")
        require(abs(x[i]-initial[i]-net[(i-1)%n]+net[i]) < 2e-9*(1+inventory),
                "Cycle transport ledger mismatch")
    return samples


def weighted_values(p, rows, scheme, coordinate, delta):
    r, c, v0, opened, inventory, coords = fixture(p)
    if coordinate is not None:
        kind, i, phase, scale = coords[coordinate]
        if kind == "R":
            r[i] *= math.exp(scale*delta)
        else:
            for k in range(2):
                if phase is None or phase == k:
                    if kind == "C":
                        c[k][i] *= math.exp(scale*delta)
                    else:
                        v0[k][i] += scale*delta
    samples = orbit(r, c, v0, opened, inventory, scheme)
    n = len(r)
    values = []
    for i in range(rows):
        k, step = (i//8)%2, (i//16)%41
        node, edge = (i//16)%n, (i//16)%n
        group = [(0,node,1.), (1,node,1.), (1,(node+2)%n,.25), (2,edge,1.),
                 (2,(edge+2)%n,1.), (3,edge,1.), (3,(edge+2)%n,.5), (0,(node+1)%n,1.)]
        kind, index, weight = group[i%8]
        values.append(math.sqrt(weight/rows)*samples[k][step][kind][index])
    return values


def finite_difference(p, rows, scheme, eps):
    cols = []
    for j in range(p):
        plus = weighted_values(p, rows, scheme, j, eps)
        minus = weighted_values(p, rows, scheme, j, -eps)
        cols.append([(a-b)/(2*eps) for a,b in zip(plus,minus)])
    return list(zip(*cols))


def curvature(j, d):
    result = [0.]*len(d)
    for row in j:
        value = sum(a*b for a,b in zip(row,d))
        for k,v in enumerate(row):
            result[k] += v*value
    return [x+.1*(k%5)*d[k] for k,x in enumerate(result)]


def direction(i, p):
    return [(.1*((7*k+3*i)%19-9)+.15)/math.sqrt(p) for k in range(p)]


def check_vectors(a, b, tol, label):
    require(len(a) == len(b), f"{label}: vector dimension")
    largest = 0.
    for x,y in zip(a,b):
        require(type(x) in (int,float) and math.isfinite(x) and math.isfinite(y),
                f"{label}: nonfinite vector")
        err = abs(x-y)
        largest = max(largest,err)
        require(err <= tol*(1+max(abs(x),abs(y))), f"{label}: mismatch {x} vs {y}")
    return largest


def reference_actions(p, rows, scheme, count):
    # Two step sizes guard against accepting a numerically unstable oracle.
    coarse = finite_difference(p, rows, scheme, FD_STEPS[0])
    fine = finite_difference(p, rows, scheme, FD_STEPS[1])
    out = [curvature(fine,direction(i,p)) for i in range(count+1)]
    error = 0.
    for i,ref in enumerate(out):
        error = max(error,check_vectors(curvature(coarse,direction(i,p)),ref,2e-7,"FD step refinement"))
    return out,error


def verify_report(report):
    require(report.get("schema_version") == 2 and report.get("action_vectors_retained") is True,
            "Expected schema 2 with retained vectors")
    count, repeats = report["actions"], report["replicates"]
    require(type(count) is int and 1 <= count <= 20 and type(repeats) is int and 1 <= repeats <= 3,
            "Oracle accepts a bounded campaign: <=20 actions and <=3 repeats")
    seen = set()
    max_error = max_refinement = 0.
    cases = []
    require(0 < len(report["scenarios"]) <= 24, "Invalid scenario count")
    for case in report["scenarios"]:
        p,rows,scheme = case["parameters"],case["rows"],case["scheme"]
        require(type(p) is int and p in (4,15,64) and type(rows) is int and 1 <= rows <= 4096
                and scheme in ("be","trapezoidal") and (p,rows,scheme) not in seen,
                "Invalid or duplicate scenario")
        seen.add((p,rows,scheme))
        require(case["nodes"] == (3 if p <= 15 else 13), "Fixture node count mismatch")
        reference, refinement = reference_actions(p,rows,scheme,count)
        error = 0.
        evidence = case["replicate_action_vectors"]
        require(set(evidence) == set(MODES), "Missing native comparison mode")
        for mode in MODES:
            require(len(evidence[mode]) == repeats, "Replicate count mismatch")
            for record in evidence[mode]:
                require(len(record["outputs"]) == count, "Action count mismatch")
                for actual,expected in zip([record["warmup"],*record["outputs"]],reference):
                    error = max(error,check_vectors(actual,expected,2e-6,mode))
        max_error = max(max_error,error)
        max_refinement = max(max_refinement,refinement)
        cases.append({"parameters":p,"rows":rows,"scheme":scheme,
                      "max_native_fd_difference":error,"max_fd_refinement_difference":refinement})
    return {"schema_version":1,"method":"independent full-space theta cycle, centered FD columns",
            "fd_steps":list(FD_STEPS),"max_native_fd_difference":max_error,
            "max_fd_refinement_difference":max_refinement,"scenarios":cases}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    require(args.report.stat().st_size <= 16*1024*1024,"Report too large")
    print(json.dumps(verify_report(json.loads(args.report.read_text(encoding="utf-8"))),indent=2,allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError,OverflowError) as error:
        print(f"independent oracle: {error}",file=sys.stderr)
        sys.exit(1)
