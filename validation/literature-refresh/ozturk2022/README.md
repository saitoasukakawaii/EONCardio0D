# Ozturk 2022 集总模型图表核对

**正文与补图的形状接近，但 HFpEF 的绝对容积坐标有差别。** 将补图左室容积减少 5 mL、左房增加 30 mL，各自的原始压力保持不变，图 5 蓝线与补充图 S2 的双向覆盖均超过 99%。这个试验不能确定差异来自参考容积、初值还是绘图过程。平移前的数据和未通过的对照都保留。

[原文](https://doi.org/10.3389/fphys.2022.815787)和[补充材料](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/Data_Sheet_1.docx)包含多个模型。以下只使用 LP 的图形和数值。原图关系、[原定判据](protocol.md)、[读图后提出的假设](exploratory.md)分别记录。压容功与积分由同一 [C++ 工具](../../../docs/trace-diagnostics.md)及独立 Python 求和核对。完整连接、初值和全部驱动不可得，故不把图表内部一致性计入整循环复现率。另见[前一篇的独立腔室验证](../rosalia2021/)。

新增的[双储腔回路](transfer/)将 S2A 四条曲线接入 `FlowSource`。用独立解析解检查每段实际输运量与压差，并量化接缝处理带来的影响。

## 原表和图形

[LP 列](source/tables.csv)共 66 个值。表 1 与 S1 的基线及 HFpEF 各有四个重复指标，表 1 与 S2 的 HFpEF 另有四个，合计 [12 项](measured/overlap.csv)相同。按 $T=0.06\,SV/CO$，表 S1 隐含的两个周期分别为 0.99956 和 0.99955 s。按末位取 ±0.005 的[舍入区间](measured/periods.csv)，均包含 1 s。

以下使用图上的局部坐标刻度。原补图为 Word 内嵌 EMF，每个 EMF 的 GDICOMMENT 又包含带小数坐标的 PDF。校验原件与嵌入文件哈希后，按每个面板的仿射变换和颜色抽取图元。横纵轴独立标定，检查四条边和中间刻度。完整数据见[轴标定](source/axes.csv)、[图元清单](source/traces.csv)及[物理单位对照](measured/measurements.csv)。存档 `source/S*.csv` 是绘图局部坐标，不能直接给 `eon-trace` 当物理量。

|图 S2|心室压峰值 B (mmHg)|主动脉脉压 C (mmHg)|左室容积差 E (mL)|心室压峰值 E (mmHg)|
|---|---:|---:|---:|---:|
|HFpEF|141.645|37.783|74.295|141.400|
|A|146.813|39.190|59.368|146.615|
|B|149.035|34.546|52.675|148.835|
|D|153.907|23.580|39.323|153.710|
|H|170.119|18.616|9.256|170.048|

20 项与表 S2 的差均在 1 mmHg 或 1 mL 以内。前三列 15 项的绝对差均不足 0.005 个相应单位。另将图 S3 的同相组与表 1 的脉动列作三项追加比较。脉压、高峰压、容积差的绝对差分别为 0.0034 mmHg、0.0681 mmHg、0.0041 mL。图 S3 的反相组与正文的连续流组含义不同。图 S2 的字母组是第一轮波形试验，不能代替正文的最终组。

## 四条流量曲线

[原定半正弦候选](measured/waves.csv)取周期 1 s，峰时 0.2 s，活动期 $D$，峰值 $A$，其理论积分为 $2AD/(0.06\pi)$ mL。图形按 100 个点的 99 个区间积分，H 组有 13 个点位于图例下方，原始路径完整。均方根差按每个采样点等权计算。积分差为图形减理论。

|组|图形积分 (mL)|积分差 (mL)|均方根差 (L/min)|达到两项限值|
|---|---:|---:|---:|---|
|A|29.243|−0.466|0.093|是|
|B|43.738|−0.826|0.230|否|
|D|73.340|−0.932|0.195|否|
|H|146.680|−1.865|0.390|否|

只有 A 同时达到 1 mL 与 0.15 L/min 的限值。**单独的事后拟合**采用含两端零点的 40、60、100、100 个半正弦样本，补零到 100 点，各自向左循环移动 0、9、29、29 个位置。最大逐点差均小于 0.000003 L/min。原文只给出近似正弦的描述，无法据此认定绘图脚本或积分器确实采用该构造。

B、D、H 的末点与起点并不相同。若当作周期输入，可按首末区间长度对两个端点加权，再将两端都替换为此值。这保留原图梯形积分。将 100 个点改为 100 个等时区间并补回首值会改变积分，如 H 从 146.680 变为 147.047 mL。两种接合试验均单列，存档图元始终保留原样。

## 采样与压力平滑

S2B 与 S2C 各组时刻相差最多 0.24 µs。S2D、E 对应组的顶点数也相同。图面存在 253–531 个时标重合的相邻区间，不能仅凭顶点索引假定等间距。图 S2D 自身没有时间，以下估计按序借用 S2B 时标。保留同一时间的各个点，但零时长区间不积分。

|组|表 S2 平均左房压 (mmHg)|顶点均值|假设同序的时间均值|
|---|---:|---:|---:|
|HFpEF|14.66|14.657|14.111|
|A|11.35|11.344|11.445|
|B|10.63|10.630|10.333|
|D|8.54|8.539|8.469|
|H|1.27|1.267|1.455|

[顶点平均](measured/averages.csv)更接近印刷值。原始时序、是否已平滑及实际平均定义均未知，不能据此断言原作者的平均方法。

[压力配对](measured/filters.csv)显示 S2B 与 S2E 纵坐标的局部差异最高达 6.863 mmHg。尝试 179 种宽度与端点处理方式，五组都以 29 点、靠近边缘时等量缩短两侧的对称移动平均最接近，最大逐点差小于 0.000052 mmHg。29 点的实际时长随采样密度变化。保持图 E 容积顺序，将图 E 压力换成图 B 的对应值后，路径功的差为 0.00010–0.00070 J。此检验仅提示两处图形的处理差异。

## 路径方向与闭合

[16 条压容路径](measured/paths.csv)按原图元顺序计算 $-133.322\times10^{-6}\int P\,dV$。以直接分段积分、反向描迹和符合条件时的有向多边形面积核对，最大数值差小于 $2\times10^{-15}$ J。这只是对相同折线的数值一致性，不能用作物理测量精度。14 条按判据给出直线补闭的面积。时间方向不能仅凭图形保证。

- 图 S2E 的 H 组首尾容积相差 −5.585 mL，开放路径功 0.206382 J。数值坐标显示最低点约 0.418 mmHg，仍在图框内。问题在端点缺口。
- 图 S3A 的左室引流组有四条完全相同的线，按一条计。末段跳升 23.353 mmHg，恰好回到起点。包含该段的路径功为 0.374800 J，去掉该段为 0.377613 J。无法确认这是否为连续的动力学路径，故不另报闭合面积。

## 正文图 5 与补图的容积偏移

[原 PDF 第 7 页](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/PMC8822361.1.pdf#page=7)的图 5 是 JPEG。直接解码嵌入字节，保留原分辨率。图 5A、B 的轴位置由边框灰度中位线估算。按原图每半个像素或更短的弧长采样，以曲线点到最近同色色点和反方向的距离做[双向覆盖](main/registration.csv)，阈值均为 4 个原图像素，两个方向都达到 95% 才通过。计算不利用图例位置之外的手动排除。

|正文与补图|分组|加到补图容积的偏移 (mL)|曲线 → 色点|色点 → 曲线|
|---|---|---:|---:|---:|
|5A / S2E|HFpEF|0|25.93%|16.69%|
|5A / S2E|HFpEF|−5|99.05%|100.00%|
|5B / S2D|HFpEF|0|2.24%|1.45%|
|5B / S2D|HFpEF|+30|99.40%|99.92%|
|5A / S3A|同相|0|100.00%|84.63%|
|5B / S3B|同相|0|100.00%|71.84%|

调整 JPEG 色差阈值为 24、32、48，距离限为 3、4、5 像素，平移后两条蓝线在[九种组合](main/sensitivity.csv)下都通过，其他四项对照均未通过。红实线与红虚线颜色接近，保留两者后反向覆盖不足。[局部搜索](main/search.csv)按 0.05 mL 递增，用色点到曲线的距离在 5 像素截尾后求均方。名义色差阈值下最小值位于 −5.10 和 +29.90 mL。搜索最优值没有替代先记录的平移假设。

平移保持 $dV$ 不变，所以容积跨度和路径功不变。它会直接改变绝对容积，不能据此验证舒张末、收缩末容积或以绝对容积为分母的指标。图 5C 四条 LP [柱高](main/pressures.csv)与表 1 的脉压差均小于 0.014 mmHg。

## 复核和导出

在仓库根目录使用 C++17 和 Python 3.9 以上版本。前两项脚本只依赖标准库。离线页中的「压容路径功」可导出校准后的压力与容积，按下例重新积分。数据从原始点开始编号，CSV 的首行是表头。

```sh
P=validation/literature-refresh/ozturk2022
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-trace
python3 -B "$P/audit_ozturk.py" --trace build/eon-trace
python3 -B "$P/report.py" build/ozturk.html --trace build/eon-trace
build/eon-trace pv pressure_mmhg volume_ml < Ozturk2022_pv_S2E_H.csv
```

如需核对源文件，下载 [Word 补充文档](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/Data_Sheet_1.docx)、[正文 XML](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/PMC8822361.1.xml) 和[正文 PDF](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/PMC8822361.1.pdf)，以下命令假定它们放在 `build/paper`。未打包原文件。`--pdf` 额外使用 Pillow、NumPy 和 SciPy。JPEG 解码器版本可能影响边缘像素，当前使用 Pillow 13、NumPy 2.5.5、SciPy 1.18.1。原文件的 SHA-256 在 [extract.py](extract.py) 和 [figure5.py](figure5.py) 中。提取器限定于已验证的文件版本。

```sh
python3 -B "$P/audit_ozturk.py" --trace build/eon-trace \
  --docx build/paper/Data_Sheet_1.docx --xml build/paper/PMC8822361.1.xml \
  --pdf build/paper/PMC8822361.1.pdf
python3 -B "$P/analysis.py" --trace build/eon-trace --out build/measured
python3 -B "$P/test_report.py" build/ozturk.html --trace build/eon-trace
```

最后一项需 Playwright 和本地 Chromium，也可通过 `EON_CHROMIUM` 指定已有浏览器。测试在离线环境遍历七种宽度、1,637 个界面状态与 49 次 CSV 导出，所有压容导出重新由 C++ 积分。

两种已核对的 XML 分别来自 [Europe PMC](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC8822361/fullTextXML) 和 [PMC Open Data](https://pmc-oa-opendata.s3.amazonaws.com/PMC8822361.1/PMC8822361.1.xml)。XML 声明及标记存在差异，校验值分别锁定，按行列读取的表 1 单元格和全部 LP 存档值相同。

## 归属

Caglar Ozturk, Luca Rosalia, Ellen T. Roche (2022). [A Multi-Domain Simulation Study of a Pulsatile-Flow Pump Device for Heart Failure With Preserved Ejection Fraction](https://doi.org/10.3389/fphys.2022.815787). Frontiers in Physiology 13, 815787。[开放获取全文](https://pmc.ncbi.nlm.nih.gov/articles/PMC8822361/)采用 [CC BY](https://creativecommons.org/licenses/by/4.0/) 许可。项目提取 LP 数值、标定原图坐标、去重并重绘，另计算匹配误差、端点缺口及有向积分。公式拟合与平移都是新增分析。
