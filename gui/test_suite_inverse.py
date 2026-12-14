"""Controller regression with injected native CLI responses; no solver execution."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

from suite_inverse import InverseController, SCRIPTS


class NativeInverseControllerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.pins = {}
        for name in SCRIPTS:
            p = self.tools / name
            p.write_text("# trusted fixture\n")
            self.pins[name] = hashlib.sha256(p.read_bytes()).hexdigest()
        self.inputs = {}
        for name in ("config", "request", "problem"):
            p = self.root / (name + ".json")
            p.write_text("{}")
            self.inputs[name] = str(p)
        self.job = self.root / "job"
        self.plan = "a"*64
        self.task_sha = "b"*64
        self.problem_sha = hashlib.sha256(Path(self.inputs["problem"]).read_bytes()).hexdigest()
        self.cap = 20
        self.bound = 10
        self.registry = self.root / "registry.json"
        self.registry.write_text(json.dumps({"schema":"eon-suite-inverse-registry.v1",
            "python":str(Path(sys.executable).resolve()),"tools":str(self.tools),
            "script_sha256":self.pins,"tasks":[{"id":"model","label":"Approved fixture",**self.inputs,
                "root":str(self.job),"plan_sha256":self.plan,"max_total_model_callbacks":self.cap}]}))
        self.slot = threading.BoundedSemaphore(1)
        self.phase = "prepared"
        self.attempt = 0
        self.calls = []
        self.fail = False
        self.controller = InverseController(self.slot, self.registry, self.native)
        self.addCleanup(self.controller.close)

    def native(self, script, args):
        self.calls.append((script, list(args)))
        action = args[0]
        if action == "prepare":
            self.job.mkdir()
            task = {"schema":"eonopt.inverse-task.v1","task_sha256":self.task_sha,
                    "problem_path":self.inputs["problem"],"identity":{"problem_sha256":self.problem_sha},
                    "plan_binding":{"schema":"eonopt.inverse-plan-binding.v1","plan_sha256":self.plan,
                                    "problem_sha256":self.problem_sha},
                    "execution_policy":{"schema":"eonopt.inverse-execution-policy.v1","max_total_model_callbacks":self.cap},
                    "max_declared_model_callbacks":self.bound}
            (self.job/"task.json").write_text(json.dumps(task))
            return task
        if action == "status":
            used = self.attempt*self.bound
            return {"status":self.phase,"attempt":self.attempt,"task_sha256":self.task_sha,
                    "state_sha256":"c"*64,"audit_recovery_available":self.phase=="audit_failed",
                    "execution_budget":{"max_total_model_callbacks":self.cap,"reserved_model_callbacks":used,
                    "remaining_model_callbacks":self.cap-used,"can_reserve_attempt":self.cap-used>=self.bound}}
        if action == "run":
            self.attempt += 1
            if self.fail:
                self.phase = "execution_failed"
                raise RuntimeError("injected failure")
            self.phase = "audited"
            return {}
        if action == "recover-audit":
            self.phase = "audited"
            return {}
        if action == "verify":
            return {}
        if action == "build":
            digest = "d"*64
            Path(args[args.index("--view")+1]).write_text(json.dumps({
                "schema":"eonopt.inverse-task-view.v1","qualification":"independent_receipt_and_finite_difference_audit",
                "view_sha256":digest,"source":{"task_sha256":self.task_sha,"state_sha256":"c"*64,"plan_sha256":self.plan}}))
            return digest
        raise AssertionError("unexpected native dispatch")

    def operate(self, action):
        self.controller.start({"task_id":"model","action":action,"plan_sha256":self.plan})
        self.controller.thread.join(5)
        self.assertFalse(self.controller.thread.is_alive())
        return self.controller.snapshot()["tasks"][0]["last"]

    def test_opt_in_prepare_run_and_readonly_audit(self):
        self.assertFalse(InverseController(self.slot).snapshot()["available"])
        self.assertTrue(self.controller.snapshot()["available"])
        self.assertEqual(self.operate("status")["native"]["status"],"not_prepared")
        self.assertTrue(self.operate("prepare")["ok"])
        self.assertFalse(self.operate("prepare")["ok"])
        self.assertEqual(self.operate("run")["native"]["attempt"],1)
        self.assertFalse(self.operate("run")["ok"])
        self.assertTrue(self.operate("verify")["ok"])
        self.assertEqual(self.operate("view")["view"]["source"]["plan_sha256"],self.plan)
        self.assertEqual(sum(a[0]=="run" for _,a in self.calls),1)

    def test_unknown_or_changed_approval(self):
        for body in ({"task_id":"unknown","action":"run","plan_sha256":self.plan},
                     {"task_id":"model","action":"shell","plan_sha256":self.plan},
                     {"task_id":"model","action":"run","plan_sha256":"0"*64},
                     {"task_id":"model","action":"run","plan_sha256":self.plan,"path":"/tmp/x"}):
            with self.assertRaises(ValueError):
                self.controller.start(body)
        self.assertEqual(self.calls,[])
        self.operate("prepare")
        Path(self.inputs["problem"]).write_text('{"changed":true}')
        self.assertFalse(self.operate("run")["ok"])
        self.assertFalse(any(a[0]=="run" for _,a in self.calls))

    def test_failed_attempt_budget_and_audit_only_recovery(self):
        self.operate("prepare")
        self.fail=True
        self.assertFalse(self.operate("run")["ok"])
        self.assertEqual(self.operate("status")["native"]["attempt"],1)
        self.assertFalse(self.operate("run")["ok"])
        self.assertFalse(self.operate("retry")["ok"])
        self.assertEqual(self.attempt,2)
        self.assertFalse(self.operate("retry")["ok"])
        self.phase="audit_failed"
        self.assertTrue(self.operate("recover-audit")["ok"])
        self.assertEqual(self.attempt,2)
        self.assertEqual(sum(a[0]=="run" for _,a in self.calls),2)

    def test_shared_slot_and_script_pins(self):
        self.slot.acquire()
        try:
            with self.assertRaises(ValueError):
                self.controller.start({"task_id":"model","action":"status","plan_sha256":self.plan})
        finally:
            self.slot.release()
        (self.tools/SCRIPTS[0]).write_text("changed")
        c=InverseController(self.slot,self.registry,self.native)
        self.assertFalse(c.snapshot()["available"])
        self.assertIn("pin mismatch",c.snapshot()["configuration_error"])
        c.close()


if __name__=="__main__":
    unittest.main()
