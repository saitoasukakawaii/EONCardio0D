"""Invert a periodic two-element Windkessel driven by a rectangular flow pulse."""
import argparse
import json
import math


def identify(sbp, dbp, mean, period, compliance=None):
    """Pressure in mmHg above outlet, T in seconds, optional C in mL/mmHg."""
    if not all(math.isfinite(v) and v > 0 for v in (sbp, dbp, mean, period)) or sbp <= dbp:
        raise ValueError("Require finite SBP > DBP > 0, positive mean pressure and period")
    if compliance is not None and not (math.isfinite(compliance) and compliance > 0):
        raise ValueError("Compliance must be finite and positive")
    decay = math.log1p((sbp-dbp)/dbp)
    if not (math.isfinite(decay) and (sbp-dbp)/decay < mean < sbp):
        raise ValueError("No interior periodic rectangular pulse for these pressures")

    # x = Ts/tau, decay = Td/tau. phi(x)/phi(x+decay) decreases to 1.
    def phi(x):
        return -math.expm1(-x)/x if x else 1.

    target = sbp/mean
    low, high = 0., 1.
    while phi(high)/phi(high+decay) > target:
        high *= 2
    for _ in range(100):
        x = (low+high)/2
        if phi(x)/phi(x+decay) > target:
            low = x
        else:
            high = x
    tau = period/(x+decay)
    ts = x*tau
    if not 0 < ts < period or not tau > 0 or not math.isfinite(tau):
        raise ValueError("Unresolvable time scales")
    result = dict(tau_s=tau, ejection_s=ts, mean_flow_per_compliance_mmhg_s=mean/tau)
    if compliance is not None:
        resistance = tau/compliance
        if not 0 < resistance < math.inf:
            raise ValueError("Unresolvable resistance")
        flow = mean/resistance
        result.update(resistance_mmhg_s_ml=resistance, mean_flow_ml_s=flow,
                      stroke_ml=flow*period, peak_flow_ml_s=flow*period/ts)
    if not all(math.isfinite(v) for v in result.values()):
        raise ValueError("Nonfinite inverse estimate")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("sbp", "dbp", "mean", "period"):
        parser.add_argument(key, type=float)
    parser.add_argument("--compliance", type=float)
    try:
        print(json.dumps(identify(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))
