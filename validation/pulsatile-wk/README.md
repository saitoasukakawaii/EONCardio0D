# 脉动流驱动的纯 0D Windkessel

使用 [c071e7b](https://github.com/saitoasukakawaii/EONCardio0D/tree/c071e7bcf145b878968093fc99f6a5b08ad7e1f1) 的 C++ 瞬态 RK4、零储量节点和静态阻力。无 1D、3D 或外部求解器。两项研究独立于原 29 项清单与 393 项归档。[逐组结果](baseline.csv)和[原始输入、波形、标准错误](traces.zip)可离线复核。

## 方波正向与反演

[Fazeli & Hahn, Frontiers in Physiology, 2012](https://doi.org/10.3389/fphys.2012.00298) 式（1）、（5）至（8）。验证二元件方程和图 4 的峰压变化方向。合成输入取 T=1 s、平均流量 80 mL/s、R=1.2 mmHg·s/mL、C=1.5 mL/mmHg，射血占比 20%、40%、60%、80%。未使用原始动物记录，未复现原文统计误差或压力依赖顺应性估计。

每拍 100、200 步，按连续解的周期不动点初始化。收缩期压力向 R×峰流量指数趋近，舒张期指数衰减。8 组逐点最大 RC 压力误差不超过 3.21e-10 mmHg。200 步时峰压依次为 118.42、112.20、106.41、101.02 mmHg。校验峰压、平均压、周期闭合、每搏量和下降方向。

另实现无噪声周期反演，区别于原文的约束优化。输入为相对出口的 RC 收缩压、舒张压、时间平均压（mmHg）及周期（s）。令 d=log(S/D)、x=Ts/(RC)、φ(x)=(1−exp(−x))/x，二分求解 φ(x)/φ(x+d)=S/M，再由 RC=T/(x+d) 求射血时间。仅当 (S−D)/d < M < S 时存在内部解。接近边界时对测量误差敏感。模型不适用于直接输入含近端压降的 RCR 压力。以下示例约得 RC=1.8 s，Ts=0.4 s。未给 C 时无法分离 R 和流量绝对尺度。

```bash
python3 validation/pulsatile-wk/identify.py 112.19567646 80.39171510 96 1 --compliance 1.5
```

## Bandoła 表 3 压力极值已归档

[Bandoła, 2016, Identification and modeling the pulsatile blood flow in the cardiovascular system using a zero-dimensional model in an electrical analogy](https://yadda.icm.edu.pl/baztech/element/bwmeta1.element.baztech-a1e27b35-6729-4e3f-a42c-964c5beb0f0b/c/pp_5_-_28_Dominika_Bandola.pdf)，式（2.1）、（3.2）至（3.5）及表 3。仅复算独立的 0D 部分。采用印刷值 T=0.7 s、Ts=0.28 s、半正弦峰流量 207.49 mL/s。相应积分为 36.986 mL，和表列 36.9 mL 有舍入差。R=1.812621、C=0.550099、Rp=0.05，按 mmHg、mL、s 数值制解释，原表单位标注有歧义。出口为零压。65 mmHg 是测量舒张压，作为首拍初值假设，另查解析周期初值。表中未分别给两种模型的独立目标。

| 每拍 1120 步 | RC 最大 / 最小 | RCR 最大 / 最小 |
|---|---:|---:|
| 首拍 | 109.03 / 64.50 | 113.47 / 65.00 |
| 周期初值 | 117.69 / 75.47 | 122.35 / 76.15 |

以表列 114.60、62.12 mmHg 为对照，仓库筛查容差 ±1 mmHg。每拍 70、140、280、560、1120 步，10 组中没有一组在同一模型同时满足两个目标。40 个相关比较中 38 个超差。未调整参数。标记 ARCHIVED_UNRESOLVED_SCOPE，待有原始脚本、单位或取样时窗澄清、实现缺陷证据再打开。

## 数值口径和复查

同一给定流量经近端阻力到储量节点。储量节点给出 RC 压，入口给出 RCR 压。每步取中点流量并保持至步末，故入口压力含该步保持值，不能将它的误差等同于 RC 误差。解析参考通过指数卷积直接计算，不调用原生核。半正弦 RC 误差从 0.03121 降至 0.000122 mmHg。二阶收敛反映输入离散。数值门槛见 replay.py，涵盖流量约束、压降、储量、守恒、逐点误差和参数恢复。

在仓库根目录使用 Bash、C++17、Python 3 标准库。第一条只读存档，默认模拟仅跑方波。输出目录须不存在。手动添加 `--strict` 才会重新计算已归档半正弦并对超差返回 2。数值异常始终失败。

```bash
D=validation/pulsatile-wk
python3 -B "$D/test_replay.py"
make -j4 core
g++ -O2 -std=c++17 -Iinclude "$D/native.cpp" build/libeoncardio0d_core.a -o wk
python3 -B "$D/replay.py" ./wk results/wk
```
