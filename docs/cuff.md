# 袖带加压与释放

输入端可以叠加[周期压力激励](periodic-boundaries.md)。求解器分别按周期波形的折点和绝对时间的充放气转折拆分内部步，CSV 仍按请求的步长写出。命令行用 `stream_transient` 逐步核算和写入，长时程只需保留当前状态与摘要。参见 [Babbs 壁律对照与内存测量](../validation/literature-refresh/periodic-boundaries/)。

从仓库根目录运行。两个例子使用合成参数，覆盖基线、升压、保压、放气和恢复。每次运行模拟一个连续过程。

```sh
build/eon-cardio0d examples/cuff/cuff_arm.yaml --out results/arm
build/eon-cardio0d examples/cuff/cuff_wrist.yaml --out results/wrist
```

采用 `integrator: rk4`。命令行按 `max_cycles × 60/hr` 秒执行，必须覆盖放气结束。CSV 用绝对时间 time_s，含各节点压力、血容量、分支瞬时与步均流量、指令压力 command_mmhg、实际压力 cuff_mmhg、有效排量 displacement_ml 和各受压段的 Ptm。JSON 记录时间步和血量守恒残差。C++ 可用 `simulate_transient` 或 `Network::step`，周期稳态入口会拒绝此类配置。建议减半时间步检查结果。高刚度、很小的气囊或极快充气可能需要更小时间步。

## 在已有网络中插入

在 modules 中添加一个 Cuff，把拟受压的血管段替换为 CuffSegment，from 和 to 指向原网络两端。每个段自动展开为两个串联半阻力和中间储血节点。相邻受压段之间可设置 Junction。腕部的两支分别设置 V0、R 和 transmission，求解时共享同一气囊。

| 参数 | 含义 |
| --- | --- |
| start_s、inflate_s、hold_s、deflate_s | 开始时刻和三阶段时长，秒。升降压线性，升降时长必须为正 |
| peak_mmhg、air_ml | 峰值指令表压与参考气量。气量为 0 或省略时严格施加指令压力 |
| V0、Pinit、Pext | 零跨壁压血量 mL、初始管内表压和背景外压 mmHg。Pext 默认 0 |
| R | 初始截面积下全段阻力，mmHg·s/mL |
| a、b、transmission | 负压和正压支系数，单位 1/mmHg，传压系数 η 在 [0,1] |

## 方程和限制

跨壁压 p = P − Pext − η Pc。采用 [Babbs 2012 式 4](https://doi.org/10.1186/1475-925X-11-56) 的指数关系。p ≤ 0 时 r = exp(ap)，p > 0 时 r = 1 + (a/b)(1 − exp(−bp))，其中 r = V/V0。RK4 各阶段从血量反算压力，用 dV/dt = Qin − Qout 更新。按固定长度圆管近似，半段流阻为 (R/2)(Vinit/V)²。深度压扁后该阻力只提供趋势近似，不能表示管壁接触或完全封闭。

气囊的简化等温反馈参考[袖带容积传感研究](https://doi.org/10.1109/10.237700)。令 D = Ση(V − Vinit)，气量 B > 0 时 Pc = max(0, (760 + Pcmd) B/(B − D) − 760)，要求 D < B。指令为零时排气，Pc 归零。压力差 Pc − Pcmd 包含慢变排量与脉动，不能直接当作滤波后的示波包络。上臂例使用恒定两端压力以检验恢复，腕部例使用脉动心腔驱动。两例均未用人体或台架数据标定，不提供临床血压估计。
