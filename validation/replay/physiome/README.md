# Shi & Hose 2009 · Physiome 四腔心闭环

[运行用 YAML](shi_hose_2009.yaml) · [参考模型](https://models.physiomeproject.org/exposure/c49d416ae3a5132882e6ea7479ba50f5/ModelMain.cellml/view) · [24 个变量的误差](metrics.csv) · [四瓣净流量积分](valves.json) · [求解摘要](summary.json)

**通过公开模型的数值复现。** EONCardio0D 从 YAML 建立完整纯 0D 闭环，Physiome Model Repository（PMR）提供的 CellML 生成方程独立积分。共对齐 24 条波形，每条 40,000 点，并检查四瓣每搏净流量。全程不调整参数、不平移相位、不按输出校正初值。

该 CellML 实现属于 Shi 与 Hose 2009 年发布的简化模型。其说明引用了 [Korakianitis 与 Shi 的 2006 年心腔模型](https://doi.org/10.1016/j.medengphy.2005.10.004)、[瓣膜疾病研究](https://doi.org/10.1016/j.jbiomech.2005.06.016)及 [Shi 与 Korakianitis 的辅助泵研究](https://pubmed.ncbi.nlm.nih.gov/17181834/)。本例只验证此公开版本。这里的四个瓣均为单向平方根孔口，未复现论文中的瓣叶角运动、房室交界机械运动、病理瓣膜或辅助泵。不能用本例给这些原始工况签发通过结论。

## 运行

在仓库根目录按[构建说明](../../../README.md#快速开始)准备 C++ 依赖。普通算例运行只需前两行，模型也可通过 GUI 的打开文件功能导入。后两行运行含在线 PMR 对照的完整核验。

```bash
make -j4
build/eon-cardio0d validation/replay/physiome/shi_hose_2009.yaml --out results/shi
python3 -m pip install numpy==2.2.6 scipy==1.15.3
python3 validation/replay/physiome/compare.py --exe build/eon-cardio0d
```

Windows 下以包中的 `eon-cardio0d.exe` 路径替代上述 CLI。`compare.py` 可用 `--cfg` 指向同一份已验证 YAML 的发布副本。改变心率、每拍步数或生理参数后，固定的 PMR 对照及验收条件不再适用。

## 参考与映射

- 用户提供的 [PMR 曝光版本](https://models.physiomeproject.org/exposure/c49d416ae3a5132882e6ea7479ba50f5/ModelMain.cellml/view)指向 [shi_hose_2009 工作区 a679cdc2e974](https://models.physiomeproject.org/workspace/shi_hose_2009/@@file/a679cdc2e97429fb5280af8132c119758626c1f2/)。[来源核对日志](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079097076)记录了两者的对应关系。
- [reference.py](reference.py) 读取[该曝光版本生成的 Python 方程](https://models.physiomeproject.org/exposure/c49d416ae3a5132882e6ea7479ba50f5/ModelMain.cellml/@@cellml_codegen/Python/raw)，核对 SHA-256 `0ae89df12130d0a8027f4b700c17478b886ca2219866a651b410bb2b1e74e718`。严格匹配后只提取初始化、导数、代数输出三个函数。标量运算用于导数，向量输出使用 NumPy。下载失败或摘要改变将中止独立验算。
- PMR 的 14 个状态包括四腔容积、六路血管压力及四路惯性流量。`compare.py` 另取四腔压力、四个瓣膜流量和体肺静脉回流量。全部变量用时间 s、体积 mL、压强 mmHg、流量 mL/s 表示。EON 计算容积增量，PMR 保留原生压力状态。
- 心率 60 次/分。PMR 的 `Vlv0`、`Vrv0` 是两心室的**初始容积 500 mL**，`VlvIni`、`VrvIni` 是压力公式中的参考量 5 和 10 mL。两房初值 20 mL，参考量 4 mL。四腔压力偏移均为 1 mmHg。低压侧的肺静脉回流阻力为 0.0006 mmHg·s/mL。此处均保留 PMR 给定值。
- 初始体动脉窦和动脉压力均为 100 mmHg，肺动脉窦和动脉均为 30 mmHg，两侧静脉均为 0 mmHg。所有惯性流量从 0 开始。两个静脉的 EON 坐标均平移 100 mL，即 $V=100+CP$，以容纳起步阶段负压。`V0` 和 `Vinit` 同增，跨壁压、流量和容积增量均不受影响。EON 的 1527.4 mL 总量包含这两个常数，不能当作全身实际血量。
- 体及肺循环使用 RCL、RCL、RC 串联。无储血、流量相等的远端串联阻力合并为 $0.05+0.5+0.52=1.07$ 及 $0.01+0.05+0.25=0.31$ mmHg·s/mL，保留原有两条惯性支路。缩并的中间代数压不在 24 个通道之内。

## 判据及实测结果

[被测提交 71546bd](https://github.com/saitoasukakawaii/EONCardio0D/tree/71546bda7b9439fa1b1f8d694be8aa506ce4fdc1) · [通过记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079374226) · [运行期完整波形压缩包](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079374226/artifacts/16661925123)

EON 使用固定步长 RK4，时间步 25 μs。在第 36 拍，相邻拍归一化峰值误差 $2.742\times10^{-5}$，低于 $10^{-4}$。全程容积最大漂移 $4.55\times10^{-11}$ mL，限值 $10^{-7}$ mL。PMR 在 SciPy LSODA 中独立从 0 积到 36 s，绝对和相对容差各 $10^{-8}$，最大步长 2 ms，共计 336,885 次右端计算。两端均在 $(35,36]$ s 的同一网格比较。这里用同一物理时刻对照，PMR 没有独立的逐拍停止判据。

| 变量组 | 最大通道 MAE | MAE 限值 | 最大逐点差 | 逐点差限值 |
|---|---:|---:|---:|---:|
| 10 路压力（mmHg） | 0.00001968 | 0.02 | 0.00060301 | 0.15 |
| 4 路容积（mL） | 0.00001713 | 0.02 | 0.00009177 | 0.10 |
| 10 路流量（mL/s） | 0.0022373 | 0.2 | 2.90362 | 10 |

最大瞬时流量差发生在主动脉瓣。平方根孔口在临界压差附近对微小压力差很敏感。验收阈值为项目数值核验设置，未用于判断临床一致性。

| 末拍指标 | EON | PMR |
|---|---:|---:|
| 主动脉瓣净搏出量（mL） | 84.448910 | 84.448637 |
| 肺动脉瓣净搏出量（mL） | 84.448914 | 84.448973 |
| 主动脉窦均压（mmHg） | 107.994755 | 107.994745 |
| 肺动脉窦均压（mmHg） | 39.894079 | 39.894075 |
| 左房均压（mmHg） | 13.495349 | 13.495349 |
| 右房均压（mmHg） | 11.047405 | 11.047406 |

EON 对每个积分步的 RK4 加权平均流量求和，PMR 对末拍瞬时流量作右端矩形积分。心动周期为 1 s，故每搏净流量积分数值等于平均流量数值。四瓣最大净量差约 0.000274 mL，限值 0.05 mL。EON 心输出量 5.066935 L/min。

[输出摘要](summary.json)、[逐通道比较](metrics.csv)和[净搏量](valves.json)从该次 Actions 日志的 EON、CHECK、NET 段保存。测得的完整波形压缩包 SHA-256 为 `7b86269cc03db7c299b129b96ff3c3fd59765c0a0c72a2bd2f9415432432ad73`，需登录 GitHub 下载。到期后可用以上命令重建。
