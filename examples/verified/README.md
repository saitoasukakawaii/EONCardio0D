# 已验证的纯 0D 示例

每个案例的验收只覆盖表中列出的模型版本与观测量。这里不将生理参数未核实、病理状态由读图反推或仅通过数值收敛检查的输入标作已复现。

## GUI 和标准命令行

| 入口 | 参考 | 已核对范围 |
|---|---|---|
| [Shi & Hose](shi_hose_2009.yaml) | [Physiome CellML 的 14 个状态](../../validation/replay/physiome/README.md) | 第 36 拍 24 条曲线和四瓣净搏出量，主动脉瓣 84.44891 mL，参考 84.44864 mL |
| [Regazzoni](regazzoni.yaml) | [svZeroDSolver 上游 four-chamber two-Hill 算例](../../validation/replay/sv/README.md) | 原始第三拍 24 条曲线，另检查 EON 延长到第 20 拍的周期稳定性 |
| [CVSim 六分室静息](cvsim6.yaml) | [MIT-LCP CVSim C 后端](../../validation/replay/cvsim6/README.md) | 固定 70 次/分、无反射，第 24 拍 18 条曲线及 6 个积分通过。上游自身节律另行核对。 |
| [七个血管网络](vascular) | [svZeroDSolver 原生结果及解析解](../../validation/replay/sv/README.md) | 恒流下的阻力、末端定压、RCR、狭窄、对称和非对称分叉及汇流 |

前三例在 GUI 内置菜单顶部。血管例可通过“打开”导入。仓库和 Windows 包的 YAML 相对路径相同。使用命令行时，从项目根目录执行以下命令，在 Windows 下将可执行文件换成 `.\eon-cardio0d.exe`。

```bash
build/eon-cardio0d examples/verified/shi_hose_2009.yaml --out results/shi
build/eon-cardio0d examples/verified/regazzoni.yaml --out results/regazzoni
build/eon-cardio0d examples/verified/cvsim6.yaml --out results/cvsim6
build/eon-cardio0d examples/verified/vascular/bifurcationR_R2.yaml --out results/branches
```

Regazzoni 默认运行到收敛。追加 `--cycles 3` 对应上游指定时刻，此时退出码 2 表示尚未达到周期判据。七个稳态算例沿用上游测试数值，压力和流量用于核对模型端口，不用于人体生理解释。

## 独立 C++ 示例

[Smith 等 2004 对照](../../validation/replay/disease/README.md)验证四拍共 19 条曲线及最后一拍四瓣流量积分，包含非线性室间隔和心包约束。该模型使用 EON 库的专用求解程序。没有将四拍结果外推为周期稳态。

```bash
make -j4 paper-examples
build/eon-smith2004 smith.csv
```

Windows 便携包内运行 `.\eon-smith2004.exe smith.csv`。输出时间以秒计，压力采用参考模型的原始尺度，单位标注问题见核验记录。

### Mynard 2012 的主动脉瓣面积

[图 4 单瓣试验](../../validation/replay/mynard2012/README.md)使用论文曲线估读的压差作为输入，以独立的瓣口面积曲线作对照。[输入和目标](mynard2012.csv)只收录通过的两个时段。正常瓣快速开启和平台期共 59 点，轻度狭窄从开启至关闭共 162 点。面积平均绝对误差除以各自最大有效面积，分别为 0.54% 和 0.66%，验收限为 5%。只验证给定压差下的开度和面积，未验证整拍正常瓣关闭、流量或整套循环。重度狭窄未通过，原始数据和差异均留在验证目录中。

```bash
make -j4 paper-examples
build/eon-mynard2012 < examples/verified/mynard2012.csv > areas.csv
```

Windows 的 cmd.exe 下用 `eon-mynard2012.exe < examples\verified\mynard2012.csv > areas.csv`。输出列 `fig4_cm2`、`eon_cm2`、`analytic_cm2` 依次给出读图、EON 和相同压差输入下的分段精确积分结果。

## 另列的有条件结果

[Varanis 主动脉顺应性](../../validation/replay/arteries/README.md)和 [Tonini 前向算例](../../validation/replay/inverse/README.md)分别涉及两份来源的参数冲突和用一项发表结果确定初始储量。它们都有运行入口，保留在验证目录中。[所有研究及验收状态](../../validation/replay/README.md)

### Mynard 2012 的肺动脉瓣和二尖瓣面积

[图 6、7 核验与曲线](../../validation/replay/mynard-diagnosis/README.md)用 [707 个读图点](mynard_pulmonary_mitral.csv)中的压差驱动原生 `MynardValve`。面积读数只作对照，不参与求解。面积 MAE 除以表中各工况最大有效面积，限值为 5%。

| 工况 | 标记 | 点数 | 归一化 MAE |
|---|---|---:|---:|
| 正常肺动脉瓣 | PV | 168 | 1.24% |
| 肺动脉高压 | PV_PH | 159 | 2.14% |
| 正常二尖瓣 | MV | 189 | 1.99% |
| 二尖瓣狭窄 | MV_MS | 191 | 0.17% |

```sh
make -j4 paper-examples
build/eon-valves2012 < examples/verified/mynard_pulmonary_mitral.csv > valves.csv
```

Windows 的 cmd.exe 下运行 `eon-valves2012.exe < examples\verified\mynard_pulmonary_mitral.csv > valves.csv`。逐行比较 `observed_cm2` 与 `eon128_cm2` 即可。`eon64_cm2` 用于检查子步数的影响。输入为读图压差，结论仅覆盖这些时间窗内的开度及面积，不外推到流量、完整循环或重度主动脉瓣狭窄。

### Bjørdalsbakke 体循环的六组正向计算

[六个输入](bjordalsbakke/)和[对照方程、误差与复算说明](../../validation/replay/forward-expansion/README.md)。同一程序输出 6 组 × 2 个步长 × 100 个第 5 拍采样点。原作者后续公开程序的两个默认工况用于核查代码，不作为健康值。其余四组为同一参数下比较两种流出项的成对实验。**使用专用程序运行整个目录。** 单独把 `eq11.yaml` 交给普通 CLI 或界面会漏掉从体动脉向体静脉转移的额外流量。

```sh
make -j4 paper-examples
build/eon-bjordalsbakke examples/verified/bjordalsbakke > systemic.csv
python3 validation/replay/forward-expansion/results/check.py systemic.csv
```

Windows 便携包在 cmd.exe 下运行 `eon-bjordalsbakke.exe examples\verified\bjordalsbakke > systemic.csv`。查看 `substeps=128` 的 `pao` 和 `vlv`，分别为主动脉压和左室容积。第 5 拍按原程序固定截取，未作稳态推断。

| 同参数组合 | 后续程序的流出压力 | 2023 年公式的流出压力 | 公式减程序的收缩压差 |
|---|---|---|---:|
| 开环 | control | eq15 | −1.772 mmHg |
| 闭环 | closed_control | eq11 | −2.760 mmHg |

逐点参考由作者后续代码及独立的原方程积分给出，验收限见[核验脚本](../../validation/replay/forward-expansion/results/check.py)。本例只验证给定参数的前向解，未使用纵向队列或估计患者参数。
