"""Loopback transient tests using the pinned actual eon-transient build.
No periodic legacy or archived 70-second run is repeated.
"""
import csv
import io
import json
import math
import os
from pathlib import Path
from http.client import HTTPConnection
from threading import Thread
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import server as bridge
import transient_bridge as tb

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=bridge.ModelServer(0,bridge.DEFAULT_EON,
            os.environ["EON_TRANSIENT_EXE"],os.environ["EON_TRANSIENT_PROFILE"])
        cls.thread=Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.thread.join();cls.server.server_close()
    def req(self,path,data=None,status=200,headers=None):
        conn=HTTPConnection(*self.server.server_address,timeout=100)
        try:
            h={"Content-Type":"application/json"};h.update(headers or {})
            conn.request("GET" if data is None else "POST",path,None if data is None else json.dumps(data),h)
            res=conn.getresponse();raw=res.read();self.assertEqual(res.status,status,raw[:700])
            return json.loads(raw) if res.getheader("Content-Type").startswith("application/json") else raw
        finally:conn.close()
    def rc(self):
        return {"schema_version":1,"backend":"hybrid_bdf","duration_s":1,"sample_hz":128,
            "controls":{"adaptive":True,"relative":1e-6,"initial_dt":.001},
            "model":{"hr":60,"modules":[{"type":"Pressure","name":"S","P":10},
                {"type":"C","name":"A","C":2,"Vinit":1},{"type":"R","name":"feed","from":"S","to":"A","R":3}]}}
    def test_native_rc_and_csv(self):
        d=self.req("/api/transient/run",{"case":self.rc()})
        s=d["summary"];self.assertEqual(s["status"],"completed_transient");self.assertNotIn("converged",s)
        t=d["series"]["time_s"];v=d["series"]["V_A"]
        self.assertEqual(len(t),129);self.assertEqual(t[0],0);self.assertEqual(t[-1],1)
        self.assertLess(max(abs(a-(20-19*math.exp(-b/6))) for a,b in zip(v,t)),.001)
        self.assertLess(s["max_balance_error_ml"],1e-7)
        rows=list(csv.DictReader(io.StringIO(self.req(d["csv"]).decode())))
        self.assertEqual(len(rows),129);self.assertEqual(float(rows[-1]["V_A"]),v[-1])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(self.req(d["event_csv"]).decode())))),s["event_count"])
    def test_native_cv_and_profile(self):
        info=self.req("/api/transient");self.assertTrue(info["available"]);self.assertTrue(info["profile"])
        c=self.req("/api/transient/profile")["case"];c.update(duration_s=1,sample_hz=128)
        d=self.req("/api/transient/run",{"case":c});s=d["summary"]
        self.assertEqual(s["backend"],"cvsim21_events");self.assertEqual(len(s["nodes"]),21);self.assertEqual(len(s["branches"]),24)
        self.assertEqual(len(d["series"]["time_s"]),129)
        self.assertIn("HR_signal",d["series"]);self.assertTrue(any(x["subject"]=="ventricles" for x in d["event_preview"]))
        self.assertLess(s["max_balance_error_ml"],1e-7)
    def test_named_feedback(self):
        c=self.rc()
        c.update(backend="bound_feedback_be",duration_s=2,sample_hz=8,controls={"control_dt":.125,"max_dt":.01})
        network=c["model"];network["modules"][0]["P"]=80
        network["modules"][1].update(Vinit=10,V0=5)
        r={"name":"r","sensor":"S","target":"feed","kind":"resistance_scale","setpoint":100,
           "filter_tau":.1,"gain":.05,"tau":.5,"delay":.25,"lower":.5,"upper":3}
        v=dict(r,name="v",target="A",kind="unstressed_volume",gain=-.1,lower=0,upper=10)
        c["model"]={"network":network,"bindings":[r,v]}
        d=self.req("/api/transient/run",{"case":c});s=d["summary"];a=d["series"]
        self.assertEqual(s["backend"],"bound_feedback_be")
        self.assertEqual(len(a["time_s"]),17)
        self.assertEqual(a["control_tick_count"],list(range(17)))
        for t,x,y,z,q in zip(a["time_s"],a["feedback_r_applied"],a["feedback_v_applied"],a["V_A"],a["I_feed"]):
            f=1-math.exp(-max(0,t-.375)/.5)
            self.assertAlmostEqual(x,1+f,places=11)
            self.assertAlmostEqual(y,5-2*f,places=11)
            self.assertLess(abs(z-10-q),1e-7)
        self.assertEqual([e["kind"] for e in d["event_preview"]],["phase_reset"]*2)
        self.assertLess(s["max_balance_error_ml"],1e-7)
        units={x["name"]:x["unit"] for x in s["channels"]}
        self.assertEqual(units["feedback_v_applied"],"mL")
        before=set(self.server.results)
        for bad in [dict(r,sensor="missing"),dict(r,lower=0),dict(r,kind="unknown"),dict(r,gain=True),dict(r,name="bad-name")]:
            self.req("/api/transient/run",{"case":dict(c,model={"network":network,"bindings":[bad]})},400)
        self.req("/api/transient/run",{"case":dict(c,model={"network":network,"bindings":[r,dict(r,name="r2")]})},400)
        self.req("/api/transient/run",{"case":dict(c,controls={"control_dt":.01,"max_dt":.1})},400)
        self.assertEqual(set(self.server.results),before)
    def test_adaptive_named_feedback(self):
        c=self.rc();network=c["model"];network["modules"][0]["P"]=80
        c.update(backend="bound_feedback_trapezoid",duration_s=1,sample_hz=8,
                 controls={"control_dt":.125,"max_dt":.125,"min_dt":1e-8,"relative":1e-7,"absolute":1e-8},
                 model={"network":network,"bindings":[{"name":"r","sensor":"S","target":"feed",
                    "kind":"resistance_scale","setpoint":100,"filter_tau":.1,"gain":.05,"tau":.5,
                    "delay":.25,"lower":.5,"upper":3}]})
        d=self.req("/api/transient/run",{"case":c});s=d["summary"];a=d["series"]
        self.assertEqual(s["backend"],"bound_feedback_trapezoid")
        self.assertEqual(a["control_tick_count"],list(range(9)))
        for t,x,v,q in zip(a["time_s"],a["feedback_r_applied"],a["V_A"],a["I_feed"]):
            self.assertAlmostEqual(x,1+(1-math.exp(-max(0,t-.375)/.5)),places=10)
            self.assertLess(abs(v-1-q),1e-7)
        self.assertLess(s["max_balance_error_ml"],1e-7)
        for bad in [dict(c["controls"],min_dt=.2),dict(c["controls"],relative=0),
                    dict(c["controls"],absolute=0),dict(c["controls"],min_dt=True)]:
            self.req("/api/transient/run",{"case":dict(c,controls=bad)},400)
    def test_hybrid_leaflet_feedback(self):
        c={"schema_version":1,"backend":"hybrid_feedback_be","duration_s":2,"sample_hz":100,
           "controls":{"control_dt":.01,"max_dt":.001},
           "model":{"network":{"hr":60,"integrator":"rk4","modules":[
               {"type":"Chamber","name":"LV","Vinit":50,"Ep":.1,"Ea":1.,
                "activation":"cosine","start":0,"rise":.3,"fall":.2},
               {"type":"C","name":"A","Vinit":100,"C":4},
               {"type":"Leaflet","name":"AV","from":"LV","to":"A","CQ":25,"Kp":150,
                "Kf":20,"Kb":0,"Kv":0,"max_deg":75,"ref_deg":75},
               {"type":"R","name":"ret","from":"A","to":"LV","R":2}]},
               "bindings":[{"name":"r","sensor":"A","target":"ret","kind":"resistance_scale",
                "setpoint":30,"filter_tau":.1,"gain":.01,"tau":.15,"delay":.03,"lower":.5,"upper":2}]}}
        d=self.req("/api/transient/run",{"case":c});s=d["summary"];a=d["series"]
        self.assertEqual(s["backend"],"hybrid_feedback_be")
        self.assertEqual(a["control_tick_count"][-1],200)
        self.assertGreaterEqual(s["event_count"],4)
        self.assertGreater(abs(a["feedback_r_applied"][-1]-1),1e-4)
        self.assertIn("Theta_rad_AV",a)
        self.assertLess(max(abs(v-100-f+r) for v,f,r in zip(a["V_A"],a["I_AV"],a["I_ret"])),1e-7)
        self.assertLess(s["max_balance_error_ml"],1e-7)
        c["model"]["bindings"][0].update(kind="heart_rate",target="heart_rate")
        self.req("/api/transient/run",{"case":c},400) # bounds exclude nominal HR
        c["model"]["bindings"][0].update(lower=40,upper=120,gain=.2)
        d=self.req("/api/transient/run",{"case":c});a=d["series"];s=d["summary"]
        self.assertGreater(max(abs(h-60) for h in a["HR_signal"]),1e-5)
        self.assertTrue(all(0<=x<=1 for x in a["cardiac_phase"]))
        self.assertTrue(any(e["kind"]=="phase_reset" for e in d["event_preview"]))
        self.assertLess(s["max_balance_error_ml"],1e-7)
    def test_adaptive_hybrid_feedback(self):
        c=self.rc();network=c["model"];network["modules"][0]["P"]=80
        c.update(backend="hybrid_feedback_bdf",duration_s=1,sample_hz=8,
                 controls={"control_dt":.125,"max_dt":.125,"min_dt":1e-8,"relative":1e-6,"absolute_factor":1e-8},
                 model={"network":network,"bindings":[{"name":"r","sensor":"S","target":"feed",
                    "kind":"resistance_scale","setpoint":100,"filter_tau":.1,"gain":.05,"tau":.5,
                    "delay":.25,"lower":.5,"upper":3}]})
        d=self.req("/api/transient/run",{"case":c});s=d["summary"];a=d["series"]
        self.assertEqual(s["backend"],"hybrid_feedback_bdf")
        self.assertGreater(a["integration_bdf2_steps"][-1],0)
        self.assertEqual(a["integration_rejected"][-1],s["rejected_steps"])
        self.assertLessEqual(a["integration_max_defect"][-1],1)
        self.assertEqual(a["control_tick_count"],list(range(9)))
        self.assertLess(max(abs(v-1-q) for v,q in zip(a["V_A"],a["I_feed"])),1e-7)
        for bad in [dict(c["controls"],absolute=1e-8),dict(c["controls"],min_dt=.25),dict(c["controls"],relative=0)]:
            self.req("/api/transient/run",{"case":dict(c,controls=bad)},400)
    def test_requests_and_shared_slot(self):
        c=self.rc()
        self.req("/api/transient/run",{"case":c},403,{"Origin":"https://elsewhere.test"})
        self.req("/api/transient/run",{"case":dict(c,duration_s=121)},400)
        self.req("/api/transient/run",{"case":dict(c,sample_hz=True)},400)
        self.req("/api/transient/run",{"case":dict(c,unknown=1)},400)
        self.req("/api/transient/run",{"case":dict(c,controls={"relative":float("inf")})},400)
        self.req("/api/transient/run",{"case":dict(c,backend="unknown")},400)
        self.req("/api/transient/run",{"case":dict(c,duration_s=.123)},400)
        self.server.slot.acquire()
        try:
            self.req("/api/transient/run",{"case":c},409)
            self.req("/api/run",{"config":c["model"]},409)
        finally:self.server.slot.release()
    def test_failure_not_cached(self):
        before=set(self.server.results)
        c=self.rc();c["model"]["modules"][-1]["to"]="missing"
        self.req("/api/transient/run",{"case":c},400)
        self.assertEqual(set(self.server.results),before)
    def test_static_workbench(self):
        page=self.req("/transient.html").decode();self.assertIn("瞬态工作台",page)
        self.assertIn("transient.js",page);self.assertIn("瞬态计算",self.req("/").decode())
    def test_parser_rejects_unsampled_nan_and_bad_events(self):
        case=self.rc();case.update(duration_s=32,sample_hz=128)
        count=4097
        summary={"schema_version":1,"backend":"hybrid_bdf","status":"completed_transient","time_basis":"absolute_seconds",
          "initial_sample_included":True,"duration_s":32,"initial_inventory_ml":1,"final_inventory_ml":1,
          "external_net_ml":0,"max_balance_error_ml":0,"event_count":0,"accepted_steps":4096,"rejected_steps":0,
          "channels":[{"name":k,"unit":"s" if k=="time_s" else "mL"} for k in
              ("time_s","inventory_ml","external_net_ml","balance_residual_ml")]}
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"summary.json").write_text(json.dumps(summary))
            rows=["time_s,inventory_ml,external_net_ml,balance_residual_ml"]+[f"{i/128},1,0,0" for i in range(count)]
            (p/"events.csv").write_text("time_s,subject,kind\n")
            (p/"waveform.csv").write_text("\n".join(rows)+"\n")
            result,_,_=tb.parse_outputs(p,json.dumps(summary),case,count)
            self.assertEqual(len(result["series"]["time_s"]),3000);self.assertEqual(result["series"]["time_s"][-1],32)
            keep={i*(count-1)//2999 for i in range(3000)}
            i=next(j for j in range(count) if j not in keep);old=rows[i+1];rows[i+1]=f"{i/128},nan,0,0"
            (p/"waveform.csv").write_text("\n".join(rows)+"\n")
            with self.assertRaises(RuntimeError):tb.parse_outputs(p,json.dumps(summary),case,count)
            rows[i+1]=old;(p/"waveform.csv").write_text("\n".join(rows)+"\n")
            (p/"events.csv").write_text("time_s,subject,kind\n1,AV,open\n")
            with self.assertRaises(RuntimeError):tb.parse_outputs(p,json.dumps(summary),case,count)
if __name__=="__main__":unittest.main()
