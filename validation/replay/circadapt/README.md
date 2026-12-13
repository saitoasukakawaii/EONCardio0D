# van Osta 等（2025）的压力–流量反馈多起点试验

[论文](https://doi.org/10.1098/rsta.2024.0208)第 2e、3d 节 · [上游多起点脚本](https://github.com/CircAdapt/VanOsta2024NumericalCredibilityAssessment/blob/96a0d5649f068992f74df40ab0961169632e29fb/stability_multi_reproducibility.py) · [上游参数映射](https://github.com/CircAdapt/VanOsta2024NumericalCredibilityAssessment/blob/96a0d5649f068992f74df40ab0961169632e29fb/_stability_functions.py) · [此前的多拍验证](../../van_osta/README.md)

这里检验多次改变起点后，EON 的压力–流量反馈能否将同一组目标驱动到相近的左室压力和容积波形。仅取论文发表的 CircAdapt 汇总数据作外部参照。复算时不下载或运行 CircAdapt。

## 计算结果

全部 10,000 次重启在两种参考定义下均通过波形重复性检查。目标与起点均按 0–99 编号。以作者脚本定义计算，偏差最大的是从起点 7 进入目标 90，左室容积和压力 MAE 分别为 0.02542 mL 和 0.01507 mmHg。全程扣除反馈交换后的最大容积余差为 $1.03\times10^{-10}$ mL。没有重启出现单拍平均左房压大于 50 mmHg。

| 计算方式 | 完成或论文报告稳定的组数 | 容积 MAE 中位数（mL） | 压力 MAE 中位数（mmHg） |
|---|---:|---:|---:|
| 论文 CircAdapt，第 3d 节 | 9,939 / 10,000 | 0.0000071 | 0.0000012 |
| EON，同一目标的平均波形 | 10,000 / 10,000 | 0.000964 | 0.000412 |
| EON，同一目标的默认初值轨迹 | 10,000 / 10,000 | 0.001195 | 0.000514 |

EON 的左室误差中位数高于论文报告值。EON 全部完成也不能推断其稳定性优于 CircAdapt，因为抽样维度、心脏力学、数值方法和稳定判据不同。**此项通过的是重启重复性测试，尚未复现 CircAdapt 原队列的定量结果。** 保留为验证用例。

回流目标不超过 6 L/min 的 2,800 次重启相对默认初值的 MAE 中位数为 0.001872 mL、0.000876 mmHg。另 7,200 次重启的对应值为 0.001021 mL、0.000426 mmHg。第 100 拍的最大体动脉平均压和回流目标偏差分别为 0.03845 mmHg 和 0.03184 mL/s。

[计算汇总](summary.json) · [版本与文件校验值](receipt.json) · [八组 C++ 计算](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079288229) · [独立核验](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079464491) · [原始波形和逐组核对记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49079464491/artifacts/16661518294)

首次运行的八个求解作业均成功，汇总阶段遇到 NumPy 整数无法直接写入 JSON 的问题。修正后重用原始波形独立计算指标并通过验收。GitHub Actions 下载链接有保留期限。可通过[工作流](../../../.github/workflows/replay-circadapt.yml)重新计算或在八份分片未过期时指定原始 run ID 重做核验。

## 协议范围

1. [参数生成器](parameters.py) 与作者脚本同用 NumPy RandomState(1) 产生 100 × 25 随机矩阵。只将两种模型都能表达的末三列输入 EON。周期取 $60000/(60+40x_{22})$ ms 并四舍五入至整毫秒，目标均压取 $12200(0.8+0.4x_{23})/133$ mmHg，目标回流取 $4+6x_{24}$ L/min。作者脚本使用 133 Pa/mmHg，表 1 与脚本在周期和目标回流范围上有差异。汇总另按回流目标是否超过表 1 的上限 6 L/min 分组。另外 22 个涉及心室壁、室间隔、心肌及瓣口的参数没有可直接等价的 EON 控件，未纳入抽样。
2. [C++ 驱动器](multistart.cpp) 使用 [mixed_r.yaml](../../../examples/mixed_r.yaml) 及原生 `Network::step`，每步 1 ms，后向欧拉。EON 采用时变弹性心腔和线性单向瓣。作者模型含 TriSeg、心包和二阶 Adams–Moulton。两种模型无法逐点等同。按论文式 (2.2)–(2.4) 更新体循环外周阻力，采用已有 [steady.cpp](../../van_osta/steady.cpp) 的步后分裂做法改变有效储血量。循环血量核算扣除每步有意引入的 $Q\Delta t(1/s_p-s_p)$。
3. 每组目标从 YAML 初值先运行 100 拍。保留终态中的各节点容积、压力、支路流量以及下一拍生效的阻力和反馈系数。每个保存状态都作为 100 组目标的新起点，再各运行 100 拍。每组起点与目标的组合占一条记录，包括起点和目标序号相同的对角线。矩阵按目标分片，分片各自重建同一组初始状态，避免跨节点传送内存对象。统计只计不重复的 10,000 组重启。
4. [独立汇总](summarize.py) 读取末拍原始波形，按目标匹配时刻 $\Delta t,\ldots,T$，逐点计算绝对误差再作整拍平均。同一目标的记录时长相同。论文第 3d 节描述相对于平均波形的误差，作者脚本的 `signal_true` 实际取从默认状态起算的第 100 拍。因此同时提供 `mean`（同一目标所有有效重启的平均波形）和 `reference`（该目标默认起点的第 100 拍）两种对照。
5. 在启动计算前设定本次 EON 验收条件。每条重启均须完成 100 拍，任一拍左房平均压不超过 50 mmHg，扣除反馈后的最大血量误差小于 $10^{-5}$ mL。每次重启相对两种参考的左室容积及压力 MAE 都须分别不超过 0.1 mL 与 0.1 mmHg。这里沿用论文第 4a 节的两项容许误差数值并用于重启检查。此判断不能排除所有起点共同具有的积分偏差，也无法证明全局稳态唯一性。

## 复算

在仓库根目录运行。需要 Linux、支持 OpenMP 的 C++17 编译器、JsonCpp、yaml-cpp、Python 3 和 NumPy。下面的单分片命令依次处理全部目标。

```bash
make -j4 build/libeoncardio0d.a
src=validation/replay/circadapt
g++ -std=c++17 -O3 -Wall -Wextra -fopenmp -Iinclude "$src/multistart.cpp" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o build/multistart
python3 "$src/parameters.py" > controls.txt
OMP_NUM_THREADS=4 build/multistart 0 1 < controls.txt
python3 "$src/summarize.py"
```

`output/target-i.csv` 的第一行数据为默认初值计算，`source=-1`。随后依次列出 0–99 号起点。相应的 `target-i.f64` 是 64 位浮点数组，按运行、时间、通道排列。GitHub 的 Linux x64 记录可用 `np.fromfile(path, dtype="<f8").reshape(101, n, 2)` 读取，`n` 为该目标的整毫秒周期，末维依次是左室容积和压力。失败记录的波形用零占位并由 `status` 排除。`targets.csv` 和 `comparisons.csv` 保留目标参数与逐次误差。`summary.json` 的分布顺序为 2.5%、50%、97.5% 分位数，`_max` 后缀的字段按最大值、目标编号、起点编号排列。

