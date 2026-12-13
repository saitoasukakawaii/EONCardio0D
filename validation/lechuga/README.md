# Lechuga 等（2026）右心与肺循环复算

[论文](https://doi.org/10.1002/cph4.70102) · [开放全文及补充材料](https://pmc.ncbi.nlm.nih.gov/articles/PMC12835583/) · [图件读数和授权](DIGITIZATION.md) · [逐例结果](evidence/metrics.csv) · [独立积分核验](evidence/independent.csv) · [自动验证记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49074424356)

**四个代表病例的方程核验通过，公开图示结果部分吻合。** 作者未公开逐例原始测量数据，须向通讯作者申请。这里用主文图 4 的实线重新拟合四例，保留该图虚线和图 6 全部指标作事后比较。实线与虚线属于同一批个体，不能据此评价新患者的预测能力。未重做 25 例的分组统计、Morris 筛选或分类分析。

## 结果

表中前两列为相对图 4 临床实线的拟合优度 $R^2=1-\mathrm{SSE}/\mathrm{SST}$。后两列为相对作者模型虚线的 RMSE，括号内按该例虚线的可见峰值归一化。P 为肺动脉压，Q 为经肺动脉瓣流量。图中虚线被遮挡的区间不补零、不外推，因此 Q 误差主要反映射血段。

| 图 4 代表例与配置 | P 拟合 R² | Q 拟合 R² | 对图示 P 的误差 mmHg | 对图示 Q 的误差 mL/s |
|---|---:|---:|---:|---:|
| [#4 Pre-cap](cases/ph4.yaml) | 0.896 | 0.948 | 2.26 (3.63%) | 25.65 (6.46%) |
| [#11 Ipc-PH](cases/ph11.yaml) | 0.819 | 0.820 | 1.86 (4.38%) | 96.60 (22.68%) |
| [#20 Cpc-PH](cases/ph20.yaml) | 0.819 | 0.836 | 1.34 (2.74%) | 27.97 (9.75%) |
| [#23 No PH](cases/ph23.yaml) | 0.752 | 0.877 | 0.73 (3.02%) | 45.73 (11.70%) |

**右室压容环的宽度较接近，绝对容积仍有明显偏移。** 下表每格依次为 EON / 图 6 近似读数。SW 用闭合环的 $-\oint P\,dV$ 换算为 J。

| 编号 | EDV (mL) | ESV (mL) | SV (mL) | SW (J) |
|---|---:|---:|---:|---:|
| 4 | 164.94 / 155.10 | 86.94 / 74.82 | 78.00 / 80.28 | 0.552 / 0.596 |
| 11 | 170.02 / 209.57 | 91.71 / 132.93 | 78.30 / 76.64 | 0.360 / 0.361 |
| 20 | 109.25 / 170.63 | 61.91 / 125.67 | 47.35 / 44.96 | 0.251 / 0.238 |
| 23 | 111.37 / 132.43 | 55.13 / 77.83 | 56.23 / 54.60 | 0.131 / 0.123 |

第 20 例 SV 高 5.31%，ESV 低 50.74%。第 11 例 Q 与论文虚线差异最大。EON 由净流量得到的四例 CO 分别为 4.68、4.62、3.60、4.95 L/min，原文表 1 为 4.8、5.8、4.5、6.0。图 6 估计的 SV 乘以表 1 的心率也不能逐一还原表 1 的 CO，例如第 11 例约为 4.52 L/min。图示吻合不能证明所有临床量吻合。

![灰色临床实线、青色 EON 复算、橙色作者模拟读数，右列虚线标示图 6 的 ESV 和 EDV](evidence/comparison.png)

原始读数改编自 Lechuga 等（2026）图 4、6，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。额外小数只为方便复核计算。

## 建模与参数

- 按式 (1)–(4) 建立固定压 RA → 三尖瓣 → 时变弹性 RV → 肺动脉瓣 → PA → PC → PV → 固定压 LA。两瓣取单向线性电阻，PA、PC、PV 各为 RC，四个动态容积均满足流入减流出。RV 的零压容积为零。心室收缩至 `tmax` 后舒张至 `tmin`，采用[Colunga 等的实现](https://github.com/msolufse/CDG_NCSU/blob/a700810b8514494a81975f82f6ee70aa7534681c/Cardiovascular-Systems-Model-PH/ElastanceVentricle.m)中的余弦升降形式。YAML 用 `rise=tmax`、`fall=tmin−tmax`。
- 表 1 提供 HR、CO、PAWP。按表 2 计算名义参数，CO 换算为 mL/s，SV 取 CO 乘周期，LA 取 PAWP 与图中最低肺动脉压的较小值。右房压及初始右室 EDV、ESV 缺失。主分析统一假设 RAP 为 6 mmHg，名义射血分数为 0.50，因此初始 EDV=2SV、ESV=SV。血管初始容积取 `V0 + C × 名义均压`。这些是复算假设。
- 以各图的可见一拍长度归一化相位，按表 1 的心率还原周期。在两条临床曲线共同可见的区间插值到 200 个等距相位。按式 (5) 拟合 Rtv、Rpa、Rpc、Rpv、Cpa、Emax、Emin、tmax、tmin，固定肺动脉瓣阻力和 PC、PV 顺应性。前七项为名义值的 0.01–6 倍，两个时刻范围分别是 0.05–0.35 T 与 0.35–0.70 T。
- 按式 (6) 将两条序列的残差各除以对应峰值，均方相加，再加上最低压、最高压和最大流量相对误差平方和的两倍。按公式未额外加入 CO 项。采用 SciPy 信赖域反射法，每例 20 个初值，随机种子 70102 加编号，每个初值为名义值乘以 0.75–1.25 的独立均匀随机数。[全部 80 次优化](cases/starts.csv)保留终止码和代价，选最低代价，未按论文虚线或压容环挑选参数。
- 搜索时由 [C++ 梯形积分器](fit.cpp)消去三段血管压力，每拍 400 步，推进 40 拍。最终图表均来自生产 C++ CLI 读取 YAML 后单独运行的 RK4，每拍 20000 步，共 40 拍。原文使用 MATLAB ode15s。`J_EON` 由 CLI 末拍重算，允许与搜索阶段的离散代价有差异。
- 多项参数触及边界，特别是多个病例的 tmax、tmin 接近上限。对缺失的 RAP 另取 [4 mmHg](evidence/rap-4.csv) 和 [8 mmHg](evidence/rap-8.csv)，各重做全部 80 次拟合。第 20 例的 ESV 仍仅 58.52、66.92 mL，图 6 约 125.67 mL。以上拟合参数不可当作真实个体参数。

## 数值核验

[validate.py](validate.py) 读取相同 YAML，独立构造右室容积与三段血管压力的微分方程。SciPy LSODA 从相同初值积分 40 拍，`rtol=1e-10`、`atol=1e-11`、最大步长 T/120。独立解不调用 EON 库或拟合加速器。对第 40 拍的 20000 个同相位点核对四个压力、右室容积及五条流量。下列为本项目设定的数值检查标准，与论文的临床拟合评价分开。

| 量 | 各通道整拍 RMSE 上限 | 观察到的最大 RMSE | 最大点误差 |
|---|---:|---:|---:|
| 压力 mmHg | 0.001 | 9.56e-6 | 0.00122 |
| 容积 mL | 0.001 | 3.71e-7 | 6.22e-6 |
| 流量 mL/s | 0.1 | 0.00153 | 0.195 |

40/40 个通道满足 RMSE 条件，累计容积平衡的最大绝对残差小于 7.52e-11 mL。第 4 例曾在每拍 10000 步时出现逐拍重复但瞬时瓣流量失真的现象。当前 RK4 会对正在导通的线性阻力支路检查 `dt × (E上游 + E下游) / R`。超过经典 RK4 实轴稳定区的此类配置会被拒绝。该检查不能保证整个非线性网络稳定。使用第 4 例配置加 `--steps 10000` 可验证拒绝路径。

## 复算命令

在仓库根目录使用已构建的 CLI。固定参数核对无需再次优化。这里使用 Python 3.12、NumPy 2.3.5、SciPy 1.17.0、PyYAML 6.0.3，出图需 Matplotlib。Windows 可直接在 GUI 左上方选择 Lechuga 四例。

```bash
python3 -m pip install numpy scipy pyyaml matplotlib
python3 -B validation/lechuga/validate.py --exe build/eon-cardio0d --out results/ph --plot
```

如需从图示临床实线重新拟合，可在 Linux 上执行以下命令。把 `--rap 6` 改成 4 或 8 可复算敏感性试验。不同编译器和优化器版本可能选出不同的极小点。

```bash
mkdir -p results
g++ -std=c++17 -O3 -shared -fPIC validation/lechuga/fit.cpp -o results/fit.so
OPENBLAS_NUM_THREADS=1 python3 -B validation/lechuga/calibrate.py \
  --lib results/fit.so --rap 6 --output results/refit
python3 -B validation/lechuga/validate.py --exe build/eon-cardio0d \
  --cases results/refit --out results/check --plot
```
