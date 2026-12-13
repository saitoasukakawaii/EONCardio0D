# Heldt 等 2010 · CVSim-6 静息闭环

[文章](https://doi.org/10.2174/1876536X01003010045) · [PhysioNet 的版本说明](https://physionet.org/content/cvsim/1.0.0/) · [所选 MIT-LCP C 源代码](https://github.com/MIT-LCP/cvsim/tree/8ae91dd5e2626c3a08075fc719db1045a596757c/cvsim/devel/C/6_comp_backend) · [EON 输入](cvsim6.yaml)

本文介绍多个版本。此处选择 MIT-LCP 仓库的六分室 C 后端，关闭动脉压力反射及心肺反射，在固定胸腔压下运行静息闭环。本例只核对公开程序的无反射六分室血流动力学，未验证 21 分室、反射控制、体位变化或教学软件的交互流程。

## 运行 EON 算例

从项目根目录运行以下命令。也可直接用 GUI 打开 [cvsim6.yaml](cvsim6.yaml)。

```sh
make -j4 build/eon-cardio0d
D=validation/replay/cvsim6
build/eon-cardio0d "$D/cvsim6.yaml" --out results/cvsim6
```

[第 24 拍](summary.json)体动脉压范围 88.599–121.773 mmHg，平均体动脉压 106.052 mmHg，平均肺动脉压 17.966 mmHg，主动脉瓣每搏净流量 84.719009 mL，心输出量 5.930331 L/min。原生 EON 报告使用 RK 各阶段加权流量，跨程序核对对两者使用相同的右端点积分，因而最后几位稍有区别。总血量 5150 mL，全程最大漂移约 $1.1\times10^{-10}$ mL。

## 模型对应

六个储血分室依次为左室、体动脉、体静脉、右室、肺动脉、肺静脉。二尖瓣与三尖瓣分别直接连接肺静脉和左室、体静脉和右室。四个阀均采用单向阻力。EON 用容积作状态，CVSim 用压力作状态。对照由[适配器](reference.c)直接编译调用原 C 后端，参考端完全独立于 EON。第三方程序不随本目录发布。

- 由上游 main/initial.c 的 initial_ptr、mapping_ptr 和 sim/estimate.c 的 estimate_ptr 获得默认参数、直流平衡初压和时标。调用 sim/equation.c 的 elastance_ptr、eqns_ptr 得到初始容积。[初值表](paced-inputs.csv)的 V0 至 V5 是顺序编号的初始容积，p162 至 p167 才是各分室的零压容积。
- [转换脚本](model.py)独立写入顺应性、瓣阻力、外压和时程，并核对全部六个起始压力。心率 70 次/分，周期 $T=60/70$ s，余弦激活的起始、上升、回落时长分别为 $0.12\sqrt T$、$0.30\sqrt T$、$0.15\sqrt T$。胸腔压 −4 mmHg 只加在两心室和肺动、静脉。
- 上游初值估计最后将局部上半身阻力 p53（3.9）写入阻力槽，而 sim/reflex.c 的 queue_ptr 在关闭两条反射时使用 p156（1.0）。适配器从第一步起使用 p156，不调用反射队列。上游源文件未修改。直接调用上游 rk4_ptr 固定步长积分，未经过 GUI 压缩、整机自适应步长或图示读数。

## 三组时钟检查

[比较脚本](compare.py)逐时刻检查第 24 拍 18 条波形，每条 20000 点。EON 每拍 20000 步，CVSim 每拍 80000 步，每四步取一值。另对六条流量比较每拍积分。项目预设的 RMSE 限值为压力 0.005 mmHg、容积 0.005 mL、流量 0.3 mL/s，积分绝对差限值为 0.01 mL。两种程序均从相同初态连续运行，未重置任何压力或容积。

| CVSim 时钟与 EON 激活时钟 | 通过 | 各压力通道最大 RMSE (mmHg) | 容积最大 RMSE (mL) | 流量最大 RMSE (mL/s) | 主动脉瓣积分 EON / CVSim (mL) |
|---|---:|---:|---:|---:|---:|
| 两者固定周期 | 24/24 | 0.00000176 | 0.0000141 | 0.000169 | 84.719045 / 84.719030 |
| CVSim 连续计时，EON 固定周期 | 9/24 | 0.12777 | 0.09451 | 3.57395 | 84.719045 / 84.718134 |
| 两者使用 CVSim 计时 | 24/24 | 0.00000195 | 0.0000132 | 0.0000508 | 84.718128 / 84.718134 |

1. **固定周期。** 在每个标称周期的起点恢复 CVSim 的时钟和恒定的控制参数，保留所有六个压力状态。EON 运行原始 YAML。该检查验证相同起搏时刻下的模型方程。
2. **连续计时。** 保持 CVSim 内置的 sanode 连续推进，直接对照固定节律 EON，6 个积分和 3 条波形通过。此组超差保留在[逐项结果](metrics.csv)中。未用互相关或平移曲线修正。
3. **独立得到的时钟驱动。** 为排查第二组差异，[单独调用 sanode](clock.c)计算时钟，完全不读取压力或流量。[该步长下的记录](timing.csv)显示，CVSim 起搏相位每拍约提前 0.010714 ms，到第 24 拍开始已提前 0.246429 ms。上游 sim/reflex.c 在跨过触发阈值时将心动周期时间赋为阈值时刻与步前时刻的差。在本组恒心率、整数步长设置下，这个差值接近一个参考子步，后续拍提前。该偏差取决于离散设置，不能推广为固定生理延迟。[C++ 验证程序](replay_clock.cpp)将上一标称周期末的时钟偏移用于下一拍心室激活，实际积分步长保持不变，重算全部状态。对照 CVSim 原始连续计时结果，[24 项均达标](aligned-metrics.csv)。图形界面加载的 YAML 仅对应第一组。

[固定周期与连续计时采样](samples.csv) · [时钟统一后的采样](aligned-samples.csv)。每条曲线归档 100 个等距时刻。全部评分使用原始 20000 点，未从抽样数据估计。两套一致计时的检查分别适用于不同起搏输入，不能累加成独立的 48 项生理学验证。

## 重建独立参考

需 Bash、GNU C、C++17、Python 3 与 NumPy。按前面的命令编译 EON 后运行。CVSim 头文件中的历史数组长度表达式会触发 GCC 警告，未修改上游源代码。

```sh
git clone https://github.com/MIT-LCP/cvsim.git /tmp/cvsim-source
git -C /tmp/cvsim-source checkout 8ae91dd5e2626c3a08075fc719db1045a596757c
D=validation/replay/cvsim6
O=build/cvsim6-check
bash "$D/run.sh" /tmp/cvsim-source build/eon-cardio0d "$O"
bash "$D/clock.sh" /tmp/cvsim-source "$O" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp
diff "$D/cvsim6.yaml" "$O/cvsim6.yaml"
```

第一条脚本检查固定节律的 24 项并报告不同计时下的敏感性。第二条检查保持原生时钟时的 24 项。输出目录包含末拍的全分辨率波形、摘要和初始输入。编译器和浮点环境可能影响起搏触发与输出尾数，跨平台对照请同时检查 timing.csv。
