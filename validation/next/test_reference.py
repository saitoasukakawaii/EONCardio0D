import unittest
import numpy as np
from linear_reference import (linear_circuit, modes, propagate_linear,
                              waveform_metrics, exponential_storage,
                              inverse_exponential_storage)


class MathematicalTests(unittest.TestCase):
    def test_rc(self):
        A,B,W,names=linear_circuit([2,None],[(0,1,3,0)])
        np.testing.assert_allclose(A,[[-1/6]],rtol=0,atol=1e-14)
        np.testing.assert_allclose(B,[[1/6]],rtol=0,atol=1e-14)
        y=propagate_linear(A,B,np.array([12.]),np.array([0.]),np.array([0.]),6)
        np.testing.assert_allclose(y,[12*np.exp(-1)],rtol=1e-12)

    def test_rlc_mode_and_energy(self):
        A,B,W,names=linear_circuit([2,None],[(0,1,.2,.5)])
        eig=modes(A)[0]
        np.testing.assert_allclose([eig["real_per_s"],eig["imag_per_s"]],
                                   [-.2,np.sqrt(.96)],rtol=1e-12)
        np.testing.assert_allclose(W@A+A.T@W,[[0,0],[0,-.4]],atol=1e-14)

    def test_closed_inventory(self):
        A,B,W,names=linear_circuit([2,3],[(0,1,4,0),(1,0,1,.5)])
        np.testing.assert_allclose(np.array([2.,3.,0.])@A,0,atol=1e-14)
        self.assertLessEqual(np.linalg.eigvalsh(W@A+A.T@W).max(),1e-13)
        y=propagate_linear(A,B,np.array([3.,1.,0.]),np.array([]),np.array([]),1)
        self.assertAlmostEqual(2*y[0]+3*y[1],9,places=12)

    def test_sharma_sinus(self):
        A,_,_,_=linear_circuit([.08,1.6,20.5,None],
                               [(0,1,.003,.000062),(1,2,1.07,.0017),(2,3,.075,0)])
        eig=modes(A)[0]
        self.assertAlmostEqual(eig["period_s"]*1000,13.674777130902308,places=8)
        self.assertAlmostEqual(eig["decay_time_s"]*1000,41.31826883477221,places=7)

    def test_compliance_inverse_and_tangent(self):
        for beta in (0,.023):
            for p in (-5,0,80,150):
                v=exponential_storage(p,1.47,beta,10,30)
                self.assertAlmostEqual(inverse_exponential_storage(v,1.47,beta,10,30),p,places=10)
                derivative=(exponential_storage(p+1e-4,1.47,beta,10,30)
                           -exponential_storage(p-1e-4,1.47,beta,10,30))/2e-4
                self.assertAlmostEqual(derivative,1.47*np.exp(-beta*(p-10)),places=8)
        with self.assertRaises(ValueError):
            inverse_exponential_storage(100,1,.02)

    def test_fixed_phase_metric(self):
        row=waveform_metrics([1,2,3],[4,5,6])
        self.assertEqual(row["bias"],3)
        self.assertEqual(row["centered_rmse"],0)
        self.assertEqual(row["bias_mse_fraction"],1)
        row=waveform_metrics([1,2,3],[3,2,1])
        self.assertEqual(row["bias"],0)
        self.assertAlmostEqual(row["rmse"],np.sqrt(8/3))


if __name__=="__main__":
    unittest.main()
