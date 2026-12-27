# 从 CSV 核对时间均值、输运与压容功

`eon-trace` 从 CSV 的两列或三列逐行计算，不要求等间隔采样，无需构造网络或保存整段时序。适用于外部参考数据、图形顶点和数值求解器的采样输出。库和工具均可只用 C++17 核心构建。只有涉及时间积分时才需要时钟。

## 三条命令

从仓库根目录执行。命令使用标准输入，首行是列名。结果为单个 JSON 对象，异常以退出码 2 返回，错误说明在标准错误流。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-trace eon-cardio0d
build/eon-cardio0d examples/liang_biv.yaml --out build/trace-example --pv-work
build/eon-trace signal phase_s P_LV < build/trace-example/liang_biv.csv
build/eon-trace pv P_LV V_LV < build/trace-example/liang_biv.csv
printf 't,p,q\n0,80,-1\n0.5,120,3\n1,80,1\n' | build/eon-trace phases t p q --split 0.375
```

- `signal` 后依次给时间列和数值列。单位为 s 和自行指定的数值单位。`sample_mean` 对各点等权。`time_mean` 对相邻点的线性插值按时长积分，再除以从首点到末点的时长。
- `integral` 为有符号积分。`positive_integral` 和 `negative_integral` 分别为正负部分的非负量，遇到异号相邻值，在插值的零点处分段。以 mL/s 为输入时，积分单位为 mL。以 L/min 为输入时，积分值还需除以 0.06 才得到 mL。
- `pv` 后依次给压力列和容积列，单位为 mmHg 和 mL。保持原始顺序，不能按容积排序。`path_work_j` 为沿实际路径的 $-\int P\,dV$，首末相对变化按末点减起点。`volume_min_index` 和 `volume_max_index` 从零计数，取首次达到极值的位置。
- `pv` 默认只提供开放路径。显式传 `--chord` 才补连接终点与起点的直线，返回 `closure_correction_j` 与 `loop_work_j`。该选项不判断轨迹是否真的周期收敛。闭合依据需独立给出。反转描迹次序将反转有向功的符号。

**可观测时长由文件的首末时刻决定。** 上述双心室算例的 CSV 以第一步末点开始。800 个样本实际覆盖 0.799 s。直接积分缺少开始的 0.001 s，时间均压约 32.5286 mmHg，点平均约 32.4951 mmHg。需要包含真实拍初的全拍压容功时，读取原求解器 `--pv-work` 生成的 [JSON 结果](../validation/literature-refresh/pressure-volume/)。同理，求解器的 `Mean_Q_` 列是各个时间段的平均流量，应乘相应段长后求和。把它当作瞬时值再线性插值会改变积分。

## 收缩期与舒张期

`phases` 依次读取时间（s）、中心压力（mmHg）、瞬时流量（mL/s）。使用者提供从收缩期起点开始的单拍区间，`--split` 指定收缩结束时刻，须严格位于首末时刻之间。跨过分界的线段先线性插值切开，跨过零流量时正反向量分开积分。工具不检测瓣膜事件，不自动补全周期。可追加 `--allow-repeated`。重复时刻可用来表示一次跃变。

按 [Drost 与 Drost，式 (1)–(2)](https://doi.org/10.1007/s13239-024-00765-8) 记两期时长为 $T_s,T_d$，时间平均压力为 $P_s,P_d$，$V_s,V_d$ 为分别对 $|Q|$ 积分得到的绝对输运量。设 $\bar Q$ 为整个窗口的有符号均流。`systole` 和 `diastole` 各给出净量、正反向量、绝对量、平均压力和时长。

| 字段 | 定义 | 上述三点示例 |
|---|---|---:|
| `mean_ml_s` | $\int Q\,dt/(T_s+T_d)$ | 1.5 |
| `pulsatility_index` | $(Q_{\max}-Q_{\min})/\bar Q$ | 2.66667 |
| `diastolic_systolic_ratio` | $V_d/V_s$ | 4.2 |
| `diastolic_filling_pct` | $100V_d/(V_s+V_d)$ | 80.7692 |
| `diastolic_resistance_index` | $(P_d T_d/V_d)/(P_s T_s/V_s)$ | 0.430242 |

示例中最初 0.125 s 有反流。收缩期净量为 0.1875 mL，绝对量为 0.3125 mL。平均流量为负时保留脉动指数的负号，遇零分母，相应指标输出 `null`。C++ 接口 [FlowPhases](../include/eoncardio0d/flow_phases.hpp) 对未定义的比值返回空 `std::optional`。

```sh
D=validation/literature-refresh/cabg2025
build/eon-trace phases phase_s P_AO Q_Zpa --split 0.3505 < "$D/loop/wave/primary_75.csv"
```

这份[条件重建的波形](../validation/literature-refresh/cabg2025/)以收敛周期末点作为相位零的近似，含首末两个端点。分界取 0.3505 s，接近图 13 的颜色交界，得到 D/S 约 2.556。改变分界会改变该比值。逐段线性曲线均值也可能与 RK4 内部阶段累计的均值不同。

## 重复时刻和阶跃

```sh
printf 't,q\n0,2\n1,4\n1,-6\n3,2\n' | build/eon-trace signal t q --allow-repeated
```

默认拒绝非递增时刻。`--allow-repeated` 接受相邻的相同时刻以表示阶跃或图面精度造成的时间重合，仍拒绝时钟倒退和全程零时长。上例的时间跨度为 3 s，等权点均值为 0.5，时间均值为 −1/3。正负部分分别积分为 3.5 和 4.5。两条 `t=1` 记录之间没有时长，不能合并成一个平均点。程序不会自动识别单位、重采样或将端点接回起点。

CSV 使用逗号分隔，支持 UTF-8 BOM、双引号和字段内双引号转义。所选列名各需唯一，数据行须与表头等宽。空值、非数值、溢出和不完整行都会报错。名为 `eon-trace` 的独立工具不改变 `eon-cardio0d` 的输入格式或历史结果。

## C++ 接口

[SampledSignal](../include/eoncardio0d/sampled_signal.hpp) 和 [PressureVolumePath](../include/eoncardio0d/pressure_volume.hpp) 都可增量调用。`summary()` 不改变状态，可以继续追加。记录两个点后可计算路径功。时间统计额外要求正时长。下例展示输入顺序。

```cpp
#include <eoncardio0d/sampled_signal.hpp>
#include <eoncardio0d/pressure_volume.hpp>

namespace d = eon::cardio::diagnostic;
d::SampledSignal flow(d::TimeOrder::allow_repeated);
flow.append(0., 2.);
flow.append(1., 4.);
flow.append(1., -6.);
flow.append(3., 2.);
auto totals = flow.summary();

d::PressureVolumePath pv;
pv.append(10., 20.);
pv.append(10., 60.);
pv.append(100., 60.);
pv.append(100., 30.);
auto observed = pv.summary();
auto with_chord = pv.summary(d::PathClosure::straight_chord);
```

[Ozturk 2022 图表核对](../validation/literature-refresh/ozturk2022/)使用相同接口处理非等间隔的时间点与没有时间轴的压容曲线。均值加权和路径闭合需要分别判断。
