# 双心室闭环、冠脉分层灌注与旁路流量指标

**证据边界**　这里检验方程、数值实现及从论文插图恢复的计算曲线。未取得 Drost 作者的完整输入和 OpenModelica 模型。图 13 下排的结果依赖几何、阻抗、参考跨壁压等假设。禁止据此评估个人的旁路通畅性或决定治疗。项目既有的验证等级和阈值保持原样。

[核对方案与事后补充](protocol.md)　·　[冠脉方程、字段与限制](../../../docs/coronary.md)　·　[相位积分接口](../../../docs/trace-diagnostics.md)　·　[可运行的四档模型](compact/)

## 快速运行

从项目根目录执行。使用有解析器的常规构建。离线核对只需要构建产物和 Python 3.10+ 标准库。输出写入单独的目录，避免覆盖输入 JSON。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target eon-cardio0d eon-trace
D=validation/literature-refresh/cabg2025
E=build/eon-cardio0d
T=build/eon-trace
F=build/cabg
mkdir -p "$F"
"$E" "$D/avanzolini1988.yaml" --out "$F" --energy
"$E" "$D/compact/level_75.json" --out "$F" --diagnostics --energy
python3 -B "$D/audit_cabg.py" --exe "$E" --trace "$T" --full
python3 -B "$D/report.py" --out "$F/对照.html"
```

`ctest --test-dir build -R cardio_cabg --output-on-failure` 运行短版，复算基础回路、图示指标、50% 紧凑算例并核对存档及预期差异。`--full` 还重跑其余紧凑算例、75% 换压及 90% 固定阻力的预期失败。通过回归表示结果和已知偏差可重现。

生成的对照页包含五种视图。选择缩径档位后可将模型波形、图示点和配置导出到本机。浏览器检查可选装 Playwright，再执行 `python3 -B "$D/test_report.py" "$F/对照.html" --chromium /path/to/chromium`。检查使用离线浏览器。

## 图 13 下排的纯 0D 对照

[Sita Drost 与 Cornelis J. Drost，2025](https://doi.org/10.1007/s13239-024-00765-8) 的图 4、5 和附录 C 描述了一条从主动脉到体静脉的左室游离壁回路。`Zpa` 对应冠脉入口。表 4 指定的心输出量占比 2.54% 和内外层流量比 1.24 用于无狭窄标定，随后锁定三层阻力。阻力分配和穿透支路顺应性比例参照 [Mynard 等，2014](https://doi.org/10.1152/ajpheart.00603.2013)。主试验借用表 2 的 LM-1 尺度，参考直径 4.5 mm、有效长度 12.1 mm。原文没有明确指定这些数值供纯 0D 试验使用。相位原点不平移。

| 直径减少 | 图示均流 mL/s | 模型均流 mL/s | 均流相对差 | 流量 RMS 差 / 图示极差 | 内层 / 外层 | 收敛拍数 |
|---|---:|---:|---:|---:|---:|---:|
| [0%](compact/level_0.json) | 1.83815 | 1.89469 | +3.08% | 4.73% | 1.240 | 24 |
| [50%](compact/level_50.json) | 1.77877 | 1.82248 | +2.46% | 4.45% | 1.228 | 24 |
| [75%](compact/level_75.json) | 1.23612 | 1.22691 | −0.75% | 4.01% | 1.097 | 28 |
| [90%](compact/level_90.json) | 0.19837 | 0.18135 | −8.58% | **15.78%** | 0.289 | 153 |

- [主结果](loop/summary.csv) 取 `primary`。均流 4/4 和波形 3/4 满足各自 10% 参考线。图示均流在实际流量支持区间约 889 ms 上积分，模型用完整 890 ms 周期的分支输运量除以时长。RMS 差在共同时间上对分段线性差的平方积分，除以图示峰谷差。保留原始幅度。图中只给出一条下排主动脉压，条件对应无狭窄算例的 RMS 差为 1.095 mmHg。
- [离散误差](loop/grid.csv) 与 [拍数上限](loop/short.csv) 单列。90% 算例第 120 拍收敛残差为 1.43×10⁻⁶，延长到 153 拍才满足 10⁻⁷。粗细网格收敛均流相差约 3.6×10⁻¹⁰ mL/s，远小于图示差值。波形存档每 1 ms 一行，第 0 点取收敛末点。表中 RMS 用内部网格。`compact` 将每步 RK4 子步数设为 4、4、8、80，保留每拍 890 行。与全分辨率的[逐点和输运量核对](compact/check.csv)另存。
- [独立首拍检查](loop/reference.csv) 从相同初值用压力及跨壁压坐标、CGS 狭窄系数和 Radau 积分，每 1 ms 比对。四级 × 两档网格 × 51 项均在限内。仅检验实现。独立计算的假设和标定量相同。
- [固定微循环阻力](loop/rejected.csv) 另行标定。75% 时均流和波形均超限。90% 时内层静脉有效容积于第 4 拍降至零，两个网格均拒绝继续。独立 [LSODA 与 Radau](loop/event.csv) 定位在 2.9513489144 s，[最细步长的拒绝区间](loop/bracket.csv) 为 2.9513375 至 2.9513500 s。未裁剪容积或补造收敛波形。
- [事后改动](sensitivity/summary.csv) 覆盖 8 组假设。90% 时把有效长度分别缩短、增加一半，均流差变为 +29.81% 和 −30.20%。用 [50% 对 0% 的均流比](sensitivity/length.csv) 求得 7.3376 mm 后，90% 的均流和波形差仍为 +19.47% 和 36.25%。改用零参考跨壁压时 90% 的波形差降到 5.40%，但这是看过目标后的探索。两组首次达到拍数上限的记录见 [limits.csv](sensitivity/limits.csv)。

### 哪部分误差最大

[误差分解](loop/residuals.csv) 使用相同的图示时间窗和完整积分网格。记两条线性插值曲线的时间均值、标准差和标准化曲线为 μ、σ、z。均方差等于 (μ₁−μ₂)²、(σ₁−σ₂)² 和 σ₁σ₂ mean[(z₁−z₂)²] 之和。表中另按图示分界计算收缩期的平方误差占比、两期各自的有符号体积差及最大绝对流量差所在的时刻。

90% 时均值差贡献 93.80% 的均方差。两期累积量分别少 0.00697 和 0.00817 mL。在 75% 时，均值项只占 4.37%，两期偏差分别为 −0.01582 和 +0.00766 mL，部分抵消。该事后诊断描述输出差异，不能确定其参数来源，也不改变前述判定。

## 图示指标与压力替换

[图 10 和图 13 下排](figure/) 共提取 8,056 个流量边界点，图 13 [上排](upper/) 另有 2,969 点。各组黑色路径与红蓝填充的公共段积分均在预设差限内。分界取红蓝交界的中点，另列 [±10 ms 和补齐周期](metrics/sensitivity.csv)。计算均流和 PI 使用有符号流量，D/S、DF 和 DRI 先对流量取绝对值并在过零处拆段。[图 10 的标注](metrics/fig10.csv) 为多尺度模型。24 个直接流量指标均达工程差限，其中 22 个落在末位半单位内。近端 0% 和远端 75% 的 D/S 分别为 3.14988 对 3.2、1.45509 对 1.4。另有 8 个 DRI 在共用图 13 上排压力的条件下落入显示区间。

[附录 C 换压](clamp/summary.csv) 用规定压力库代替整个主动脉储腔，计入边界交换量。用本模型主动脉压回放时，四级流量 RMS 差均低于各自原极差的 0.004%。换用图 13 左上压力后，对右上曲线分别除以各自均值比较，形状差为 21.71%、27.53%、138.90%、29.40%。75% 目标极差很小，需同时查看有量纲误差。原作者压力替换接口未知，上排量测点为 LITA 远端，灌注范围与下排可能不同。这一实现不能确认其关于换压的描述。[上排与图 10 远端](clamp/upper_vs_distal.csv) 的 RMS 差最大约为极差的 0.262%，两者不重复计为独立验证。

## Avanzolini 基础循环

[Avanzolini 等，1988](https://pubmed.ncbi.nlm.nih.gov/3346090/) 的表 I 至 III 给出 12 个状态、双室压力源和两拍算例。用 [2 ms RK4](avanzolini1988.yaml) 计算至 1.6 s，[30 个终点量](base/table3.csv) 中有 29 个满足 0.1% 的工程差限，9 个在印刷末位半单位内。DX2 为 −5.45345，原表 −5.4654。导数由末状态代入表 I 计算。0.25 ms 网格对独立 DOP853 的[最大缩放终点差](base/convergence.csv) 为 7.28×10⁻⁸。

[初值区间的 4,096 个角点](base/rounding.csv)、π 精度及单精度向量试验均未覆盖原表 DX2。按[方案第十节](protocol.md)的两条动量方程约束显示区间，终点总储量下界比精确印刷初值高约 0.00624 mL。允许初值本身有印刷误差后，该必要条件不再构成冲突。未确定作者实际内部精度。

在 1.6 s 将外周阻力 R3 加倍并连续传递状态。[40 拍后](base/peripheral_step.csv) 平均主动脉压、脉压、右室每搏量相对第二拍分别变化 +35.76%、−20.54%、−28.28%。按文中约 +36%、−25%、−25% 加减 3 个百分点计，仅平均压满足。

## 从原始输入重算

使用上面的 `D E T F` 变量。生成存档所用的环境为 Python 3.12、NumPy 2.5.5、SciPy 1.18.1、PyYAML 6.0.5，提取图形另用 pypdf 6.21.4。将 `PAPER` 指向[固定版本的 PDF](https://pmc-oa-opendata.s3.amazonaws.com/PMC11933184.1/PMC11933184.1.pdf)，脚本首先核对摘要。先比较提取结果，再运行读取本目录图示 CSV 的脚本。不同的求解库或平台可能改变末位。

```sh
python3 -B "$D/extract.py" "$PAPER" --out "$F/figure" --upper-out "$F/upper"
diff -qr "$D/figure" "$F/figure" && diff -qr "$D/upper" "$F/upper"
python3 -B "$D/avanzolini.py" --exe "$E" --out "$F/base"
python3 -B "$D/rounding.py" --folder "$F/base"
python3 -B "$D/metrics.py" --trace "$T" --in-dir "$F/figure" --random 512 --out "$F/metrics"
python3 -B "$D/reconstruct.py" --exe "$E" --trace "$T" --out "$F/loop"
python3 -B "$D/reference.py" --exe "$E" --input "$F/loop/cases" --out "$F/loop/reference.csv"
python3 -B "$D/collapse.py" --exe "$E" --folder "$F/loop"
python3 -B "$D/compact.py" --exe "$E" --source "$F/loop" --out "$F/compact"
python3 -B "$D/sensitivity.py" --exe "$E" --trace "$T" --out "$F/sensitivity"
python3 -B "$D/clamp.py" --exe "$E" --trace "$T" --out "$F/clamp"
```

图 10 和 13 的曲线数据依据 Sita Drost 与 Cornelis J. Drost 的 [Flow-Based Coronary Artery Bypass Graft Patency Metrics](https://doi.org/10.1007/s13239-024-00765-8) 重新标定、分相并转换为 CSV，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。坐标读取、模型选择和重绘由本项目负责。两篇论文原文均未打包。
