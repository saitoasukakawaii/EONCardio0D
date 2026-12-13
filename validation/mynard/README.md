# Mynard 四腔心与集总循环

[直接打开闭环 YAML](../../examples/mynard.yaml) · [分层冠脉、双入口肝床及通用床](beds.md) · [GUI 操作](../../gui/README.md#mynard-四腔耦合) · [七组结果](evidence.csv)

本例在纯 0D 负载上检查四腔相互作用和动态瓣膜。基准闭环在第 14 拍达到周期判据，心输出量 6.212 L/min。论文表 6 给出 6.2 L/min，但本例的体、肺动脉平均压分别低约 9.1 和 1.7 mmHg。原研究包含分布式血管和心室流出道，不能把这里的结果当作原文全循环复现。

## 如何运行

在 GUI 内选择 **Mynard · 四腔耦合**。中央模块的四条洋红虚线表示力学关系，蓝灰实线表示血流。选中心腔可编辑自由壁参数，选中中央模块可核对四腔角色。运行后在结果选择器中查看 `Ppc_Heart`、四个心腔的压力和容积、`Zeta_MV` 等瓣膜开度，或切到 P–V 环。Windows 便携包中还可用“打开”加载 `examples/mynard/` 下的其他三个 YAML。

[Windows x64 便携包](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49076748978/artifacts/16659714336) · [Windows 运行记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49076748978)。本版通过 9 项 CTest 和 10 项打包程序的 Chromium 测试。依次解压下载文件和其中的 `EONCardio0D-windows-x64.zip` 后运行 `EONCardio0D-GUI.exe`。GitHub Actions 的下载需要登录且有保留期限，过期后可从[后续构建](https://github.com/saitoasukakawaii/EONCardio0D/actions/workflows/windows.yml)获取新包。

从仓库根目录复算，C++ 依赖见[构建说明](../../README.md#快速开始)。Python 脚本只需要标准库与 PyYAML。

```bash
make -j4
build/eon-cardio0d examples/mynard.yaml --out results
python3 -m pip install PyYAML
python3 validation/mynard/check.py --exe build/eon-cardio0d
python3 validation/mynard/compare.py --exe build/eon-cardio0d --out results
python3 validation/mynard/test_beds.py --exe build/eon-cardio0d
python3 validation/mynard/test_coronary.py --exe build/eon-cardio0d --out results
make test
```

`compare.py` 写出每组输入、末拍波形和 `comparison.csv`。`test_coronary.py` 在指定输出目录时另存 `coronary.csv`。CLI 返回 2 表示到达最大拍数，保留的波形仍需检查收敛性。

## 参数出处与约定

- [Mynard 与 Smolich，2015](https://doi.org/10.1007/s10439-015-1313-8) 的[作者公开稿](https://hdl.handle.net/11343/58855)中，图 1 给出心脏相互作用，图 2 给出三种血管床，表 1 中 T5–T19 为这里使用的 0D 方程。表 3–4 给出四腔和瓣膜参数，表 5 给出总顺应性，表 6 的模型列用于下文对照。
- [2016 年正式勘误](https://doi.org/10.1007/s10439-016-1564-z)更正了表 3 的房室平面系数。默认左房 0.033、右房 0.050，两心室为 0。旧表的取值只用于 `old_table`。
- [Müller 等，2023，第 2.2.2 节](https://doi.org/10.3389/fphys.2023.1162391)用于交叉核对对侧心腔压力和双 Hill 舒张项。这里用对侧压力本身，舒张因子随时间衰减。
- 时间、容积、压强、流量依次用 s、mL、mmHg、mL/s。`Ks` 已乘表头的 $10^{-3}$，单位为 s/mL。`muAV` 按表中的 $\mathrm{g\,cm^{-7}\,s^{-1}}$ 输入，转换为 mmHg 单位时除以 1333.22。

### 四腔压力

`MynardHeart` 的 `la, lv, ra, rv` 关联四个不同的 `Chamber`，均设 `activation: mynard`。每腔只参与一组心脏耦合，不与 `Diaphragm` 重复叠加。节点储存真实的腔内容积。心包内其他组织容积 `Vextra` 只进入心包压力，计算流体守恒时不再计入。

令 $s=(t-t_{\mathrm{onset}})\bmod T$，$g_i=(s/\tau_i)^{m_i}$。自由壁弹性是

$$
h(s)=\frac{g_1}{(1+g_1)(1+g_2)},\qquad
E_{\mathrm{fw}}=E_p+E_a\frac{h(s)}{\max_{[0,T]}h}.
$$

`Ep` 为最小弹性，`Ea` 为最大与最小弹性的差，单位均为 mmHg/mL。归一化峰值在建网时由对数导数求得。`start`、`tau1`、`tau2` 用秒，改变心率后须检查起始相位和时间常数。

在心房对和心室对内分别计算 $E_{\mathrm{sep}}$。下式中 $i^*$ 是对侧同类心腔，$v(i)$ 是同侧心室。令 $q_i$ 为流出减流入，即 $-\dot V_i$，射血为正。T6 以心室容积变化表示房室平面运动。T8 的流量按串联源阻上的有符号净流量解释，充盈时允许为负。此处 $\mu$ 已换算单位。

$$
\begin{aligned}
P_{\mathrm{pc}} &= K_{\mathrm{pc}}\exp\left(\frac{\sum_i V_i + V_{\mathrm{extra}} - V_{\mathrm{pc0}}}{\Phi}\right),\\
E_{\mathrm{sep}} &= \kappa_L E_{\mathrm{fw},L} + \kappa_R E_{\mathrm{fw},R},\\
E_i &= \frac{E_{\mathrm{fw},i} E_{\mathrm{sep}}}{E_{\mathrm{fw},i}+E_{\mathrm{sep}}} - \mu_i q_{v(i)},\\
P_i &= P_{\mathrm{pc}} + E_i(V_i-V_{0,i})(1-K_{s,i}q_i) + \frac{E_i}{E_{\mathrm{sep}}}P_{i^*}.
\end{aligned}
$$

`Kpc` 为 0.5 mmHg，`Vpc0`、`Vextra`、`Phi` 分别为 641、222、40 mL。每个 RK4 子阶段在[四腔实现](../../src/mynard.cpp)中以 Newton 法同时求解所有耦合心腔的压力。惯性支路流量取当前阶段的状态，代数支路随试探压力重算，雅可比包含回流和房室平面反馈。压强残差上限为 $10^{-10}$ mmHg。

### 瓣膜

`MynardValve` 以开度 $\zeta$ 和流量 $Q$ 为状态。令 $\Delta p=1333.22(P_{\mathrm{from}}-P_{\mathrm{to}})$，压差使用 dyn/cm²，`rho` 用 g/cm³，`length` 用 cm，`Amin`、`Amax` 用 cm²，`Kvo`、`Kvc` 用 cm²/(dyn·s)。

$$
\begin{aligned}
A &= A_{\min}+(A_{\max}-A_{\min})\zeta,\\
\dot\zeta &=
\begin{cases}
K_{\mathrm{vo}}(1-\zeta)\Delta p & \Delta p\geq 0,\\
K_{\mathrm{vc}}\zeta\Delta p & \Delta p<0,
\end{cases}\\
\dot Q &= \frac{1}{\ell}\left(\frac{A\Delta p}{\rho}-\frac{Q|Q|}{2A}\right),\quad A>0.
\end{aligned}
$$

[RK4 实现](../../src/rk4.cpp)允许关瓣期短暂反流。零面积时流量为零。当 `Amin: 0` 且步末开度低于 $10^{-12}$ 时，将开度及流量归零。若步长与当前开闭速率绝对值之积超过 1.5，程序要求增加每拍步数。此保护不能替代步长敏感性检查。

### 外周负载与解释范围

心率 75 次/分，每拍 0.8 s。体动脉、体静脉、肺动脉、肺静脉的合计顺应性分别设成 1.7、146、6.7、15.8 mL/mmHg。用原文的 80、5、11、10 mmHg 初压得到各自初值。外周只计受压容积，基准总量 1543.7 mL 包括四腔，不能据此推断人体全血量。

体循环把参考总阻力 0.90 分为 0.89 的 `Bed` 与 0.01 的回流阻力，肺循环把 0.06 分为 0.05 和 0.01，单位 mmHg·s/mL。两床参考跨壁压为 80 和 11 mmHg，零流压设为 0。阻力拆分与零流压为简化假设。T16 的瞬时电导依赖压力，故实际周期平均压差与流量之比会偏离输入参考阻力。基准未另加肝床或冠脉支路，单列它们以免将体循环负载重复计入。

## 结果与核验

[计算版本 48f4ebf](https://github.com/saitoasukakawaii/EONCardio0D/tree/48f4ebf7333bd48668e762761a8bfc48f62d8157) · [Linux 运行记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49076749009) · [完整末拍波形](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49076749009/artifacts/16660656983) · [界面截图包](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49076749009/artifacts/16660741681)

下表以论文表 6 的模型输出为参照。差值为本例减文献值。SA 和 PA 分别是集总的体、肺动脉节点，只能近似对照原文的主动脉根部和肺动脉干。

| 指标 | 本例 | 论文模型 | 差值 |
|---|---:|---:|---:|
| 心输出量 (L/min) | 6.212 | 6.2 | +0.012 |
| 体动脉平均压 (mmHg) | 87.91 | 97 | −9.09 |
| 肺动脉平均压 (mmHg) | 13.27 | 15 | −1.73 |
| 左房平均压 (mmHg) | 8.22 | 8 | +0.22 |
| 右房平均压 (mmHg) | 4.27 | 4 | +0.27 |
| 左室最大容积 (mL) | 136.07 | 141 | −4.93 |
| 右室最大容积 (mL) | 155.85 | 156 | −0.15 |
| 左房最大容积 (mL) | 122.95 | 115 | +7.95 |
| 右房最大容积 (mL) | 106.12 | 110 | −3.88 |
| 左室射血分数 | 0.620 | 0.60 | +0.020 |
| 右室射血分数 | 0.537 | 0.53 | +0.007 |

### 逐项改变模型

每次只改变表中列出的一项，初始容积、心率和负载不变。回流峰值是 `return` 支路流入右房的瞬时最大流量。关闭房室平面效应后，回流峰值由 269.6 降至 161.2 mL/s，心输出量只降低 0.070 L/min。仅检查心输出量难以识别这一作用。

| [CSV](evidence.csv) 标识 | 改动 | 收敛拍数 | 心输出量 (L/min) | 回流峰值 (mL/s) |
|---|---|---:|---:|---:|
| `corrected` | 勘误后基准 | 14 | 6.211634 | 269.60 |
| `half_step` | 步长减半 | 14 | 6.211634 | 269.60 |
| `old_table` | 按未更正的表 3 | 15 | 6.198947 | 233.31 |
| `no_av_plane` | 两房 muAV 置零 | 15 | 6.141214 | 161.22 |
| `no_pericardium` | Kpc 置零 | 15 | 6.440370 | 297.57 |
| `rigid_septa` | 间隔系数均乘 10⁷，接近刚性极限 | 15 | 6.180195 | 237.41 |
| `no_source_resistance` | 四腔 Ks 置零 | 13 | 6.890848 | 416.98 |

`evidence.csv` 来自运行日志的 `SUMMARY` 行，常规指标最多保留九位小数。`net_AV`、`net_PV` 为跨主动脉瓣和肺动脉瓣每拍净流量积分，单位 mL。`mean_*` 与 `peak_Ppc` 单位 mmHg，`max_*` 心腔容积单位 mL。`EF_*` 按容积极差除以最大容积计算。`max_pressure_error`、`max_step_balance` 和 `drift` 分别是末拍最大压力重建差、相邻采样点的四腔最大单步守恒误差和全程最大容积漂移。

### 如何判断数值结果

1. [压力核验](check.py)在等容、改变预负荷、带流动三种工况下独立求双 Hill 峰值，直接求解成对的 2×2 线性方程。共核对 3 × 800 × 4 个压力值，最大差 $3.98\times 10^{-13}$ mmHg。带流动试验和闭环重建读取 C++ 输出的容积与流量，因此核验的是本构关系。
2. [原生测试](../../tests/test_cardio.cpp)对固定压差下的全开流量双曲正切解、开度上升和下降的指数解各检查 2000 步。另检查关瓣流向和非法初始状态。
3. [闭环核验](compare.py)用每步 RK4 加权平均流量 `Mean_Q_*` 验证容积变化，用瞬时流量 `Q_*` 重建压力。基准末拍的四腔最大单步容积误差为 $1.42\times10^{-14}$ mL，全程最大血量漂移为 $2.05\times10^{-11}$ mL。主动脉和肺动脉瓣净流量积分分别为 82.8218、82.8134 mL，末拍两者仍相差 0.0084 mL。
4. 相邻两拍按同相位比较。每通道最大绝对差除以当拍绝对峰值与 1 中的较大值，然后取所有通道最大值。基准第 14 拍为 $9.59\times10^{-5}$，小于 $10^{-4}$。将步长从 0.08 ms 改为 0.04 ms，两组均在第 14 拍停止。按相同相位对齐后，左室压力、左室容积和主动脉瓣流量的平均绝对差分别为 $1.11\times10^{-7}$ mmHg、$6.78\times10^{-7}$ mL 和 $1.06\times10^{-6}$ mL/s。此比较仅反映这组输入对步长的敏感性。
5. [其他集总元件](beds.md)的通用床和双入口肝床稳态流量分别为 10 和 15 mL/s。冠脉的静态解析试验覆盖左室壁、右室壁和室间隔的压力驱动，动态试验检查左室三层冠脉及其与体循环汇合处的容积守恒。
