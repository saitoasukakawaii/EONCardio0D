"""Propagate ±2 pixels on the two calibration targets. No pressure-based reselection."""
import csv
import itertools
import numpy as np
from calibrate import OUT, obs, goal, native, report


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    x0 = np.array([205.,7.])
    def measurement(z):
        y,_ = native("trial_linear","volume",z,10000)
        return np.array([y["P_LV"].max(),y["Q_AV"].min()])
    center = measurement(x0)
    jac = np.column_stack([(measurement(x0+d)-center)/d[k]
                           for k,d in enumerate(np.diag([15.,-1.]))])
    pixels = []
    for key in ("P_LV","Q_AV"):
        *_,bottom,top,low,high = obs[key]["axis"]
        pixels.append(2*(high-low)/(bottom-top))
    with (OUT/"envelope.csv").open("w") as s, (OUT/"landmarks.csv").open("w") as p, (OUT/"modes.csv").open("w") as m:
        w,points,matrices = csv.writer(s),csv.writer(p),csv.writer(m)
        w.writerow("case LV_goal Qmin_goal V_SV Kv LV_peak Qmin V_err PV_err rmse local_rmse max_timing_ms a1 match".split())
        for i,j in itertools.product((-1,0,1),repeat=2):
            name = f"shift_{i}_{j}"
            target = goal+np.array([i,j])*pixels
            # Reuse the same first secant update as the packaged calibration.
            # These are perturbed inputs, not iterative refits for candidate selection.
            z = x0+np.linalg.solve(jac,target-center)
            if i==j==0:
                np.testing.assert_allclose(z,[234.9602323438478,6.409603411334414],atol=.001,rtol=0)
            r = report(name,"volume",z,20000,points,matrices)
            row=[name,*target,*z,r[4],r[5],r[9],r[11],r[15],r[17],r[21],r[22],r[-1]]
            w.writerow(row)
            print("ENVELOPE",",".join(map(str,row)))


if __name__=="__main__":
    main()
