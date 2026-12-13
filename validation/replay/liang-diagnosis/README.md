# Liang 与 Liu（2005）双心室压力校勘

[论文 DOI](https://doi.org/10.1299/jsmec.48.484) · [第 487 页表 2–3 与式（2）–（7）](https://www.jstage.jst.go.jp/article/jsmec/48/4/48_4_484/_pdf#page=4) · [第 489 页图 4–5](https://www.jstage.jst.go.jp/article/jsmec/48/4/48_4_484/_pdf#page=6) · [运行记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083052130)

**撤回[旧读图结果](../liang2005/)作为论文对照的依据。** 原记录保留以追溯转录错误。这里从图 5(a,b) 取两室模拟容积，用 EON 重建图 4(a,b) 的压力，仅检验心室本构关系。图 5(e) 的实测曲线未作输入。论文给出的循环方程为通式，缺少完整分区参数和初态，尚未复算 62 个状态的闭环。

## 读图和参数修正

[提取脚本](source.py)检查出版商 PDF 的 SHA-256，按四个子图各自的横轴及有标注的纵轴刻度标定矢量路径，逐条线性插值到 $0,8,\dots,792$ ms 共 100 个相位。时间轴是 0–0.8 s。图 4 的零压刻度在下边框上方，图 5 的底边为 40 mL。曲线节点数量包含右边框之后的一点。下列为整条矢量曲线极值，表中点数不代表原始求解步数。

| 图 | 坐标轴 / 曲线编号 | 节点数 | 纵轴标定 | 曲线范围 |
|---|---|---:|---|---|
| 4(a) RV | 31 / 35 | 95 | 0–30 mmHg | 0.18–27.41 |
| 4(b) LV | 122 / 123 | 92 | 0–140 mmHg | 2.34–122.60 |
| 5(a) RV | 281 / 283 | 94 | 40–130 mL | 47.12–121.18 |
| 5(b) LV | 434 / 436 | 88 | 40–130 mL | 47.65–121.60 |

表 2 的 $(E_a,E_b)$ 分别为左室 $(6.0,0.07)$ 和右室 $(1.2,0.05)$ mmHg/mL，两室 $\tau_c=0.4$ s、$\tau_r=0.02$ s。表 3 的 $V_{\max}=380$ mL，$\beta=1.1$，$\theta=1.0$。旧版的 750 ms 周期、零容积基准、时间常数和右室提前 20 ms 均不适用。

## 三个预设情景

- `printed` 照表 3 列名采用 $T_{s,\max}=0.2259$、$T_{s,\min}=0.4299$ s。式（7）的分数项为 $\beta^4/[(\beta/T)^4+\theta^4]$。
- `ordered` 仅将两个数按实际大小赋给最小值和最大值，检查两列可能对调的影响。该解释需要作者确认。
- `ordered_both` 进一步把左室 $F_s=1-V_{LV}(0)/380$ 也用于右室，检查右室是否沿用式（2）。前两组按式（4）只缩放左室。文中仅列左室和左房的具体形式。

全部采用同步激活，假设式（2）的 $t_{s0}=T_s$。表 2–3 没有给出室间隔弹性 $E_s$，保留旧版 45 mmHg/mL 作为敏感性分析假设。没有用图 4 回归任何常数。逐时刻以冻结自由壁弹性调用 [EON](pressure.cpp)，令 $\kappa_L=\kappa_R=E_s/(e_L+e_R)$，其余耦合项为零。[独立复核](check.py)用 $z=(e_L V_L-e_R V_R)/(E_s+e_L+e_R)$ 求 $P_L=e_L(V_L-z)$、$P_R=e_R(V_R+z)$。

## 结果与剩余偏差

**代数检查通过，压力波形仍未复现。** 三个情景合计 600 个心室压力，独立计算与 EON 的最大绝对差为 $5.12\times10^{-13}$ mmHg。下表为同一 100 点网格上的压力比较，单位为 mmHg。图 4 的 LV/RV 峰压为 122.60/27.41。

| 情景 | 峰值弹性时刻 ms | LV 峰压 | RV 峰压 | LV 波形 RMSE | RV 波形 RMSE |
|---|---:|---:|---:|---:|---:|
| printed | 364.61 | 127.70 | 39.62 | 26.67 | 11.60 |
| ordered | 291.19 | 127.70 | 39.62 | 8.35 | 6.30 |
| ordered_both | 291.19 | 127.40 | 30.25 | 8.37 | 3.47 |

1. **时间影响集中于舒张开始时。** 在 $296\le t<400$ ms，按大小重新分配表 3 两列后，左室 RMSE 从 72.33 降至 20.39。320 ms 的压力从 108.24 变成 28.48，而图示为 46.23。两种解释都留下相位偏差。原文第 488 页提到心室弹性每 5 步更新一次，步长 0.5–2 ms，精确更新时刻未知。
2. **右室缩放的影响随相位变化。** 共用左室的缩放因子降低了右室峰压，但 400 ms 以后的右室 RMSE 从 1.49 增至 3.54。仅按峰压选择模型会掩盖这一问题。
3. **改变室间隔弹性无法单独消除偏差。** 式（5）–（6）相加消去间隔位移，得到必要条件 $P_L/e_L+P_R/e_R-V_L-V_R=0$。以图示压力代入，ordered 情景在 200、320、600 ms 分别得到 −25.17、+25.24、−54.85 mL。该残差衡量同一时刻图示压力、图示容积与假设自由壁弹性的相容性，不代表闭环失血。600 ms 的 LV/RV 压力均低于相应模型值，需继续核实原程序中的自由壁基线、容积零点和外压定义。

[分相汇总](summary.csv) · [关键相位](points.csv) · [完整数据包](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083052130/artifacts/16663003355) · [自动运行步骤](../../../.github/workflows/replay-liang-diagnosis.yml)

## 本地复查

在仓库根目录执行以下命令。需安装 C++17、yaml-cpp、jsoncpp、Python 3.12 和下列 Python 依赖。若结果目录已有原始 PDF，脚本直接校验并读取。

```bash
python -m pip install PyMuPDF==1.26.6 numpy==2.2.6
d=validation/replay/liang-diagnosis
mkdir -p results
python "$d/source.py" results/liang.pdf results/observations.csv
make -j4 build/libeoncardio0d.a
c++ -std=c++17 -O2 -Iinclude "$d/pressure.cpp" build/libeoncardio0d.a -lyaml-cpp -ljsoncpp -o build/diagnosis
build/diagnosis results/observations.csv > results/pressure.csv
python "$d/check.py" results
```
