# 文献差异归档与复验

基线为 [bf932ed](https://github.com/saitoasukakawaii/EONCardio0D/tree/bf932ede7eacd8c1d237d0aa3fbb7202a2cb0a28)。沿用[九项研究的原有归档范围和来源记录](../literature-refresh/archive.json)。[逐项快照](archive.csv)覆盖严格离线检查的 310 项判定及 VAL 的 68 项数值、15 项探索性判定。不同指标相关，不能合并解释为模型准确率。保留所有原始数据、阈值与失败状态，已通过的子项仍独立有效。

| 对照 | 已过 | 未过 | 复验所需线索 |
|---|---:|---:|---|
| [原始 VAL](../val/README.md) | 8 | 20 | KS 2006a、Sharma 的原始波形、初值或方程勘误 |
| [KS 2006b](ks-regurgitation/) | 5 | 14 | 反流参数及原文取样时窗 |
| [Mynard 图 4](mynard-volume/) | 2 | 1 | 重度组的面积、测点或驱动数据 |
| [Varanis 原表 R6](varanis-diagnosis/) | 0 | 36 | 阻力来源和原作者输入 |
| [Scarsoglio](af-followup/) | 188 | 34 | 逐拍数据及统计定义，均值与标准差分列 |
| [Sharma 窦压](sharma-sinus/)及[二尖瓣](sharma-joint/) | 0 | 2 | 原始未拟合输入及同步压力、流量 |
| VAL 探索性病理 | 10 | 5 | 病理输入的实测或作者参数 |
| VAL 数值检查 | 68 | 0 | 数值失败始终阻断检查 |

KS 与 Sharma 原始标量有 11 项在步长减半后仍超差，KS 延长计算后仍有 10 项超差。统一时间偏移也未消除 [KS 压容矛盾](ventricles/README.md)。这些观察支持暂停重复计算，未确定唯一原因。其他项目保留原有归档分类，不推断每项都做过相同次数的复算。

## 日常检查

安装 PyYAML 后在仓库根目录运行以下命令。第一条核对来源表和已验证示例。第二条调用 VAL 的 evaluate 在内存中重建 111 项结果，再对照逐项快照。两条均不执行求解器或改写证据。

```sh
python3 -B validation/replay/audit.py
python3 -B validation/replay/archive_check.py
```

按范围、工况、指标匹配。缺项、重复、状态变化、上下限变化或超出浮点舍入容差的数值变化均需审查。Sharma 窦压使用原始综合判据的布尔值，组成指标由 audit.py 复核。日常检查通过只说明存档一致。

## 重新打开

出现作者输入、勘误、新的独立证据或可复现的实现缺陷时，在新结果目录仅重算受影响工况，保留旧快照，记录差异和来源后再评审。勿用拟合输入替代原始结果。完整严格检查仍可手动运行 `python3 -B validation/replay/audit.py --strict`，或在 GitHub Actions 的 Archived 0D comparisons 勾选 strict。已有超差时返回 2。此开关不改变 VAL 完整计算的退出规则。
