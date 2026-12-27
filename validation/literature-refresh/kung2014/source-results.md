# 通用 YAML 对照作者程序与公开模拟波形

[Kung 等 2014 年论文](https://doi.org/10.1115/1.4027271)给出两组示例体型、六档运动负荷。[作者 2018 年程序](https://doi.org/10.17632/r654xpb8n2.1)还能核对输入文件、存储状态、取样顺序和统计方法。我们用 EON 的 17 个节点和 22 条支路重新组装全部 12 例。两侧肺床分开，腔静脉汇合于零储量节点，腿静脉和房室瓣单向导通。运行 [A1 输入](source_A1.yaml)只需普通 `eon-cardio0d`。

**主要结果。** 沿用作者程序的离散约定，所有工况的 396 个通道检查均通过。按 MATLAB 中间文件的写出精度重建，另有 132/132 个通道与 [Clemson 公开的模拟波形](https://cecas.clemson.edu/ekung/tools.php)在工程误差限内。两项比较的参考输入和输出不同。均不检验临床预测能力。[原论文重建](README.md)的 108 项主分析、[历史专用实现](../../../experimental/kung/README.md)的结果和验收分类保持独立。

## 直接运行

在 EONCardio0D 根目录执行。脚本向新目录写入结果。

```sh
D=validation/literature-refresh/kung2014
# 只复核保存的比较结果，需要 Python 标准库
python3 -B "$D/source_audit.py"

# 实际计算 A1，无需 Python 依赖和外部数据
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-cardio0d --parallel 4
build/eon-cardio0d "$D/source_A1.yaml" --out results/kung-A1

# 以下脚本需要 NumPy 和 PyYAML。先生成四套共 48 个可单独运行的输入
python3 -B "$D/source_replay.py" --models-only --out results/kung-yaml
# 无需任何 ZIP，按归档参数重算默认和兼容两种阀门处理及表 3
python3 -B "$D/source_replay.py" --exe build/eon-cardio0d --out results/kung-native --jobs 2
python3 -B "$D/source_audit.py" results/kung-native/source.json
```

读取参考包时先校验 SHA-256，只读取固定名称的文件，不运行包内的程序。`--a` 和 `--b` 必须同时提供，指向[历史工作流的两个 ZIP](source-protocol.md)。它们包含旧计算输出，GitHub 的保留时间有限。`--waveforms` 使用独立的 [Clemson ZIP](https://cecas.clemson.edu/ekung/files/fontan_exercise.zip)，可在没有前两个包时单独运行。`--keep-csv` 另存整段输出，默认只保存新增对照所需的 EON 末窗和摘要。

```sh
# 完整的归档与公开波形比较。最后一项圆周率敏感性试验可选
python3 -B "$D/source_pi.py" results/kung-pi
python3 -B "$D/source_replay.py" --exe build/eon-cardio0d --jobs 3 \
  --a kung-reference-A.zip --b kung-reference-B.zip --waveforms fontan_exercise.zip \
  --pi-exe results/kung-pi/eon-test --out results/kung-reference
python3 -B "$D/source_audit.py" results/kung-reference/source.json

# 与论文主分析一起显示。kung-full 由 README 中的 verify.py 命令生成
python3 -B "$D/report.py" --results results/kung-full --archive fontan_exercise.zip \
  --source results/kung-reference --out results/kung-comparison.html
```

`source_pi.py` 需要 C++17 编译器和可通过 pkg-config 查找的 yaml-cpp、jsoncpp。它将诊断版源文件和程序写入独立目录。常规比较可以去掉这个命令与 `--pi-exe`。本地对照页包含参考样本，请勿将生成的原始文件和网页收入仓库。

## 归档结果揭示了什么

[追加方案](source-protocol.md)在读取原程序后确定。两套历史工作流都使用原程序生成参数，使用确定的文件单元和辅助导数槽运行 Fortran。此次读取原始文件、重算旧程序输出与专用实现的差值，复核了全部 396 个旧误差和限值。未在本机重新执行归档中的外部程序。

- 初态使用 21 个有物理含义的状态。血管以管内压给定，受胸压的部分先减去初始胸压，再乘顺应性转为储血量。两个心腔用原始容积。有电感的支路保留初流。输入未使用任何参考输出。
- [源参数重建](source_parameters.py)以作者 `ref_params.csv` 的 current 列为起点，保留作者的 5000 点腿阻搜索、九位小数文本和单精度字面量。12 × 63 个参数与旧工作流输入逐个相等。初值和缩放向量的绝对差均不超过 $5\times10^{-13}$。
- 论文与发布程序的输入有细小差别。例如静息尺度从 33 变为 32.998，肺阻公式的系数从 0.4329 变为 0.432919，心室傅里叶末项的实部从 −0.00013225 变为 −0.000039917。旧工作流保留了原始血管参数的更多位数。没有按参考输出调整这些量。
- 原程序每 50 次计算输出一次更新前的状态。600000 个微步后共有 12000 行，步号为 49、99、…、599999。单精度 `0.001/50` 转双精度后每步约 20.00000131 μs，首个输出约 0.98 ms，末次约 11.999980788 s。全部 33 列按这一时标直接对照。`P_ith` 由上腔静脉管内压减跨壁压得到，`E_sv` 由心室跨壁压除以超出容积截距的体积得到，肺流量为两肺入口之和。

| 普通 YAML 中的房室瓣 | 12 × 33 项 | 表 3 相对差 ≤ 5% | 表 3 印刷精度内 | 最大容积残差 mL |
|---|---:|---:|---:|---:|
| 默认投影 `projected` | 331/396 | 120/120 | 112/120 | 4.44×10⁻¹¹ 以下 |
| 保留积分坐标 `stage_only` | 396/396 | 120/120 | 112/120 | 3.67×10⁻¹¹ 以下 |

**仅用表 3 无法发现这处差异。** 默认规则在所有 12 例的房室瓣流量上均超出软件对照限值。A3 的最大流量差为 15.267 mL/s，限值为 0.0389256 mL/s。作者程序只在计算试算流量时截零，下一步仍从未投影的坐标开始。将这一条支路显式设置为 `stage_only` 后，最接近限值的通道是 A2 的腹主动脉压，最大差约 0.00493 mmHg，占限值 40.71%。对旧的高精度专用输出，最大流量差约 0.000552 mL/s。全部失败项与位置见[逐通道记录](evidence/source.json)的 `totals.projected.archive_failed` 与 `cases.*.modes.*.archive`。见[状态和恢复约定](../../../docs/fixed-duration.md)。

## 公开波形与输入文件精度

作者的 `calcPatient.m` 使用 `csvwrite` 写出中间量，`calcPatient1.m` 再读入并写初态。工作流中的 Octave 中间文件保留约 16 位有效数字。[MathWorks 文档](https://www.mathworks.com/help/matlab/ref/csvwrite.html)说明 MATLAB 这一接口至多写出五位有效数字。因此即使最终的 Fortran 文件有九位小数，也可能在上一步已经失去精度。本试验固定阀门、时钟和通道顺序，仅在对应的文件交接处改变精度。所有组都用末窗原始顺序比较，未搜索相位。

| 路径 | 公开通道通过数 | 舍入后与作者相同的数值 | 表 3 印刷精度内 | 主动脉瓣流量最差均方根差 mL/s |
|---|---:|---:|---:|---:|
| `full` · 历史工作流输入 | 19/132 | 85,391 / 305,492 | 112/120 | 11.0582 |
| `hr5` · 只把心率缩至五位有效数字 | 119/132 | 227,682 / 305,492 | 117/120 | 0.19970 |
| `csv5` · 按 MATLAB 写出中间参数和初态 | 132/132 | 305,400 / 305,492 | 117/120 | 0.00669 |
| `pi` · 在上一行基础上单独使用原程序 π | 132/132 | 305,469 / 305,492 | 117/120 | 0.00669 |

每个通道限值为 `max(0.001, 0.00012 × 参考绝对峰值)`，按各通道的原单位比较未舍入的输出。相同数值个数是另一个描述统计，先把 EON 输出按五位有效数字舍入。`csv5` 的 92 处差异有 17 处在胸腔压，16 处在主动脉瓣流量。另建的诊断程序使用 3.14159265，剩下的 23 处差异有 13 处在主动脉瓣流量。EON 日常运行保留双精度的 π。取样点接近并不能证实原始公开文件的生成环境。两套源路径各有合适的参考对象。

## 表 3 的三处剩余偏差

`PlotResults.m` 的 `sv/Vmax` 是行向量[矩阵右除](https://www.mathworks.com/help/matlab/ref/double.mrdivide.html)。设四段每搏量为 $s$，对应最大容积为 $v$，程序报告 $(s\cdot v)/(v\cdot v)$。沿用[历史评分脚本](../../../experimental/kung/score_table3.py)的分段与时间窗。公开模拟数据以此计算 EF，有 10/12 与印刷精度一致。原先的逐拍比值取平均得到 2/12，分别取均值再求比得到 3/12，见[主分析](README.md)。

| 工况与指标 | 论文 | 公开样本重算 | 通用 YAML 文件五位 | 印刷半末位 |
|---|---:|---:|---:|---:|
| A3 射血分数 | 0.620 | 0.620736 | 0.620735 | 0.0005 |
| A4 射血分数 | 0.661 | 0.661819 | 0.661817 | 0.0005 |
| B1 下腔流量 L/min | 2.73 | 2.735260 | 2.735260 | 0.005 |

四种输入/常量路径均达到 120/120 项的历史相对差阈值。五位文件路径的最大绝对相对差约 0.7811%。其中 12 项心率为输入，12 项氧提取量从 CO、体重和 MET 导出。此处按历史统计口径计数。主分析按 108 项绝对误差限计数，二者不能合并。B6 仍有[负弹性](README.md#负弹性必须单列)。

**来源与许可。** [source_inputs.json](source_inputs.json) 和 [source_A1.yaml](source_A1.yaml) 的数值源于 Ethan Kung 的 [2018 年发布包](https://doi.org/10.17632/r654xpb8n2.1)，适用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。转换包括字段命名、数值格式、复数至正弦余弦系数、管内压至储血量和通用支路连接。原包及两份历史 ZIP 的摘要见输入文件，原作者的代码、二进制与参考波形没有随本次修改再分发。
