# 固定时长模拟与解析压力律

当循环和呼吸的周期不同、需要观察初态过渡或要按某个程序的时标输出时，按绝对时间推进。普通周期求解仍按相邻两拍比较。两种设置都能使用[周期边界](periodic-boundaries.md)。完整的[Fontan 运动示例](../validation/literature-refresh/kung2014/source_A1.yaml)使用 17 个节点、22 条支路，配置文件直接由通用命令行读取。

```sh
D=validation/literature-refresh/kung2014
build/eon-cardio0d "$D/source_A1.yaml" --out results/kung-A1
```

## 一次性输入

在 `boundaries` 的单条波形上指定 `clock: absolute`，时间从模拟起点算起，跨拍或跨瞬态分段时不重置。起始时间可以大于零，首尾数值可以不同。采样范围外保持最近端点的数值，因此仅在指定时段生效的脉冲应以零开始、以零结束。省略 `clock` 或使用 `periodic` 保留原周期规则。两种波形可以在不同端口同时使用。周期求解和 RCR 周期初值拒绝绝对时间波形。

在[Thiel 2026 合成算例](../validation/literature-refresh/thiel2026/bolus.json)中，SVN 在第 50 秒开始接收一次 150 mL 的正向输入。执行 `build/eon-cardio0d validation/literature-refresh/thiel2026/bolus.json --energy --out results/bolus` 可查看全程净输入和能量收支。命令行及 C++ 支持此时钟，画布的波形编辑器只支持周期波形。

固定时长及袖带摘要的 `absolute_inputs` 对每条绝对时间流量波形分别列出正向、反向输运量的幅值、指定净量和积分得到的净量，单位均为 mL。积分范围包括最后一个抽样点之后的时段。`transfer` 沿支路方向计量，内部输运不会增加总血量。后向欧拉逐段积分线性的 `transfer` 与绝对时间 `injection`，对 `flow` 及周期 `injection` 采用子步右端值。RK4 采用各阶段加权值。

混合型心腔 `mixed_cosine` 和 `cosine_exp` 可设置 `Pdiastolic`（mmHg，默认 0）。它随静息权重 `1 − a` 缩放，`Pext` 则始终生效。令 `v = V − V0`，压力为 `Pext + a Ees v + (1 − a) [A expm1(B v) + Pdiastolic]`，被动储能按同一压力律从 `V0` 积分。

## 时间和抽样

以下可保存成 `filling.yaml`。入口流量为 3 mL/s，容积从 10 mL 增加，外压每 2 秒变化一周。末次抽样为 1.1875 s，此时容积为 13.5625 mL。总时长为 1.25 s，完整计算的末态容积为 13.75 mL。摘要中的外部净输入为 3.75 mL。

```yaml
hr: 60
integrator: rk4
duration_s: 1.25
total_steps: 20
sample_every: 5
first_sample: 4
modules:
- {type: Junction, name: inlet, Qsource: 3}
- {type: R, name: path, from: inlet, to: tank, R: 2}
- {type: C, name: tank, C: 1, Vinit: 10, Pext: -2, Pext_amp: -4, Pext_period_s: 2}
```

| 字段 | 含义 |
|---|---|
| `hr` | 心率，bpm。决定心腔和周期边界的基本周期 |
| `duration_s` | 有限正数，单位 s，与 `total_steps` 同时指定 |
| `total_steps` | 正整数，等长外步数。每步为 `duration_s / total_steps`。跨越周期边界折点时，内部会再分步 |
| `rk4_substeps` | 仅 `integrator: rk4` 可指定的正整数，默认 1。每个外步内部的等分数，与波形折点合并。[分步示例](coronary.md#时间网格) |
| `sample_every` | 正整数，输出步距，默认 1 |
| `first_sample` | 首次输出对应的接受步号，从 1 开始。默认等于输出步距，不能超出该步距或总步数 |

- 输出 `first_sample + k × sample_every` 对应的状态。`time_s` 为绝对时间，文件不含零时刻或另补的末行。`P_*`、`V_*`、`Q_*` 是采样时刻的管内压、容积和瞬时流量。`Mean_Q_*` 是上次采样到这次采样的时间加权平均，首行从零时刻开始。用区间长度乘以它，可还原该区间内的有符号输运量。
- 摘要的 `mode` 是 `time_course`。`duration_s`、`total_steps`、`boundary_net_ml`、`volume_initial_ml` 和 `volume_max_residual_ml` 覆盖全程，含最后一次输出后的微步。`samples` 与 `last_sample_s` 只描述写出的样本。没有周期收敛标志。后向欧拉和 RK4 均可固定时长运行，各模块仍受自身积分器条件约束。
- 不与 `Cuff`、周期计数、收敛阈值或周期误差范数混用。命令行的 `--cycles`、`--steps`、`--diagnostics`、`--pv-work`、`--rcr-periodic-init` 在此模式会报错。不能用单拍周期判据判断一次固定时长模拟是否已稳定。
- C++ 的 [stream_time_course](../include/eoncardio0d/transient.hpp) 接受 `Config::time_course` 和一个非空观察函数。回调内的 `qmean`、`qforward` 是输出区间的净平均流量和正向平均流量。返回值 `integration` 保留初态与真实末步。要在回调返回后继续使用样本，请自行复制。

## 三类解析压力律

单位为 mmHg、mL 和 s。令 $T=60/\mathrm{hr}$，$s=t\bmod T$，$x=V-V_0$。这些规律在每个 RK4 试算时刻直接求值，不对输出文件反插值。JSON 与 YAML 使用相同字段。下列字段目前适用于 CLI 和原生接口。

### 带独立周期的外压

在 `C` 和下面两种 `Chamber` 上可选 `Pext`，默认 0。使用周期变化时同时给出 `Pext_amp` 和正的 `Pext_period_s`，分别为有符号的峰值变化量 $D$ 与周期 $T_e$。

$$
P_e(t)=P_{\rm ext}+\tfrac{D}{2}\left(1-\cos(2\pi t/T_e)\right).
$$

`C` 的管内压为 $P_e+x/C$，切线为 $1/C$。若已知零时刻的管内压 $P_0$，则 `Vinit` 为 $V_0+C(P_0-P_{\rm ext})$。采用逐拍收敛模式时，$T/T_e$ 必须为正整数。呼吸跨多拍时应使用固定时长。这种 `C` 不能叠加 `beta`、黏性系数或同一节点上的周期 `reference`、`injection`。

### 傅里叶弹性

```yaml
- type: Chamber
  name: ventricle
  activation: fourier
  Ep: 0.2
  Ea: 1.5
  V0: 5
  Vinit: 75
  wave_period_s: 0.8
  harmonics: [[0.5, 0], [-0.4, 0.1]]
```

设 `harmonics` 第 $k$ 项为 $[a_k,b_k]$，从零阶开始。首项是 $[a_0,0]$，不再除以二。最多 64 对有限数值。以 `wave_period_s` 为 $T_w$，`cutoff_s` 为 $t_c$，默认一拍。

$$
E(s)=E_p+E_a\,\mathbf 1_{s\le t_c}
\sum_k\left[a_k\cos(2\pi k s/T_w)+b_k\sin(2\pi k s/T_w)\right],
\qquad P=P_e+E(s)x.
$$

切线为 $E$。若源系数写成复数乘以 $e^{i\theta}$ 后取实部，则这里的正弦系数取虚部的相反数。`V0` 表示回归的容积截距，可为负。实际容积仍受保护。`tangent` 默认为 `nonnegative`，负斜率会停止运行。`signed` 可显式保留文献中出现的负斜率，例如 [B6 试验](../validation/literature-refresh/kung2014/README.md#负弹性必须单列)。这项选择不会将负值截零。时间分辨率仍需独立检验，尤其是有截断或跨拍不连续时。

### 主动与被动压力相加

```yaml
- {type: Chamber, name: atrium, activation: additive_cosine,
   Ea: 1.3, A: 0.35, B: 0.225, V0: 15, Vinit: 20, start: 0.7, duration_s: 0.25}
```

`start` 为拍内开始时刻，模块内的 `duration_s` 为收缩持续时间 $d$，可跨过拍末。令 $u=(s-\mathrm{start})\bmod T$。当 $0\le u<d$，$a(u)=(1-\cos(2\pi u/d))/2$，其余时刻为零。

$$
P=P_e+E_a a(u)x+A\left(e^{Bx}-1\right),\qquad
\partial P/\partial V=E_a a(u)+ABe^{Bx}.
$$

被动压在收缩期间仍完整保留。$A$ 为 mmHg，$B$ 为 mL⁻¹，$E_a$ 为 mmHg/mL。`Ea`、`A`、`B` 和 $d$ 必须为正，`start` 应落在 $[0,T)$，$d\le T$。

## 惯性单向瓣的兼容选项

只有 RK4 的 `type: Valve` 且 `L > 0` 时可用 `contact`。省略或选择 `projected` 时，接受步把小于零的积分变量投影到零。`stage_only` 用于[作者数值程序的离散约定对照](../validation/literature-refresh/kung2014/source-results.md)，保留有符号的辅助坐标 $z$，在所有试算和输出时取 $Q=\max(0,z)$。关闭时若压差不利，导数为零。此后正压差须先抵消残留负值，可能推迟重新开启。这是离散算法的差异，不能解释成新的瓣膜物理参数。

`Raw_Q_*` 表示辅助积分坐标，允许为负。它从 `Qinit` 初始化，保存在 `State::motion` 末尾，按采用此选项的支路顺序排列。恢复时必须同时保存 `motion` 与 `q`。输运、守恒、正向流量和常规 `Q_*` 都使用非负物理流量。
