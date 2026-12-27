"""Shared column definitions for the 2018 numerical exercise comparison."""
from spec import COLUMNS as PUBLIC_COLUMNS, HALF_LAST, HERE, targets, oxygen_targets

HISTORY = HERE.parents[2] / "experimental/kung"
INPUT = HERE / "source_inputs.json"
INPUT_SHA = "c34ac88936983037144c05a374d80f10337820a94e7eb9695408c95e7b30216a"
COLUMNS = """P_svc P_ub Q_uba P_ao Q_thao P_thao Q_abao P_abao Q_lega P_lega P_legv
P_abivc P_thivc V_sa Q_av V_sv P_l P_k P_i P_p1 P_p2 Q_ivc P_sa P_sv Q_svc Q_ao Q_pul
Q_lv P_pul P_ith Q_abivc E_sv time_s""".split()
PUBLIC_IDS = [3,22,23,28,29,13,15,14,25,21,24]
METRICS = """hr_bpm co_l_min sv_ml ef pao_mmhg psa_mmhg ppul_mmhg svc_l_min ivc_l_min o2_l_per_l""".split()
PRINT = [dict(HALF_LAST, o2_l_per_l=.0005)[k] for k in METRICS]
DRIFT = 1e-7
REL = .05


def table():
    oxygen = oxygen_targets()
    return {f"{k[0]}{k[1]}": [dict(row,o2_l_per_l=oxygen[k])[m] for m in METRICS]
            for k,row in targets().items()}


def score_sheet(values, target):
    return dict(values=values,
                relative=sum(abs(v/t-1)<=REL for v,t in zip(values,target)),
                printed=sum(abs(v-t)<=h for v,t,h in zip(values,target,PRINT)))
