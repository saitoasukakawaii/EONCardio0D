"""Independent closed-form two-chamber energy tests on uneven, reversing transfers."""
import argparse
import json
import math
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

UNIT = 133.322e-6


def moments(points, n):
    """Integrate q and q². Also compute endpoint sums on the BE subgrid."""
    period = points[-1][0]
    grid = [period*i/n for i in range(1, n)]
    net = square = endpoint = cross = damping = 0.
    for (a, x), (b, y) in zip(points, points[1:]):
        net += (b-a)*(x+y)/2
        square += (b-a)*(x*x+x*y+y*y)/3
        inner = [u for u in grid if a < u < b]
        if x*y < 0:
            inner.append(a-(b-a)*x/(y-x))
        t, q = a, x
        for s in sorted(inner)+[b]:
            r = x+(y-x)*(s-a)/(b-a)
            delta = .5*(s-t)*(q+r)
            endpoint += (s-t)*r*r
            cross += r*delta
            damping += .5*delta*delta
            t, q = s, r
    return net, square, endpoint, cross, damping


def test(exe, count):
    rng = Random(202212)
    maximum = {}
    with TemporaryDirectory() as folder:
        path = Path(folder)/"case.json"
        for i in range(count):
            hr = rng.uniform(30., 180.)
            period = 60./hr
            n = rng.choice([2, 3, 7, 16, 25, 36, 72, 103, 257])
            times = [0.]+sorted(period*rng.random() for _ in range(rng.randrange(1, 50)))+[period]
            q = rng.choices([-2., 0., 1., 3., -4., 5., -7.5], k=len(times)-1)
            points = list(zip(times, q+q[:1]))
            net, square, endpoint, cross, damping = moments(points, n)
            e1, e2 = rng.uniform(.1, 2.), rng.uniform(.1, 2.)
            a, b = rng.uniform(-20., 70.), rng.uniform(-20., 70.)
            s1, s2 = rng.random(), rng.random()
            viscosity = s1+s2
            ext = UNIT*(a-b)*net
            elastic = UNIT*net*(30*e2-20*e1+.5*net*(e1+e2))

            def node(name, e, shift, pressure, visc):
                return dict(type="Chamber", name=name, activation="cosine", Ep=e, Ea=0,
                            Vinit=100+shift, V0=100, Pext=pressure, S=visc,
                            start=0, rise=.3*period, fall=.3*period)

            case = dict(hr=hr, duration_s=period, total_steps=n,
                        sample_every=n, first_sample=1,
                        modules=[node("a", e1, 20, a, s1), node("b", e2, 30, b, s2),
                                 {"type": "FlowSource", "name": "x", "from": "a", "to": "b"}],
                        boundaries=[dict(name="x", kind="transfer", samples=points)])
            for method in ("rk4", "backward_euler"):
                case["integrator"] = method
                path.write_text(json.dumps(case), encoding="utf-8")
                report = json.loads(subprocess.check_output(
                    [exe, path, "--energy", "--out", path.parent/"out"], text=True))
                e = report["energy"]
                be = method == "backward_euler"
                leak = UNIT*viscosity*(endpoint if be else square)
                damp = UNIT*(e1+e2)*damping if be else 0.
                adjust = UNIT*viscosity*(endpoint-cross) if be else 0.
                targets = dict(external_j=ext, stored_change_j=elastic, viscous_loss_j=leak,
                               be_damping_j=damp, be_transfer_correction_j=adjust,
                               transfer_j=elastic-ext+damp+leak-adjust, accounted_error_j=0.,
                               max_cumulative_error_j=0.)
                for field, expected in targets.items():
                    error = abs(e[field]-expected)
                    if not math.isfinite(error) or error > 1.e-10:
                        raise ValueError((i, method, field, e[field], expected))
                    maximum[field] = max(error, maximum.get(field, 0.))
    print(count*2, "source checks, max errors (J)", maximum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--count", type=int, default=8)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("positive count required")
    test(args.exe.resolve(), args.count)
