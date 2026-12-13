# 已验证的纯 0D 示例

每个案例的验收只覆盖表中列出的模型版本与观测量。这里不将生理参数未核实、病理状态由读图反推或仅通过数值收敛检查的输入标作已复现。

## GUI 和标准命令行

| 入口 | 参考 | 已核对范围 |
|---|---|---|
| [Shi & Hose](shi_hose_2009.yaml) | [Physiome CellML 的 14 个状态](../../validation/replay/physiome/README.md) | 第 36 拍 24 条曲线和四瓣净搏出量，主动脉瓣 84.44891 mL，参考 84.44864 mL |
| [Regazzoni](regazzoni.yaml) | [svZeroDSolver 上游 four-chamber two-Hill 算例](../../validation/replay/sv/README.md) | 原始第三拍 24 条曲线，另检查 EON 延长到第 20 拍的周期稳定性 |
| [七个血管网络](vascular) | [svZeroDSolver 原生结果及解析解](../../validation/replay/sv/README.md) | 恒流下的阻力、末端定压、RCR、狭窄、对称和非对称分叉及汇流 |

前两例在 GUI 内置菜单顶部。血管例可通过“打开”导入。仓库和 Windows 包的 YAML 相对路径相同。使用命令行时，从项目根目录执行以下命令，在 Windows 下将可执行文件换成 `.\eon-cardio0d.exe`。

```bash
build/eon-cardio0d examples/verified/shi_hose_2009.yaml --out results/shi
build/eon-cardio0d examples/verified/regazzoni.yaml --out results/regazzoni
build/eon-cardio0d examples/verified/vascular/bifurcationR_R2.yaml --out results/branches
```

Regazzoni 默认运行到收敛。追加 `--cycles 3` 对应上游指定时刻，此时退出码 2 表示尚未达到周期判据。七个稳态算例沿用上游测试数值，压力和流量用于核对模型端口，不用于人体生理解释。

## 独立 C++ 示例

[Smith 等 2004 对照](../../validation/replay/disease/README.md)验证四拍共 19 条曲线及最后一拍四瓣流量积分，包含非线性室间隔和心包约束。该模型使用 EON 库的专用求解程序。没有将四拍结果外推为周期稳态。

```bash
make -j4 paper-examples
build/eon-smith2004 smith.csv
```

Windows 便携包内运行 `.\eon-smith2004.exe smith.csv`。输出时间以秒计，压力采用参考模型的原始尺度，单位标注问题见核验记录。

## 另列的有条件结果

[Varanis 主动脉顺应性](../../validation/replay/arteries/README.md)和 [Tonini 前向算例](../../validation/replay/inverse/README.md)分别涉及两份来源的参数冲突和用一项发表结果确定初始储量。它们都有运行入口，保留在验证目录中。[所有研究及验收状态](../../validation/replay/README.md)
