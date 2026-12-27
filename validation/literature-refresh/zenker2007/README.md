# Zenker 2007 的平均循环、压力反馈与直接稳态解

[两次压力观测下的参数反演](inference/README.md)单独比较图 5、6 的 16 个面板，报告 28 组分布和非正压参数区域的影响。`challenge` 可以从标准输入批量读取总量与收缩系数，逐行输出两次有限时长观测和稳态近似。

[加入外周阻力后的三参数反演](resistance/README.md)比较图 7 的三幅投影、原文与附件的两套阻力先验，以及不同的积分与平滑方法。`challenge3` 在每行末尾再读取阻力倍率。另附[稳态压力约束与有限时长多解](resistance/limits.md)。

用[论文](https://doi.org/10.1371/journal.pcbi.0030204)的方程和[作者 Text S1](https://doi.org/10.1371/journal.pcbi.0030204.sd001)的输入，EON 对图 3、4、8、9 的 **279 个读图点**均满足[预设读图限值](protocol.md)。换成原表的舍入参数，图 9 的 45 和 50 mL 两处超差。两组输入始终分开。没有用读图点拟合任何前向参数。

这个五状态模型描述平均流量和逐拍特征量，适合观察数分钟的压力调节。它无法给出拍内压力波形。作者附件提供方程、时程与拟合输入，本次未取得原作者逐时输出。本页的前向核验覆盖图形、独立积分、稳态残差和拟合参数。贝叶斯反演列在独立试验中。各项结果都不代表临床验证，历史研究分类保持不变。

## 先运行

在仓库根目录执行。只需支持 C++17 的编译器。`make paper-examples` 也会一起构建此程序。

```sh
D=validation/literature-refresh/zenker2007
cmake -S . -B build-mean -DEON_CORE_ONLY=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build-mean --target eon-zenker2007 test_meanloop
X=build-mean/eon-zenker2007
"$X" equilibrium text_s1 > build-mean/steady.csv
"$X" fluid text_s1 40 > build-mean/fluid.csv
"$X" starling text_s1 40 > build-mean/starling.csv
python3 -B "$D/audit.py" --exe "$X"
```

- `equilibrium` 直接求根。输出先是 306 个固定 $S=0.5$ 的点，再是同网格的 306 个反馈点，最后两行是 4825 和 3825 mL 的闭环基准。`feedback` 区分模式，`time_s=0` 表示没有推进时间，`max_rate` 给出各状态导数绝对值的最大数值。
- `starling` 输出固定反馈水平下 306 次积分的 600 s 终点。`fluid` 输出图 4 一小时的 36001 个时刻。最后一个参数是每秒的步数，允许 10 至 400 的整十数。把 `text_s1` 改为 `table` 运行表格舍入组。
- `initial_ml` 是初始总量，`external_ml` 是外部累计净流入。`max_residual_ml` 同时检查总量和累计量。总血量是 $V_a+V_v$。ES 和 ED 是拍特征量，若将它们再加一次会破坏总量核算。
- `python3 -B "$D/audit.py"` 仅用标准库检查已存结果。加 `--exe` 后还检查命令行输入与两个参数组的 1228 个平衡点。完整的独立积分和重拟合见下文。

## 读图与时程

| 原图 | 附件参数的最大绝对偏差 | 附件参数 | 表格参数 |
|---|---|---:|---:|
| [3](https://doi.org/10.1371/journal.pcbi.0030204.g003) 每搏量 | 0.03424 mL | 138/138 | 138/138 |
| [4](https://doi.org/10.1371/journal.pcbi.0030204.g004) 动脉压、静脉压 | 0.286、0.160 mmHg | 58/58 | 58/58 |
| 4 心率、心输出量 | 1.0064 bpm、0.219 mL/s | 58/58 | 58/58 |
| [8](https://doi.org/10.1371/journal.pcbi.0030204.g008) 初始每搏量 | 0.1665 mL | 15/15 | 15/15 |
| [9](https://doi.org/10.1371/journal.pcbi.0030204.g009) 舒张末压 | 0.1704 mmHg | 10/10 | 8/10 |

[原刊 PDF](https://journals.plos.org/ploscompbiol/article/file?id=10.1371/journal.pcbi.0030204&type=printable) 第 4、13 页的[像素位置与换算读数](readings.csv)在计算之前固定。[逐点表](evidence/comparison.csv)中的正偏差表示计算值较大。图 3 按静脉压对离散终点作分段线性插值，读数限定在可区分全部六条曲线的区间。图 8 图注引用图 5，附件 `plot_fluid_withdrawal_and_reinfusion.m` 第 67–91 行使用图 4 同一次模拟的前 45 秒。本次按该脚本比较实线。虚线为当前状态代入离散映射一次的预测值。

**两个方向问题。** [2019 年正式更正](https://pmc.ncbi.nlm.nih.gov/articles/PMC6590780/)涉及被动充盈式 9 的 $k_3$ 正号。另有一个未列在该更正中的差异，正文式 20、24 的动脉平衡方向与附件相反。附件第 76、87 行和流量定义支持 $\dot V_a=I_{CO}-I_C$，$\dot V_v=-\dot V_a+I_{\mathrm{external}}$。关泵时这个方向会使正的动静脉压差衰减。[符号测试](../../../tests/test_meanloop.cpp)还验证了外部流量只直接作用于静脉。详见[来源核对](protocol.md)。

**附件参数的闭环时程。** 作者从 4825 mL 开始，600 至 1600 秒匀速减少 1000 mL，2000 至 3000 秒等速补回。按 0.1 s 输出，模型的最低动脉压 54.1620 mmHg 出现在 1603.5 s，晚于停止减量 3.5 s。这说明用阶段末压力代表最低压力会低估这次模拟的降幅。数值来自独立前向计算。

| 时间 s | 总量 mL | 动脉压 mmHg | 静脉压 mmHg | 心率 bpm | 心输出量 mL/s |
|---:|---:|---:|---:|---:|---:|
| 600 | 4825 | 69.9772 | 8.5097 | 110.146 | 46.0285 |
| 1600 | 3825 | 54.2672 | 1.6388 | 170.956 | 25.6705 |
| 2000 | 3825 | 54.7043 | 1.6515 | 172.061 | 25.9651 |
| 3600 | 4825 | 69.9772 | 8.5097 | 110.146 | 46.0285 |

[降维参考解](reference.py)以动脉压替代动脉容积，利用总量守恒消去静脉容积，单独实现充盈分支和反馈源项。对全部 306 个终点及图 4 每一秒的 3601 行均比较 12 个通道。RK4 的 0.05 s 与 0.025 s 两个步长对照 DOP853，图 4 动脉压最大绝对误差分别为 $9.59\times10^{-7}$ 和 $5.77\times10^{-8}$ mmHg。最初 45 秒另按 0.1 秒细查，结果为 $1.19\times10^{-6}$ 与 $7.13\times10^{-8}$ mmHg。两组时程的逐步总量核算最大误差为 $6.36\times10^{-10}$ mL。[完整误差及峰值行号](evidence/results.json)使用从 0 开始的对照行号。

用附件自带的 18 个已数字化点对 $P(V)=P_0\operatorname{expm1}[k(V-V_0)]$ 做独立最小二乘拟合，三参数相对差最大 $1.88\times10^{-8}$，0 至 50 mL 每隔 0.1 mL 检查，曲线最大差 $2.60\times10^{-8}$ mmHg。图 9 读数针对拟合曲线。参数舍入使 45、50 mL 的读图偏差增至 0.288、0.648 mmHg。拟合结果没有回填仿真。

## 稳态方程与低容量边界

[直接求解器](../../../experimental/zencur-meanloop/equilibrium.hpp)适用于外部流量和再充盈均为零的情形。固定交感效应量 $S=s$，记 $T$ 为总容量，$u=ED-ES$，$f$ 为每秒心拍数，$R$ 为外周阻力，$A=4$ 和 $C_v$ 为两处顺应性。流量平衡与容量约束给出

$$
P_a-P_v=Rfu,\qquad P_v=\frac{T-(3800-400s)-ARfu}{A+C_v}.
$$

当 $T\le3800-400s$ 时，充盈阀可保持关闭，$ED=ES=V_0$，$P_a=P_v$。固定 $s=0.5$ 的零输出界限是 **3600 mL**。图 3 的全网格中，3000 至 3600 mL 共 42 例落在这条分支，其中 36 例出现负压，最低 −5.2124 mmHg。它们处于线性顺应性模型的外推区间。将压力强制截成零会改变平衡方程。本次保留原值并标出边界。

对于正的超额容量，令 $h=1-\exp[-k(P_0+P_v)(1/f-4/15)/R_{\mathrm{valve}}]$。由充盈不动点反解

$$
z=\frac{P_v}{P_0}+\left(1+\frac{P_v}{P_0}\right)\frac{\operatorname{expm1}(-ku)}{h},\qquad
a=ES-V_0=\frac{\log(1+z)}{k}.
$$

在 $0\le u\le[T-(3800-400s)]/(ARf)$ 上二分。可行点须有 $z\ge0$。记 $G=P_a-P(ED)$，$W$ 为收缩功系数，另一约束是 $(G-W)u\le Wa$。到达界限时，要么 $a=0$，要么射血功达到平衡。开启反馈时再对 $s\in[0,1]$ 二分，令效应量变化率为零。最后代回原始微分方程，拒绝任一状态残差超限的结果。

- [附件参数的 614 行](evidence/text_s1-equilibrium.csv)中，导数的最大绝对数值为 $1.94\times10^{-13}$ 以内。306 个固定 $S$ 稳态和细步长 600 s 终点的每搏量最大差 $1.19\times10^{-12}$ mL。两个闭环基准与相应时刻的动脉压最大差 $5.12\times10^{-12}$ mmHg。另存[舍入参数组](evidence/table-equilibrium.csv)。
- 额外的 306 个闭环点中，零输出共 30 例。闭环点的方程残差和两个终点的对照无法证明其他工况的唯一性或动态稳定性。该网格属项目扩展，未计入原图成绩。
- 本机 macOS arm64、Release、输出重定向到空设备，每条命令先预热一次，再交替运行五次，含启动和 CSV 格式化。`equilibrium text_s1` 求 614 个点的中位用时 36.3 ms。`starling text_s1 40` 求 306 个 600 s 终点用时 1.272 s。两者输出集合不同。需要研究时间过程时仍须积分。

## 重算与查看

在同一终端使用上文的 `D`、`X`。复算依赖 Python 3、NumPy、SciPy。生成本地对照页时，程序先检查归档，再运行前向模型并核对每个图形读数。无需下载附件。页面在当前图的单位下显示有符号偏差，可在两组参数间切换并导出 CSV。

```sh
python3 -B "$D/report.py" "$X" build-mean/zenker.html
```

完整复算还要[作者原始附件](https://journals.plos.org/ploscompbiol/article/file?id=10.1371%2Fjournal.pcbi.0030204.sd001&type=supplementary)。将原样保存的压缩包路径传给 `verify.py`。检查大小与 SHA-256 后仅读取指定的 MAT 和 CSV。作者代码受其附带许可约束，此仓库不分发附件，也不执行其中的脚本。重新读图还用到 pypdf 和 Pillow。输出路径均须为新路径。

```sh
python3 -B "$D/verify.py" "$X" /path/to/text-s1.gz build-mean/run
python3 -B "$D/audit.py" build-mean/run/evidence --exe "$X"
python3 -B "$D/digitize.py" /path/to/article.pdf build-mean/readings.csv
```

`verify.py` 在 `raw/` 下保留两种参数、两种步长的时程与直接求解结果，在 `evidence/` 下保存对照。可选的 `test_report.py` 需要 Playwright 与 Chromium，支持环境变量 `EON_CHROMIUM` 指定浏览器路径。四种屏宽各测试 84 个视图，并检查键盘选点、超差标记和 CSV 内容。

**归属。** 读图数据由 S. Zenker、J. Rubin 与 G. Clermont 的 [PLOS Computational Biology 论文](https://doi.org/10.1371/journal.pcbi.0030204)图 3、4、8、9 数字化并换算坐标，原文采用 CC BY 许可。独立重算与直接求根的结果由本项目生成。
