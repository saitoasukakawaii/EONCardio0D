# svZeroDSolver 原生对照

[Menon 等，2025，软件论文第 5 页](https://doi.org/10.21105/joss.07595)指向上游测试目录。这里复现的是[固定提交的数值算例](https://github.com/SimVascular/svZeroDSolver/tree/36a4a6aae0cadaba7d51b5a486c57d7191aeaa58/tests/cases)，所有误差限均由本项目设定。计算同时运行两个 C++ 求解器，未改动上游方程或输入。

[成熟示例](../../../examples/verified/README.md) · [计算摘要](evidence.json) · [运行记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080497567) · [波形与逐通道误差](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49080497567/artifacts/16662066779) · [自动核验流程](../../../.github/workflows/replay-sv.yml)

## 四腔心与体肺循环

[模型输入](regazzoni.yaml)对应 `closed_loop_two_hill.json`。使用独立双 Hill 心腔、四个瓣膜和体肺循环各两段血管。保留原始微分状态初值，压力按 133.322 Pa/mmHg、体积按 10⁶ mL/m³ 换算。原配置的 PV 瓣在 EON 中称为 PValve。四段血管的储量由入口压力乘顺应性得到。

[比较程序](compare.py)使用原定的第三拍。去除参考序列的相位零点，从 EON 的 5504 个步末样本中每 8 点取一点，逐一对齐 688 个时刻。无互相关配准或幅值调整。下表列出每类 8 条曲线中最大的均方根误差。

| 对照 | 压力 (mmHg) | 容积 (mL) | 流量 (mL/s) |
|---|---:|---:|---:|
| EON 与原生 sv | 0.005550 | 0.002548 | 0.888673 |
| EON 与上游历史输出 | 0.005550 | 0.002548 | 0.888672 |
| 原生 sv 与上游历史输出 | 2.38 × 10⁻¹³ | 0.00003151 | 0.00002944 |
| EON 各通道验收上限 | 0.5 | 0.5 | 6 |

原生与历史结果另用每通道 0.0001 的上限。EON 第三拍主动脉瓣净流量积分为 72.857413 mL，尚未通过周期判据。默认继续计算到第 20 拍后为 72.666382 mL，心输出量 6.321977 L/min，最大容积漂移 1.80 × 10⁻¹¹ mL。将步长减半后为 72.666381 mL。步长改变引起的差异和末拍主动脉、肺动脉瓣每搏净流量差均要求小于 0.01 mL。延长计算仅检查 EON。

## 七个稳态网络

[独立解析值](steady.py)在检查两套计算输出以前直接由各支路压降、边界和节点守恒得到。检查 EON 整个末拍和 sv 原生输出的末点。沿用测试文件的数值尺度，不用这些数值推断生理压力。对每个端口的绝对误差均要求小于 10⁻⁵。

| [输入](steady) | 支路数 | EON 最大差 | sv 最大差 |
|---|---:|---:|---:|
| [R_R](steady/R_R.yaml) | 1 | 0.000e+0 | 8.004e-9 |
| [R_steadyPressure](steady/R_steadyPressure.yaml) | 1 | 0.000e+0 | 2.728e-9 |
| [R_RCR](steady/R_RCR.yaml) | 1 | 8.340e-7 | 7.985e-10 |
| [stenosis_R](steady/stenosis_R.yaml) | 1 | 0.000e+0 | 6.548e-9 |
| [bifurcationR_R1](steady/bifurcationR_R1.yaml) | 3 | 2.274e-13 | 8.004e-9 |
| [bifurcationR_R2](steady/bifurcationR_R2.yaml) | 3 | 9.095e-13 | 1.260e-8 |
| [confluenceR_R](steady/confluenceR_R.yaml) | 3 | 1.819e-12 | 5.894e-8 |

## 从仓库根目录复算

下列命令适用于 Ubuntu 24.04 且当前目录中没有名为 `sv` 的副本。仅运行 EON 示例见[入口说明](../../../examples/verified/README.md)。

```bash
sudo apt-get install build-essential pkg-config libeigen3-dev nlohmann-json3-dev libjsoncpp-dev libyaml-cpp-dev python3-yaml
make -j4
git clone https://github.com/SimVascular/svZeroDSolver.git sv
git -C sv checkout --detach 36a4a6aae0cadaba7d51b5a486c57d7191aeaa58
sed 's/-O2/-O1/' validation/svzero/sv.mk > build/sv.mk
make -f build/sv.mk -j3
/usr/bin/python3 validation/replay/sv/compare.py --cases sv/tests/cases --eon build/eon-cardio0d --sv "$PWD/svzerodsolver" --out results/sv
/usr/bin/python3 validation/replay/sv/steady.py --cases sv/tests/cases --eon build/eon-cardio0d --sv "$PWD/svzerodsolver" --out results/sv/steady
```

CI 还会逐字节核对发布用 YAML 及验证副本。计算摘要与代码保存在仓库中，Actions 的大文件有保留期限。
