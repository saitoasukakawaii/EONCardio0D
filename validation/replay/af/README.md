# Scarsoglio 等 2014 · 房颤与心输出量

[论文及表 2](https://arxiv.org/pdf/1409.2814) · [原表目标](table2.csv) · [111 条统计对照](comparison.csv) · [逐拍结果下载和运行记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079719961) · [复算流程](../../../.github/workflows/replay-af.yml)

**部分复现。** EON 在房颤组重现了搏出量和心输出量均值下降的方向。心输出量的标准差为 1.401 L/min，超过原表 0.67 L/min 的两倍。使用预先设定的相对差限值，11 项主要指标在三组的均值 33/33 进入 5% 范围，标准差 25/33 进入 20% 范围。完整表中的均值为 107/111，标准差为 81/111。保留未通过的项目，不将该模型放入已验证示例。

| 组别 | EON 搏出量 (mL) | 原文 (mL) | EON 心输出量 (L/min) | 原文 (L/min) | 均值达标 | 标准差达标 |
|---|---:|---:|---:|---:|---:|---:|
| 窦律 | 65.358 ± 2.879 | 63.84 ± 2.63 | 4.916 ± 0.224 | 4.80 ± 0.17 | 34/37 | 21/37 |
| 房颤 | 48.503 ± 11.737 | 47.21 ± 8.32 | 4.564 ± 1.401 | 4.38 ± 0.67 | 36/37 | 28/37 |
| 房颤，左室最大弹性固定 | 54.396 ± 6.450 | 53.61 ± 7.26 | 5.125 ± 1.130 | 4.92 ± 0.55 | 37/37 | 32/37 |

## 协议与限制

- [基础网络](scarsoglio.yaml)按表 3–8 输入。初始血量按表中舍入数合计 5249.94 mL。[逐拍驱动](rhythm.cpp)保留上一拍的储血量、惯性流量和瓣叶运动状态。单独在 GUI 打开 YAML 只能看到固定周期基础网络。
- [节律生成与指标](study.py)采用 NumPy 种子 14092814，对高斯噪声按频率的平方根倒数加权后标准化。窦律 RR 为 0.8 ± 0.06 s。房颤 RR 为 0.5 ± 0.05 s 的相关分量加上速率 6 Hz 的独立指数变量。两种房颤试验共用同一序列。重建分布不保证与原文逐拍相同。
- 窦律的心房收缩从 0.875 RR 起，升降各 0.0625 RR。两种房颤模型均令心房弹性为 0.15 mmHg/mL。左室最大弹性在窦律与固定组取 2.5，变收缩力组取 $0.59 RR_{i-1}/RR_{i-2}+0.91$，缺失的两拍初值各为 0.8 s。心室激活上升时间为 $0.3\sqrt{RR}$，回落时长为其一半。
- 每组推进 5020 拍，舍去前 20 拍。压力和容积的连续统计按时间加权。每拍首次房室瓣闭合与半月瓣闭合界定舒张末、收缩末，两者左室容积之差为 SV。心输出量按每拍 $0.06\,SV/RR$ 统计。初始事件未识别数为零，最大血量漂移为 $1.91\times10^{-9}$ mL。
- RK4 的最大时间步为 0.1 ms。前 120 拍另用 0.05 ms 检查，舍去前 20 拍后主要均值的最大改变量小于原表均值的 0.057%。此项只检查短时离散误差。

### 事件配对敏感性

在[原始结果上另做的核对](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080033568)使用相同的中间 4998 拍。房颤组心输出量标准差按同拍 RR 为 1.401，改用上一拍 RR 为 0.609，按下一次舒张末与本拍收缩末容积之差配合同拍 RR 为 0.710 L/min。5000 拍总搏出量除以总时长换算得到 4.355 L/min。配对方法显著影响结果，未据此改动主计算的指标或验收范围。[全部配对结果](pairing.csv)

## 复算

在仓库根目录按[编译说明](../../../README.md#快速开始)安装开发依赖，并安装 `python3-numpy`。运行后每个子目录保存 RR 输入、逐拍数据和对照表。

```bash
make -j4 build/libeoncardio0d.a
g++ -std=c++17 -O3 -Iinclude validation/replay/af/rhythm.cpp build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o build/rhythm
for mode in nsr af control
do
  /usr/bin/python3 validation/replay/af/study.py --exe build/rhythm --mode "$mode" --out "results/af/beats-$mode"
done
/usr/bin/python3 validation/replay/af/pairing.py results/af
```
