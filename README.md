# EONCardio0D

EONCardio0D 是一个 C++17 纯 0D 心血管集总参数网络求解器。优先用 YAML（兼容 JSON）指定血管、心腔和瓣膜，也可以直接在 C++ 中组装子循环。仓库提供静态库、命令行程序、十三套内置闭环配置和四套肺循环开环配置，求解时无需 Python。

[已验证的示例](examples/verified/README.md) · [纯 0D 文献复现结果](validation/replay/README.md) · [29 项研究的来源与适用条件](validation/replay/sources.md)

## 模型功能与近期文献复算

| 入口 | 可核查的结果 |
|---|---|
| [周期波形、三元 Windkessel 初值与等径血管](docs/periodic-boundaries.md) | 两套画布算例和[独立解析对照](validation/literature-refresh/periodic-boundaries/)，检查入口末压的初值残留 |
| [规定流量源与双储腔](validation/literature-refresh/ozturk2022/transfer/) | 支路波形可双向输运，四条文献曲线与合成负载的 96 组解析解对照 |
| [心腔压容功与净输运](validation/literature-refresh/pressure-volume/) | 在「P–V 环」查看，或用 `--pv-work` 导出实际拍初、有向路径功及收敛后的闭合修正和环功 |
| [机械能收支](docs/energy.md) | `--energy` 按实际积分阶段核对储能、驱动、损耗与边界功。单列后向欧拉的数值耗散及[隔膜界面功](validation/literature-refresh/regazzoni2022/interfaces.md) |
| [局部狭窄和冠脉三层](docs/coronary.md) | 在画布打开 75% 缩径模型，或运行[四档条件重建](validation/literature-refresh/cabg2025/compact/)。RK4 可独立细分每个输出间隔，`eon-trace phases` 支持相位与反流积分 |
| [Avanzolini 1988 与 Drost 2025](validation/literature-refresh/cabg2025/) | 双心室表 III 有 29/30 项满足工程差限。图 13 下排 4/4 组均流及 3/4 组波形达参考线。保留 90% 组、固定阻力及主动脉压力替换的差异 |
| [外部采样、输运和压容功](docs/trace-diagnostics.md) | `eon-trace` 逐行读取 CSV，分别计算时间均值、样本均值、过零前后积分及开放路径功 |
| [一次性输入与 Thiel 2026](validation/literature-refresh/thiel2026/) | [合成时程](validation/literature-refresh/thiel2026/bolus.json)含一次 10 ms 注入。图 3 的 127 组独立输入中，95 组稳定，32 组右房容积越界，保留与读图结果的差异 |
| [固定时长与解析压力律](docs/fixed-duration.md) | 胸压、傅里叶弹性和叠加被动压的心房模型，含 [YAML 示例](validation/literature-refresh/kung2014/source_A1.yaml)和[瓣膜及文件精度比较](validation/literature-refresh/kung2014/source-results.md) |
| [上臂与腕部袖带加压模型](docs/cuff.md) | 单支、双支共享气囊和完整充放气瞬态输出 |
| [Kung 2014 的 Fontan 运动闭环](validation/literature-refresh/kung2014/) | 表 3 对照中 108/108 项达到工程阈值，81/108 项在印刷精度内。B 组 6 MET 有[负弹性区间](validation/literature-refresh/kung2014/#负弹性必须单列) |
| [Zenker 2007 的平均循环与压力反馈](validation/literature-refresh/zenker2007/) | 两种稳态、一小时容量变化、四幅图的 279 个读数及负压区 |
| [容量与收缩系数的反演](validation/literature-refresh/zenker2007/inference/) | 两次模拟压力观测下 28 组分布、图 5 和图 6 的 16 个面板与 7 个多解例子 |
| [加入外周阻力的三参数反演](validation/literature-refresh/zenker2007/resistance/) | 图 7 投影、先验和网格敏感性，以及相同压力对应[不同流量的构造](validation/literature-refresh/zenker2007/resistance/limits.md) |
| [Curcio 2020 平均循环与回填](validation/literature-refresh/curcio2020/) | 复算四组参数，图 2–4 的 11/12 条实线符合读图限值。第 4 组心率超出反馈上界。另有[439 个观测点及参数扰动](validation/literature-refresh/curcio2020/observations.md)与起始误差控制 |
| [Rosalia 2021 可变顺应性腔室](validation/literature-refresh/rosalia2021/) | 分离液体压缩和腔壁变形。九组瞬态、含气条件下的储量修正和三组小扰动等效网络均有独立对照 |
| [Ozturk 2022 图表复核](validation/literature-refresh/ozturk2022/) | 30 条矢量路径和 23 项表图对照。保留容积偏移、非闭合压容路径、采样偏差与三组半正弦假设不符的结果 |
| [Regazzoni 2022 能量与流向](validation/literature-refresh/regazzoni2022/) | 图 4 的 28 条曲线还原了四项日功。表 3 两种开阀解释均未还原分项。单列同图反推与稳定周期的区别 |
| [Tlałka 2026 下身负压试验](validation/literature-refresh/tlalka2026/) | 常规 0D 网络核对机械部分。含延迟的独立程序满足 134/135 个模拟窗均值的误差限，另附[损失差异](validation/literature-refresh/tlalka2026/loss.md) |

## 其他示例与复现记录

[脉动 Windkessel 纯 0D 复算和参数反演](validation/pulsatile-wk/README.md)包括方波解析对照、半正弦原表差异和可离线复核的原始波形。

[EONOpt 文献反演](validation/paper-inverse/README.md)提供 Varanis 六工况校准 YAML、Mynard 重度瓣口面积复算及 Bandoła 跨心率对照。

可从 `examples/verified/shi_hose_2009.yaml` 开始，查看与 Physiome 逐点核对过的四腔闭环。`regazzoni.yaml` 对应 svZeroDSolver 的双 Hill 算例，另有 7 个稳态血管网络。Smith 2004、Mynard 2012 的六组单瓣面积对照与 [Bjørdalsbakke 体循环六组正向算例](validation/replay/forward-expansion/README.md)使用专用 C++ 程序。Bjørdalsbakke 式（11）含附加流量项，须用 `eon-bjordalsbakke` 运行。按[示例说明](examples/verified/README.md)执行 `make -j4 paper-examples` 构建。Windows 包已包含对应可执行程序。带参数矛盾、需校准或统计偏差超限的结果另列在验证目录。

**新增可运行模型**　[CVSim 六分室静息](examples/verified/cvsim6.yaml)在同一心率和起搏时钟下与 MIT-LCP 原生程序逐点对照。固定节律的 18 条波形和 6 个流量积分通过，见[时钟差异排查](validation/replay/cvsim6/)。[Sharma 联合拟合](examples/joint_sharma.yaml)用于同时观察窦压、二尖瓣流量和左室压容环，单独列在探索模型中。[文献算例进展](validation/replay/README.md)区分原表复现和参数假设。

**连续达标拍数**　YAML 和 GUI 均支持 `stable_cycles`。在 [KS 2006b 的健康闭环](validation/replay/ks-regurgitation/)中，第 17 拍达标后出现短暂超差，要求连续 3 拍时可识别这次中断。另见 [KS 房室交界运动](validation/replay/ks-motion/)、[Mynard 瓣流和容积核对](validation/replay/mynard-volume/)及 [Varanis 图 13 逐点对照](validation/replay/varanis-figure/)。

## 拖拽式 0D 建模

[图形工作台操作教程](gui/static/tutorials.html) · [新手引导、血管参数与 Matplot++ 构建](gui/README.md#新手引导与科研绘图)。启动后从首页进入交互教程。

**Windows x64** 可从 [Windows 构建记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/workflows/windows.yml) 下载便携包。完整解压后双击 `EONCardio0D-GUI.exe`。从源码构建时运行 `Build-Windows.cmd` 和 `Start-GUI.cmd`。[编译、离线依赖和运行说明](docs/windows.md)

**Linux** 在仓库根目录运行 `make -j4 gui`，浏览器会打开本机建模页面。依赖安装见下方快速开始。

图形界面使用 Drawflow、Python 3 和 PyYAML，计算由同一个 C++ 程序完成。支持拖入整颗四腔心、单独心腔、瓣膜和血管，调整参数、导入导出 YAML、保存画布、查看波形和 P–V 环。

[界面使用与四腔心搭建示例](gui/README.md) · [仿真结果预览](gui/screenshots/simulation.png)

选择 **KS · 房室耦合** 可查看三类连线。蓝灰实线带箭头，指示血流正方向。洋红双向虚线表示房室膈膜的力学耦合。青绿点线连接共用心动周期的心腔，各腔的激活相位可不同。后两种连线可以分别显隐，隐藏不会改变方程。

![四腔心、血流、机械耦合及共同心动周期](gui/screenshots/coupling.png)

选择 **Mynard · 四腔耦合** 可查看一组连接 LA、LV、RA、RV 的力学端口。四腔共用心包，左右心房和左右心室分别通过间隔相互影响，同侧心室运动还会影响心房。点击中央模块可修改心包参数。运行后可选 `Ppc_Heart`、`Zeta_AV` 等通道。

[四腔闭环 YAML](examples/mynard.yaml) · [方程与独立核验](validation/mynard/README.md) · [通用床、双入口肝床与分层冠脉床](validation/mynard/beds.md)

## VAL-01～09 验收

反复超差的文献对照已[按指标归档](validation/replay/ARCHIVE.md)。日常检查运行 `python3 -B validation/replay/archive_check.py`，只读已有结果。新证据或实现修正需要复验时再运行完整计算。

[完整结果和逐项证据](validation/val/README.md) · [数值与文献指标](validation/val/evidence/acceptance.csv) · [YAML 验收阈值](validation/val/criteria.yaml)

YAML 是首选配置格式。可以直接编辑 [Sharma 健康模型](examples/sharma.yaml) 的心腔、瓣膜和血管模块。求解器依赖 yaml-cpp 和 JsonCpp。独立核验另需 Python 3、PyYAML、NumPy、SciPy，绘图可选 Matplotlib。

**数值一致性通过，论文定量复现仅部分通过。** KS 的压力与房室交界位移仍有明显偏差。Sharma 的病理情景为估计参数，固定初压与固定闭环储量两种约定会改变结果趋势。

## 文献复算与独立对照

| 研究 | 计算与证据 | 当前结论 |
|---|---|---|
| [Mynard 与 Smolich，2015，含勘误](validation/mynard/README.md) | [纯 0D 闭环](examples/mynard.yaml) 和[七组数值结果](validation/mynard/evidence.csv) | 四腔本构、瓣膜和守恒通过核验。用集总负载替代分布血管，表 6 仅作参照。 |
| [van Osta 等，2025](validation/van_osta/README.md) | [闭环](validation/van_osta/eon.csv)与[外置反馈](validation/van_osta/pfc.csv)，[Windows 核验](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49074112782) | mixed_r 在 1 ms 下分别从第 11 和 48 拍持续满足双目标。5 ms 下终拍容积误差超标。原文 CircAdapt 队列未重跑。 |
| [Lechuga 等，2026](validation/lechuga/README.md) | [四例图示对照](validation/lechuga/evidence/comparison.png)，[独立积分检查](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49074424356) | 四例共 40 条波形通过独立积分核对。与论文图示相比，每搏量偏差不超过 5.31%，收缩末容积偏差可达 50.74%。仅完成公开曲线的重新拟合。 |

- [Sharma 2026 和 Korakianitis 与 Shi 2006 的复算报告](validation/literature/README.md)包括参数、初值、逐项对比和误差。Sharma 健康例第 30 拍的主动脉瓣净流量积分为 74.86 mL。KS 算例的左室峰压和房室交界位移与论文仍有明显偏差。
- [原生 svZeroDSolver 对照](validation/svzero/README.md)包括四腔闭环、30 条波形和 Sharma 血管复算。共用线性单向瓣时，两个求解器的净搏出量为 71.3998 和 71.4064 mL。动态瓣膜另用独立压力方程核对。
- [算例汇总表](validation/literature/metrics.csv)记录固定拍、延长计算、步长减半和按图表估计的三种病理工况。

## 快速开始

在 Ubuntu 或 Debian 上使用 GNU Make 和 JsonCpp 1.9.x 构建。

```bash
sudo apt-get install build-essential pkg-config libjsoncpp-dev libyaml-cpp-dev python3-yaml
git clone https://github.com/saitoasukakawaii/EONCardio0D.git
cd EONCardio0D
make -j4
make test
./build/eon-cardio0d examples/mixed.yaml --out results
```

程序将末次心搏的波形写入 `results/mixed.csv`，将收敛状态、容积漂移、每搏输出量和平均压力写入 `results/mixed.json`。CSV 的第一列是周期内时间，后续 `P_`、`V_`、`Q_` 列分别给出压力、容积和流量。采样时刻从第一步末至周期末。不同模型应使用不同文件名或输出目录，同名输出会覆盖。

也可使用 CMake 3.16 及以上版本。使用独立目录可以避免与 Make 构建混用。

```bash
cmake -S . -B build-cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build-cmake --parallel 4
(cd build-cmake && ctest --output-on-failure)
```

命令行和 C++ 接口 `load_config` 按扩展名读取 `.yaml`、`.yml` 或 `.json`。内存输入使用 `parse_yaml` 或 `parse_config`（JSON）。yaml-cpp 读取单个文档，数值字段不加引号，重复键、未知字段及非有限值会报错。摘要仍输出 JSON。Make 支持 `JSON_CFLAGS`、`JSON_LIBS`、`YAML_CFLAGS` 和 `YAML_LIBS`。CMake 优先查找 JsonCpp 的配置包，其次查询 pkg-config。编译器需支持 C++17 的标准文件系统库。

## 手动完整验证

```bash
sudo apt-get install python3-yaml python3-numpy python3-scipy
python3 -B validation/val/run.py
```

严格模式会执行批量算例、独立方程、压力与容积平衡、刚性积分、瓣膜限位和文献曲线检查。当前版本因文献指标超差，完整报告生成后返回 2。只将数值检查作为自动测试门槛，可用 `make validate-numerical`，两种模式均保留全部文献差异。若仅复查仓库内的验收结果，见[快速核验](validation/val/README.md#快速核验)。

## 运行文献算例

```bash
./build/eon-cardio0d examples/sharma.yaml --out results/healthy
./build/eon-cardio0d examples/ks_simple.yaml --cycles 60 --out results/extended
./build/eon-cardio0d examples/ks_full.yaml --cycles 60 --out results/extended
python3 -B validation/literature/run.py --independent
```

前 3 条命令直接执行 C++。最后一条使用 Python 3 和 PyYAML 批量运行并独立核验，包括按 KS 论文固定在第 11 拍的两份未收敛快照。三个输入文件分别为 [sharma.yaml](examples/sharma.yaml)、[ks_simple.yaml](examples/ks_simple.yaml)、[ks_full.yaml](examples/ks_full.yaml)。

**主动脉窦压力波形**　[原始输入](examples/sharma.yaml)的关瓣振荡偏早。[校准对照](examples/sharma_sinus_fit.yaml)保留窦部 R、L、C，只改变初始静脉储量与主动脉瓣涡旋系数。用 GUI 运行这两例后点击“关瓣放大”。窦压 57 个读图点的 RMSE 从 2.56 降至 0.70 mmHg，但左室容积误差上升。详见[误差分解与适用范围](validation/replay/sharma-sinus/README.md)。

**联合拟合**　[新增的二尖瓣流量对照](validation/replay/sharma-joint/README.md)显示舒张晚期偏差集中在心房收缩时段。联合拟合的窦压 RMSE 为 0.49 mmHg，左室容积和压容轨迹误差分别为 3.48%、5.19%。图中仅拟合窦压的蓝线使用此前九组扰动中事后选出的输入，与 GUI 的“窦压校准对照”不同。

![Sharma 左室和两瓣流量联合核验](validation/replay/sharma-joint/comparison.svg)

[原始健康工况的左室压、主动脉窦压、容积和流量](validation/literature/sharma.svg)

## 后向欧拉基础算例

| 配置 | 结构 | 节点 / 支路 | 收敛心搏数 | 心输出量 (L/min) | 平均主动脉压 (mmHg) |
|---|---|---:|---:|---:|---:|
| [mixed](examples/mixed.yaml) | 四心腔、四瓣、混合血管床 | 10 / 10 | 26 | 5.349 | 89.49 |
| [mixed_r](examples/mixed_r.yaml) | 将外周 RCR 换成 R | 9 / 9 | 26 | 5.443 | 91.07 |
| [liang_biv](examples/liang_biv.yaml) | 双心室、上半身和下半身并联 | 16 / 17 | 32 | 5.456 | 81.18 |
| [liang_fontan](examples/liang_fontan.yaml) | 基线 Fontan、上下腔静脉接肺循环 | 15 / 16 | 20 | 3.437 | 56.20 |

四例默认心率均为 75 次/分，每搏 800 步，步长 1 ms。可用 `--steps N` 和 `--cycles N` 分别修改每搏步数和心搏上限。退出码 0 表示已达周期判据，1 表示配置、数值或文件错误，2 表示达到周期上限仍未收敛，保留最后一搏并在 JSON 中明确标记。

```bash
./build/eon-cardio0d examples/liang_biv.yaml
./build/eon-cardio0d examples/liang_fontan.yaml
./build/eon-cardio0d examples/mixed.yaml --replace-rcr bed SV --out results/swap
./build/compose_cardio
```

第三条命令把外周血管床 `bed` 的两个电阻合并，将被删除的储血节点的初始容积和零压容积转移到 `SV`。本例的直流阻力保持为 0.88 mmHg·s/mL，模型总容积保持为 1336 mL，局部顺应性随内部节点移除。最后一条命令直接在 C++ 中组装并核对两种模型，见 [examples/compose.cpp](examples/compose.cpp)。

## 组合自己的模型

先在 [mixed.yaml](examples/mixed.yaml) 中查看同名端口的连接关系。全网使用 mmHg、mL、s。箭头按 `from` 到 `to` 规定流量正方向，普通支路允许反向流动。

| 模块 | 主要参数 | 展开规则 |
|---|---|---|
| C | C, Vinit | 在 name 处储血，基础弹性为 1/C。可选指数衰减系数 beta，仅 RK4 |
| Chamber | Ep, Ea, activation, Vinit | 使用心房或心室时变弹性，可选 S、Slope |
| R | from, to, R | 代数支路，可选二次损失系数 K |
| RL | from, to, R, L | 惯性支路，保留前一步流量 |
| Valve | from, to, R | 单向支路，可选 L、K |
| Orifice | from, to, CQ | 单向平方根孔口流量，仅 RK4 |
| Leaflet | from, to, CQ, Kp, Kf, Kb, Kv, max_deg, ref_deg | 二阶瓣叶角动力学，可选最小开角 min_deg，允许反流，仅 RK4 |
| MynardHeart | la, lv, ra, rv, Kpc, Vpc0, Phi, Vextra | 四个不同的 `activation: mynard` 心腔，共用心包并联立求压，仅 RK4 |
| MynardValve | from, to, Amax, Amin, length, Kvo, Kvc, rho | 跨瓣压差驱动开度，按变化的惯性和伯努利阻力更新流量，仅 RK4 |
| Bed | from, to, R0, Ptm0, Pzf, Pext | 由上游跨壁压控制电导的微循环支路，仅 RK4 |
| CoronaryLayer | from, to, heart, wall, depth, alpha, C1, C2, V1, V2, R1, Rm, R2, Ptm1, Ptm2 | 每层含两个顺应腔与三条时变阻力支路，受心肌内压驱动，仅 RK4 |
| Diaphragm | atrium, ventricle, mass, area, Ke, Kf, Ksta, Kstv | 成对心腔的 KG 膈位移和等量反向容积变化，仅 RK4 |
| RC | from, to, C, Vinit, R | 在入口 from 创建储血节点，出口接 R |
| RCL / RLC | from, to, C, Vinit, R, L | 在入口 from 创建储血节点，出口接 RL |
| UniformVessel | from, to, length_m, radius_m, wall_m, young_pa, density_kg_m3, viscosity_pa_s, Pinit | 根据 SI 几何和材料参数展开为 RCL。可选 Pref、Pext、Qinit，见[单位约定](docs/periodic-boundaries.md) |
| RCR | from, to, Rp, C, Vinit, Rd | 两电阻之间的储血节点名为 name，支路名以 .in 和 .out 结尾 |
| FlowSource | from, to | 规定两节点间流量，必须配置同名 `transfer` 波形。可反向，独立于压差 |
| Pressure | P | 定压边界，单位 mmHg，无储血状态，可作开环入口或出口 |
| Junction | name, Qsource | 无储血节点，Qsource 默认为 0，正值注入、负值抽出。后向欧拉或 RK4，静态正阻力支路可含 K |

开环示例见 [Lechuga #4](validation/lechuga/cases/ph4.yaml)。定压边界可写为 `{type: Pressure, name: RA, P: 6}`。可在顶层 `boundaries` 添加周期压力、节点供流、支路输运、注入与附加外压，见[波形格式](docs/periodic-boundaries.md)。CSV 保留压力边界与分叉节点的零容积占位列，GUI 不给这些节点绘制 P–V 环。`boundary_net_ml` 表示从起始时刻累计至末拍的边界净流入量。`volume_max_drift_ml` 表示储血容积变化扣除边界交换后的最大绝对余差。RK4 用各子阶段加权流量。后向欧拉对规定输运及绝对时间注入逐段精确积分，其他流量采用子步右端值。一次性输入见[固定时长说明](docs/fixed-duration.md#一次性输入)。

各模块均需 `type`、`name`。储血节点可指定零压容积 `V0` 和恒定外压 `Pext`，默认均为零。Mynard 心腔的外压由心包方程给定，保持 `Pext` 为零。惯性支路可指定 `Qinit`。每份顺应性只登记一次。以主动脉分叉为例，先建一个 AO 的 C，再用两条 RL 分别连接上半身和下半身。若创建两个以 AO 为入口的 RCL，程序会报告重复储血节点。

Mynard 心腔采用双 Hill 激活，参数和单位见[四腔说明](validation/mynard/README.md)。独立双 Hill 心腔使用 `activation: two_hill` 并给定 `start, tau1, tau2, m1, m2`，无需心包模块。其他心腔激活函数可选 `liang_atrium`、`liang_ventricle` 或 `cosine`。最后一种用 `start`、`rise`、`fall` 指定周期内开始时刻、上升和回落时长，单位为秒，允许跨越周期末。Ep 是基础弹性，Ea 是主动幅值。CO 和每搏量摘要使用名为 AV 的主动脉瓣，肺动脉瓣使用 PValve。平均压摘要识别 AO、PA、LA、RA、SVC、IVC。自定义名称的其他节点和支路也完整输出到波形文件。

[Varanis 的 12 份输入](validation/replay/arteries/native)展示了指数顺应性和主动压力源。`C` 节点设置 `beta > 0` 后，顺应性为 $C_0\exp(-\beta P_{tm})$，`C` 字段给出 $C_0$，`beta` 单位为 1/mmHg。`cosine` 心腔设置正的 `Pactive` 时要求 `Ea > 0`，压力增加 `Pactive × 激活度`。这两个功能均使用 RK4。

`Leaflet` 的初始角度和闭合下限均为 `min_deg`，默认 0°。需满足 `0 ≤ min_deg < max_deg ≤ ref_deg ≤ 90`。设置 `leaflet_contact: bounded` 还会约束 RK4 中间阶段的几何。非零下限在逆压差时允许持续反流。

RK4 对导通的线性电阻支路检查局部稳定条件。若提示超过限制，请增加每拍步数，或在模块支持时使用后向欧拉。逐拍稳定仍须结合步长误差核对，详见[第 4 例的数值检验](validation/lechuga/README.md#数值核验)。

## C++ 接口

直接用 C++ 组网时，包含 [core.hpp](include/eoncardio0d/core.hpp) 并链接 `EON::Core`。只构建核心可运行 `make -j4 test-core` 或给 CMake 传入 `-DEON_CORE_ONLY=ON`。此模式无需 yaml-cpp、JsonCpp 和 Python。参见[组网示例](examples/compose.cpp)和[架构审查、迁移与验证记录](docs/architecture.md)。

读取 YAML 或 JSON 时，包含 [cardio.hpp](include/eoncardio0d/cardio.hpp) 并链接完整库 `EON::Cardio0D`。这个头文件也提供全部核心接口。

```cpp
#include <eoncardio0d/cardio.hpp>

int main() {
    using namespace eon::cardio;
    Config cfg = load_config("examples/mixed.yaml");
    const Result result = simulate(cfg);
    return result.converged ? 0 : 2;
}
```

要单独推进时间步，可构造 `Network net(cfg)`，用 `auto y = net.initial()` 初始化，再调用 `y = net.step(t_new, h, y)`。第一个参数是新时刻。求解失败时，原来的状态仍可用于诊断或缩小步长。

## 求解方法

- [config_document.cpp](src/config_document.cpp) 读取 YAML 和 JSON。[config.cpp](src/config.cpp) 按字段类型解析模块并展开网络。[model.cpp](src/model.cpp) 对文件输入和直接组网执行相同的网络检查，建立端口与状态索引。
- [network.cpp](src/network.cpp) 实现一致初始化、后向欧拉离散、局部消元、解析切线和压力 Newton 迭代。节点守恒采用容积增量，等容收缩时心室可在零流量下升压。
- [mynard.cpp](src/mynard.cpp) 在 RK4 每个子阶段求解四腔压力与瞬时流量的代数约束。[coronary.cpp](src/coronary.cpp) 用同一子阶段的心包压和心室压更新冠脉各层。
- [rk4.cpp](src/rk4.cpp) 在顶层设置 `"integrator":"rk4"` 时对容积、惯性流量与机械状态显式积分。普通心腔的黏性压力满足 P = P弹性 + (S + Slope × P) dV/dt。初始化、每个子阶段与步末用阻尼 Newton 同时求解黏性心腔压力和 Junction 流量平衡。负有效黏性、非物理解支或不收敛会报错。惯性单向 Valve 在零流量处施加单侧约束，开闭事件附近可能降阶。需要足够小的步长以解析瓣膜接触和刚性振动。
- [simulation.cpp](src/simulation.cpp) 比较相邻两搏同相位的压力、容积、流量和机械状态。`cycle_norm` 默认 `peak`，各通道最大绝对差除以当前拍绝对峰值与 1 中的较大者。选 `relative_l2` 时用通道差的 L² 范数除以当前通道 L² 范数，分母下限为 1e−12。从第 2 拍开始，所有通道的最大误差低于 `tol` 时累计一次，超差或等于容差则清零。达到 `min_cycles`（默认 2）且连续达标次数达到 `stable_cycles`（默认 1）时停止。要求 `1 <= stable_cycles < max_cycles`。例如 `min_cycles: 11`、`max_cycles: 30`、`stable_cycles: 3` 最早可在第 11 拍结束。输出 JSON 中的 `stable_cycles` 和 `required_stable_cycles` 分别为实际连续次数和要求次数。达到总拍数上限但未满足连续次数时保存最后一拍，命令行返回 2。
- [main.cpp](src/main.cpp) 处理命令行和退出码。[cli_output.cpp](src/cli_output.cpp) 写入波形和摘要。含指定压力或非零 `Qsource` 的周期模型会输出累计的 `boundary_net_ml`。

默认后向欧拉（`backward_euler`）对储血节点和输运支路分别使用以下方程，其中 B 的每一列在起点取 +1，在终点取 −1。

$$
\dot{V}+B Q=0,\qquad
P-P_{ext}=E(t)(V-V_0)+(S_0+sP)\dot V
$$

$$
B^T P=R Q+L\dot Q+K Q|Q|
$$

每个时间步先用新时刻压力消去容积增量和支路流量，再通过全局节点守恒求解压力。单向瓣使用含历史惯性项的驱动力 $z=\Delta P+LQ^n/h$，在 $z\leq 0$ 时关闭。无惯性瓣退化为按压差开启。压力系统使用带缩放选主元的稠密直接解法，适合小型闭环。

RK4 波形中 `Theta_rad_`、`Omega_rad_s_` 为瓣叶角度和角速度，`KG_m_`、`KG_m_s_` 为位移和速度。`Q_` 是步末值。RK4 和有周期波形的后向欧拉还提供 `Mean_Q_` 步内平均流量，求净输运量时优先用这一列。摘要中的正向量、反向量均为非负值，二者之差为净量。详见[动力学公式和单位](validation/literature/README.md)。

## 验证范围

[原生测试](tests/test_cardio.cpp) 覆盖双储血节点衰减、RC/RCL/RCR、惯性瓣关断、等容收缩、黏弹性、非线性损失、汇合点、错误输入、瓣叶限位及反流、KG 膈运动、两种周期误差、Mynard 变面积瓣和原有七套闭环配置。Mynard 四腔闭环另用[独立脚本](validation/mynard/compare.py)核验。回归测试核对主动脉压、心输出量、周期数、各节点容积平衡和瓣膜流向。四例的 Python 原型与 C++ 输出对照见 [验证记录](docs/validation.md)。

Liang 两例参考论文的拓扑与参数。两例的初始分配由示例指定，模型跟踪的总容积为 1650 mL，不能直接解读为人体全血量。双心室例平均主动脉压为 81.18 mmHg，论文表 2 的平均体动脉压为 93.9 mmHg。该差异仍需标定研究。标准 CLI 采用固定拓扑和固定心率，支持纯 0D 闭环与定压、恒流开环。[房颤研究](validation/replay/af/README.md)以专用驱动按拍改变节律。普通节点外压恒定，Mynard 心包压及冠脉心肌内压随状态更新。肺循环重拟合为独立验证脚本，未实现 1D 耦合。

## 参考文献

- [Mynard 与 Smolich，2015](https://doi.org/10.1007/s10439-015-1313-8) · 图 1–2、表 1 中 T5–T19、表 3–6。房室平面系数采用 [2016 年勘误](https://doi.org/10.1007/s10439-016-1564-z)。

- [Korakianitis & Shi, 2006](https://doi.org/10.1016/j.medengphy.2005.10.004) · 动态瓣膜、房室交界运动和体肺闭环。
- [Sharma et al., 2026](https://doi.org/10.3389/fbioe.2026.1841734) · [补充方程和初值](https://doi.org/10.3389/fbioe.2026.1841734.s001)、健康和狭窄工况。

- [Liang et al., 2009](https://doi.org/10.1016/j.jbiomech.2009.01.010) · 图 1b 和式 (4)–(9)，多级外周分室与时变弹性。
- [Liang et al., 2014](https://doi.org/10.1152/ajpheart.00245.2014) · 图 1–2、式 (1)–(10)、表 1–2、附录 A1–A42，双心室与 Fontan 网络。
- [Rabineau et al., 2021](https://doi.org/10.3389/fphys.2021.734311) · 图 3 和式 (20)–(21)，外周血管的集总拓扑。RCR 按图 3A 保留内部储血节点。
