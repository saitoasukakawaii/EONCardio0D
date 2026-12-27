"""Synthetic geometry, broken inputs and foreground extraction checks."""
import unittest
import tempfile
from pathlib import Path

import numpy as np

from audit_plates import check_keys
from calibration import VOL,PRESS,Axis
from geometry import compare,segments,resample
from read_plate import read_dot,read_line,plate,tick_centers,masks
from window_checks import HERE,readings
from extract_plates import spans


class Geometry(unittest.TestCase):
    def test_interior_projection_no_closure(self):
        v = [[0,0],[0,0],[2,0],[2,2]]
        q = [[-1,0],[1,.5],[1,1],[2,3],[2,2]]
        np.testing.assert_allclose(segments(q,v),[1,.5,1,1,0],atol=1e-14)
        np.testing.assert_allclose(resample(np.array(v),4),[[.5,0],[1.5,0],[2,.5],[2,1.5]])

    def test_random_polyline(self):
        rng = np.random.default_rng(72026)
        for n in (1,63,64,65,66,258):
            poly = rng.normal(size=(n,2)).cumsum(0)
            points = rng.normal(size=(42,2))*12
            expected = []
            for p in points:
                best = np.linalg.norm(poly[0]-p)
                for a,b in zip(poly,poly[1:]):
                    d = b-a
                    t = min(1,max(0,(p-a)@d/(d@d)))
                    best = min(best,np.linalg.norm(p-a-t*d))
                expected.append(best)
            np.testing.assert_allclose(segments(points,poly),expected,atol=2e-13)

    def test_occluded_curve(self):
        path = np.array([[20.,40.],[100.,40.]])
        points = np.array([[VOL.pixel(x),PRESS.pixel(40)] for x in range(20,78)])
        m = compare(path,points)
        self.assertEqual(m["ink_to_path"]["fraction"],1)
        self.assertLess(m["path_to_ink"]["fraction"],.8)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            segments([[float("nan"),0]],[[1,2]])
        with self.assertRaises(ValueError):
            resample(np.zeros((2,2)))
        with self.assertRaises(ValueError):
            Axis((0.,7.,20.),(1.,2.,3.))


class Plates(unittest.TestCase):
    def test_record_matrix(self):
        expected = [(220,2000),(500,2000)]
        keys = ("anchor","hz")
        matrix = [dict(zip(keys,row)) for row in expected]
        check_keys(matrix,keys,expected)
        for rows in [[],matrix[:1],matrix*2,matrix[:1]*2]:
            with self.assertRaises(ValueError):
                check_keys(rows,keys,expected)

    def test_point_or_line(self):
        j,i = np.mgrid[0:60,0:74]
        line = abs(j-34)<3
        point = (i-39)**2+(j-34)**2<=7**2
        self.assertIsNone(read_dot(line,38,1,59)[0])
        u,v,n = read_dot(line|point,38,1,59)
        self.assertEqual((u,v,n),(39.,34.,137))
        self.assertEqual(read_line(line,38,1,59),(38,34.,5))
        self.assertIsNone(read_dot(point&(i<40),38,1,59)[0])

    def test_ticks_and_runs(self):
        p = np.array([[4,8],[5,8],[7,8],[8,9]])
        s = spans({"a":p})
        self.assertEqual([r["left"] for r in s],[4,7,8])
        self.assertEqual([r["right"] for r in s],[5,7,8])
        np.testing.assert_array_equal(tick_centers([True,True,False,True]),[.5,3])

    def test_colors(self):
        palette = np.array([[[85,27,140],[205,150,205],[0,125,0],[220,220,220]]],np.int16)
        for i,mask in enumerate(masks(palette).values()):
            np.testing.assert_array_equal(np.flatnonzero(mask),[i])

    def test_reject_tamper(self):
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp)/"test.csv"
            f.write_bytes(b"wrong image")
            with self.assertRaises(ValueError):
                plate(f,3)
            data = (HERE/"evidence"/"readings.csv").read_text(encoding="ascii").splitlines()
            f.write_text("\n".join(data[:-1]+[data[1]]),encoding="ascii")
            with self.assertRaises((ValueError,KeyError)):
                readings(f)


if __name__=="__main__":
    unittest.main()
