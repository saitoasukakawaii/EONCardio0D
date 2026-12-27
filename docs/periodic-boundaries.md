# 周期边界、Windkessel 初值与等径血管

**先看入口末压，再判断要加拍数还是减步长。** 相邻两拍相近时，慢负载仍可能保留明显的初值影响。下面的 RCR 算例可以直接区分这两种误差。基础示例采用合成数据，另有一组公开文献的流量曲线回放。它们用于方程与软件验证，不能证明个体预测准确性。

## 运行同一算例两次

在仓库根目录按 [构建说明](../README.md) 编译。下列命令假定可执行文件在 `build/`。两次输出分开保存。

```sh
D=validation/literature-refresh/periodic-boundaries
build/eon-cardio0d "$D/rcr.yaml" --out results/cold --diagnostics
build/eon-cardio0d "$D/rcr.yaml" --out results/periodic --diagnostics --rcr-periodic-init
build/eon-cardio0d "$D/vessel.yaml" --out results/tube
```

[RCR 算例](../validation/literature-refresh/periodic-boundaries/rcr.yaml) 的心率为 60 次/分，使用 RK4，每拍 256 步。首次运行保留文件中的 `Vinit`。第二次只改本次运行的初始容积。两个 CSV 都保留最后一拍，从第一步末开始记录。

| 起点 | 初始容积 mL | 达标拍数 | 入口末压与连续周期解的绝对差 mmHg |
|---|---:|---:|---:|
| 文件给定 | 14 | 60 | 5.1585 × 10⁻⁴ |
| 解析周期初值 | 48.08694 | 2 | 2.31 × 10⁻¹⁴ |

退出码 0 表示满足原周期判据或已完成袖带时程。退出码 2 表示达到拍数上限，保留末拍数据。退出码 1 表示配置、计算或文件错误。`--diagnostics` 只增加周期结果的诊断信息，`--rcr-periodic-init` 才会设置初值。该开关拒绝不支持的网络或负的周期初始血量。

### 在画布上操作

执行 `python3 -B gui/server.py --workbench 0d --eon build/eon-cardio0d`。选择「脉动边界 · 三元 Windkessel」，运行后将鼠标移到「入口末压绝对误差」上查看初值残留和数值偏差。点击「采用周期初值并重算」会更新模型的 `Vinit`，这一步可以撤销。另一个示例是「几何参数 · 等径血管」。

选择可接受波形的模块，打开「周期边界」。将两列无表头数据粘贴到编辑框，每行一对时间和值，列间用逗号或空白分隔。改心率后若要保留相位，请明确点击「按当前周期缩放时间」。这会改时间坐标，数值不变。请逐条确认。

画布按模块标识绑定波形，导出 YAML 时按类型使用求解节点名或支路名。含波形的工程保存为 `.eon` 第 2 版，无波形仍写第 1 版。请使用支持第 2 版的编辑器打开含波形的工程。波形编辑和运行当前限定在 0D 工作台。实验 DAE、实验瞬态会话以及混合工作台的导入边界另有限制。袖带时程请用 CLI 或原生 C++。

## 输入的一拍如何驱动网络

可以在 YAML 或 JSON 顶层列出 `boundaries`，也可把列表单独保存为文件，用 `--boundaries waves.yaml` 或 `--boundaries waves.json` 读入。保留 `--studio-boundaries` 作为同义选项。每次只选一种输入来源。C++ 可使用 `Config::boundaries`、`PeriodicBoundary` 和 `load_boundaries`。

```yaml
# hr = 60。独立文件省去 boundaries 这一行，根元素为数组。
boundaries:
  - name: inlet
    kind: flow
    samples: [[0, 1], [0.125, 10], [0.375, 14], [0.625, -2], [0.875, 1], [1, 1]]
  - name: outlet
    kind: pressure
    samples: [[0, 5], [0.25, 7], [0.75, 4], [1, 5]]
```

| `kind` | 作用对象 | 数值及方向 |
|---|---|---|
| `pressure` | `Pressure` | 规定管内压，覆盖 `P`，mmHg |
| `flow` | `Junction` | 覆盖 `Qsource`，mL/s，正值注入 |
| `transfer` | `FlowSource` | 规定同名支路流量，mL/s，正向从 `from` 至 `to` |
| `injection` | 普通被动储血节点 | 加到血量变化率，mL/s，正值注入 |
| `reference` | 普通被动储血节点 | 加到 `Pext`，mmHg，改变压力参考值 |

对 `C` 和 `RCR` 用 `name`，对 `RC`、`RCL`、`RLC`、`UniformVessel` 用 `from` 指向储血节点。相同位置可同时有一条外压和一条注入波形。心腔、袖带受压段和冠脉层内部节点不接受这两类波形。

以下为默认周期规则。一次性事件使用[绝对时间波形](fixed-duration.md#一次性输入)。

每条周期波形含 2 到 20001 个有限数对 `[秒, 数值]`。时间严格递增，首时刻为 0，末时刻为一个周期 $T=60/\mathrm{hr}$，首尾值相等。容许的末时刻舍入差为 $10^{-8}T$，末值舍入差为 $10^{-8}\max(1,|x_0|)$。验收后将末点归到准确的周期端点和首值。两个点只表达常量。各通道可用不同的采样时刻。

求解器在各通道的折点并集上拆分积分步，外部输出时间网格保持不变。RK4 在各子阶段取线性插值，后向欧拉在各子步右端取值，规定输运另按下节积分。袖带指令只在绝对时间轴运行一次，充气、保压、放气的转折也会切步。短脉冲可能完全落在两个 CSV 采样时刻之间。

有规定波形的折点或 `rk4_substeps` 时，积分器在当前外步的 `[0,h]` 内合并切点，按相对时间计算持续时间和权重。先将给定终点归到一个心动周期，再从终点减去剩余时长，取出各周期驱动的相位。这样可避免绝对时间很大时两次相减改变总时长。袖带协议和用户的 `pressure_law` 回调仍在绝对时间上取值，传给 `Network::step` 之前因浮点舍入丢失的绝对时间精度不能恢复。见 [shifted_clock 与 offset_sweep](../tests/test_boundaries.cpp) 的正反向输运检查。

- `Q_` 是步末瞬时流量。RK4 和含周期波形的后向欧拉额外输出 `Mean_Q_`，乘以**外部步长**再求和得到该段有符号输运量。普通后向欧拉继续使用 `Q_`。
- 正向量与反向量分别按离散求积点的符号统计。跨零点时，步平均值本身不能恢复双向量。事件检测仍受步末采样分辨率限制。
- `boundary_net_ml` 计入规定流量、储血节点注入和规定压力端的实际交换。`volume_max_drift_ml` 检验相同积分规则下的守恒。更细时间步与独立参考解用于判断时间离散误差。

## 在两节点之间规定流量

[双储腔示例](../validation/literature-refresh/ozturk2022/transfer/loop.yaml)使用储腔 `one`、`two` 及一条单独的回流阻力。下面摘出流量源和它的波形。

```yaml
# 同一模型还需要声明两个端点。此例的 hr 为 60。
modules:
  - {type: FlowSource, name: drive, from: one, to: two}
boundaries:
  - {name: drive, kind: transfer, samples: [[0, -2], [0.25, 6], [1, -2]]}
```

`FlowSource` 不含 R、L、K 或 `Qinit`，必须配一条按支路全名匹配的 `transfer`。例如支路名为 `drive`，绑定时使用 `drive`，输出列名为 `Q_drive`。C++ 构造时将 `Branch::prescribed_flow` 置为 `true`，使用 `BoundaryKind::transfer`。端点可为储腔、心腔或 `Pressure`，不能直接连接 `Junction` 或冠脉层内部节点。连接到定压端时，按方向计入外部交换；两个储腔之间的流量只改变分配。

设 $q$ 为沿支路方向的规定流量，则两端分别贡献 $-q$ 和 $+q$。同一子步内既没有折点，也没有该波形的严格过零点，故平均值为两端流量的均值。RK4 在各阶段读取流量，后向欧拉先修正这部分已知输运，再用步末流量解压力和黏性项。回流阻力等未知流量仍服从各自的离散方程。`--diagnostics` 的 `branch_transport` 列表同时报告实际输运、原波形积分 `prescribed` 与两者的有符号差 `net_error_ml`。即使流量源被命名为 `AV` 或 `PValve`，也不会把它的流量当作瓣口输出。

在 0D 画布的「连接」中添加「规定流量源」，设置支路波形，或打开「流量源 · 双储腔回路」。运行后选择 `Q_drive` 或 `Mean_Q_drive` 核对输运。示例每拍正向 2.25、反向 0.25、净量 2 mL。另见 [Ozturk 等补图的 96 组回放](../validation/literature-refresh/ozturk2022/transfer/)。

## 区分慢负载与离散误差

[Pfaller 等，2021，式 13–15](https://pmc.ncbi.nlm.nih.gov/articles/PMC9831274/) 给出流量驱动三元 Windkessel 的指数记忆关系。这里将出口压 $P_d(t)$、储腔的总外压 $P_e(t)$ 和直接注入流量 $S(t)$ 一并纳入。定义储腔管内压 $P_c$、入口压 $P_i$、跨壁压 $x=P_c-P_e$ 和时间常数 $\tau=R_d C$。

$$
\tau \dot{x} + x = P_d-P_e + R_d (Q+S),\qquad
P_i = x+P_e + R_p Q,\qquad V=V_0+Cx.
$$

[解析模块](../src/rcr.cpp) 分别对两个输入逐段积分。长度为 $h$ 的线性输入段从 $u_a$ 变到 $u_b$。记 $z=h/\tau$，$b=e^{-z}$，$a=(1-b)/z$，则

$$x_{\mathrm{end}}=b\,x_{\mathrm{start}}+(a-b)u_a+(1-a)u_b.$$

从零推进一圈后的值除以 $1-\exp(-T/\tau)$，得到该输入的周期初值贡献。小 $z$ 使用级数和 `expm1`。四路输入各自按折点积分再叠加。直接注入不流过近端阻力，极限周期均压为 $\overline{P_i}=\overline{P_d}+(R_p+R_d)\overline Q+R_d\overline S$。C++ 的 [periodic_rcr](../include/eoncardio0d/rcr.hpp) 返回可选的连续解参考，`initialize_periodic_rcr` 才修改配置。

诊断适用于单个流量入口、两条线性正阻力、一处无黏性线性顺应腔和一个压力出口，支路方向可反转。储腔可带 `reference` 和 `injection`。其他支路、特殊心壁或附加耦合会使这个解析判据失效。求解器遇到不匹配的拓扑时省略 `diagnostics.rcr_periodicity`。参见[随呼吸变化的肺循环回放](../validation/literature-refresh/kung2014/)。

令 $\delta_0=P_c(0)-P_c^*(0)$ 为初始偏差，$\delta_n=\delta_0 e^{-nT/\tau}$。星号代表连续极限周期，$n$ 从第 1 拍计。以下有符号量均用 mmHg。

| JSON 字段 | 定义 |
|---|---|
| `endpoint_transient_mmhg` | 同一初值下，连续解在第 $n$ 拍末相对极限周期的偏差 $\delta_n$ |
| `endpoint_numerical_error_mmhg` | 数值入口末压减去该初值对应的连续入口末压 |
| `inlet_endpoint_abs_error_mmhg` | 上述两项之和的绝对值 |
| `continuous_mean_gap_mmhg` | 极限入口均压减第 $n$ 拍连续入口均压 |
| `continuous_mean_change_mmhg` | 第 $n$ 拍减第 $n-1$ 拍的连续入口均压 |

当均压差非零时，两种连续均压差的比值为 $1/(\exp(T/\tau)-1)$，见 [Pfaller 等，式 19、22、23](https://arxiv.org/pdf/2102.00107#page=6)。`asymptotic_to_cyclic_mean_ratio` 报告这个理论系数。它只对应共用分母的均压差。**请勿把它乘到 `beat_error` 上**，后者的峰值或相对 L² 判据会比较不同通道整拍的状态。

例如，取 $\tau/T=20$、`tol=0.01` 的[慢负载](../validation/literature-refresh/periodic-boundaries/verify_rcr.py)。第 41 拍 `beat_error` 已降至 0.00956，末压仍低 1.7681 mmHg，数值偏差只有约 −5.1 × 10⁻¹⁵ mmHg。此时增加步数对初值残留帮助有限。若初值具有物理意义，应保留它并计算足够长的过程。若目标是周期稳态，可选周期初值。采用连续解初值后仍需检查步长，尤其在后向欧拉下，离散周期解与连续解存在偏差。

## 用参考几何建立一个等径管段

[示例](../validation/literature-refresh/periodic-boundaries/vessel.yaml) 给出 `UniformVessel` 的 SI 参数。按 [Drost 与 Drost，2025，附录 C](https://pmc.ncbi.nlm.nih.gov/articles/PMC11933184/) 的等径、抛物线速度分布和小扰动假设，长度 $\ell$、半径 $r$、壁厚 $h$、杨氏模量 $E$、密度 $\rho$、动力黏度 $\mu$ 产生

$$
R=\frac{8\mu\ell}{\pi r^4},\quad L=\frac{\rho\ell}{\pi r^2},\quad
C=\frac{3\pi r^3\ell}{2Eh},\quad V_{\mathrm{ref}}=\pi r^2\ell .
$$

对应字段依次为 `length_m`、`radius_m`、`wall_m`、`young_pa`、`density_kg_m3`、`viscosity_pa_s`。必须为正且有限。输入半径而非直径。转换到 mmHg、mL、s 时，$R,L$ 除以 $133.322\times10^6$，$C$ 乘同一因子，体积乘 $10^6$。参见 [vessel_parameters](../include/eoncardio0d/vessel.hpp)。

入口 `from` 放置顺应腔，串联 RL 通向 `to`。`Pref` 指测量半径所对应的**跨壁压**，`Pinit` 是初始**管内压**，均为 mmHg。`Pref`、`Pext`、`Qinit` 默认零。求解时使用 $V_0=V_{\mathrm{ref}}-C P_{\mathrm{ref}}\ge0$ 和 $V_{\mathrm{init}}=V_0+C(P_{\mathrm{init}}-P_{\mathrm{ext}})>0$。带额外 `reference` 时，零相位的附加外压也会作用于血管内压。请按目标体积设定静态初值。此处只验证 0D 参数缩减及动力学，不推断空间传播或狭窄程度。

## 大型树形网络与长瞬态

**压力方程。** 当后向欧拉网络至少有 64 个节点、无黏性压力行且去掉规定流量源后各连通分量均为树时，自动采用树形消元，`Network::uses_tree_solver()` 可查询。借鉴 [Hines，1984](https://pubmed.ncbi.nlm.nih.gov/6698635/) 的消元次序。每个子节点的等效对地电导 $d$ 经父边电导 $g$ 向上贡献 $gd/(g+d)$，无须相减两个接近的对角量。预先记录迭代遍历顺序，每次线性求解用线性存储和工作量。环、平行边、黏性及小规模网络保留原有通用求解路径。RK4 不经过此消元。

**瞬态观察。** [stream_transient](../include/eoncardio0d/transient.hpp) 在每个接受步核算容积后同步回调。下列片段适用于已构造的普通 `Config cfg`，时间以秒计。

```cpp
#include <eoncardio0d/transient.hpp>
#include <iostream>

void record(eon::cardio::Config cfg) {
    using namespace eon::cardio;
    const auto report = stream_transient(cfg, {{1.0, 4096, {}}},
        [](const TransientSample& sample) {
            std::cout << sample.time_s << ',' << sample.volume_residual_ml << '\n';
        });
    std::cerr << report.sample_count << " samples, max residual (mL) "
              << report.volume_max_residual_ml << '\n';
}
```

回调只能在调用期间借用样本，需要保留时请复制。异常立即向外传播，观察者可能已看到部分有效数据。分段常量干预不能覆盖同一位置的周期波形。需要所有时刻时可继续调用 `simulate_transient`。返回的流式摘要保留初态、最后样本、样本数和容积核算。

**文件与恢复。** [袖带 CLI](cuff.md) 和[固定时长模拟](fixed-duration.md)使用流式路径。周期和瞬态结果先写同一输出目录下的 `<算例>.csv.writing/`，关闭成功后再替换 CSV 和 JSON。普通写入或重命名错误会尝试保留或恢复旧结果。两个文件不能作为整体原子提交。若进程中断，请先检查该目录中的 `previous.csv`、`previous.json` 与正式输出，保留可用副本，确认没有并行写入再处理残留目录。

## 证据范围和升级注意事项

[独立核验、测量记录与复跑命令](../validation/literature-refresh/periodic-boundaries/README.md) 包含 RCR 的 50 位算术对照、[Babbs，2012](https://link.springer.com/article/10.1186/1475-925X-11-56) 袖带壁律的独立压力积分和等径管的 SI 矩阵指数。树形消元另有稠密求解对照和独立解析分叉测试。历史[研究登记](../validation/next/registry.json)及原有验收条件保持不变。

本轮以 `fe97d8bea9857b1b222fe0b861efb96c65e772b5` 为基线。38 个既有输入的输出与退出状态一致，含 4 个按原计划到拍数上限的工况。VAL 数值检查 68/68，论文指标 8/28，探索项 10/15，严格验收仍返回 2。KS 共轭力复核的两例仍未达周期稳态。Liang 的一次试配在常规模型中符合 7/8 项，固定参数转到 Fontan 后为 0/8。未据此提升历史证据等级。

跨仓核对覆盖独立编译的 EONStudio 旧适配器和当前 CLI，四类网格对齐的波形、两种积分器共 8 例，共有列逐点一致。当前后向欧拉对有波形的输入多出步均流量列，折点不对齐时会主动切步。下游升级须改用原生入口，避免在新源码上重复套用旧的文本替换脚本。此次没有修改下游版本锁，也没有把跨仓编译通过解读为其他工作台已支持波形。
