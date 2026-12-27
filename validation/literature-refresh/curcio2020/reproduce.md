# 重建输入与核查归档

## 来源与边界

Luciano Curcio 等，*A Simple Cardiovascular Model for the Study of Hemorrhagic Shock*，Computational and Mathematical Methods in Medicine，2020，7936895。[期刊页](https://onlinelibrary.wiley.com/doi/10.1155/2020/7936895) · [DOI](https://doi.org/10.1155/2020/7936895) · [PMC7781723](https://pmc.ncbi.nlm.nih.gov/articles/PMC7781723/)。

表 3、表 4 与图 2–4 的数据按文章第 1 页注明的 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 提取。项目重新命名了列，规范了单位、负号、空格并从矢量曲线取样。模型、压力变量参考程序、损失计算、反馈边界和图表工具均在本项目实现。本仓库未打包论文全文、平台软件或原始个体记录。

原文的数据可用性说明指向文章内的资料。这里使用已发表的标定参数和图形，没有把独立重建的轨迹称为作者程序输出。早期 Zenker 补充程序与 [2019 年勘误](https://doi.org/10.1371/journal.pcbi.1007155)只用于交叉核查符号和充盈公式。Curcio 论文的式 24 另与 [Beard 等的修订稿](https://pmc.ncbi.nlm.nih.gov/articles/PMC3886803/)比较。

| 资料 | 字节数 | SHA-256 |
|---|---:|---|
| [全文 XML](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC7781723/fullTextXML) | 273233 | `fb7e32a583484c58ee155118809edf076b541f99e0b6619f4485de6c6a4b6d41` |
| [第 1 版 PDF](https://pmc-oa-opendata.s3.amazonaws.com/PMC7781723.1/PMC7781723.1.pdf) | 1107713 | `cc7cc9a3a3bf7304ed5e5c23e8969db990319eabb5bc1d16fcf0d5899e01f4bb` |

## 可选的完整再生成

仅复核已归档结果按[主说明](README.md)运行，无需网络与科学计算包。重新解析论文时将上述文件保存在项目构建目录中。解析器检查文件指纹。上游若有改版需先人工核查。此处的工具版本为 Python 3.12、NumPy 2.5.5、SciPy 1.18.1、pypdf 6.21.4。浏览器检查另需 Playwright 和 Chromium。跨编译器或数值库时以数值测试为准，归档 CSV 的末位可能有差别。

```sh
d=validation/literature-refresh/curcio2020
exe=build/curcio/eon-curcio2020
r=build/curcio/regenerated
mkdir -p "$r"
python3 -B "$d/tables.py" build/curcio/article.xml
python3 -B "$d/vectors.py" build/curcio/PMC7781723.1.pdf --out "$r"
python3 -B "$d/independent.py" "$r/dop"
python3 -B "$d/independent.py" "$r/tight" --tight
python3 -B "$d/numerics.py" --exe "$exe" --reference "$r/dop" --out "$r"
python3 -B "$d/transients.py" --exe "$exe" --reference "$r/dop" --tight "$r/tight" --out "$r"
python3 -B "$d/comparison.py" --exe "$exe" --out "$r"
python3 -B "$d/audit_curcio.py" --exe "$exe" --xml build/curcio/article.xml --full
python3 -B "$d/test_report.py" build/curcio/report.html
```

默认 `tables.py` 比较已有的两张参数表和生成的 C++ 头文件。显式使用 `--write` 才写入这三份材料。其余脚本的 `--out` 指向新的结果目录。为避免比较中混入不同版本，`comparison.py` 始终读取与自己同目录的图形和参数归档。先核对从 PDF 重建的 `axes.csv`、`markers.csv` 与 `paths_*.csv`，再解释差异。可用以下程序对比本次重建的 21 份 CSV。

```sh
python3 -B - "$d" "$r" <<'PY'
from pathlib import Path
import sys
original, rebuilt = map(Path, sys.argv[1:])
files = {p.name for p in original.glob("*.csv")} - {"table3.csv", "table4.csv"}
if files != {p.name for p in rebuilt.glob("*.csv")}:
    raise SystemExit("unexpected file set")
for name in sorted(files):
    if (original/name).read_bytes() != (rebuilt/name).read_bytes():
        print("differs", name)
PY
```

## 归档字段

- `pressure_1.csv` 至 `pressure_4.csv` 是加严容差的压力变量参考解，按 `mode` 与 `part` 区分三种工况和两种输出网格。`minute` 网格各有 501 行，`probes` 网格各有 253 行。部分时间点重叠。参考解保留四个输出的 15 位有效数字。
- `numerical.csv` 包含三种固定步长对第一次参考积分的最大绝对差及逐次步长减半的变化。`reference.csv` 给出两次参考积分的差。`transients.csv` 汇总与加严解的比较。`steps.csv` 记录局部步长检查。`states.csv` 的平衡行是直接求解值，其它行为 500 分钟时的状态。
- `paths_*.csv` 空值表示标称时间无唯一曲线读数。`_low` 与 `_high` 保存扩展范围。`curves.csv` 的 `bias` 是重算减曲线。`certain` 和 `possible` 是读图范围内必定和可能达到工程阈值的点数。
- `costs.csv` 以 `raw`、`solid`、`edge`、`integer` 区分四种取点方式。`low` 与 `high` 为观察位置变化造成的保守范围，`printed` 按表 3 印刷末位判断。`sampling.csv` 单列用较粗时间间隔插值的影响。
- `response.csv` 含每组各参数扰动后的三个带符号差商。`sensitivity.csv` 的 `signed`、`absolute`、`magnitude`、`sum`、`ordered` 对应[五种汇总](observations.md)。`printed` 检查表 4 总值，`components` 记录三个通道中落入 0.0005 的个数。该范围只是表 4 三位小数的半个单位。
