# Smith 等 2004 · 双心室相互作用与惯性瓣膜

[论文](https://doi.org/10.1016/j.medengphy.2003.10.001) · [Physiome 模型](https://models.physiomeproject.org/exposure/9d046663ba5cac5c8a61ac146183614b/smith_chase_nokes_shaw_wake_2004.cellml/view) · [EON 适配器](smith.cpp) · [独立对照](smith.py)

## 复算条件

运行独立的 C++ 示例程序，链接仓库的 `libeoncardio0d.a`。该模型需要室间隔代数约束，当前 GUI 的普通 Chamber 无法完整表达，示例没有将其替换为简化的时变弹性模型。

```bash
make -j4
mkdir -p results/smith
c++ -std=c++17 -O3 -Iinclude validation/replay/disease/smith.cpp build/libeoncardio0d.a -lyaml-cpp -ljsoncpp -o build/smith
build/smith results/smith/eon.csv
python3 -m pip install numpy==2.2.6 scipy==1.15.3
python3 validation/replay/disease/smith.py
```

六个储血腔依次为左室、右室、肺动脉、肺静脉、主动脉及腔静脉。二尖瓣、主动脉瓣、三尖瓣及肺动脉瓣均为 EON 原生惯性单向瓣，并保留两条外周阻力支路。初值按 PMR 的十个状态逐项设置，不按额外的总血量常数重分配容积。

### 心室压力与耦合

心率为 80 次/分，周期 0.75 s。设激活函数 $e(t)=\exp[-80((t\bmod 0.75)-0.375)^2]$。左、右心室自由壁容积分别为 $V_L-d$ 与 $V_R+d$，$d$ 为室间隔容积。三块组织使用各自的收缩期线性、舒张期指数压力曲线，按 $e$ 混合。在给定两侧容积时，求解

$$
P_{\mathrm{sept}}(d) = P_{\mathrm{left}}(V_L-d)-P_{\mathrm{right}}(V_R+d).
$$

适配器用二分法求根，将心包与胸腔压力叠加到自由壁压力。每个时间步内，外层迭代修正两个心室的压力偏移，每次用相同的上一步状态调用 `Network::step`。EON 后向欧拉负责节点守恒和支路动态。外层同时检查心室容积增量和压力本构残差。瓣膜可以在压差转负后一段时间内继续正向流动。

### 比较边界

- [Physiome 工作区版本](https://models.physiomeproject.org/workspace/smith_chase_nokes_shaw_wake_2004/file/f7b732c9707abdba5a55d471c49baf7dee92b036/smith_chase_nokes_shaw_wake_2004.cellml)的[生成方程](https://models.physiomeproject.org/exposure/9d046663ba5cac5c8a61ac146183614b/smith_chase_nokes_shaw_wake_2004.cellml/@@cellml_codegen/Python/raw)固定 SHA-256 为 `97f98fa86f4d52fc27c1a6ce1a82e4678e83caf8b44ef8c95bea02cf349cf98b`。版本及导出元数据见[核查记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079901743)。
- 参考脚本保留 PMR 的初值、导数、单个室间隔残差以及分段条件。PMR 原 Python 导出中，`computeRates` 调用 `rootfind_0` 多传一个 `rates` 参数，[直接使用原调用时](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080051948)发生参数数量错误。因此对照程序按实际调用的变量名传参，用 Brent 法求解原生 `residualSN_0` 的单个根，直接记录导数计算所用的代数变量。参考积分为 SciPy RK45，最大步长 0.5 ms。EON 的步长为 0.025 ms，每十步保存一条结果。两端从初值起算四拍，在 0 至 3 s 的 12,000 个相同右端点比较。
- PMR 变量声明的压力单位是 kPa。EON 适配器对所有压力和压力相关系数统一乘 7.500616827，导出前再折回 PMR 原尺度。原文件压力数量级和单位标注的生理解释仍有疑问，故报告保留原数字尺度，不据此判断临床血压正常范围。本次只核验公开方程的数值等价性，未覆盖原文全部变体和长期稳定性。

## 实测对照

[被测提交 670bdd3](https://github.com/saitoasukakawaii/EONCardio0D/tree/670bdd3ca78ce6037aa063ab91fd9387d88c5dde) · [CI 日志](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080163366) · [完整波形](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080163366/artifacts/16662330246)

19 条波形全部满足预先写入脚本的绝对误差上限。EON 初始储血容积 1500 mL，全程最大漂移 $1.18\times10^{-11}$ mL，限值 $10^{-7}$ mL。室间隔位移所对应容积的平均绝对差为 $7.40\times10^{-5}$ mL，最大逐点差为 0.000568 mL 以内。

| [逐通道误差](metrics.csv) | 最大通道 MAE | MAE 限值 | 最大逐点差 | 逐点差限值 |
|---|---:|---:|---:|---:|
| 容积及室间隔容积（mL） | 0.00256 | 0.1 | 0.01170 | 0.3 |
| 压力（PMR 原数值尺度） | 0.00171 | 0.15 | 0.01266 | 0.5 |
| 流量（mL/s） | 0.06082 | 1 | 1.03397 | 8 |

取第四拍的 3,000 个右端点计算各瓣净流量积分，两端采用相同矩形积分公式。四瓣绝对差均小于 0.1 mL。周期稳态未作要求，左右心室这一拍输出量仍有差异。

| [瓣膜](valves.csv) | EON（mL） | PMR（mL） | 绝对差（mL） |
|---|---:|---:|---:|
| Q_MV | 65.857187 | 65.858837 | 0.001651 |
| Q_AV | 65.835314 | 65.836899 | 0.001585 |
| Q_TV | 66.182227 | 66.184173 | 0.001946 |
| Q_PV | 66.203148 | 66.205172 | 0.002025 |

上面两份 CSV 由本次运行的 CHECK、VALVE 记录保存。完整波形压缩包 SHA-256 为 `1d0e470aaeb739f32f869a11605760370b11512c113ce4d36eb7ee01dbdbc7a8`。GitHub Actions 产物需登录且有保留期限，到期后可按上文重建。
