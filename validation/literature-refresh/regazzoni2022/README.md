# Regazzoni 2022 的纯 0D 机械能核对

[Regazzoni 等，J. Comput. Phys. 457, 111083](https://doi.org/10.1016/j.jcp.2022.111083)的**图 4 可以还原正文四项日功，表 3 尚不能复现这些分项**。按图中时间积分为 182.520 kJ/日，按表中周期除同一积分则为 190.049 kJ/日。由图反推的输入能很好地重放该时间段，延长至稳定周期后右室日功仍有偏差。

范围限定在第 2.4、3.1、3.3 节的 0D 回路。无三维耦合、无个体数据。判据和未给定参数的处理见[事先记录的方案](protocol.md)。原有 [svZeroDSolver 双 Hill 算例](../../../examples/verified/regazzoni.yaml)保留为另一组软件参考。

## 直接运行

仓库根目录下执行。`--energy` 的[字段和适用范围](../../../docs/energy.md)包括 RK4、后向欧拉、波形折点及固定时间窗。下列四个 JSON 使用普通 CLI，不需要下载论文。

```sh
D=validation/literature-refresh/regazzoni2022
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-cardio0d eon-trace test_energy --parallel 4
build/test_energy
build/eon-cardio0d "$D/explore/inferred.json" --energy --out build/figure-window
build/eon-cardio0d "$D/steady/table_forward.json" --energy --pv-work --out build/steady
build/eon-cardio0d "$D/steady/table_literal.json" --energy --pv-work --out build/steady
build/eon-cardio0d "$D/steady/inferred.json" --energy --pv-work --out build/steady
python3 -B "$D/audit_regazzoni.py" --exe build/eon-cardio0d --trace build/eon-trace --full
```

[图示初态](explore/inferred.json)和[稳态估计组](steady/inferred.json)同名，运行时使用不同输出目录。四个瓣均展开为并联的 `_open`、`_leak` 两支。取式 (7) 的上游至下游为正向。正向配置的净流量为两者之和，字面配置为 `_leak` 减 `_open`。统计体积用 `Mean_Q_` 乘每步时长，避免将单向支路值当作净心输出量。

## 图形证据

[米兰理工公开库的出版版](https://re.public.polimi.it/handle/11311/1201855)第 14 页将描迹展开为填充轮廓。[预印本 I 第 17 页](https://arxiv.org/pdf/2011.15040#page=17)保留中心线。提取时核对 PDF 和图形对象指纹，检出两套完整且点坐标、颜色相同的路径，每条只保留一次。四个面板共 28 条曲线、23,352 对坐标。原坐标见 [figure/](figure/)，属于图形衍生数据。

- 以[预印本的刻度](figure/axes.csv)及[出版版的灰色刻度和边框](figure/publication.csv)分别还原图框，得 0.833300、0.833305 s，差 0.0054 ms。两者与表 3 的 0.800 s 均相差约 33 ms。834 个采样点覆盖 0 至 0.833000 s，间隔约 1 ms。图框不等于观测时长。
- 在出版版渲染图上，总主动、总耗散功率各有 [834/834 个点](figure/coverage.csv)在指定邻域内呈现预期色。只检查了这两条完整可辨的线。图例遮挡或虚线间隔使其他曲线不具备同等图像核对条件。
- [逐项积分](measurements/traces.csv)由 Python 与 C++ `eon-trace` 分别计算。上左图耗散取负，右下图列损耗幅值。图中储能存在负值，按相对量处理。比较变化时均减去各自首点，没有把起点当作零容积。
- [式 (13) 的逐点均方根差](measurements/balance.csv)为 0.006934 W，四腔主动功率之和及八个损耗分项之和的误差分别为 3.11 和 4.00 µW。净功率累计积分与实际储能变化的最大差为 0.001733 J。观测首末总机械能相差 +0.010024 J，未强制闭合。

| 日功，kJ/日 | 论文 | 观测时长 | 图框宽度 | 表 3 周期 |
|---|---:|---:|---:|---:|
| 合计 | 182.5 | 182.520 | 182.454 | 190.049 |
| 左室 | 155.9 | 155.908 | 155.852 | 162.339 |
| 右室 | 24.8 | 24.803 | 24.794 | 25.826 |
| 双房 | 1.8 | 1.809 | 1.809 | 1.884 |

[四项读数](measurements/daily.csv)以时间加权平均功率乘 86.4。后两列仅更换分母，未补点、未重采样。前一列可还原正文末位。后一列与正文的差异不能通过改变步长消除。

### 图中哪些量与表 3 不相容

对同一条惯性血管，$D=uRQ^2$，$K=uLQ^2/2$，其中 $u=133.322\times10^{-6}$。即使显示的动能零点有偏移，$K$ 对 $D$ 的斜率仍应为 $L/(2R)$，且与流量方向无关。对四条血管单独拟合截距和斜率，残差均方根均低于 $10^{-7}$ J。

| 分段 | 表中阻力 | 按该阻力的流量绝对值积分，mL | 表中 L/(2R)，ms | 图示斜率，ms | 若 L 不变的条件阻力 |
|---|---:|---:|---:|---:|---:|
| 体动脉 | 0.8 | 89.02 | 3.125 | 3.906 | 0.64000 |
| 体静脉 | 0.26 | 93.52 | 0.962 | 0.963 | 0.25966 |
| 肺动脉 | 0.1625 | 42.06 | 1.538 | 7.784 | 0.03212 |
| 肺静脉 | 0.1625 | 45.26 | 1.538 | 7.006 | 0.03568 |

[原始计算](measurements/vessels.csv)的阻力单位为 mmHg·s/mL。若整拍正向且闭合，积分极差应在 1 mL 内，实测为 51.45 mL。流量反向或未达周期会削弱这条判据，无法解释同段的动能与耗散斜率。仅由该斜率只能识别比值。另一篇[同一团队的预印本表 2](https://arxiv.org/pdf/2110.13212#page=11)列出体动脉 0.64、肺动脉 0.032、肺静脉 0.036，但体静脉为 0.32，且心腔参数不同。相似数值只提供背景，不能作为图 4 的生成记录。

## 方程复算

[loop.py](loop.py)实现独立的 12 个状态方程，并生成对应的 EON 网络。心腔取受压容积 $V-V_0$，血管取 $CP$，保留四条血管的惯性流量。左室参考容积以 10 mL 为原点，左室时序缺失时用右室值。表 3 的双房松弛时长按 0.68、0.64 s 原样输入。瓣膜以 $R_{\max}$ 泄漏支路并联正向阻力 $1/(1/R_{\min}-1/R_{\max})$ 实现分段等效阻力。表中 $R_{\min}=0.0075$，$R_{\max}=75000$。

### 探索一 · 只重放图示时段

[反推代码](infer.py)先观察整幅图，再固定 72 次/分的候选时钟。由主动功率与被动心腔储能变化率的比值，参考 $-\Pi_{\rm act}/\dot{\mathcal E}=E_{\rm act}/E_{\rm pass}$ 的平滑区段，选双室收缩、松弛占周期 0.34、0.17，双房从 0.80 周期开始，各占 0.17。小导数附近不适合直接取比值。这些比例为形状假设。

只把 0 至 0.55 s 的 551 个点交给参数估计。按各段动能与耗散的回归斜率、表中惯性条件估计阻力，假定四条血管正向。对各储腔取正根

$$
v_i(t)=\sqrt{v_i(0)^2+2[\mathcal E_i(t)-\mathcal E_i(0)]/(u E_{p,i})}.
$$

血管用 $E_{p,i}=1/C_i$。以八个初始被动压和共同延迟为未知数，用惯性支路动态压差及瓣膜压差作最小二乘。若瓣耗散低于或等于 50 µW，只有超过正向压差上界的部分进入残差，避免把很小的泄漏功率一律当成开阀。仅在拟合数据内做差分，不从后段取邻点。[估计结果](explore/inference.csv)为受压容积总和约 2998.76 mL，延迟 0.1104 ms，压差残差均方根 0.00233 mmHg。

- [连续推进](explore/prediction.csv)覆盖所有 834 个时刻，后 283 点不重启。按各自整条图线极差归一，后段的最大均方根误差为 0.349%。同图的信息已用于选时钟和时序，这个结果不能当作外部验证。
- [采样积分](explore/forward.csv)用 1 ms 的瞬时量，得到总日功 182.271 kJ，式 (22) 和峰谷压近似为 152.400、138.836 kJ。正文分别为 182.5、152.4、138.8。按 100 µs 的内部阶段另算，得到 182.283 kJ。它们仅将观测区间的平均功率换算为一天。
- [独立 DOP853 与 EON 对照](explore/steps.csv)在 50 µs 时，容积、压力、流量逐点最大差分别为 $5.64\times10^{-6}$ mL、$4.70\times10^{-6}$ mmHg、0.00105 mL/s。全窗储能增加约 0.00989 J，体静脉[容积上升](explore/volume.csv)约 5.95 mL。不能据一段读数假定所有分室都已稳定。

### 达到稳定周期的对照

[steady.py](steady.py)给每组相同的起始受压容积总和 3000 mL。每拍 4096、8192 步，最大相位误差连续两拍小于 $10^{-8}$ 后停止。总容积未报告。利用分段线性齐次性，对各初始受压容积及惯性流量乘同一系数 $\sqrt{182.5/W_{\rm base}}$ 并重算。参考容积保持不变。**182.5 是标定目标，不计入通过项。**

| 8192 步/拍 | 3000 mL 下总日功 | 标定后受压容积，mL | 净主动脉瓣流量，mL/拍 | 左室 | 右室 | 双房 | 两种压力近似 | 达标 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 正文目标 | — | — | — | 155.9 | 24.8 | 1.8 | 152.4 / 138.8 | — |
| [表 3，正向低阻](steady/table_forward.json) | 141.571 | 3406.17 | 80.58 | 133.78 | 48.94 | −0.22 | 132.98 / 122.62 | 0/5 |
| [按印刷次序，反向低阻](steady/table_literal.json) | 29.195 | 7500.62 | −73.33 | 46.98 | 101.87 | 33.65 | 13.36 / 13.97 | 0/5 |
| [图示参数候选](steady/inferred.json) | 170.710 | 3101.87 | 97.91 | 154.42 | 26.24 | 1.84 | 151.48 / 137.83 | 4/5 |

功均为 kJ/日。分项及近似公式使用标定后的轨迹。[详细判定](steady/daily.csv)采用 max(1%, 0.1 kJ/日)。字面次序导致反向净流，即使能量守恒也不能支持这种生理解释。表 3 与图形不相容的结论限于所列假设，不能确定作者实际运行的初值与参数。

[12 组记录](steady/history.csv)的储能变化与净功积分差均低于 $1.5\times10^{-10}$ J/拍，细化一倍后逐腔压容功与主动功的差也下降。按各自周期相位比较[归一化波形](steady/shape.csv)，总主动功率均方根差除以图示极差依次为 10.50%、24.03%、0.318%。[另从稳定末态启动 DOP853](steady/continuous.csv)再推进一拍，对照时包含剩余周期间漂移。三组最大压力差均低于 $2.2\times10^{-5}$ mmHg。

## 从原始文件复查

[出版版](https://re.public.polimi.it/retrieve/e0c31c12-3fb4-4599-e053-1705fe0aef77/1-s2.0-S0021999122001450-main.pdf)和[预印本](https://arxiv.org/pdf/2011.15040)按 SHA-256 核对。预印本为 `7222e0922a889541710f9a0fa7ac595bc2160c8f4a3bc7d65893d954dddd7f7a`。出版版与作者署名、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)许可见[方案](protocol.md)。仅将描迹转为表格、校准和衍生数值，PDF 未随库分发。

离线快速核对只需 Python 标准库及两个已构建工具。重新提取需要 pypdf 6.21.4、pypdfium2 5.13.0、Pillow 13.0.0。参数估计及独立积分使用 NumPy、SciPy。各脚本用 `--out` 写到新目录可保留原档。不同 BLAS、求解器版本或平台可能在浮点末位有差别，档案指纹只用于固定已审核的输入和参考输出。

```sh
# 接续上面的 D 和构建目录。提取步骤需要两份本地 PDF
python3 -B "$D/extract.py" part1.pdf published.pdf --out build/energy-figure
python3 -B "$D/measure.py" build/eon-trace --input build/energy-figure --out build/energy-readings
# 从库内已存中心线重算，结果写到构建区
python3 -B "$D/infer.py" build/eon-cardio0d --out build/energy-fit
python3 -B "$D/steady.py" build/eon-cardio0d --explore build/energy-fit --out build/energy-steady
python3 -B tests/test_energy_sources.py build/eon-cardio0d --count 256
```

## 离线查看

用储存的条件和当前求解器生成单文件交互对照。可逐点比较 28 条曲线、查看归一化误差与能量余差，导出 CSV。[隔膜试验](interfaces.md)是独立的工程运用，未纳入 Regazzoni 判据。

```sh
python3 -B "$D/report.py" build/energy.html --exe build/eon-cardio0d --trace build/eon-trace
# 选做，需 Playwright 与本地 Chromium
python3 -B "$D/test_report.py" build/energy.html --chrome /path/to/chrome
```
