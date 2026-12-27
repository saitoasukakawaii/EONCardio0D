# 几何狭窄、冠脉层和时间网格

以 [Drost 与 Drost 2025，图 4、图 5、附录 B 和 C](https://doi.org/10.1007/s13239-024-00765-8) 的冠脉 0D 回路为例。四个[可运行配置](../validation/literature-refresh/cabg2025/compact/)采用 [Avanzolini 1988](https://pubmed.ncbi.nlm.nih.gov/3346090/) 的双心室和体肺循环，加入一条左室游离壁回路。图中未给定的狭窄长度、阻抗与参考压采用[单列的假设](../validation/literature-refresh/cabg2025/protocol.md)。这条回路用来比较方程与已发表的计算结果，不能据此判断个体的桥血管通畅性。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-cardio0d eon-trace
D=validation/literature-refresh/cabg2025
build/eon-cardio0d "$D/compact/level_75.json" --out build/coronary --diagnostics --energy --pv-work
```

本例在 0.89 s 一拍的时钟上，`Q_Zpa` 为冠脉入口流量，`Q_Zpv` 为静脉回流，`Q_Endo.in`、`Q_Endo.mid`、`Q_Endo.out` 分别为内层三段流量。瞬时值可因储血而不同。用 JSON 的 `diagnostics.branch_transport` 中各支路 `net_ml` 除以周期比较末拍均流。该例在第 28 拍收敛，入口约 1.22691 mL/s。改动参数后需重新判断收敛。图形工作台在「冠脉三层 · 75% 缩径（条件重建）」中提供同一配置。

## 几何狭窄

```yaml
- type: Stenosis
  name: Zpa
  from: AO
  to: PenA
  diameter_m: 0.0045
  diameter_reduction: 0.75
  length_m: 0.0121
  density_kg_m3: 1060
  viscosity_pa_s: 0.0035
  R_series: 3.744302725535505
  Qinit: 0.49694226951264286
```

`diameter_m` 是上游直径 $D_0$，`diameter_reduction` 是直径减少比例 $s$，严格在 0 和 1 之间。圆截面上 $D_s=(1-s)D_0$，$A_s/A_0=(1-s)^2$。例如 0.75 对应喉部直径 1.125 mm，剩余面积 6.25%。`length_m` 是狭窄段有效长度 $\ell_s$。无狭窄的图 5 旁路直接使用特性阻抗 `R`，完全阻塞需另行处理通路。

[Drost 式 (3)](https://doi.org/10.1007/s13239-024-00765-8) 的正流参数按 SI 制求得。$K_t=1.52$，$K_u=1.2$，$\rho$ 为密度，$\mu$ 为动力黏度。

$$
 K_v=32\,\frac{0.83\ell_s+1.64D_s}{D_0}\left(\frac{A_0}{A_s}\right)^2,\qquad
 R=\frac{4K_v\mu}{\pi D_0^3},\quad
 K=\frac{\rho K_t}{2 A_0^2}\left(\frac{A_0}{A_s}-1\right)^2,\quad
 L=\frac{\rho K_u\ell_s}{A_0}.
$$

[换算代码](../include/eoncardio0d/stenosis.hpp)将 $R,L$ 除以 $133.322\times10^6$，$K$ 除以 $133.322\times10^{12}$，得到以 mmHg、mL、s 为单位的系数。`R_series` 是可选的非负附加串联阻力，单位 mmHg·s/mL，换算之后相加。`Qinit` 为有符号初流，单位 mL/s。两者默认 0。展开后是已有的惯性支路，支持后向欧拉与 RK4。

$$
 p_{\rm from}-p_{\rm to}=(R+R_{\rm series})Q+K Q|Q|+L\dot Q .
$$

印刷式写作 $Q^2$，这里对反流采用奇函数扩展，正流部分保持一致，二次损耗功率正比于 $|Q|^3$。参见[冠脉狭窄压降式 (3)](https://onlinelibrary.wiley.com/doi/full/10.1002/cnm.3246)和 [Bessems 第 4 章](https://pure.tue.nl/ws/files/2221247/200711692.pdf#page=59)。[反流过零测试](../tests/test_stenosis.py)以 CGS 单位独立换算，按初始反向流动、过零及之后的解析分段解比较 RK4，并检查后向欧拉离散方程。

## 组织压及分层阻力

`CoronaryLayer` 需要 RK4。`from`、`to` 接血管储腔或压力边界，两者分别连接动脉和静脉侧。模块展开出 `.a`、`.v` 两储腔及 `.in`、`.mid`、`.out` 三条支路。内部节点不额外引出端口。

| 选择 | 字段及方程 |
|---|---|
| 四腔力学 | `heart` 指向 `MynardHeart`，同时给 `wall: LV`、`RV` 或 `septum`。沿用[四腔耦合的壁压与受压容积定义](../validation/mynard/beds.md) |
| 独立心室 | `ventricle` 指向 `Chamber`，激活函数为 `cosine`、`liang_ventricle` 或 `two_hill`。取外表面压力为零，用 $p_{\rm im}=d\,p_{\rm cav}+\alpha E(t)$ |
| 独立心室的源内阻 | 可成对给出 `outlet`、`R_source`。此时 $p_{\rm cav}=p_{\rm node}-R_{\rm source}Q_{\rm outlet}$。省略时直接用节点压力 |

同一层只能选一种外压来源。相对深度 `depth` 即 $d\in[0,1]$，`alpha` 单位 mL。`outlet` 必须是从指定心室指向血管储腔或压力边界的 `Valve`，其总阻力已包含源内阻，要求 $0<R_{\rm source}\le R_{\rm valve}$。校正仅用于计算组织压。`P_LV` 仍给出源内阻之前的心室节点压力。代数阀使用当前阶段的流量，惯性阀使用当前阶段满足单向约束的动量状态。

动、静脉侧分别用 $i=1,2$。`V1`、`V2` 同时给出初始与参考容积 $V_{i,\rm ref}$，`Ptm1`、`Ptm2` 为相应跨壁压。$C_i$ 单位 mL/mmHg。$V_i$ 必须保持为正，失去该条件时终止并报告层名。令 $a_i=(V_{i,\rm ref}/V_i)^2$。

$$
 p_i=p_{\rm im}+P_{{\rm tm},i}+\frac{V_i-V_{i,\rm ref}}{C_i},\qquad
 \dot V_1=Q_{\rm in}-Q_{\rm mid},\qquad
 \dot V_2=Q_{\rm mid}-Q_{\rm out}.
$$

`resistance: volume` 为默认。三段实际阻力依次为 `R1` 乘 $a_1$、`Rm` 乘 $0.75a_1+0.25a_2$、`R2` 乘 $a_2$。`resistance: fixed` 只将倍率固定为 1，仍计算组织压、跨壁压和动态容积。两种模式均在[当前 RK4 阶段求解](../src/coronary.cpp)。独立心室模型可用 [`--energy`](energy.md) 核对组织功和支路损耗。实验隐式网络尚未实现独立心室的冠脉驱动。

## 时间网格

```yaml
integrator: rk4
steps_per_cycle: 890
rk4_substeps: 8
```

`rk4_substeps` 仅用于 RK4，为正整数，省略为 1。常规每拍计算 `steps_per_cycle × rk4_substeps` 次 RK4，跨越规定波形折点时再切分。固定时长用 `total_steps` 替代 `steps_per_cycle`，抽样规则见[固定时长说明](fixed-duration.md)。C++ 的 `Network::step` 也遵守此设置。JSON 中的 `dt_s` 仍为外步时长，细分数大于 1 时另有 `rk4_substeps`。时钟精度无法区分子步时会报错。

- 各支路净量、正反向输运、边界交换和能量核算包含内部子步。`Mean_Q_*` 为整个输出区间的时长加权均流。
- 周期判据、采样峰值、`--pv-work` 的压力容积路径和 [`eon-trace phases`](trace-diagnostics.md) 使用各自能观察到的点。仅提高内部细分数无法消除这些量的欠采样误差。比较改动前后要保持输出网格一致，并用更密的输出检查峰值。
- [四档网格对照](../validation/literature-refresh/cabg2025/compact/check.csv)中，90% 组每拍 71,200 个积分步，输出 890 行。该组最初采用 120 拍上限时未收敛。保持阈值不变、增加拍数后在第 153 拍达标。以本例的子步数作为其他参数下的稳定性保证并不可靠。
