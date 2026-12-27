"""Exercise the file and process contracts used by the editor and validation scripts."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class CliTests(unittest.TestCase):
    exe = None

    def setUp(self):
        if self.exe is None:
            self.skipTest("Run test_cli.py with the path to eon-cardio0d")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.case = self.folder / "模型 case.json"
        self.output = self.folder / "结果 output"

    def invoke(self, config, *options, code=0, output=None):
        source = json.dumps(config).encode()
        self.case.write_bytes(source)
        process = subprocess.run(
            [self.exe, self.case, "--out", output or self.output, *options],
            cwd=self.folder, capture_output=True, timeout=30,
        )
        self.assertEqual(process.returncode, code, process.stderr)
        self.assertEqual(self.case.read_bytes(), source)
        if code == 1:
            self.assertEqual(process.stdout, b"")
            self.assertIn(b"eon-cardio0d:", process.stderr)
            self.assertFalse(self.output.exists())
            self.assertFalse(self.case.with_suffix(".csv").exists())
            return
        self.assertEqual((self.output / self.case.name).read_bytes(), process.stdout)
        with (self.output / self.case.with_suffix(".csv").name).open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
        return json.loads(process.stdout), rows

    def test_fixed_duration_schedule(self):
        cfg = dict(hr=60,duration_s=1.25,total_steps=20,modules=[
            dict(type="Junction",name="source",Qsource=3),
            {"type":"R","name":"in","from":"source","to":"tank","R":2},
            dict(type="C",name="tank",C=1,Vinit=10)])
        for method in ("rk4","backward_euler"):
            for waves in ([], [dict(name="source",kind="flow",samples=[[0,3],[.45,-2],[.66,8],[1,3]])]):
                cfg.update(integrator=method, boundaries=waves)
                base, full = self.invoke(cfg)
                self.assertEqual(len(full),20)
                summary, rows = self.invoke(dict(cfg,sample_every=5,first_sample=4))
                self.assertEqual(summary["mode"],"time_course")
                self.assertEqual(summary["samples"],4)
                self.assertEqual(summary["total_steps"],20)
                self.assertEqual(summary["last_sample_s"],1.1875)
                self.assertNotIn("converged",summary)
                self.assertLess(summary["volume_max_residual_ml"],1e-10)
                self.assertEqual(base["boundary_net_ml"],summary["boundary_net_ml"])
                self.assertAlmostEqual(summary["boundary_net_ml"],float(full[-1]["V_tank"])-10)
                prev_time, prev_vol = 0,10
                for row,index in zip(rows,(4,9,14,19)):
                    for key in ("time_s","P_source","V_tank","Q_in"):
                        self.assertEqual(row[key],full[index-1][key])
                    self.assertNotIn("phase_s",row)
                    time,volume = float(row["time_s"]),float(row["V_tank"])
                    self.assertAlmostEqual((time-prev_time)*float(row["Mean_Q_in"]),volume-prev_vol)
                    prev_time, prev_vol = time,volume
                _, right=self.invoke(dict(cfg,sample_every=5))
                self.assertEqual([r["time_s"] for r in right],[r["time_s"] for r in full[4::5]])

    def test_absolute_input_budget(self):
        cfg = dict(hr=60,duration_s=2,total_steps=2,sample_every=2,first_sample=1,modules=[
            dict(type="Junction",name="source"),
            {"type":"R","name":"in","from":"source","to":"tank","R":2},
            dict(type="C",name="tank",C=1,Vinit=10),
            dict(type="C",name="other",C=1,Vinit=5),
            {"type":"FlowSource","name":"drive","from":"tank","to":"other"}],
            boundaries=[
                dict(name="source",kind="flow",clock="absolute",samples=[[.25,1],[.75,5]]),
                dict(name="tank",kind="injection",clock="absolute",
                     samples=[[1.99,0],[1.991,1000],[1.999,1000],[2,0]]),
                dict(name="tank",kind="reference",clock="absolute",samples=[[0,0],[2,3]]),
                dict(name="drive",kind="transfer",clock="absolute",samples=[[1.25,-2],[2.25,6]])])
        for method in ("rk4","backward_euler"):
            net = 8 if method=="rk4" else 9
            info, rows = self.invoke(dict(cfg,integrator=method),"--energy")
            self.assertEqual(len(rows),1)
            self.assertEqual(info["last_sample_s"],1)
            self.assertAlmostEqual(info["boundary_net_ml"],9+net)
            self.assertAlmostEqual(info["volume_max_residual_ml"],0)
            self.assertAlmostEqual(info["energy"]["accounted_error_j"],0)
            inputs = info["absolute_inputs"]
            self.assertEqual([x["kind"] for x in inputs],["flow","injection","transfer"])
            for item,(pos,neg,actual) in zip(inputs,[(8,0,net),(9,0,9),(1,2.75,-1.75)]):
                self.assertAlmostEqual(item["requested_positive_ml"],pos)
                self.assertAlmostEqual(item["requested_negative_ml"],neg)
                self.assertAlmostEqual(item["requested_net_ml"],pos-neg)
                self.assertAlmostEqual(item["applied_net_ml"],actual)

    def test_absolute_periodic_rejection(self):
        cfg = dict(hr=60,modules=[dict(type="C",name="tank",C=1,Vinit=10)],
                   boundaries=[dict(name="tank",kind="injection",clock="absolute",samples=[[0,0],[1,0]])])
        self.invoke(cfg,code=1)

    def test_valve_contact_output(self):
        def valve(name,q):
            return {"type":"Valve","name":name,"from":"A","to":"B","R":0,"L":1,
                    "contact":"stage_only","Qinit":q}
        cfg = dict(hr=60,duration_s=1,total_steps=1,integrator="rk4",modules=[
            dict(type="Pressure",name="A",P=0),dict(type="Pressure",name="B",P=1),
            valve("Q_av",.25),
            {"type":"MynardValve","name":"d","from":"A","to":"B","Amax":2,"Amin":1,
             "length":1e6,"Kvo":1e-6,"Kvc":1e-6,"rho":1,"zeta0":.5},
            valve("second",3),dict(valve("third",.25),contact="projected")])
        _, (row,) = self.invoke(cfg)
        self.assertAlmostEqual(float(row["Raw_Q_av"]),-.25)
        self.assertAlmostEqual(float(row["Q_av"]),0)
        self.assertAlmostEqual(float(row["Mean_Q_av"]),.125)
        self.assertAlmostEqual(float(row["Raw_Q_second"]),2)
        self.assertAlmostEqual(float(row["Q_second"]),2)
        self.assertTrue(.49<float(row["Zeta_d"])<.5)
        self.assertEqual(float(row["Q_third"]),0)
        self.assertNotIn("Raw_Q_third",row)

    def test_invalid_analytic_laws(self):
        def reject(module,method="rk4"):
            self.invoke(dict(hr=60,integrator=method,modules=[module]),code=1)
        chamber = dict(type="Chamber",activation="fourier",name="v",Vinit=1,Ea=1,Ep=0,
                       wave_period_s=1,harmonics=[[1,0]])
        for terms in ([], [1], [[1]], [[0,1]], [["0",0]], [[True,False]], [[0,0]]*65):
            reject(dict(chamber,harmonics=terms))
        reject(dict(chamber,cutoff_s=0))
        reject(dict(chamber,wave_period_s=-1))
        reject(dict(chamber,tangent="automatic"))
        reject(dict(chamber,Pext_amp=-2))
        reject(dict(chamber,Pext_period_s=1))
        reject(dict(chamber,S=1))
        reject(chamber,"backward_euler")
        atrium = dict(type="Chamber",activation="additive_cosine",name="a",Ea=1,A=2,B=.5,
                      Vinit=2,start=.75,duration_s=.5)
        for extra in (dict(A=0),dict(B=-1),dict(start=1),dict(duration_s=1.1),dict(V0=-1)):
            reject(dict(atrium,**extra))
        for method,kind,inductance,contact in (("backward_euler","Valve",1,"stage_only"),
                                                ("rk4","Valve",0,"projected"),
                                                ("rk4","Valve",1,"wrong"),
                                                ("rk4","RL",1,"stage_only")):
            self.invoke(dict(hr=60,integrator=method,modules=[
                dict(type="C",name="A",C=1,Vinit=2),dict(type="Pressure",name="B",P=1),
                {"type":kind,"name":"flow","from":"A","to":"B","R":1,
                 "L":inductance,"contact":contact}]),code=1)

    def test_invalid_time_course(self):
        cfg = dict(hr=60,duration_s=1,total_steps=5,
                   modules=[dict(type="C",name="tank",C=1,Vinit=10)])
        for bad in (dict(duration_s=0),dict(sample_every=0),dict(total_steps=0),dict(total_steps=2.5),
                    dict(first_sample=0),dict(first_sample=2),dict(sample_every=6),dict(max_cycles=2),
                    dict(tol=.01),dict(stable_cycles=2),dict(steps_per_cycle=3)):
            self.invoke(dict(cfg,**bad),code=1)
        for key in ("duration_s","total_steps"):
            self.invoke({k:v for k,v in cfg.items() if k!=key},code=1)
        for opts in (("--steps","3"),("--cycles","3"),("--pv-work",),("--diagnostics",),
                     ("--rcr-periodic-init",)):
            self.invoke(cfg,*opts,code=1)

    def test_pressure_volume_path(self):
        # With a single resistive feed, the true phase-zero state on beat
        # three is exactly the final state emitted at the end of beat two.
        cfg = dict(hr=60, steps_per_cycle=48, tol=1e-12, modules=[
            dict(type="Chamber", name="X", Ep=.4, Ea=.5, activation="cosine",
                 start=0, rise=.2, fall=.3, Vinit=90),
            {"type": "R", "name": "feed", "from": "inlet", "to": "X", "R": 3},
            dict(type="Pressure", name="inlet", P=20)])
        for method in ("backward_euler", "rk4"):
            for waves in ([], [dict(name="inlet",kind="pressure",
                                    samples=[[0,20],[.251,33],[.998,19],[1,20]])]):
                cfg.update(integrator=method, boundaries=waves)
                summary, before=self.invoke(cfg, "--cycles", "2", code=2)
                self.assertNotIn("pressure_volume", summary)
                plain, reference=self.invoke(cfg, "--cycles", "3", "--diagnostics", code=2)
                info, rows=self.invoke(cfg, "--cycles", "3", "--diagnostics", "--pv-work", code=2)
                pv, = info.pop("pressure_volume")["chambers"]
                self.assertEqual(plain, info)
                self.assertEqual(reference, rows)
                self.assertEqual(pv["node"], "X")
                self.assertNotIn("loop_work_j", pv)
                self.assertNotIn("closure_correction_j", pv)
                points=[(float(r["V_X"]),float(r["P_X"])) for r in [before[-1],*rows]]
                self.assertEqual(points[0], (pv["start_volume_ml"], pv["start_pressure_mmhg"]))
                integral=sum((p+q)*(v-w)/2 for (v,p),(w,q) in zip(points,points[1:]))
                self.assertAlmostEqual(pv["path_work_j"], integral*133.322e-6, places=12)
        cfg.update(tol=1e-6, max_cycles=200)
        summary, _=self.invoke(cfg, "--pv-work")
        pv, = summary["pressure_volume"]["chambers"]
        self.assertAlmostEqual(pv["loop_work_j"],pv["path_work_j"]+pv["closure_correction_j"],places=12)

    def test_flow_boundary_without_pressure_reservoir(self):
        for method, supply in (("backward_euler", 2), ("rk4", -2)):
            with self.subTest(method=method):
                cfg = dict(hr=60, integrator=method, modules=[
                    dict(type="Junction", name="J", Qsource=supply),
                    dict(type="C", name="S", Vinit=10, C=1),
                    {"type": "R", "name": "Q_feed", "from": "J", "to": "S", "R": 1},
                ])
                summary, rows = self.invoke(cfg, "--steps", "4", "--cycles", "2", "--diagnostics", code=2)
                self.assertFalse(summary["converged"])
                self.assertEqual(summary["cycles"], 2)
                self.assertIn("boundary_net_ml", summary)
                self.assertAlmostEqual(summary["boundary_net_ml"], 2 * supply)
                self.assertLess(summary["volume_max_drift_ml"], 1e-8)
                transport, = summary["diagnostics"]["branch_transport"]
                self.assertAlmostEqual(transport["net_ml"], supply)
                self.assertIn(summary["beat_error_channel"], rows[0])
                columns = ["phase_s", "P_J", "P_S", "V_J", "V_S", "Q_feed"]
                if method == "rk4":
                    columns.append("Mean_Q_feed")
                self.assertEqual(list(rows[0]), columns)
                self.assertEqual([float(r["phase_s"]) for r in rows], [.25, .5, .75, 1.])
                self.assertAlmostEqual(float(rows[-1]["V_S"]), 10 + 2 * supply)

    def test_invalid_options_and_overwrite_protection(self):
        cfg = dict(hr=60, modules=[dict(type="C", name="S", Vinit=10, C=1)])
        self.invoke(cfg, code=1, output=self.folder)  # JSON output would replace the input.
        self.invoke(cfg, "--steps", "2.5", code=1)
        self.invoke(cfg, "--out", code=1)

    def test_boundary_input_and_busy_output_preserved(self):
        model = self.folder / "input.yaml"
        model.write_text("hr: 60\nmodules: [{type: C, name: S, Vinit: 10, C: 1}]\n", encoding="utf-8")
        self.output.mkdir()
        sidecar = self.output / "input.json"
        source = json.dumps([dict(name="S", kind="reference", samples=[[0, 3], [1, 3]])]).encode()
        sidecar.write_bytes(source)
        args = [self.exe, model, "--out", self.output]
        p = subprocess.run([*args, "--boundaries", sidecar], capture_output=True, timeout=30)
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"overwrite the input", p.stderr)
        self.assertEqual(sidecar.read_bytes(), source)
        self.assertEqual(list(self.output.iterdir()), [sidecar])
        stage = self.output / "input.csv.writing"
        stage.mkdir()
        pending = stage / "previous.csv"
        pending.write_bytes(b"recovery")
        p = subprocess.run(args, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"staging directory", p.stderr)
        self.assertEqual(pending.read_bytes(), b"recovery")
        self.assertEqual(sidecar.read_bytes(), source)
        self.assertFalse((self.output / "input.csv").exists())

    def test_prescribed_boundaries(self):
        cfg = dict(hr=60, steps_per_cycle=4, max_cycles=2,
                   modules=[dict(type="C", name="S", Vinit=10, C=1)])
        waves = [dict(name="S", kind="injection", samples=[[0, 0], [.5, 4], [1, 0]]),
                 dict(name="S", kind="reference", samples=[[0, 3], [.5, -1], [1, 3]])]
        sidecar = self.folder / "边界.json"
        sidecar.write_text(json.dumps(waves), encoding="utf-8")
        yaml = self.folder / "waves.yaml"
        yaml.write_text("- {name: S, kind: injection, samples: [[0, 0], [.5, 4], [1, 0]]}\n"
                        "- {name: S, kind: reference, samples: [[0, 3], [.5, -1], [1, 3]]}\n",
                        encoding="utf-8")
        self.invoke(dict(cfg, boundaries=waves), "--boundaries", sidecar, code=1)
        for kind, points in (("velocity", [[0, 1], [1, 1]]), ("injection", [[0, "1"], [1, 1]]),
                             ("flow", [[0, 1], [1, 1]]), ("reference", [[0, 1], [1, 2]])):
            self.invoke(dict(cfg, boundaries=[dict(name="S", kind=kind, samples=points)]), code=1)
        for method in ("backward_euler", "rk4"):
            cfg["integrator"] = method
            summary, rows = self.invoke(dict(cfg, boundaries=waves), code=2)
            self.assertAlmostEqual(summary["boundary_net_ml"], 4)
            self.assertLess(summary["volume_max_drift_ml"], 1e-9)
            self.assertAlmostEqual(float(rows[-1]["P_S"]), 17)
            self.assertAlmostEqual(float(rows[0]["V_S"]), 12.25 if method == "rk4" else 12.5)
            for flag, file in (("--boundaries", yaml), ("--studio-boundaries", sidecar)):
                self.assertEqual(self.invoke(cfg, flag, file, code=2), (summary, rows))

    def test_prescribed_transfer(self):
        driver = {"type": "FlowSource", "name": "AV", "from": "A", "to": "B"}
        cfg = dict(hr=60, steps_per_cycle=2, max_cycles=2,
                   modules=[dict(type="C", name="A", Vinit=20, C=1),
                            dict(type="C", name="B", Vinit=30, C=.5), driver])
        wave = dict(name="AV", kind="transfer", samples=[[0,-2], [.25,6], [1+1e-10,-2+1e-9]])
        self.invoke(cfg, code=1)
        self.invoke(dict(cfg, boundaries=[wave, wave]), code=1)
        self.invoke(dict(cfg, modules=[*cfg["modules"][:2], dict(driver,R=1)], boundaries=[wave]), code=1)
        sidecar = self.folder / "transfer.yaml"
        sidecar.write_text("- {name: AV, kind: transfer, samples: [[0,-2], [.25,6], [1,-2]]}\n",
                           encoding="utf-8")
        for method in ("backward_euler", "rk4"):
            cfg["integrator"] = method
            summary, rows = self.invoke(dict(cfg, boundaries=[wave]), "--diagnostics", code=2)
            self.assertEqual(self.invoke(cfg, "--boundaries", sidecar, "--diagnostics", code=2),
                             (summary, rows))
            self.assertNotIn("CO_L_min", summary)
            self.assertNotIn("boundary_net_ml", summary)
            self.assertLess(summary["volume_max_drift_ml"], 1e-9)
            entry, = summary["diagnostics"]["branch_transport"]
            self.assertEqual(entry["branch"], "AV")
            self.assertAlmostEqual(entry["net_error_ml"], 0)
            for key, value in dict(net_ml=2, forward_ml=2.25, reverse_ml=.25).items():
                self.assertAlmostEqual(entry[key], value)
                self.assertAlmostEqual(entry["prescribed"][key], value, places=13)
            self.assertAlmostEqual(sum(float(r["Mean_Q_AV"])*.5 for r in rows), 2)
            self.assertAlmostEqual(float(rows[-1]["Q_AV"]), -2)
            self.assertAlmostEqual(float(rows[-1]["V_A"]), 16)
            self.assertAlmostEqual(float(rows[-1]["V_B"]), 34)
            course = dict(hr=60, integrator=method, modules=cfg["modules"], boundaries=[wave],
                          duration_s=2, total_steps=6, sample_every=3)
            out, recorded = self.invoke(course)
            self.assertAlmostEqual(out["boundary_net_ml"], 0)
            self.assertEqual(len(recorded), 2)
            for row in recorded:
                self.assertAlmostEqual(float(row["Mean_Q_AV"]), 2)

    def test_pulses_between_output_samples(self):
        cfg = dict(hr=60, steps_per_cycle=4, max_cycles=2, modules=[
            dict(type="Junction", name="pump"), dict(type="C", name="V", C=1, Vinit=10),
            {"type": "R", "name": "AV", "from": "pump", "to": "V", "R": 1}],
            boundaries=[dict(name="pump", kind="flow",
                             samples=[[0, 0], [.03, 0], [.04, 100], [.05, 0], [1, 0]])])
        for method in ("backward_euler", "rk4"):
            cfg["integrator"] = method
            summary, rows = self.invoke(cfg, "--diagnostics", code=2)
            self.assertEqual(len(rows), 4)
            self.assertAlmostEqual(float(rows[0]["Q_AV"]), 0)
            self.assertAlmostEqual(float(rows[0]["Mean_Q_AV"]), 4)
            self.assertAlmostEqual(summary["AV_ml_per_beat"], 1)
            self.assertAlmostEqual(summary["boundary_net_ml"], 2)
            self.assertAlmostEqual(summary["diagnostics"]["branch_transport"][0]["net_ml"], 1)

    def test_output_uses_replaced_network(self):
        cfg = dict(hr=60, modules=[
            dict(type="C", name="A", Vinit=10, C=1),
            dict(type="C", name="B", Vinit=8, C=1),
            {"type": "RCR", "name": "bed", "from": "A", "to": "B", "Vinit": 2,
             "C": 1, "Rp": .25, "Rd": .75},
        ])
        summary, rows = self.invoke(cfg, "--replace-rcr", "bed", "B", "--steps", "2")
        self.assertTrue(summary["converged"])
        self.assertNotIn("boundary_net_ml", summary)
        self.assertNotIn("diagnostics", summary)
        self.assertEqual(summary["volume_initial_ml"], 20)
        self.assertEqual(list(rows[0]), ["phase_s", "P_A", "P_B", "V_A", "V_B", "Q_bed"])
        self.assertEqual(len(rows), 2)

    def test_failed_run_preserves_previous_output_pair(self):
        cfg = dict(hr=60, modules=[dict(type="C", name="S", Vinit=10, C=1)])
        self.invoke(cfg, "--steps", "3")
        wave = self.output / self.case.with_suffix(".csv").name
        report = self.output / self.case.name
        previous = {f: f.read_bytes() for f in (wave, report)}

        def fails(model):
            self.case.write_text(json.dumps(model), encoding="utf-8")
            p = subprocess.run([self.exe, self.case, "--out", self.output],
                               capture_output=True, timeout=30)
            self.assertEqual(p.returncode, 1)
            self.assertEqual(p.stdout, b"")
            self.assertEqual(wave.read_bytes(), previous[wave])
            self.assertEqual(set(self.output.iterdir()), set(previous))
            return p.stderr

        # The CSV alone could be opened, but the summary cannot be written.
        report.unlink()
        report.mkdir()
        self.assertIn(b"regular output", fails(cfg))
        report.rmdir()
        report.write_bytes(previous[report])

        # The cuff is initially quiescent. The shrinking vessel makes this
        # deliberately coarse integration fail after some rows were emitted.
        cuff = dict(hr=60, integrator="rk4", steps_per_cycle=4, max_cycles=2, modules=[
            dict(type="Cuff", start_s=.5, inflate_s=.5, hold_s=.5, deflate_s=.5, peak_mmhg=1000),
            dict(type="Pressure", name="A", P=0),
            {"type": "CuffSegment", "name": "arm", "from": "A", "to": "B", "V0": 10,
             "Pinit": 0, "R": 10, "a": .1, "b": .1, "transmission": 1},
            dict(type="Pressure", name="B", P=0),
        ])
        self.assertIn(b"Cuff wall", fails(cuff))
        self.assertEqual(report.read_bytes(), previous[report])
        self.invoke(cfg, "--steps", "5")
        self.assertNotEqual(wave.read_bytes(), previous[wave])
        self.assertNotEqual(report.read_bytes(), previous[report])
        self.assertEqual(set(self.output.iterdir()), set(previous))

    def test_cuff_uses_the_full_absolute_time_grid(self):
        cfg = dict(hr=60, integrator="rk4", steps_per_cycle=4, max_cycles=2, modules=[
            dict(type="Cuff", start_s=.25, inflate_s=.5, hold_s=.5, deflate_s=.5, peak_mmhg=1),
            dict(type="Pressure", name="A", P=0),
            {"type": "CuffSegment", "name": "arm", "from": "A", "to": "B", "V0": 10,
             "Pinit": 0, "R": 10, "a": .1, "b": .1, "transmission": .5},
            dict(type="Pressure", name="B", P=0),
        ])
        self.invoke(cfg, "--diagnostics", code=1)
        self.invoke(cfg, "--pv-work", code=1)
        summary, rows = self.invoke(cfg)
        self.assertEqual(summary["mode"], "cuff_transient")
        self.assertEqual(summary["duration_s"], 2)
        self.assertEqual(summary["dt_s"], .25)
        self.assertNotIn("converged", summary)
        self.assertLess(summary["volume_max_residual_ml"], 1e-8)
        self.assertEqual([float(r["time_s"]) for r in rows], [i / 4 for i in range(1, 9)])
        self.assertEqual([float(r["command_mmhg"]) for r in rows], [0, .5, 1, 1, 1, .5, 0, 0])
        for row in rows:
            self.assertAlmostEqual(float(row["Ptm_arm"]), float(row["P_arm"]) - .5 * float(row["cuff_mmhg"]))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: test_cli.py <path to eon-cardio0d>")
    CliTests.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
