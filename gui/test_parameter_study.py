import csv
import json
from pathlib import Path
import tempfile
import unittest
from parameter_study import prepare,run_study,observations,optimizer,local_rank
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
