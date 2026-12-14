import csv
import json
from pathlib import Path
import tempfile
import unittest
from parameter_study import prepare,run_study,observations,optimizer,local_rank,changed_graph,run_global,channel_means,prepare_campaign,run_campaign,calibration_module
import os

class Study(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.graph={"version":2,"nodes":[{"id":"R1","type":"R","params":{"R":2.0}},
                    {"id":"tube","type":"Vessel1D","params":{"E":10.0}}]}
        self.channel={"source":"lumped","domain":"0","object":"A","cell":"","quantity":"pressure_pa","channel":""}
        self.root.joinpath("lumped.csv").write_text("time_s,domain,name,quantity,value_si\n0,0,A,pressure_pa,12\n1,0,A,pressure_pa,24\n")
        self.study={"mode":"sensitivity","parameters":[{"node":"R1","key":"R","lower":1,"upper":4},
                    {"node":"tube","key":"E","lower":5,"upper":20}],
                    "series":[{"channel":self.channel,"samples":[[0],[.5],[1]]}],
                    "budget":24,"iterations":8,"fd_step":.01}
    def test_sensitivity(self):
        problem=prepare(self.graph,self.study,self.root,False)
        self.assertEqual(problem["baseline"],[12,18,24])
        def forward(g):
            r,e=(g["nodes"][0]["params"]["R"],g["nodes"][1]["params"]["E"])
            return [r+e,1.5*(r+e),2*(r+e)]
        report,graph=run_study(self.graph,problem,forward)
        self.assertEqual(report["native_evaluations"],4)
        self.assertEqual(report["local_rank"]["rank"],1)
        self.assertAlmostEqual(report["local_rank"]["column_cosines"][0][1],1)
        for col in report["sensitivity_columns"]:
            for v,e in zip(col["physical"],[1,1.5,2]):self.assertAlmostEqual(v,e)
        self.assertEqual(graph,self.graph)
    def test_rank_diagnostic(self):
        for columns,expected in (([[1,0],[0,1]],2),([[1,1],[2,2]],1),([[0,0],[0,0]],0),([[1,0],[0,1e-12]],1)):
            info=local_rank([{"normalized":x} for x in columns])
            self.assertEqual(info["rank"],expected)
    def test_validation(self):
        for mod in ("bad_channel","out_of_range","bad_parameter","duplicate"):
            study=json.loads(json.dumps(self.study))
            if mod=="bad_channel":study["series"][0]["channel"]["object"]="B"
            elif mod=="out_of_range":study["series"][0]["samples"]=[[0],[2]]
            elif mod=="bad_parameter":study["parameters"][0]["key"]="command"
            else:study["parameters"].append(study["parameters"][0])
            with self.assertRaises(ValueError):prepare(self.graph,study,self.root,False)
    def test_imported_network_parameter(self):
        self.graph["nodes"].append({"id":"tree","type":"Network1D","params":{"config":{"network":[
            {"label":"a","E":10,"R0":.01,"h0":.001},{"label":"b","E":20,"R0":.02,"h0":.002}]}}})
        self.study["parameters"]=[{"node":"tree","vessel":"b","key":"E","lower":10,"upper":30}]
        p=prepare(self.graph,self.study,self.root,False)
        g=changed_graph(self.graph,p["parameters"],[25])
        vessels=g["nodes"][-1]["params"]["config"]["network"]
        self.assertEqual([v["E"] for v in vessels],[10,25])
        self.assertEqual(self.graph["nodes"][-1]["params"]["config"]["network"][1]["E"],20)
        for k,v in (("vessel","missing"),("key","sn"),("key","vesselType")):
            bad=json.loads(json.dumps(self.study));bad["parameters"][0][k]=v
            with self.assertRaises(ValueError):prepare(self.graph,bad,self.root,False)
    def test_global_budget(self):
        self.study.update(mode="morris",design={"samples":10,"seed":42,"levels":4})
        with self.assertRaisesRegex(ValueError,"budget"):prepare(self.graph,self.study,self.root,False)
        self.study["design"]["samples"]=3
        p=prepare(self.graph,self.study,self.root,False)
        self.assertEqual(p["design"]["rows"],9)
        self.assertEqual(channel_means([12,18,24],p),[.75])
        with self.assertRaises(ValueError):run_global(self.graph,p,lambda g:[],lambda *a:[[2,10]])
    @unittest.skipUnless(os.environ.get("EON_OPT_DESIGN_CLI"),"EONOpt CLI not configured")
    def test_native_global_statistics(self):
        import subprocess
        for mode,n in (("morris",4),("sobol",32)):
            self.study.update(mode=mode,budget=192,design={"samples":n,"seed":42,"levels":4})
            p=prepare(self.graph,self.study,self.root,False)
            def cli(mode,space,args,values=None):
                f=self.root/"space.txt";f.write_text(space)
                argv=[os.environ["EON_OPT_DESIGN_CLI"],mode,str(f),*args]
                if values is not None:
                    y=self.root/"values.txt";y.write_text("\n".join(map(repr,values)));argv.append(str(y))
                return json.loads(subprocess.check_output(argv,text=True,timeout=20))
            def forward(g):
                r,e=[g["nodes"][j]["params"][k] for j,k in ((0,"R"),(1,"E"))]
                return [r+e,1.5*(r+e),2*(r+e)]
            report,candidate=run_global(self.graph,p,forward,cli)
            self.assertIsNone(candidate)
            self.assertEqual(len(report["design_points"]),p["design"]["rows"])
            stats=report["statistics"][0]
            if mode=="morris":
                self.assertAlmostEqual(stats["mean_absolute"][0],3/16)
                self.assertAlmostEqual(stats["mean_absolute"][1],15/16)
                self.assertLess(max(stats["standard_deviation"]),1e-12)
            else:
                self.assertGreater(stats["total"][1],stats["total"][0])
            self.assertLessEqual(report["native_evaluations"],p["design"]["rows"])
    def test_global_zero_variance_and_cache(self):
        self.study.update(mode="sobol",budget=12,design={"samples":4,"seed":42,"levels":4})
        self.study["parameters"]=self.study["parameters"][:1]
        problem=prepare(self.graph,self.study,self.root,False)
        # The design fixture checks orchestration and zero-variance handling,
        # not the statistical correctness of the real EONOpt generator.
        rows=[[2.0],[1.0],[4.0]]*4
        def cli(mode,*args):
            self.assertEqual(mode,"sobol-design")
            return rows
        report,_=run_global(self.graph,problem,lambda g:problem["baseline"],cli)
        self.assertEqual(report["native_evaluations"],2)
        self.assertEqual(report["cached_rows"],10)
        self.assertEqual(report["statistics"][0]["status"],"undefined_zero_variance")
        self.assertEqual(report["statistics"][0]["first"],[None])
    def campaign_fixture(self, held_target=4.):
        sources={}
        for sid,factor in (("a",1.),("b",3.),("c",5.)):
            g=json.loads(json.dumps(self.graph));g["settings"]={"factor":factor}
            d=self.root/sid;d.mkdir(exist_ok=True)
            d.joinpath("lumped.csv").write_text("time_s,domain,name,quantity,value_si\n0,0,A,pressure_pa,"+str(2*factor)+"\n1,0,A,pressure_pa,"+str(4*factor)+"\n")
            sources[sid]=(g,d,False,"manifest-"+sid)
        def series(f,target):return [{"channel":self.channel,"samples":[[0,f*target,1],[1,2*f*target,1]]}]
        req={"mode":"inverse","parameters":[{"node":"R1","key":"R","lower":1,"upper":4}],
             "series":series(1,3),"budget":30,"iterations":12,"fd_step":.01,"data_id":"data-a",
             "inverse_options":{"algorithm":"gauss_newton","priors":[None]},
             "cases":[{"name":"second","role":"train","source_job":"b","data_id":"data-b","series":series(3,3)},
                      {"name":"validation","role":"holdout","source_job":"c","data_id":"data-c","series":series(5,held_target)}]}
        return sources,req
    def test_campaign_contract(self):
        sources,req=self.campaign_fixture()
        p=prepare_campaign(req,"a",sources.__getitem__)
        self.assertEqual(p["baseline"],[2,4,6,12]);self.assertEqual(p["targets"],[3,6,9,18])
        self.assertEqual(p["campaign"]["native_limit"],65)
        for kind in ("duplicate_data","duplicate_material","duplicate_payload","inconsistent_parameter","over_budget"):
            ss,rr=self.campaign_fixture()
            if kind=="duplicate_data":rr["cases"][0]["data_id"]="data-a"
            elif kind=="duplicate_material":ss["b"]=(*ss["b"][:3],"manifest-a")
            elif kind=="duplicate_payload":rr["cases"][0]["series"]=rr["series"]
            elif kind=="inconsistent_parameter":ss["b"][0]["nodes"][0]["params"]["R"]=2.1
            else:rr["budget"]=96
            with self.assertRaises(ValueError):prepare_campaign(rr,"a",ss.__getitem__)
    @unittest.skipUnless(os.environ.get("EON_OPT_CALIBRATION"),"EONOpt source not configured")
    def test_campaign_holdout_not_fit(self):
        mod=calibration_module(Path(os.environ["EON_OPT_CALIBRATION"]))
        for held_target in (4.,1.25):
            sources,req=self.campaign_fixture(held_target)
            p=prepare_campaign(req,"a",sources.__getitem__)
            order=[]
            def forward(g,series,periodic,case):
                order.append(case);f=g["settings"]["factor"];r=g["nodes"][0]["params"]["R"]
                return [f*r,2*f*r]
            report,graph=run_campaign(sources["a"][0],p,forward,mod.calibrate,lambda:None,mod.inverse_diagnostics)
            self.assertAlmostEqual(report["final_parameters"][0],3.,places=6)
            self.assertEqual(order[-1],"validation");self.assertEqual(order.count("validation"),1)
            self.assertEqual(len(order),report["native_evaluations"])
            self.assertEqual(len(report["calibration"]["residual"]),4)
            self.assertEqual(report["case_reports"][2]["role"],"holdout")
            self.assertAlmostEqual(report["case_reports"][2]["objective_final"],62.5*(3-held_target)**2,places=5)
            self.assertEqual(report["inverse_diagnostics"]["data_rank"],1)
            self.assertAlmostEqual(report["inverse_diagnostics"]["posterior"]["standard_deviation"][0],1/(50**.5),places=6)
    @unittest.skipUnless(os.environ.get("EON_OPT_CALIBRATION"),"EONOpt source not configured")
    def test_prior_and_pattern(self):
        mod=calibration_module(Path(os.environ["EON_OPT_CALIBRATION"]))
        self.study.update(mode="inverse",budget=96,iterations=24)
        self.study["parameters"]=self.study["parameters"][:1]
        self.study["series"][0]["samples"]=[[0,13,1],[.5,19.5,1],[1,26,1]]
        self.study["inverse_options"]={"algorithm":"pattern_search","priors":[[2.,1.]]}
        p=prepare(self.graph,self.study,self.root,False)
        def forward(g):
            y=g["nodes"][0]["params"]["R"]+10
            return [y,1.5*y,2*y]
        report,_=run_study(self.graph,p,forward,mod.calibrate_pattern,diagnostics=mod.inverse_diagnostics)
        self.assertAlmostEqual(report["final_parameters"][0],(7.25*3+2)/8.25,places=4)
        self.assertEqual(report["algorithm"],"pattern_search")
        self.assertAlmostEqual(report["inverse_diagnostics"]["posterior"]["standard_deviation"][0],1/(8.25**.5),places=6)
        self.assertGreater(report["prior_objective_final"],0)
    def test_periodic_gate(self):
        self.root.joinpath("periodic.json").write_text('{"converged":false}')
        with self.assertRaisesRegex(ValueError,"converged"):
            observations(self.root,[],True)
    @unittest.skipUnless(os.environ.get("EON_OPT_CALIBRATION"),"EONOpt source not configured")
    def test_real_eonopt_optimizer(self):
        self.study["mode"]="inverse"
        self.study["parameters"]=self.study["parameters"][:1]
        self.study["series"][0]["samples"]=[[0,13,1],[.5,19.5,1],[1,26,1]]
        problem=prepare(self.graph,self.study,self.root,False)
        def forward(g):
            y=g["nodes"][0]["params"]["R"]+10
            return [y,1.5*y,2*y]
        report,g=run_study(self.graph,problem,forward,optimizer(Path(os.environ["EON_OPT_CALIBRATION"])))
        self.assertAlmostEqual(g["nodes"][0]["params"]["R"],3,places=6)
        self.assertLess(report["objective_final"],1e-10)
        self.assertLessEqual(report["native_evaluations"],report["native_evaluation_limit"])
        self.assertEqual(self.graph["nodes"][0]["params"]["R"],2)
if __name__=="__main__":unittest.main()
