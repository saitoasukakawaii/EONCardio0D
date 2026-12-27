# Thiel 2026 合成闭环与一次性血容量变化

**主分析的 127 组输入中，95 组达到相邻心拍稳定条件，32 组因右房容积越界停止。** 已完成的 95 组中，平均动脉压（MAP）均低于图示估计值，平均绝对误差为 12.32 mmHg。心排量（CO）的平均绝对误差为 0.317 L/min。回归检查保留这些差异和失败，不能据此认定论文复现通过或指导个人治疗。

[预先写定的对照方案](protocol.md) · [后续容量约束与干预时序检查](followup.md) · [主结果](data/primary.csv) · [150 mL 示例](bolus.json)

## 快速复查

从 EONCardio0D 根目录执行。使用带文件解析器的常规构建和 Python 3.10+ 标准库。多配置生成器请将两个程序路径改为对应的 Release 目录。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target eon-cardio0d eon-thiel2026
D=validation/literature-refresh/thiel2026
E=build/eon-cardio0d
T=build/eon-thiel2026
python3 -B "$D/audit_thiel.py" --exe "$E" --study "$T"
python3 -B "$D/analysis.py"
```

短版核对存档摘要和预期差异，再用 4 s 算例的全分辨率 CSV 独立计算末两拍的 MAP、CO，检查输入量与能量收支。也可运行 `ctest --test-dir build -C Release -R cardio_thiel_archive --output-on-failure`。

## 完整复查与运行示例

```sh
python3 -B "$D/audit_thiel.py" --exe "$E" --study "$T" --full --jobs 2
"$E" "$D/bolus.json" --out build/thiel-bolus --energy
"$T" < "$D/bolus.json"
```

`--full` 在临时目录重算原生网格、心率和步长变体、中心拟合与后续诊断，逐行对照九份存档，再运行 100 s 示例。示例在 50 s 向体静脉注入一次 150 mL，持续 10 ms。查看 `build/thiel-bolus/bolus.json` 的 `absolute_inputs`、`boundary_net_ml` 和 `volume_max_residual_ml`。CSV 每 10 ms 记录一次，采样点可能错过脉冲峰值。研究程序从标准输入读取模型，直接用每个积分步的结果计算干预前和结束前各两拍的指标。

## 读数、假设和限制

- 依据 [Thiel 等，2026，第 2.1 节和图 3](https://doi.org/10.1016/j.compbiomed.2025.111371)、[附录 A1–A13](https://ars.els-cdn.com/content/image/1-s2.0-S0010482525017251-mmc1.docx) 和 [前作表 S-1](https://ars.els-cdn.com/content/image/1-s2.0-S0010482525000186-mmc1.docx) 构建四腔心闭环。未取得作者完整求解器与原始网格。主分析假设心率 70 次/分，将约 550 mL 受压血量解释为四腔容积与六段血管弹性容积之和。初值分配、激活时序缩放与等面积梯形脉冲均属重建假设。
- [图 3 读数](data/figure3.csv) 来自三个切面各 49 个位置，重合坐标合并后为 127 组。图中颜色来自插值，读数相互关联。[等值线核对](data/contours.csv) 显示，在标为 3 L/min 的实线上按色标反读约为 3.12–3.24 L/min。
- [步长减半](data/refine.csv) 后，11 组中有 8 组在两个步长均完成，MAP 最大差约 0.00015 mmHg。另 3 组均越界。[独立积分](data/domain.csv) 在中心参数抽出 333 mL 时给出右房容积过零时刻约 50.02948 s。[短程波形](data/short.csv) 还显示，0.10 ms 步长下累计瓣膜输运误差低于 0.00063 mL，瞬时流量差仍可达约 10 mL/s。
- [只拟合中心 MAP](data/fit.csv) 得到 774 mL。对照[调整结果](data/adjusted.csv)与主分析共同完成的 94 个非中心点，MAP 平均绝对误差从 12.32 降至 4.07 mmHg，CO 误差却从 0.316 升至 0.658 L/min。该探索不能确定作者的初始容量。

## 重新生成数据

以下步骤额外需要 NumPy、SciPy 和 Pillow。把[前作补充材料](https://ars.els-cdn.com/content/image/1-s2.0-S0010482525000186-mmc1.docx)、[本作附录](https://ars.els-cdn.com/content/image/1-s2.0-S0010482525017251-mmc1.docx)和[出版方图 3 原图](https://ars.els-cdn.com/content/image/1-s2.0-S0010482525017251-gr3_lrg.jpg)分别保存到 `build/thiel-sources/` 下，命名为 `previous-mmc.docx`、`apx.docx`、`gr3.jpg`。提取脚本会核对 SHA-256、系数和公式编号。输出目录须为新目录，避免覆盖存档。

```sh
F=$(mktemp -d build/thiel-data.XXXXXX)
python3 -B "$D/extract.py" build/thiel-sources "$F/figure3.csv" --contours "$F/contours.csv"
python3 -B "$D/run_study.py" --exe "$T" --out "$F" --jobs 2
python3 -B "$D/centre_fit.py" --figure "$F/figure3.csv" --exe "$T" --out "$F" --jobs 2
python3 -B "$D/counterfactual.py" --exe "$T" --out "$F" --jobs 2
python3 -B "$D/verify_reference.py" --exe "$E" --study "$T" --out "$F"
python3 -B "$D/analysis.py" --data "$F"
```
