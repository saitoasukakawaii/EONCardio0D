# 四心腔闭环与 svZeroDSolver 对照

两套原生 C++ 程序独立积分同一套纯 0D 方程。固定的 [svZeroDSolver 版本](https://github.com/SimVascular/svZeroDSolver/tree/36a4a6aae0cadaba7d51b5a486c57d7191aeaa58) 为 `36a4a6aae0cadaba7d51b5a486c57d7191aeaa58`，上游源文件未经修改。Python 仅生成输入和比较结果。

## 模型与假设

参数取自 [Korakianitis 与 Shi 2006](https://doi.org/10.1016/j.medengphy.2005.10.004) 表 1、2、5 和式 (18)–(23)。单位为 s、mL、mmHg。左室经主动脉瓣流入主动脉窦 AO、体动脉 SA、体静脉 SV，再经右房、三尖瓣、右室、肺动脉瓣、肺动脉窦 PA、肺动脉 PAT、肺静脉 PV、左房和二尖瓣回到左室。

- 两套模型都采用入口顺应性和出口串联阻力、惯性。sv 的 `BloodVesselCRL` 对应 EON 的 `RCL`，静脉取 L = 0 对应 `RC`。SA 的总阻力是 0.05 + 0.50 + 0.52，PAT 为 0.01 + 0.05 + 0.25。对原文式 (21) 采用局部动脉压力减静脉压力的压差，与式 (19) 及血管拓扑一致。
- 时间周期 1 s。心室收缩 0.30 s，舒张 0.15 s。心房在 0.92 s 开始激活，持续 0.09 s，按周期延拓至次搏 0.01 s。sv 的 `wrapping_cosine` 参数为 `Tsa=0.09`、`tpwave=100`。sv 的 `Emax` 表示主动增量，对应 EON 的 `Ea`。两者都采用 P = (Ep + Ea × 激活度) × (V − V0)，将全回路的压力零点平移至表 1 所列 1 mmHg 参考压力。
- 为使两套原生元件的方程一致，四瓣都使用 Q = max(ΔP, 0) / R，R = 0.005 mmHg·s/mL。此值及初始状态是本对照的设定。初始四腔容积依次为 LA 70、LV 125、RA 65、RV 125 mL。AO 和 SA 初始压为 80，PA 和 PAT 为 20，两条静脉为 12 mmHg。有惯性的支路初始流量均为 0。四腔容积与六段血管 C × P 之和为 1091 mL，这是模型中计入的容积。
- 本对照用于检验求解器的一致性。原论文的非线性孔口、动态瓣叶和房室交界运动均未纳入本对照。原文展示第 11 搏，此处按 EON 周期误差阈值 1e−8 取收敛搏，细网格为第 37 搏。

## 复算

从本目录执行。设置 `EON` 指向已编译的 EON 命令行程序，`SV` 指向上游可执行文件。预先生成的两个 JSON 可直接用于求解。运行 Python 脚本只需 Python 3 标准库。

```sh
"$EON" eon_closed_loop.json --out results
"$SV" sv_closed_loop.json results/sv.csv
python3 compare_sv.py results/eon_closed_loop.csv results/sv.csv \
  --trace results/trace.csv > results/comparison.json
python3 refine.py "$EON" "$SV" --out results/grids > results/refinement.csv
```

`make_pair.py` 从同一组参数生成两份输入，在当前目录运行会重新写入这两份 JSON。`refine.py` 自动运行三套步长，每次将 sv 的搏数设置为 EON 实际达到周期判据时的搏数。原生 sv 在每搏输出 N+1 个点，比较程序核对时间并舍弃 t=0，逐点对齐 EON 的 N 个步末值。血管流量取模块出口，血管压力取入口，对 sv 血管容积按 C × P 重建。

### 构建参考程序

本次使用 GCC 14.2.0、Eigen 3.4.0、nlohmann/json 3.11.2。下述做法在独立目录中直接构建上游命令行目标所用的 model、solve、algebra 源码及应用入口。已安装 Eigen 3.4.0 时，按以下命令构建，非标准路径可给 make 增加 `EIGEN=/path/to/eigen3`。

```sh
mkdir -p results/svbuild
cp sv.mk results/svbuild/
(
  cd results/svbuild
  git clone https://github.com/SimVascular/svZeroDSolver.git sv
  git -C sv checkout --detach 36a4a6aae0cadaba7d51b5a486c57d7191aeaa58
  git clone --depth 1 --branch v3.11.2 https://github.com/nlohmann/json.git json
  make -f sv.mk -j4
)
SV="$PWD/results/svbuild/svzerodsolver"
```

## 实测结果

![两套求解器的主动脉窦压力、主动脉瓣流量和压力差](matched.svg)

| 第 37 搏，Δt = 0.1 ms | EONCardio0D | svZeroDSolver |
|---|---:|---:|
| 主动脉瓣每搏流量积分 (mL) | 71.399789 | 71.406387 |
| 心输出量 (L/min) | 4.283987 | 4.284383 |
| 平均主动脉窦压 (mmHg) | 90.809366 | 90.816019 |
| 平均肺动脉窦压 (mmHg) | 32.882011 | 32.883867 |
| 左室射血分数 (%) | 60.080098 | 60.080984 |

EON 使用后向欧拉，sv 使用广义 α 法，ρ∞ = 0 对应 αm = 1.5、αf = 1、γ = 1。两者时间离散不同。由 [三档步长实测值](refinement.csv) 可见，步长从 0.4 ms 依次减半至 0.1 ms，主动脉窦压力均方根差从 0.03765 降至 0.02042 和 0.01101 mmHg。三十条波形中最大的归一化均方根差相应为 0.44484%、0.21706%、0.10896%。每一列的归一化分母为对应 sv 波形的峰谷差。

[详细比较](comparison.json) 使用细网格末搏全部 10,000 个时刻。[对照曲线样本](trace.csv) 每 5 ms 取一点，仅用于绘图。原始 CSV 可由上面的两条原生命令重新生成。

## Sharma 动态瓣膜工况的血管复算

针对[健康闭环](../../examples/sharma.json)，从 EON 第 30 搏读取主动脉瓣流量和右房压作为体循环两端边界，肺动脉瓣流量和左房压作为肺循环两端边界。两个计算各含三段原生 `BloodVesselCRL`。以周期末状态近似该拍初值，在 sv 中按 0.05 ms 步长各积分一拍。对比量为每段入口压力和出口流量，排除输入的两端边界。

在 20,000 个相同时刻，体循环六条波形最大 NRMSE 为 0.03097%，肺循环为 0.00471%。主动脉窦压 RMSE 为 0.01153 mmHg。[逐通道误差](replay.json)包括最大绝对差。此检验依赖 EON 提供的初值和边界，可核查包含反流时的血管响应，不能独立检验心肌和瓣叶模型。

在本目录运行，输出目录包含生成的全部 sv 输入和求解结果。

```sh
"$EON" ../../examples/sharma.json --out results
python3 replay.py "$SV" results/sharma.csv --out results/replay > results/replay.json
```
