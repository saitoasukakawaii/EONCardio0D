"""Process-management tests only: fixtures do not qualify numerical kernels."""
import os
import hashlib
import io
import json
import zipfile
from pathlib import Path
import sys
import tempfile
from threading import BoundedSemaphore
import time
import unittest
from unittest.mock import patch
from multiscale_bridge import Jobs, PERIODIC_FILES, native_diagnostic, diagnostic_topology, failure_location, check_control_manifest, portable_runtime

class BridgeTests(unittest.TestCase):
    def test_tree_interval_report_and_result_rejections(self):
        from types import SimpleNamespace
        from server import tree_wave, transient_bridge
        graph = json.loads((Path(__file__).parent/"static/multiscale-imported_tree.json").read_text())
        config = next(n["params"]["config"] for n in graph["nodes"] if n["type"] == "Network1D")
        body = {"config": config, "duration": .004, "steps": 2, "waves": [
            {"node": 1, "kind": "flow", "samples": [[0, 0], [.0005, 2e-6], [.002, 0], [.004, -2e-6]]},
            {"node": 3, "kind": "pressure", "samples": [[0, 10000], [.008, 10008]]}]}
        # Deliberately reverse the pairs relative to input. The first triangular
        # pulse has mean 1e-6, different from its midpoint value. Second
        # interval reverses flow and cancels both volume and signed residual.
        raw = ("start_s,end_s,volume_residual_m3,n3_Pa,n3_m3_s,n1_Pa,n1_m3_s\n"
               "0,0.002,1e-15,10001,2e-6,10100,1e-6\n"
               "0.002,0.004,-1e-15,10003,4e-6,10200,-1e-6\n")
        jobs = SimpleNamespace(available=True, runner="unused", slot=BoundedSemaphore(1))

        def run(text):
            def emit(argv, *, cwd, **kwargs):
                self.assertEqual(argv[-1], "--tree-wave")
                self.assertEqual(json.loads((cwd/"waves.json").read_text()), body)
                (cwd/"ports.csv").write_text(text, encoding="ascii")
                return SimpleNamespace(returncode=0)
            with patch.object(transient_bridge.native_process, "run_bounded", side_effect=emit):
                return tree_wave(jobs, body)

        result = run(raw)
        self.assertEqual(result["csv"], raw)
        report = result["summary"]
        inlet, outlet = report["ports"]
        self.assertEqual((inlet["port"], inlet["end"], outlet["port"], outlet["end"]),
                         ("n1", "inlet", "n3", "outlet"))
        self.assertEqual(inlet["mean_pressure_pa"], 10150)
        self.assertEqual(inlet["axial_volume_m3"], 0.)
        self.assertAlmostEqual(outlet["axial_volume_m3"], 1.2e-8, delta=1e-21)
        self.assertAlmostEqual(outlet["mean_axial_flow_m3_s"], 3e-6, delta=1e-19)
        self.assertLess(inlet["max_abs_imposed_mean_error_si"], 1e-20)
        self.assertLess(outlet["max_abs_imposed_mean_error_si"], 1e-10)
        self.assertEqual(report["signed_residual_m3"], 0.)
        self.assertEqual(report["sum_abs_interval_residual_m3"], 2e-15)
        self.assertEqual(report["peak_abs_interval_residual_m3"], 1e-15)
        for bad in (raw.replace("n3_", "n1_"), raw.replace("n3_", "n2_"),
                    raw.replace("n1_m3_s", "n3_m3_s"), raw.replace("_Pa", "_mmHg"),
                    raw.replace("start_s", "start_ms"), raw.replace("0.002", "0.003"),
                    raw.replace("0.002,0.004", "0.0021,0.004"), raw.replace("0.004", "0.002"),
                    raw.replace("0.004", "0.005"), raw.replace("10100", "1e999"),
                    raw.replace("10100", "1_000"), raw.replace("10100", '"10100"'),
                    raw.replace("10100", ""), raw.rsplit("\n", 2)[0], raw+"\n"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "原生端口"):
                run(bad)
        # Slot is reusable after rejection. Measured discrepancies are retained.
        changed = run(raw.replace("10003", "10008"))
        self.assertAlmostEqual(changed["summary"]["ports"][1]["max_abs_imposed_mean_error_si"], 5.)

    def test_network_import_preserves_strict_boolean_types(self):
        from server import parse_native_network, InputLoader
        import yaml
        values = [("true", True), ("false", False), ('"true"', "true"),
                  ("'true'", "true"), ("1", 1), ("0", 0), ("null", None),
                  ("yes", "yes"), ("TRUE", "TRUE")]
        for token, expected in values:
            with self.subTest(token=token):
                for text in (
                        "solver: {couplingConservativeJunctions: " + token + "}\n"
                        "network: [{label: true, wellBalancedArtery: " + token + "}]\n",
                        '{"solver":{"couplingConservativeJunctions":' + token + '},'
                        '"network":[{"label":"true","wellBalancedArtery":' + token + '}]}'):
                    result = parse_native_network(text)
                    flag = result["solver"]["couplingConservativeJunctions"]
                    self.assertIs(type(flag), type(expected))
                    self.assertEqual(flag, expected)
                    balanced = result["network"][0]["wellBalancedArtery"]
                    self.assertIs(type(balanced), type(expected))
                    self.assertEqual(balanced, expected)
                    self.assertEqual(result["network"][0]["label"], "true")
        result = parse_native_network("solver: {}\nnetwork: [{label: NO}]\n")
        self.assertNotIn("couplingConservativeJunctions", result["solver"])
        self.assertEqual(result["network"][0]["label"], "NO")
        self.assertEqual(yaml.load("name: true", Loader=InputLoader)["name"], "true")
        for text in (
                "solver: {couplingConservativeJunctions: true, couplingConservativeJunctions: false}\nnetwork: []",
                "solver: {couplingConservativeJunctions: !!bool true}\nnetwork: []",
                "solver: &s {couplingConservativeJunctions: true}\nnetwork: [*s]"):
            with self.assertRaises(ValueError):
                parse_native_network(text)

    def test_portable_runtime_discovery_is_all_or_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"multiscale").mkdir();(root/"runtime").mkdir()
            self.assertIsNone(portable_runtime(root))
            for n in ("multiscale/multiscale_graph.py","multiscale/eon-multiscale.exe",
                      "runtime/python.exe","runtime/python313._pth","multiscale/NOTICE.txt",
                      "multiscale/libstdc++-6.dll"):
                (root/n).write_text("fixture")
            payload=root/"multiscale"
            names=("multiscale_graph.py","eon-multiscale.exe","NOTICE.txt","libstdc++-6.dll")
            (payload/"SHA256SUMS").write_text("".join(hashlib.sha256((payload/n).read_bytes()).hexdigest()+"  "+n+"\n" for n in names))
            (payload/"unlisted.dll").write_text("fixture")
            self.assertIsNone(portable_runtime(root))
            (payload/"unlisted.dll").unlink()
            (payload/"eon-multiscale.exe").write_text("tampered")
            self.assertIsNone(portable_runtime(root))
            (payload/"eon-multiscale.exe").write_text("fixture")
            self.assertEqual(portable_runtime(root),tuple((root/n).resolve() for n in
                ("multiscale/multiscale_graph.py","multiscale/eon-multiscale.exe","runtime/python.exe")))
            (payload/"libstdc++-6.dll").write_text("tampered")
            self.assertIsNone(portable_runtime(root))
            (payload/"libstdc++-6.dll").write_text("fixture")
            (root/"runtime/python.exe").unlink()
            self.assertIsNone(portable_runtime(root))

    def test_unavailable(self):
        with patch.dict(os.environ,{"EON_MULTISCALE_COMPILER":"","EON_MULTISCALE_EXE":""}):
            j=Jobs(BoundedSemaphore(1))
            try:
                self.assertFalse(j.available)
                with self.assertRaises(RuntimeError):j.submit({"version":2})
            finally:j.close()
    @unittest.skipIf(os.name=="nt","Unix executable script fixture")
    def test_completed_and_cancelled(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);compiler=p/"compile.py";runner=p/"runner"
            compiler.write_text("import pathlib,sys\npathlib.Path(sys.argv[-1]).write_text('{}')\n")
            runner.write_text("#!"+sys.executable+"\nimport pathlib,sys,time\np=pathlib.Path(sys.argv[2]);p.mkdir();print('progress 1/1',flush=True)\ntime.sleep(.5)\nfor f in ['interfaces.csv','fields.csv','lumped.csv','ledger.csv','exchanges.csv']: (p/f).write_text('fixture\\n')\n(p/'complete.json').write_text('{\"status\":\"completed\"}')\n")
            runner.chmod(0o700)
            with patch.dict(os.environ,{"EON_MULTISCALE_COMPILER":str(compiler),"EON_MULTISCALE_EXE":str(runner),"EON_MULTISCALE_PYTHON":sys.executable}):
                j=Jobs(BoundedSemaphore(1))
                def terminal(i):
                    deadline=time.monotonic()+8
                    while time.monotonic()<deadline:
                        r=j.get(i)
                        if r["status"] in ("completed","failed","cancelled"):return r
                        time.sleep(.05)
                    self.fail("job did not terminate")
                try:
                    graph_json='{"version":2}'
                    receipt={"service_id":j.service_id,"job_id":"7"*32,"graph_sha256":hashlib.sha256(graph_json.encode()).hexdigest()}
                    request={**receipt,"graph_json":graph_json}
                    a=j.submit(campaign=request)["id"]
                    self.assertEqual(a,receipt["job_id"])
                    self.assertEqual(j.submit(campaign=request)["id"],a)
                    self.assertEqual(j.campaign_status(j.service_id,a)["campaign_receipt"],receipt)
                    # A seal arriving after the accepted POST reports the
                    # existing job; it never cancels or changes its identity.
                    existing=j.seal_campaign(receipt)
                    self.assertEqual(existing["id"],a)
                    self.assertIn(existing["status"],("queued","running","completed"))
                    self.assertFalse(j.jobs[a]["cancel"].is_set())
                    self.assertEqual(j.campaign_status("0"*32,a)["status"],"service_changed")
                    self.assertEqual(j.campaign_status(j.service_id,"9"*32)["status"],"not_found")
                    with self.assertRaises(ValueError):j.submit(campaign={**request,"graph_sha256":"0"*64})
                    other='{"version":2,"settings":{}}'
                    with self.assertRaises(ValueError):j.submit(campaign={**request,"graph_json":other,"graph_sha256":hashlib.sha256(other.encode()).hexdigest()})
                    with self.assertRaises(ValueError):j.cancel_campaign({**receipt,"graph_sha256":"0"*64})
                    self.assertEqual(terminal(a)["status"],"completed")
                    self.assertEqual(j.submit(campaign=request)["status"],"completed")
                    self.assertEqual(j.file(a,"graph.json"),graph_json.encode())
                    self.assertEqual(j.get(a)["summary"]["provenance"]["source_graph_sha256"],receipt["graph_sha256"])
                    self.assertIsNotNone(j.file(a,"ledger.csv"));self.assertIsNone(j.file(a,"../graph.json"))
                    self.assertEqual(j.file(a,"manifest.json"),b"{}")
                    self.assertIn("manifest.json",j.get(a)["files"])
                    self.assertEqual(len(j.get(a)["summary"]["manifest_sha256"]),64)
                    provenance=j.get(a)["summary"]["provenance"]
                    digest=lambda raw:hashlib.sha256(raw).hexdigest()
                    self.assertEqual(provenance["source_graph_sha256"],digest(graph_json.encode("utf-8")))
                    self.assertEqual(provenance["manifest_sha256"],digest(j.file(a,"manifest.json")))
                    self.assertEqual(provenance["completion_sha256"],digest(j.file(a,"complete.json")))
                    self.assertEqual(provenance["runtime"]["compiler_sha256"],digest(compiler.read_bytes()))
                    self.assertEqual(provenance["runtime"]["runner_sha256"],digest(runner.read_bytes()))
                    inventory=j.get(a)["summary"]["native_file_inventory"]
                    self.assertEqual(set(inventory),set(j.get(a)["files"]))
                    for name,entry in inventory.items():
                        raw=j.file(a,name)
                        self.assertEqual(entry,{"bytes":len(raw),"sha256":digest(raw)})
                    self.assertEqual(inventory["graph.json"]["sha256"],provenance["source_graph_sha256"])
                    self.assertIsNone(j.file(a,"../graph.json"))
                    # Emulate eviction without creating another numerical fixture.
                    with j.lock:saved=j.jobs.pop(a)
                    try:
                        self.assertEqual(j.campaign_status(j.service_id,a),{"id":a,"status":"expired","campaign_receipt":receipt})
                        self.assertEqual(j.seal_campaign(receipt),{"id":a,"status":"expired","campaign_receipt":receipt})
                        with self.assertRaises(ValueError):j.submit(campaign=request)
                    finally:
                        with j.lock:j.jobs[a]=saved
                    b=j.submit({"version":2})["id"];j.cancel(b);self.assertEqual(terminal(b)["status"],"cancelled")
                    self.assertIsNone(j.file(b,"fields.csv"))
                    self.assertIsNone(j.file(b,"manifest.json"))
                finally:j.close()
    def test_unknown_campaign_seal_blocks_late_submission(self):
        # Pure receipt lifecycle: no compiler, runner, subprocess or extra solve.
        slot=BoundedSemaphore(1)
        j=Jobs(slot)
        graph_json='{"version":2}'
        receipt={"service_id":j.service_id,"job_id":"6"*32,"graph_sha256":hashlib.sha256(graph_json.encode()).hexdigest()}
        sealed={"id":receipt["job_id"],"status":"sealed","campaign_receipt":receipt}
        try:
            self.assertEqual(j.campaign_status(j.service_id,receipt["job_id"])["status"],"not_found")
            for bad in ({**receipt,"service_id":"0"*32},{**receipt,"job_id":"../bad"},{**receipt,"graph_sha256":"bad"}):
                with self.assertRaises(ValueError):j.seal_campaign(bad)
            self.assertEqual(j.campaign_receipts,{})
            self.assertEqual(j.seal_campaign(receipt),sealed)
            self.assertEqual(j.seal_campaign(receipt),sealed)
            self.assertEqual(j.campaign_status(j.service_id,receipt["job_id"]),sealed)
            with patch.object(Jobs,"available",True):
                with self.assertRaisesRegex(ValueError,"sealed"):
                    j.submit(campaign={**receipt,"graph_json":graph_json})
                with self.assertRaisesRegex(ValueError,"different graph"):
                    other='{"version":2,"settings":{}}'
                    j.submit(campaign={**receipt,"graph_json":other,"graph_sha256":hashlib.sha256(other.encode()).hexdigest()})
            with self.assertRaises(ValueError):j.seal_campaign({**receipt,"graph_sha256":"0"*64})
            with patch("multiscale_bridge.MAX_CAMPAIGN_RECEIPTS",1):
                with self.assertRaises(RuntimeError):j.seal_campaign({**receipt,"job_id":"8"*32})
                self.assertEqual(j.seal_campaign(receipt),sealed)
            self.assertEqual(j.jobs,{})
            self.assertTrue(slot.acquire(blocking=False));slot.release()
        finally:j.close()

    def test_native_evidence_zip_is_complete_or_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"result").mkdir()
            manifest={"version":1,"domains":[],"junctions":[]}
            completion={"status":"completed","accepted_steps":1}
            raw={"graph.json":b'{"version":2}',"manifest.json":json.dumps(manifest).encode(),
                 "complete.json":json.dumps(completion).encode()}
            for name in ("interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"):
                raw[name]=b"fixture\\n"
            for name,value in raw.items():
                (root/name if name in ("graph.json","manifest.json") else root/"result"/name).write_bytes(value)
            inventory={name:{"bytes":len(value),"sha256":hashlib.sha256(value).hexdigest()} for name,value in raw.items()}
            provenance={"source_graph_sha256":inventory["graph.json"]["sha256"],"manifest_sha256":inventory["manifest.json"]["sha256"],
                        "completion_sha256":inventory["complete.json"]["sha256"],"runtime":{"compiler_sha256":"a"*64,"runner_sha256":"b"*64,"python_sha256":"c"*64}}
            j=Jobs(BoundedSemaphore(1));ident="1"*32
            record={"id":ident,"status":"completed","root":root,"files":set(raw),"summary":{"mode":"transient","provenance":provenance,"native_file_inventory":inventory}}
            try:
                j.jobs[ident]=record
                result=j.evidence_zip(ident)
                self.assertIsNotNone(result)
                with zipfile.ZipFile(io.BytesIO(result)) as z:
                    self.assertEqual(set(z.namelist()),set(raw)|{"native-computation-report.json"})
                    self.assertEqual(len(z.namelist()),len(raw)+1)
                    for name,value in raw.items():self.assertEqual(z.read(name),value)
                    report=json.loads(z.read("native-computation-report.json"))
                    self.assertEqual(report["native_file_inventory"],inventory)
                    self.assertEqual(report["manifest"],manifest)
                    self.assertIsNone(report["independent_transient_audit"])
                record["status"]="running"
                self.assertIsNone(j.evidence_zip(ident))
                record["status"]="completed"
                record["study"]={}
                self.assertIsNone(j.evidence_zip(ident))
                del record["study"]
                (root/"result"/"fields.csv").write_bytes(b"fixturE\\n")
                self.assertIsNone(j.evidence_zip(ident))
                (root/"result"/"fields.csv").write_bytes(raw["fields.csv"])
                provenance["manifest_sha256"]="0"*64
                self.assertIsNone(j.evidence_zip(ident))
                self.assertIsNone(j.evidence_zip("missing"))
            finally:
                # The fixture is not a real threaded job.
                j.jobs.clear();j.close()

    def test_native_diagnostic_protocol(self):
        d=native_diagnostic(b"eon_diag transient 2 3 3 1 0.002 0.001 10 4 8 0 1e-15")
        self.assertEqual(d["native_1d_substeps"],10)
        self.assertEqual(d["worst_junction_index"],0)
        p=native_diagnostic(b"eon_diag periodic 1 4 20 2 0.8")
        self.assertEqual(p["accepted_steps"],20)
        self.assertNotIn("native_1d_substeps",p)
        for line in (b"eon_diag periodic 2 1 4 0 .8",b"eon_diag periodic 1 2 4 0 nan",
                     b"eon_diag transient 1 2 1 0 .1 0 1 2 3 0 0",
                     b"eon_diag transient 1 2 1 0 .1 .1 1 2 3 512 0",b"x"*300):
            self.assertIsNone(native_diagnostic(line))
        m={"domains":[{"dimension":"storage","ports":[0],"config":{"name":"C1","Vinit":75}}],
           "junctions":[{"name":"EON_J1","ports":[{"model":0,"port":0}],"initial_pressure_pa":100}]}
        t=diagnostic_topology(m)
        self.assertEqual(t["domains"][0]["config"],{"name":"C1"})
        self.assertEqual(failure_location("Native trial failed at model 0: error",t),{"domain":0})
        self.assertEqual(failure_location("Interface Newton iteration limit reached; worst residual junction EON_J1",t),
                         {"worst_residual_junction":"EON_J1"})
        self.assertEqual(failure_location("Native trial failed at model 99",t),{})
    def test_control_manifest_fail_closed(self):
        g={"settings":{"coupling":{"linear_solver":"sparse_gmres"}}}
        check_control_manifest(g,g)
        with self.assertRaises(RuntimeError):check_control_manifest(g,{"settings":{}})
        with self.assertRaises(RuntimeError):check_control_manifest({},g)
        with self.assertRaises(RuntimeError):check_control_manifest(g,{"settings":{"coupling":{"linear_solver":"dense"}}})
    @unittest.skipIf(os.name=="nt","Unix executable script fixture")
    def test_old_runner_rejects_explicit_controls(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);compiler=root/"compile.py";runner=root/"runner"
            compiler.write_text("import pathlib,sys,json\ng=json.loads(pathlib.Path(sys.argv[1]).read_text());pathlib.Path(sys.argv[-1]).write_text(json.dumps({'settings':g['settings']}))\n")
            runner.write_text("#!"+sys.executable+"\nimport sys\nprint('legacy runner')\nsys.exit(0)\n")
            runner.chmod(0o700)
            with patch.dict(os.environ,{"EON_MULTISCALE_COMPILER":str(compiler),"EON_MULTISCALE_EXE":str(runner),"EON_MULTISCALE_PYTHON":sys.executable}):
                j=Jobs(BoundedSemaphore(1))
                try:
                    ident=j.submit({"version":2,"settings":{"coupling":{"linear_solver":"sparse_gmres"}}})["id"]
                    deadline=time.monotonic()+8
                    while time.monotonic()<deadline:
                        result=j.get(ident)
                        if result["status"] in ("completed","failed","cancelled"):break
                        time.sleep(.05)
                    self.assertEqual(result["status"],"failed")
                    self.assertEqual(result["stage"],"negotiating")
                    self.assertIn("does not support explicit coupling controls",result["error"])
                    self.assertIsNone(j.file(ident,"manifest.json"))
                finally:j.close()
    def test_periodic_result_contract(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name in PERIODIC_FILES:(p/name).write_text("fixture\n")
            meta={"converged":False,"cycles":1,"max_cycles":1,"stable_cycles":0,
                  "required_stable_cycles":2,"worst_scaled_error":None,"previous_available":False}
            (p/"periodic.json").write_text(json.dumps(meta))
            (p/"complete.json").write_text(json.dumps({"status":"completed","mode":"periodic","converged":False}))
            files,summary=Jobs.completed_files(p,True)
            self.assertEqual(files,PERIODIC_FILES);self.assertFalse(summary["converged"])
            meta.update(cycles=2,max_cycles=2,previous_available=True)
            (p/"periodic.json").write_text(json.dumps(meta))
            with self.assertRaises(RuntimeError):Jobs.completed_files(p,True)
            (p/"periodic_previous.csv").write_text("fixture\n")
            self.assertIn("periodic_previous.csv",Jobs.completed_files(p,True)[0])
            with self.assertRaises(RuntimeError):Jobs.completed_files(p,False)

    def test_split_console_and_failure_tail(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            jobs=Jobs(BoundedSemaphore(1))
            self.addCleanup(jobs.close)
            state={"root":Path(d),"cancel":threading.Event(),"progress":"running"}
            code="import sys;sys.stderr.write('x'*2000000+'\\nprogress 9/9\\nwarning\\n');print('version')"
            raw=jobs.process(state,[sys.executable,"-c",code],time.monotonic()+15,full_output=True)
            self.assertEqual(raw.strip(),b"version")
            self.assertEqual(state["progress"],"running")
            self.assertLessEqual(len(state["warning"]),2000)
            self.assertTrue(state["warning"].endswith("warning"))
            code="import sys;print('progress 1/2');sys.exit('solver failed')"
            with self.assertRaisesRegex(RuntimeError,"^solver failed$"):
                jobs.process(state,[sys.executable,"-c",code],time.monotonic()+10)
            self.assertEqual(state["progress"],"progress 1/2")
            code="print('progress 2/3');raise SystemExit(7)"
            with self.assertRaisesRegex(RuntimeError,"^Native process exited 7$"):
                jobs.process(state,[sys.executable,"-c",code],time.monotonic()+10)

    def test_verbose_native_console_is_bounded(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            j=Jobs(BoundedSemaphore(1))
            state={"root":Path(d),"cancel":threading.Event(),"progress":"running"}
            # Much larger than the test file budget; console is not a result.
            with patch("multiscale_bridge.MAX_OUTPUT",1024):
                j.process(state,[sys.executable,"-c","import sys; sys.stdout.write('x'*2000000+'\\nprogress 3/3\\n');sys.stdout.flush()"],time.monotonic()+10)
                self.assertEqual(state["progress"],"progress 3/3")
                self.assertFalse(list(Path(d).iterdir()))
            j.close()

if __name__=="__main__":unittest.main()
