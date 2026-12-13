"""Generate the three shared controls from the authors' 25-dimensional seed."""
from pathlib import Path
import numpy as np

def cohort():
    x = np.random.RandomState(1).random_sample((100, 25))
    for row in x:
        period_ms = int(np.rint(60000 / (60+40*row[22])))
        # Match the authors' Pa-to-mmHg convention and runnable script range.
        p0 = 12200*(.8+.4*row[23])/133
        q0 = (4+6*row[24])*1000/60
        yield period_ms, p0, q0

if __name__ == "__main__":
    Path("output").mkdir(exist_ok=True)
    for n, p, q in cohort():
        print(n, p, q)
