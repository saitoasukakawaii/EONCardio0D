# 周期波形与绝对时间袖带的方程核验

本目录只使用合成驱动。计量单位为 mmHg、mL、s。文献用于选定方程和核对参数。新增的数值限值是项目回归判据，未改写原有研究归档。

## 运行前规定的检查

1. 依据 [Pfaller 等，2021，式 13–15、19–23](https://pmc.ncbi.nlm.nih.gov/articles/PMC9831274/) 的流量驱动 RCR 和指数卷积关系，使用分段线性有符号入口和独立时变出口。出口压和固定外压是本项目的扩展。用 50 位十进制算术在所有折点的并集上求特解和周期不动点。检查时间常数与周期比 0.5、3、6，每拍 32、64、128 步，后向欧拉和 RK4 各 9 组。解析周期初始储量、入口末压和均压绝对差分别小于 1e−9 mL、1e−9 mmHg、1e−9 mmHg。每个分辨率的入口激励、出口压和累计守恒差分别小于 1e−8 mL/s、1e−9 mmHg、1e−8 mL。细网格入口压力最大误差低于 0.2 mmHg 和 2e−6 mmHg，若粗网格误差超过 1e−8 mmHg，步长减半时两种方法的最低观测阶分别为 0.85 和 3.5。另用慢负载展示相邻拍与极限周期差异。只对指定的线性单负载成立。
2. 依据 [Babbs，2012，出版商版式 2、4、5、图 3](https://link.springer.com/article/10.1186/1475-925X-11-56) 和 [PMC 版式 9–11](https://pmc.ncbi.nlm.nih.gov/articles/PMC3541069/) 核对管壁正负跨壁压分支、顺应性和压力输入。采用图 3 给出的圆整值 a=0.11、b=0.03、V0=0.3。以跨壁压为独立状态，对照原生以容积为状态的积分。两档时间步下，波形最大误差限为压力 0.02 mmHg、血量 0.0002 mL、流量 0.01 mL/s，原生总量守恒限 1e−8 mL。气囊反馈、流阻和充放气时程按本项目设定，单独核对。没有进行示波包络识别、血压估计或人体数据验证。
3. 依据 [Drost 与 Drost，2025，附录 C](https://pmc.ncbi.nlm.nih.gov/articles/PMC11933184/) 的等半径管段缩减关系，核对黏性阻力、惯性和壁顺应性。独立 SI 单位计算与手工 RCL 模型对照，参数相对差小于 1e−12，动态压力、体积、流量的最大差各小于 1e−8（原生单位）。仅检查管段方程，不外推至旁路手术或狭窄分级。
4. 补充检验用每拍 31、67、127 步错开 RCR 波形折点，检查最大误差随网格加密下降。127 步时后向欧拉与 RK4 分别沿用上面的细网格上限。另逐步核对规定流量的积分。RK4 对分段线性输入的有符号体积误差须低于 1e−9 mL。后向欧拉对照含折点的右端矩形求积，采用同一限值。该检查区分时间离散误差与求解器内部的守恒误差。
5. 大型无环网络使用 [Hines，1984](https://pubmed.ncbi.nlm.nih.gov/6698635/) 的树形消元思路。仅借用数值线性代数结构。在 64 个节点及以上的合成压力网络中，与原稠密消元逐点比较，压力、容积、流量的绝对差均小于 1e−8（原生单位），累计容积残差小于 1e−7 mL。另检验随机构造的分叉、节点乱序、外部注入、阀门开闭及多个独立分量。计时只用于分析，不设跨机器速度门槛。
6. 依据 [Pfaller 等式 19、22、23](https://arxiv.org/pdf/2102.00107#page=6)，另从周期解下方、上方分别开始。用 50 位算术独立传播每段的储腔压，用流量平衡积分恢复逐拍均压，检查末拍连续解终压、极限均压差和相邻拍均压差，绝对差均须小于 1e−9 mmHg。分离初值未衰减量和离散化偏差的有符号和，重构数值终压与周期终压的偏差，误差须小于 1e−9 mmHg。

## 补充的守恒和加密检查

在首轮波形对照后追加。利用导出的两支路步均流量及相邻行容积，重新计算 RCR 和管段的逐步及累计守恒，最大残差限 1e−8 mL。首行的前值未输出，以第一行作为积分起点。另用两拍总边界交换和起始血量核对终值。对 SI 管段三个状态量分别检查每次网格加密的误差，后向欧拉和 RK4 沿用第 1 项规定的最低观测阶。阈值用于回归，不属于原论文的判据。

## 本轮结果

在 macOS 26.3 arm64、Apple Clang 21 Release 运行。脚本和输出只涉及合成驱动。下列极值跨同组全部工况，压力、容积、流量分别使用 mmHg、mL、mL/s。末位数字会随平台变化。

| 原生与参考比较 | 覆盖 | 观测结果 |
|---|---|---|
| [RCR 对连续解](evidence/rcr.json) | 36 个网格 | 128 步入口压最大误差为 BE 0.144344、RK4 9.394 × 10⁻⁹。127 步错开折点时为 0.142993、9.546 × 10⁻⁹ |
| RCR 初值分解 | 16 个固定第 7 拍的双向偏差，另 2 个慢负载 | 有符号压差的最大误差为 3.20 × 10⁻¹⁴。慢负载可见[误差解释](../../../docs/periodic-boundaries.md) |
| RCR 四路独立输入 | 入口流量、出口压、储腔外压和储腔注入各用不同折点。3 种时间常数、2 种起点、2 种积分器 | 12 例，第 7 拍的解析诊断和初值对 50 位十进制解的最大绝对差 4.55 × 10⁻¹³。127 步周期起点 RK4 入口压最大误差 9.80 × 10⁻⁹ mmHg |
| RCR 容积 | 逐步核算及两拍总量 | 入口步积分最大差 4.45 × 10⁻¹⁶，导出重算最大残差 8.24 × 10⁻¹⁴，原生最大漂移 8.53 × 10⁻¹⁴ |
| [袖带对压力状态 DOP853](evidence/cuff.json) | 80 次/分，8 拍。每周期 64 段压力激励，4096 或 8192 步，关闭或启用 180 mL 气囊反馈 | 压力 5.40 × 10⁻⁶，容积 1.04 × 10⁻⁸，流量 1.37 × 10⁻⁶，守恒 3.19 × 10⁻¹⁴ |
| [等径管对手工 RCL](evidence/vessel.json) | 两个积分器，512、1024、2048 步 | 三列中最大绝对差 5.69 × 10⁻¹⁴，导出重算最大残差 5.73 × 10⁻¹⁵ |
| 等径管对 SI 矩阵指数 | 每拍 2048 步，取第 2 拍 | BE 的压、容、流误差为 0.00549、4.14 × 10⁻⁵、0.00459。RK4 为 2.55 × 10⁻⁸、1.92 × 10⁻¹⁰、3.03 × 10⁻⁹ |
| [无环网络](../../../tests/test_tree.cpp) | 12 个 64 至 141 节点网络，每例 32 步 | 与稠密求解逐点最大差 3.06 × 10⁻¹⁴，最大容积残差 7.60 × 10⁻¹¹。另通过 127 节点正反向解析分叉和 12000 节点长链测试 |

`verify_rcr.py` 用分段特解在时间域中推进组合输入，原生参考则分别滤波后叠加。两者都以零相位为周期起点。`verify_cuff.py` 将图中压力输入离散为分段线性波形，独立解在同一波形上积分，比较的是相同输入下两种状态变量的结果。`verify_vessel.py` 在 Pa、m³、s 下对含斜坡驱动的线性系统取矩阵指数。前两拍的固定拍试验允许原生程序返回 2，以相同时间作数值比较。它们不作为周期收敛证明。

## 复跑

在仓库根目录运行。仅复查已保存的指标与覆盖矩阵只需 Python 标准库。离线检查不会从头重建波形。重算用 Python 3.12，袖带需要 NumPy 和 SciPy，等径管还需要 PyYAML。每个 `--out` 必须使用新目录，避免混入旧数据。

```sh
D=validation/literature-refresh/periodic-boundaries
python3 -B "$D/audit.py"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
ctest --test-dir build --output-on-failure
for case in rcr cuff vessel
do
  python3 -B "$D/verify_$case.py" build/eon-cardio0d --out "results/recheck/$case" || exit 1
done
```

详细时序留在 `results/recheck`，每组的 `metrics.json` 对应本目录下的同名分类 JSON。旧的 38 个 CLI 输入、VAL、KS 和 Liang 的适用范围见[本轮影响记录](../../../docs/periodic-boundaries.md)。

## 工程测量

[原始计时、内存、输出摘要和对照版本](evidence/engineering.json)只记录本机情况。速度和内存不设跨机器验收阈值。计时前预热一次，报告 5 次中位数。每次包括网络构造、16 步后向欧拉（共 0.016 s）、样本保留和释放，排除配置解析与文件写出。峰值驻留内存用 `wait4` 测量，每组 3 个独立进程取中位数。腕部两种时长的 CSV 与 JSON 均分别匹配基线摘要。

| 工作负载 | 基线 | 本轮 |
|---|---:|---:|
| 512 节点链，ms | 22.519 | 0.323 |
| 512 节点二叉树，ms | 44.033 | 0.282 |
| 腕部 8 拍，MiB | 28.67 | 2.22 |
| 腕部 32 拍，MiB | 108.02 | 2.20 |

同一平台上，先用相同编译器构建基线 `fe97d8bea9857b1b222fe0b861efb96c65e772b5` 的 Release 库和 CLI。`BASE` 指向该版本的独立源码目录，`BASE_BUILD` 指向该版本构建目录。对照网络基准程序时两次均使用当前的源文件，链接各自头文件和静态库，避免混用更改过的数据结构。

```sh
python3 -B tools/compare_solvers.py "$BASE_BUILD/eon-cardio0d" > results/before.json
python3 -B tools/compare_solvers.py build/eon-cardio0d --reference results/before.json > results/after.json
python3 -B tools/benchmark_cuff_memory.py "$BASE_BUILD/eon-cardio0d" build/eon-cardio0d
c++ -std=c++17 -O3 -DNDEBUG -I"$BASE/include" tools/benchmark_networks.cpp \
    "$BASE_BUILD/libeoncardio0d_core.a" -o build/benchmark_base
cmake --build build --target benchmark_networks
build/benchmark_base
build/benchmark_networks
```

如已在独立目录中构建应用了 EONStudio `070aa52a40ed3d6d2ba2bc1df7eb9aa89f7cfbf4` 的 `packaging/zero_boundaries.py` 的旧版 0D，可执行 `python3 -B tools/compare_studio_boundaries.py "$STUDIO_EXE" build/eon-cardio0d`。检查 4 种激励 × 2 种积分器，每个工况 100 行共有列，另核对三角波、外压与供流。只覆盖网格对齐的波形。本轮 8 个工况的共有列最大绝对差均为零。
