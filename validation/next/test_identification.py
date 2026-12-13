import unittest
import numpy as np
from identification import Parameter, identify

class IdentificationTest(unittest.TestCase):
    def test_rc_recovery_and_holdout(self):
        # Different initial pressure and independent forcing on holdout condition.
        t=np.linspace(.1,4,40)
        def forward(x):
            r,c=x
            return np.r_[10*(1-np.exp(-t/(r*c))),10/r*np.exp(-t/(r*c)),
                         3+5*np.exp(-t/(r*c))]
        truth=forward([2,1.5])
        report=identify([Parameter("R","mmHg s/mL",.5,6),Parameter("C","mL/mmHg",.2,5)],
                        forward,truth,np.ones(len(truth)),np.arange(80),np.arange(80,120),
                        [[1,1],[5,4],[2,4]])
        self.assertEqual(report["status"],"CALIBRATION_ONLY")
        np.testing.assert_allclose(report["fitted"],[2,1.5],atol=1e-7,rtol=0)
        self.assertLess(report["holdout_rmse"],1e-8)
        self.assertEqual(len(report["runs"]),3)
        self.assertGreater(report["singular_values"][-1],.1)
    def test_disjoint_split(self):
        with self.assertRaises(ValueError):
            identify([Parameter("x","1",0,2)],lambda x:x,[1],[1],[0],[0],[[1]])

if __name__=="__main__": unittest.main()
