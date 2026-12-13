# van Osta 等（2025）闭环稳态验证

[论文全文](https://doi.org/10.1098/rsta.2024.0208) · [补充材料](https://doi.org/10.6084/m9.figshare.28387176.v1) · [作者计算脚本](https://github.com/CircAdapt/VanOsta2024NumericalCredibilityAssessment/tree/96a0d5649f068992f74df40ab0961169632e29fb) · [Windows 计算工作流](../../.github/workflows/van-osta.yml)

**已在 EON 上完成多拍方法验证，并从论文图 4 和图 5 提取了定量参考。尚未用作者的 CircAdapt 2409 重跑原始队列。** 这里的双心室使用时变弹性，瓣膜使用单向线性阻力，求解器为隐式 Euler。作者用的是 VanOsta2024、TriSeg 室间相互作用、心包及二阶 Adams–Moulton。两个框架的波形和达标拍数没有逐点等价关系。

## 实际结果

对同一个 [mixed_r](../../examples/mixed_r.yaml)，**1 ms 时，无反馈从第 11 拍起持续满足左室容积和压力的双目标，开启反馈后需第 48 拍**。分别算到第 100 和第 250 拍。双目标取自文中第 2 节，要求整拍平均绝对误差（MAE）分别不超过 0.1 mL 和 0.1 mmHg。每类实验都以 **同一模型、同一反馈状态、0.1 ms 终拍** 为数值参考。用无反馈参考比较有反馈轨迹会混入两种工况的差异。

下表在图 4 和图 5 的竖虚线处比较结果。无反馈时作图阈值为 0.1，有反馈时为 0.01。两列 MAE 均按容积（mL）、压力（mmHg）的顺序列出。论文数据为图上中位曲线近似读数，EON 为一个确定性算例。作者绘图脚本用从 0 起始的数组索引。为便于比较，下表把图上索引加 1 并取约数，EON 直接给出从 1 开始计数的心拍。

| 反馈 | 步长 ms | 论文图示首达拍约值 | EON 流量指标首达拍 | 论文 MAE 约值 | EON 此拍 MAE | EON 持续满足双目标的起始拍 |
|---|---:|---:|---:|---:|---:|---:|
| 关 | 0.1 | 11 | 15 | 0.0045 / 0.0037 | 0.01127 / 0.01049 | 11 |
| 关 | 1 | 11 | 15 | 0.014 / 0.011 | 0.02533 / 0.01458 | 11 |
| 关 | 2 | 11 | 15 | 0.13 / 0.082 | 0.05708 / 0.03435 | 11 |
| 开 | 0.1 | 33 | 75 | 0.0011 / 0.00082 | 0.00625 / 0.00284 | 47 |
| 开 | 1 | 33 | 75 | 0.037 / 0.019 | 0.02404 / 0.01220 | 48 |
| 开 | 2 | 33 | 75 | 0.22 / 0.20 | 0.04718 / 0.02519 | 50 |

反馈增加稳态等待时间，这个方向与论文一致。**实际拍数和误差存在差异**，尤其在 2 ms 时，图 4 和图 5 的容积 MAE 读数均超过 0.1 mL，EON 这两个结果则均小于 0.1 mL。论文摘要的 7–15 拍只适用于其自身无反馈实验，据此无法规定所有网络的统一拍数。

**5 ms 未通过双目标。** 即使运行到终拍，[mixed](../../examples/mixed.yaml)、mixed_r 和带反馈的 mixed_r 的容积 MAE 仍分别为 0.14313、0.13875、0.19373 mL。单看流量指标，三者均能达到最严测试阈值。延长仿真可以减少未达稳态造成的误差，却无法消除步长造成的偏差。0.5、1、2 ms 三个步长下，这三个算例的终拍均满足双目标。0.1 ms 终拍与自身相比较，误差为零仅用于检查取样对齐。

## 协议和计算口径

- [steady.cpp](steady.cpp) 通过 EON::Cardio0D 的 Network::step 逐步推进。实验固定 75 次/分，右端点时刻为 Δt 至 0.8 s，各粗网格与细网格严格嵌套。对每拍的 LV 容积和压力分别取同相位绝对误差的算术平均。生产求解器原有停止条件和 GUI 行为保持不变。
- 式 (2.1) 用六条通道的逐拍均流变化量。四个瓣口和两条静脉回流通道依次为 return、TV、PValve、pulmonary_return、MV、AV。令 $D_b=\sqrt{\sum_v(\bar q_{v,b}-\bar q_{v,b-1})^2/6}/(\sum_v\bar q_{v,b}/6)$，从第 2 拍起寻找严格小于阈值的第一拍。
- [作者图 4、5 的脚本](https://github.com/CircAdapt/VanOsta2024NumericalCredibilityAssessment/blob/96a0d5649f068992f74df40ab0961169632e29fb/stability_multi-beat.py#L1460-L1483) 对 CircAdapt 的 error_q_std 乘以 1000。EON 同时给出公式和仿照该缩放的两种口径。无反馈使用 $k D_b$，有反馈使用 $\sqrt{(kD_b)^2+(\bar q_{VR,b}/q_0-1)^2}$，取 $k=1$ 或 $1000$。上表用后者。未核实 CircAdapt 内部 error_q_std 与 $D_b$ 是否完全相同。
- 反馈实验只作用在 mixed_r 的体循环外周阻力 SA→SV。选取目标平均 SA 压力 90 mmHg、体静脉回流量 5 L/min 和指数 $f=1$。参考式 (2.2)–(2.4)，用上一拍的均值计算 $s_p=(\bar p/p_0)^f$ 和 $s_q=(\bar q_{VR}/q_0)^f$，更新 $R\gets R s_q/s_p$。初始 $s_p=1$。每步先用原求解器推进，再对 SA、SV 容积作显式修正，使流出和流入分别为 $s_p Q$ 与 $Q/s_p$。这是实验驱动器上的算子分裂实现，只对本例两个线性顺应腔适用。
- 反馈有意调节有效血容量。体积核算扣除逐步累积的 $\Delta t Q(1/s_p-s_p)$，最大余差为 $1.62\times10^{-9}$ mL 以下。无反馈总血量最大漂移低于 $1.29\times10^{-10}$ mL。五种步长的反馈终拍均达到目标均压和回流量。以 1 ms 为例，按未缩放的式 (2.5) 直接取 0.01 时，第 23 拍就会停止，此拍 MAE 仍有 0.94240 mL 和 0.42391 mmHg。
- [eon.csv](eon.csv) 有 70 行，记录两个模型、五个步长、七个未缩放阈值。[pfc.csv](pfc.csv) 有 30 行，记录五个步长、两种缩放和三个阈值。same 指同一步长终拍参考，total 指 0.1 ms 终拍参考，final 指两者终拍的差异。total_start 表示其后每一拍均满足双目标的最早拍数，留空表示终拍仍未满足。反馈表中的 final_volume_mL 为最后一拍开始时的有效血容量。

## 复算

在仓库根目录执行。Windows 多配置构建用 build/Release/van_osta_steady.exe 调用。检查脚本只用 Python 标准库。

```bash
cmake -S . -B build -DEON_FETCH_DEPS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target van_osta_steady --parallel 4
build/van_osta_steady examples > eon.csv
build/van_osta_steady examples --pfc > pfc.csv
python validation/van_osta/check.py eon.csv pfc.csv
```

[check.py](check.py) 检查有限值、各阈值首达及终拍、血量核算、反馈目标和细步长的终拍 MAE。5 ms 作为粗步长对照，完整列出超标结果。通过这套检查只说明数值实验通过所列断言。原论文图上读数只作描述性比较。

Linux Release 重建后的结果与已存 CSV 一致。[Windows Server 2022 / MSVC 复算](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49074112782) 的 EON 作业通过。两平台 100 行输出按行对齐，在 CSV 所保留的精度下各数值列最大绝对差低于 1.1×10⁻¹¹。

### 论文图表读数

[paper.csv](paper.csv) 来自 van Osta N, van den Acker G, van Loon T, Arts T, Delhaas T, Lumens J. *Numerical accuracy of closed-loop steady state in a zero-dimensional cardiovascular model*. Phil. Trans. R. Soc. A 383, 20240208 (2025)，图 4 和图 5，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[digitize.py](digitize.py) 对第 9、10 页的矢量图，取虚线中心和各中位曲线轮廓相交处的中点，用刻度网格作线性或对数标定。虚线可能落在两个绘制点之间，因此用小数表示插值后的曲线位置。MAE 只留两位有效数字。这些读数无法还原每条原始波形。脚本核对 [指定版本 PDF](https://pdfs.semanticscholar.org/85f4/0aa799c68aa3c0e7179d06b83603d84e941f.pdf) 的 SHA-256。

```bash
python -m pip install PyMuPDF==1.26.6
python validation/van_osta/digitize.py article.pdf > paper.csv
```

### 作者模型复算入口与未完成项

[reference.py](reference.py) 留作独立 Windows x64 复算入口。运行前须确认适用的 [CircAdapt 学术研究许可](https://framework.circadapt.org/2409/license.html)。本仓库未打包其代码或 DLL。Windows 工作流的 reference 仅手动选中后启动，默认 8 个样本用于试跑。脚本按 SHA-256 校验作者原始参数映射，采用种子 1 的 1000×25 随机矩阵前 N 行，独立计算两种反馈状态和 0.1、1、2、5 ms 四个步长。大队列可能超出托管任务时限。原脚本的部分参数范围和论文表 1 不同，例如作者代码的目标回流量为 4–10 L/min，表 1 列 4–6 L/min。驱动器沿用作者代码，输出最后有效拍左房均压、已完成拍数、流量阈值和 MAE，方便识别崩溃与不能比较的样本。

本次只做了该入口的静态检查和上游文件校验，未运行受许可约束的 CircAdapt。论文的 1000 个病例、反馈组 818 个稳定病例、单拍积分器筛选、TriSeg 张力阈值及多初值实验均未独立确认。
