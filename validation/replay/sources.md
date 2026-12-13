# 纯 0D 文献与复现目标

本表把 39 条文献网址合并为 **29 项研究**。其中 28 个不同的 DOI 直接来自原清单，CVSim 由 PMC3178445 补全 DOI。另给的两份 PDF 已分别计入 Mynard 等 2012 和 Korakianitis 与 Shi 2006b。按出版卷期标年，Haghebaert 等于 2025 年在线发表、2026 年编入卷期。

这是文献索引和核对清单。题名和标识符按出版页、存档或题录核对，部分研究仅能核对摘要。表内数值均为原文目标。每项的实际完成范围以代码版本、具体输入、计算输出和误差记录为准。

- **方程核验**可用解析结果或独立实现检查符号、单位、限位和守恒。
- **跨程序对照**先确认物理方程、边界及初值相同。若只共享一个部件或判据，就将结论限定在该范围内。
- **原文复现**保留原模型假设、取样方式和对照数据。应单列拟合数据与独立验证数据，以及论文未列明的自行设定值。反演、队列和随机节律研究还要核对数据分组及统计量。

## 常规闭环、心室与瓣膜

| 文献与原文 | 输入、核对指标与适用边界 |
|---|---|
| **Liang 与 Liu 2005** · [A Closed-Loop Lumped Parameter Computational Model for Human Cardiovascular System](https://doi.org/10.1299/jsmec.48.484) · [J-STAGE PDF](https://www.jstage.jst.go.jp/article/jsmec/48/4/48_4_484/_pdf) | 心腔参数见表 2–3，静脉模型见表 4。对照图 4–5 的四腔压力与容积、表 5 的分区血量。正文只列部分参数，须核清外周各分室阻抗和初始血量。 |
| **Smith 等 2004** · [Minimal haemodynamic system model including ventricular interaction and valve dynamics](https://doi.org/10.1016/j.medengphy.2003.10.001) · [Canterbury 存档](https://ir.canterbury.ac.nz/items/7065f59b-3440-4703-9894-7190bb3ffa52) | 按压差开瓣、按流量闭瓣，保留瓣流惯性与室间隔耦合。核对闭瓣时序、两室压力容积环及长程稳定性。需要同步核对室间隔位置的代数约束。 |
| **Arts 等 2005** · [Adaptation to mechanical load determines shape and properties of heart and circulation: the CircAdapt model](https://doi.org/10.1152/ajpheart.00444.2004) | 按原版 CircAdapt 组织负载与适应规则初始化。核对心腔压力容积、心肌和血管适应后的几何。应区分固定组织参数的单拍响应和长期适应。 |
| **Korakianitis 与 Shi 2006a** · [A concentrated parameter model for the human cardiovascular system including heart valve dynamics and atrioventricular interaction](https://doi.org/10.1016/j.medengphy.2005.10.004) | 恢复房室交界位移、瓣叶动力学与两循环负载。按文中观察时刻对照左室峰压、脉压与交界位移，另报周期误差。 |
| **Korakianitis 与 Shi 2006b** · [Numerical simulation of cardiovascular dynamics with healthy and diseased heart valves](https://doi.org/10.1016/j.jbiomech.2005.06.016) · PII S0021929005002927 | 保留二阶瓣叶角运动与开闭限位，分别核对健康及瓣膜病工况的瓣角、压差、反流量。须按本篇参数重建，避免沿用 2006a 的房室交界条件。 |
| **Mynard 等 2012** · [A simple, versatile valve model for use in lumped parameter and one-dimensional cardiovascular models](https://doi.org/10.1002/cnm.1466) · 附件 Mynard 2012 | 按瓣膜压差驱动面积及开度，用式（5）–（7）的启闭阈值与病理面积参数，核对开闭时刻、峰值流量和反流量。仅提取 0D 可独立驱动的部分，记录边界波形来源。 |
| **Sharma 等 2026** · [Integrated lumped parameter modeling of cardiac–vascular interaction with valve dynamics and ventricular pressure–volume](https://doi.org/10.3389/fbioe.2026.1841734) | 以健康闭环作基准，检查主动脉瓣流量积分、主动脉脉压和左室压力容积环。各病理输入须区分原表值、图读值与自行设定值，并注明是否保持总血量。 |
| **Varanis 等 2026** · [A nonlinear windkessel model for cardiovascular dynamics: Variable compliance and pathological simulations](https://doi.org/10.1007/s11517-026-03638-5) | 按式（10）取主动脉顺应性 1.470 exp(−0.023 P)，P 用 mmHg。核对表 2 的 12 个初值、式（6）–（7）的参考容积和两室压力源幅值，比较表 3 末十拍平均值。 |

## 调节、辅助循环与特定生理工况

| 文献与原文 | 输入、核对指标与适用边界 |
|---|---|
| **Ursino 1998** · [Interaction between carotid baroregulation and the pulsating heart: a mathematical model](https://doi.org/10.1152/ajpheart.1998.275.5.H1733) | 输入颈动脉窦压力扰动并保留传入与传出延迟，比较心率、平均动脉压及外周阻力的动态响应。固定心率循环只能检查其中的血流部分。 |
| **Heldt 等 2002** · [Computational modeling of cardiovascular response to orthostatic stress](https://doi.org/10.1152/japplphysiol.00241.2001) · [期刊全文](https://journals.physiology.org/doi/full/10.1152/japplphysiol.00241.2001) | 输入头高位倾斜或下半身负压时程，包含重力与动脉、心肺压力反射。核对五分钟内的心率、血压和静脉回流。 |
| **Shi 与 Korakianitis 2006** · [Numerical simulation of cardiovascular dynamics with left heart failure and in-series pulsatile ventricular assist device](https://doi.org/10.1111/j.1525-1594.2006.00326.x) | 左心衰基线与串联搏动泵使用同一体肺循环。按三种泵驱动曲线核对流量、左室负荷和肺循环压力。须给出泵相位与行程。 |
| **Scarsoglio 等 2014** · [Impact of atrial fibrillation on the cardiovascular system through a lumped-parameter approach](https://doi.org/10.1007/s11517-014-1192-4) · [arXiv:1409.2814](https://arxiv.org/abs/1409.2814) | 窦律和房颤各统计 5000 拍。重建相关 RR 间期、房颤时恒定心房弹性和式（2）的左室收缩力。比较搏出量、心输出量的均值与离散度，报告随机种子。 |
| **Kung 等 2014** · [A simulation protocol for exercise physiology in Fontan patients using a closed loop lumped-parameter model](https://doi.org/10.1115/1.4027271) · [PMC5101033](https://pmc.ncbi.nlm.nih.gov/articles/PMC5101033/) | 按表 2 的 Fontan 参考网络、体型及运动缩放规则重建。比较表 3 中 A、B 两例各 1–6 MET 的心输出量、肺压及上下腔静脉分流。 |
| **Doyle 等 2021** · [Lumped parameter models for two-ventricle and healthy and failing extracardiac Fontan circulations](https://doi.org/10.1093/imammb/dqab012) | 分别重建双心室、健康和衰竭的心外管道 Fontan 循环。比较周期解、静脉压力、心输出量及关键顺应性与阻力的敏感性。 |
| **Albanese 等 2016** · [An integrated mathematical model of the human cardiopulmonary system: model development](https://doi.org/10.1152/ajpheart.00230.2014) | 按模型开发篇建立血流、呼吸、气体交换及短时控制，先核对静息血流和通气。仅血管与心脏子系统不能检验气体响应。 |
| **Cheng 等 2016** · [An integrated mathematical model of the human cardiopulmonary system: model validation under hypercapnia and hypoxia](https://doi.org/10.1152/ajpheart.00923.2014) | 沿用开发篇模型，明确吸入气体浓度和暴露时程，比较高碳酸血症与低氧条件下的通气、动脉气体及循环响应。 |
| **Chalumuri 等 2024** · [A Lumped-Parameter Model of the Cardiovascular System Response for Evaluating Automated Fluid Resuscitation Systems](https://doi.org/10.1109/ACCESS.2024.3395008) | 输入失血、输液时程与基线条件，比较动脉压和血容量响应。复核虚拟队列构造、校准和验证数据的分组方式。 |
| **Lechuga 等 2026** · [Patient-Specific Lumped-Parameter Model for Quantifying Vessel-Specific Remodeling and Predicting Right Ventricular Function in Pulmonary Hypertension](https://doi.org/10.1002/cph4.70102) | 核对肺循环分段阻抗、右室压力容积环及图 4、6 指标。公开曲线可支持图示重建，完整个体分析还需要逐例测量及分组。 |

## 求解方法、软件与综述

| 文献与原文 | 输入、核对指标与适用边界 |
|---|---|
| **Heldt 等 2010** · [CVSim: An Open-Source Cardiovascular Simulator for Teaching and Research](https://doi.org/10.2174/1876536X01003010045) · [PMC3178445](https://pmc.ncbi.nlm.nih.gov/articles/PMC3178445/) | 已对照 [MIT-LCP 六分室静息模型](cvsim6/)，含固定频率和内置时钟、无反射。其他版本、体位扰动、反射与 21 分室尚未验证。 |
| **Shi 等 2011** · [Review of zero-D and 1-D models of blood flow in the cardiovascular system](https://doi.org/10.1186/1475-925X-10-33) | 用作 0D 元件及拓扑的综述索引，数值目标需追溯至具体原始论文。排除 1D 血管传播及接口。 |
| **van Osta 等 2025** · [Numerical accuracy of closed-loop steady state in a zero-dimensional cardiovascular model](https://doi.org/10.1098/rsta.2024.0208) · [PMC11963903](https://pmc.ncbi.nlm.nih.gov/articles/PMC11963903/) | 固定 CircAdapt 版本、患者参数、反馈开关及参考步长。对照图 4–5 的压力与容积平均绝对误差、达到阈值所需拍数。将单模型结果和队列分布分开。 |
| **Menon 等 2025** · [svZeroDSolver: A modular package for lumped-parameter cardiovascular simulations](https://doi.org/10.21105/joss.07595) | 软件论文第 5 页指向上游 tests/cases。锁定输入版本、边界、单位、网格与末拍相位，对照压力和流量。上游算例与解析解可提供软件级验证。 |

## 参数反演、可辨识性与不确定性

| 文献与原文 | 输入、核对指标与适用边界 |
|---|---|
| **Schiavazzi 等 2017** · [Patient-specific parameter estimation in single-ventricle lumped circulation models under uncertainty](https://doi.org/10.1002/cnm.2799) · [PMC5499984](https://pmc.ncbi.nlm.nih.gov/articles/PMC5499984/) | 先用虚拟患者真值，再用 Norwood 单心室观测。记录先验、测量误差和分层更新，比较参数后验与血流观测。 |
| **Bjørdalsbakke 等 2022** · [Parameter estimation for closed-loop lumped parameter models of the systemic circulation using synthetic data](https://doi.org/10.1016/j.mbs.2021.108731) | 以左心和体循环的合成真值生成时间序列与临床指标，按同一噪声模型和参数子集比较真值恢复误差。 |
| **Bjørdalsbakke 等 2023** · [Monitoring variability in parameter estimates for lumped parameter models of the systemic circulation using longitudinal hemodynamic measurements](https://doi.org/10.1186/s12938-023-01086-y) | 按受试者和测量日期分层，比较两种模型拟合后的参数四分位距。须保留纵向重复测量结构。 |
| **Tonini 等 2025** · [Two New Calibration Techniques of Lumped-Parameter Mathematical Models for the Cardiovascular System](https://doi.org/10.1002/nme.7648) | 在相同初猜、参数范围和噪声下比较相关矩阵法、联合方法及 L-BFGS-B，核对目标函数下降和对初猜的敏感性。 |
| **Hanna 等 2025** · [A comparative analysis of metamodels for 0D cardiovascular models, and pipeline for sensitivity analysis, parameter estimation, and uncertainty quantification](https://doi.org/10.1016/j.compbiomed.2025.110381) | 统一训练样本、留出数据及输出定义，对照神经网络、多项式混沌和高斯过程的预测误差与不确定性。须隔离训练和检验集。 |
| **Haghebaert 等 2026** · [A comparative study of lumped heart models for personalized medicine through sensitivity and identifiability analysis](https://doi.org/10.1113/JP287929) | 统一循环网络和观测子集，比较时变弹性与单纤维模型的敏感性、可辨识参数集合。注明参数范围与数据可得性。 |
| **Blanco 等 2026** · [From Hemodynamics to Energetics: Parameter Identification in a Closed-Loop Model of the Cardiovascular System](https://doi.org/10.1002/cnm.70214) | 在不同观测可用性下用 CMA-ES 标定，比较导管血流动力学指标与能量学结果。完整队列涉及 20 例心衰患者。 |

## 可直接核查的原文数字

| 出处 | 原始条件 | 原文数值 |
|---|---|---|
| [Liang 与 Liu 2005，第 3.2 节](https://www.jstage.jst.go.jp/article/jsmec/48/4/48_4_484/_pdf) | 主动脉至上肢小动脉 | 平均压约从 100 降至 45 mmHg，脉压约从 40 降至 1.5 mmHg。正文给的是近似值。 |
| [Scarsoglio 等 2014，表 2](https://arxiv.org/pdf/1409.2814) | 窦律 RR 均值 0.8 s、标准差 0.06 s。房颤使用均值 0.5 s、标准差 0.05 s 的相关高斯分量及速率 6 Hz 的独立指数分量 | 窦律和房颤的搏出量分别为 63.84 ± 2.63、47.21 ± 8.32 mL，心输出量分别为 4.80 ± 0.17、4.38 ± 0.67 L/min。此处 ± 表示标准差。 |
| [Kung 等 2014，表 3](https://web.eng.ucsd.edu/~etkung/web/reprint_ExerciseLPN.pdf) | A 为 50 kg、150 cm，B 为 75 kg、180 cm。比较 1 和 6 MET | A 心输出量 3.54、7.91 L/min，B 为 4.68、9.62 L/min。两例的平均肺压分别从 12.3 升至 16.1 和从 11.6 升至 16.3 mmHg。 |
| [Varanis 等 2026，表 3](https://link.springer.com/content/pdf/10.1007/s11517-026-03638-5.pdf) | 非线性名义参数，末十拍，主动脉压取自 x1，搏出量取自 x12 | 收缩压 113.79、舒张压 68.63、平均压 86.24 mmHg，搏出量 61.92 mL，心输出量 4.64 L/min。 |

## 参考实现的选择

- [svZeroDSolver](https://github.com/SimVascular/svZeroDSolver) 对应 Menon 等的[软件论文](https://www.theoj.org/joss-papers/joss.07595/10.21105.joss.07595.pdf)及[官方输入](https://github.com/SimVascular/svZeroDSolver/tree/master/tests/cases)。引用具体输入时还要记录提交号。
- [CircAdapt](https://www.circadapt.org/) 对应 Arts 等的适应模型与 van Osta 等的稳态问题。后者另有[作者实验脚本](https://github.com/CircAdapt/VanOsta2024NumericalCredibilityAssessment)和[补充材料](https://doi.org/10.6084/m9.figshare.28387176.v1)。两者模型版本及实验目标不同。
- [Physiome 的 ModelMain.cellml](https://models.physiomeproject.org/exposure/c49d416ae3a5132882e6ea7479ba50f5/ModelMain.cellml/view) 是 Shi 与 Hose 2009 的简化实现。其收录条目关联 Korakianitis 与 Shi 2006a，见 [Physiome 收录索引](https://models.physiomeproject.org/workspace/c3f/file/be0e999a849003020e5a044c287af79c971d6448/vital_exposure_frontpage.rst)。[本次对照](physiome/README.md)使用公开方程和起始条件。该实现没有动态瓣叶、房室膈或辅助泵。
