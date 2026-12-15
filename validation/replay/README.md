# 纯 0D 文献复现与跨程序核验

[运行已验证示例](../../examples/verified/README.md) · [原始文献、数据位置与复现条件](sources.md) · [离线核验程序](audit.py) · [核验记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49091982878)

原清单去重后共 **29 项研究**。下表的 14 项有 EON 数值对照，覆盖完整公开模型、软件测试、部分工况和元件实验。其余 15 项列于末尾。另行对照了指定的 Shi 与 Hose 2009 公开模型。**有计算结果不代表整篇论文通过。** 本目录只评估纯 0D 计算。

[Windows x64 便携包](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49091871589/artifacts/16666832939)来自[构建 345750d](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49091871589)。通过 9 项 CTest、15 项浏览器界面测试以及便携目录迁移和五个独立算例程序的运行检查。登录 GitHub 后下载，解压外层及内层 ZIP，运行 `EONCardio0D-GUI.exe`。若构建产物到期可用根目录 `Build-Windows.cmd` 重新打包。

## 连续达标与文献波形复核

KS 2006b 的健康组在第 17 拍首次达标后又超差。求解器和 GUI 现在支持 [`stable_cycles`](ks-regurgitation/stopping.py)。默认值为 1。设置为 3 后，当前两档步长分别在第 21 和第 22 拍停机。详见 [7 组停机对照](ks-regurgitation/stopping.csv)和 [Linux 回归](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49091982917)。原论文固定时间窗、长期稳态与调整参数的试验分开统计。

| 研究 | 新增核验 | 结果 |
|---|---|---|
| [KS 2006a](ks-motion/) | 房室交界位移、双侧驱动力、阻尼、4 组各 120 拍 | 校准后第 11 拍 8/10 项达限，位移最低 −28.60 mm，目标 −29.10 mm。稳态右心两瓣峰流仍偏低，未通过完整闭环验证。 |
| [KS 2006b](ks-regurgitation/) | 8 组各 80 拍，图 12–13 与原反流判据 | 原表反流组从第 11 拍的 2/5 降至第 80 拍的 1/5。开瓣前的主动脉压略低于下限，图示校准组仍为 2/5。 |
| [Mynard 2012](mynard-volume/) | 在同一时窗核对瓣流积分、左室容积和流出道储量 | 正常、轻度和原表重度终点残差 +14.34、+28.56 和 +41.66 mL。原有正常、轻度瓣口面积对照的适用范围不变。 |
| [Varanis 2026](varanis-figure/) | [图 13 四条波形](varanis-figure/waveforms.svg)和肺压极值 | 图示肺脉压变化约 3.83 mmHg，历史阻力约 3.74，原表阻力约 6.25。历史阻力下主动脉压平均偏高 3.24 mmHg。 |

本阶段未将这四组结果新增为已验证示例。离线检查会重算各项差值、停机判据、图示误差和积分关系，原始文献的严格判定保持不变。

## 前期复算与偏差定位

下表列出前期运行的九项研究及各自适用范围。通过波形限值的拟合输入与按原表重现的输入分别归档。数据来源和命令见每一行链接。

| 研究 | 对照设计 | 实算结果 |
|---|---|---|
| [Heldt 2010](cvsim6/) | 分开固定节律和原生起搏节律 | 统一时钟后两组各 24/24。固定节律版本进入已验证示例。 |
| [Sharma 2026](sharma-joint/) | 增加 44 个二尖瓣流量点，分开检查左室容积基准与心房时程 | [探索输入](../../examples/joint_sharma.yaml)的原七项及窦压、二尖瓣流量均达标。仅拟合窦压时压容轨迹误差为 9.49%，联合拟合后为 5.19%。原表仍为 6/7。 |
| [KS 2006a](ks-followup/) | 只用简化心脏估计两室峰压及容积相关参数，再换回房室交界动力学 | 简化模型四条波形的 NRMSE 均低于 5%。完整模型的瓣流和房室交界位移仍超差。 |
| [KS 2006b](ks-followup/) | 固定简化模型校准结果，迁移到健康、二尖瓣狭窄与主动脉瓣反流 | 图示角度与替代涡旋系数假设下 12/19，狭窄 3/3。原始动态判定 5/19。 |
| [Mynard 2012](mynard-followup/) | 根据重度跨瓣压差驱动原生瓣膜，同时检查面积和累计瓣流 | 图示面积假设下误差 1.19%，射血中段瓣流积分 62.20 mL，左室压推算的容积下降约 51.73 mL。原表面积误差 23.05%。 |
| [Scarsoglio 2014](af-followup/) | 两个新房颤工况各 5000 拍，核查缺失闭瓣事件 | 表 1 有明确方向的 31 项均一致。快速组同拍心输出量标准差 2.607 L/min，高于原文约 2.1。 |
| [Liang 与 Liu 2005](liang-followup/) | 图示容积驱动，两室共用峰时和压力基准，仅用 22 个左室压点识别 | 双室缩放时，留出左室 78 点及全部右室压的 RMSE 分别为 4.27、1.11 mmHg。缺完整分区阻抗。 |
| [Varanis 2026](varanis-pulmonary/) | 复算图 13 的肺毛细血管顺应性，双阻力、八组输入 | 从 0.010 到 0.040，肺毛细血管脉压变化分别为 6.25 和 3.74 mmHg，仍不同于正文的约 1 mmHg。 |
| [Lechuga 2026](lechuga-followup/) | 80 组优化终点重算及三组三尖瓣阻力试验 | 第 20 例固定右房压和最低弹性时，最大右室容积上界 109.25 mL，小于图 6 的最小容积约 125.67 mL。 |

## 如何选择示例

| 目的 | 可直接运行的模型 | 通过的检查 |
|---|---|---|
| 固定心率的六分室闭环 | [CVSim-6](../../examples/verified/cvsim6.yaml) | [MIT-LCP 原生 C 后端](cvsim6/README.md)，70 次/分，关闭反射。第 24 拍 18 条波形各 20000 个时刻及 6 个流量积分通过。 |
| 先运行四腔心闭环 | [Shi 与 Hose 2009](../../examples/verified/shi_hose_2009.yaml) | 指定 [Physiome 实现](physiome/README.md)由生成的 14 状态方程独立积分。第 36 拍 24 条波形各 40000 个时刻及 4 个瓣净流量积分均达标。主动脉瓣 EON 84.448910、参考 84.448637 mL。 |
| 与 svZeroDSolver 对照 | [双 Hill 四腔心](../../examples/verified/regazzoni.yaml)与[七个稳态血管网络](../../examples/verified/vascular) | 使用上游原生程序。第三拍 24 条波形全部达标。每个稳态网络的两个程序还分别与解析解核对。 |
| 研究非线性室间隔与心包 | [Smith 2004](disease/README.md) | 专用 C++ 程序与 Physiome 公开模型对齐四拍。19 条波形各 12000 个时刻和末拍 4 个瓣积分达标。参考求根接口修正及压力尺度见记录。 |
| 研究给定跨瓣压差下的瓣口运动 | [Mynard 2012](mynard2012/README.md) | 专用 C++ 程序验证图 4 正常瓣快速开启及平台期、轻度狭窄开启至关闭。[图 4 的 221 点](../../examples/verified/mynard2012.csv)和[图 6、7 的 707 点](../../examples/verified/mynard_pulmonary_mitral.csv)均提供输入及目标。 |
| 对比体循环的两种流出压力 | [Bjørdalsbakke 2023](forward-expansion/README.md) | 六组固定参数前向计算，含原文式（11）、（15）及作者后续开源程序。专用程序逐一重放[六个输入](../../examples/verified/bjordalsbakke/)，第 5 拍每组 100 个相位。 |

这六类示例的输入、版本和验收量各自固定。Shi 与 Hose 公开版本采用单向平方根孔口，不能替代两个 KS 动态瓣膜模型的验证。Smith 的四拍也不代表周期稳态。Mynard 的输入为图示压差，输出只核对开度和有效面积。单独预测流量、压力与全循环需要另设试验。

## 14 项已有对照的研究

| 原清单中的研究 | 实算范围及判断 | 数据与误差 |
|---|---|---|
| Heldt 等 2010 | 六分室静息模型的固定周期、原生时钟输入两种同节律比较各 24/24。混用时钟时仅 9/24。未验证反射、体位负荷或 21 分室网络。 | [时钟与方法](cvsim6/README.md) · [固定节律](cvsim6/metrics.csv) · [连续计时](cvsim6/aligned-metrics.csv) |
| Menon 等 2025 | 上游软件测试通过。原生解对 EON 的最大通道 RMSE 为压力 0.00555 mmHg、容积 0.00255 mL、流量 0.88867 mL/s。默认周期收敛结果与上游固定三拍分开。 | [方法](sv/README.md) · [数据](sv/evidence.json) |
| Smith 等 2004 | 公开模型数值对照通过。第四拍主动脉瓣净流量积分为 65.835314 和 65.836899 mL。原始压力单位解释仍有疑问。 | [波形](disease/metrics.csv) · [瓣积分](disease/valves.csv) |
| Mynard 等 2012 | 元件部分通过。图 4 正常、轻度、重度面积 MAE 除以各自最大有效面积为 0.542%、0.661%、23.051%，限值 5%。图 5 的轻、重度归一化开度 MAE 为 0.00462、0.00912。重度狭窄按图 5 开度及原表计算应约 1.02 cm²，图 4 约 0.67 cm²，保留原表参数。[图 6、7 四组](mynard-diagnosis/README.md)面积归一化 MAE 为 0.17%–2.14%。 | [图 4 误差](mynard2012/observed.csv) · [图 5 与适用区间](mynard2012/README.md) |
| Korakianitis 与 Shi 2006a | 简化、房室交界耦合两种计算对原文合计 2/21 项进入项目限值。[反推位移所需压差](ventricles/README.md)不支持现有两种系数解释，强制给定位移后左室峰压进一步下降。 | [报告](../literature/README.md) · [VAL](../val/evidence/acceptance.csv) |
| Korakianitis 与 Shi 2006b | 健康、二尖瓣狭窄、主动脉瓣反流及敏感性共 18 组。论文第 11 拍仅 5/19 项达标。延长至周期稳定仍有右室峰压偏高。[38 组排查](ks-diagnosis/README.md)发现稳定周期假设下图 9 的压力界限与表中阻力难以同时满足。 | [假设与计算](ks2006b/README.md) · [19 项](ks2006b/targets.csv) |
| Sharma 等 2026 | 健康例原判据 6/7。另查图 2a 主动脉窦压，原配置 57 点 RMSE 为 2.56 mmHg，五组谷峰平均提前 3.75 ms。校准对照为 0.70 mmHg 和 1.48 ms，但左室容积误差增大。仅原始参数进入严格判定。 | [主动脉窦波形](sharma-sinus/README.md) · [七组对照](ventricles/sharma.csv) · [VAL](../val/evidence/acceptance.csv) |
| Varanis 等 2026 | 六工况每组 6 项。按 2026 表 2 的肺动脉阻力 0.003761 为 0/36。仅替换为所引 1988 表 III 的 0.03376 后为 36/36。压力源幅值也按 1988 文献补全。[16 组追加试验](varanis-diagnosis/README.md)显示历史阻力更接近心率扰动结果，未见正式勘误。其反流工况的左室排量为 5.696 L/min，净流量为 4.250 L/min。 | [两套输入](arteries/README.md) · [全部结果](arteries/summary.csv) |
| Scarsoglio 等 2014 | 三组各统计 5000 拍。表 2 的均值 107/111、标准差 81/111 达标。[3 万拍事件复核](af/intervals.md)显示按充盈配对可解释部分标准差偏差，但不能替代同拍射血量。 | [统计与事件定义](af/README.md) · [结果](af/comparison.csv) |
| van Osta 等 2025 | 仅用作者公开汇总数值和脚本定义作对照，未运行 CircAdapt。EON 100 × 100 次重启均通过自身重复性条件。抽样只覆盖原 25 个参数中共用的 3 个，不能据此比较两个软件优劣。 | [协议](circadapt/README.md) · [汇总](circadapt/summary.json) |
| Tonini 等 2025 | 健康前向解用论文搏出量 64.1 mL 确定一个初始储量。其余 18 个直接对照量最大相对误差 2.258%。[等储量三种初态](tonini-diagnosis/README.md)的末拍搏出量均舍入至 64.1 mL，早期相邻拍距离未复现。未复算患者与优化器。 | [方法](inverse/README.md) · [分组](inverse/comparison.csv) |
| Liang 与 Liu 2005 | 旧读图结果已撤回。由图 5 容积重建图 4 压力，按原表列名的左、右室峰压为 127.70、39.62 mmHg，矢量图读数为 122.60、27.41。600 个压力的代数核验通过，但波形未复现，分区阻抗不全。 | [修订过程](liang-diagnosis/README.md) · [三种假设](liang-diagnosis/summary.csv) |
| Bjørdalsbakke 等 2023 | 原文开环和闭环方程及作者后续实现的六组正向检查通过。主动脉压最大绝对误差 0.0000146 mmHg。成对切换流出压力使开环和闭环收缩压分别下降 1.772 和 2.760 mmHg。未复现个体参数反演及纵向队列。 | [方法](forward-expansion/README.md) · [逐点数据](forward-expansion/results/) |
| Lechuga 等 2026 | 既有四例公开曲线重拟合，最大每搏量偏差 5.31%，收缩末容积偏差可达 50.74%。未验证患者队列。 | [拟合记录](../lechuga/README.md) |

## 如何复查

从仓库根目录执行。只读已存档的数据与发布副本，无需联网、编译或重跑大批量计算。

```bash
python3 validation/replay/audit.py
python3 validation/replay/audit.py --strict
```

默认模式检查已发布输入与验证副本、已通过项目的误差限、统计表及记录的一致性。严格模式追加[原始 VAL 的 28 项论文指标](../val/README.md)、KS 2006b、Scarsoglio 表 2、Varanis 表 3 原表阻力、Mynard 图 4 的所选目标和 Sharma 原始窦压与二尖瓣流量筛查。当前返回 **2**，表示仍有原始目标超差。未运行的研究、诊断性试验和事后调整均不进入该总判定。默认检查通过只表示归档一致和合格示例未退化。重建波形请用各研究目录中的命令，GitHub Actions 大文件下载需要登录且有保留期限。

## 其余 15 项的复现边界

以下项目尚无可据以验收整项研究的 EON 对照。本次未替换成通用健康参数。更细的方程、数据与文献网址见[来源索引](sources.md)。

| 范围 | 研究 | 尚未完成的工作 |
|---|---|---|
| 反馈与体位 | Ursino 1998、Heldt 2002 | 控制延迟、压力反射、体位和负压协议的动态对照 |
| 适应与辅助泵 | Arts 2005、Shi 与 Korakianitis 2006 | 组织负载与几何适应，串联泵时程和心衰基线 |
| 单心室 | Kung 2014、Doyle 2021 | 原始 Fontan 阻抗、体型与运动缩放、健康和衰竭目标 |
| 气体交换及复苏 | Albanese 2016、Cheng 2016、Chalumuri 2024 | 呼吸、气体反馈、失血与输注时程和验证队列 |
| 综述 | Shi 2011 | 用于追溯原始模型，不另设模拟通过项。 |
| 反演与不确定性 | Schiavazzi 2017、Bjørdalsbakke 2022、Hanna 2025、Haghebaert 2026、Blanco 2026 | 分别核对合成真值、患者或纵向观测、先验与参数域、训练验证划分和原文统计量 |

### KS 2006a 与 Sharma 原始 VAL 的步长及拍数对照

在仓库根目录运行以下命令可复查归档，无需重新积分。

```bash
python3 -B validation/replay/test_val_replay.py
python3 -B validation/replay/audit.py --val-csv > val-sensitivity.csv
```

离线核验器独立抄录 [VAL 阈值](../val/criteria.yaml)，从 metrics.csv 和 curves.csv 重建 28 项判定，核对每项名称、值、上下限和状态。曲线项使用已归档的 NRMSE，未从波形重新采样。原始 KS 简化模型通过 1/10、完整模型 1/11、Sharma 6/7。导出成功仅表示归档一致。完整论文验收仍需运行 `--strict`。

CSV 中的 14 行 half_dt 对照固定拍数，另 11 行 extended 对照固定步长，仅覆盖 KS。delta 为对照值减原值，baseline_gap 和 comparison_gap 是各自到验收区间的距离，区间内取零。压力、流量、位移和净量分别使用 mmHg、mL/s、mm 和 mL。两类对照均不替换原判定。

| 量 | 原值 | 步长减半 | 延长至周期达标 | 验收区间 |
|---|---:|---:|---:|---:|
| KS 简化左室峰压 | 87.1473 | 87.1472 | 87.2011（第 21 拍） | 111.53–123.27 |
| KS 完整左室峰压 | 85.7407 | 85.7566 | 85.8625（第 18 拍） | 97.565–107.835 |
| KS 完整房室交界最低位移 | −4.9994 | −5.0223 | −4.9986（第 18 拍） | −30.555 至 −27.645 |
| Sharma 左室峰压 | 112.5720 | 112.5720 | 未比较 | 115–120 |

步长减半后原先超差的 11 项标量均未达标。KS 延长运行后满足周期条件，但 10 项超差标量仍未达标。这两组归档对照不能确定偏差的具体成因，也不能评估后续求解器改动。
