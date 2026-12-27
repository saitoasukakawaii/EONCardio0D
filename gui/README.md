# EONCardio0D 可视化建模

在本机浏览器中拖入心脏、瓣膜和血管，连接端口，编辑参数，直接调用仓库中的 C++17 求解器。首次打开时载入 Sharma 四腔心闭环。点击左上方的模型名称，完整源码树可切换 21 个内置模型。Lechuga 的 4 个肺循环算例来自论文图 4 的重新拟合，定压 RA、LA 是开放边界，详见[复算说明](../validation/lechuga/README.md)。

选择「冠脉三层 · 75% 缩径（条件重建）」，点击「运行仿真」查看 `Q_Zpa`，切换到 `Q_Epi.mid` 或 `Q_Endo.mid` 查看分层流量。选中局部狭窄后填入直径减少比例，例如 0.75 对应剩余截面积 6.25%。选择冠脉层可切换独立心室与四腔耦合，指定出口瓣时须填写源内阻。仿真设置中的「每步细分」只用于 RK4。图形界面要求每拍步数乘以细分数不超过 100,000。该算例使用假设的有效狭窄长度与参考压力，[参数及四组差异](../validation/literature-refresh/cabg2025/)仅适用于模型核对。

选择「流量源 · 双储腔回路」，修改「规定流量源」模块的支路波形。运行后选择 `Q_drive` 或 `Mean_Q_drive`，摘要会显示正向、反向、净输运量及其与输入波形的净量差。选择回流支路 `Q_back` 或压力通道可返回全局摘要。参见[合成负载与解析对照](../validation/literature-refresh/ozturk2022/transfer/)。

选择「脉动边界 · 三元 Windkessel」运行，查看入口末压误差。点击「采用周期初值并重算」会修改储血容积，可撤销。选择「几何参数 · 等径血管」可通过半径、壁厚和材料参数建立 RCL。选中边界模块，在「周期边界」中粘贴时间和值。含波形的 `.eon` 工程保存为第 2 版。详见[操作与单位](../docs/periodic-boundaries.md)。

![四腔心闭环与左室时变弹性](screenshots/editor.png)

## 压容环功与出口净量

运行四腔心模型，在结果区切到「P–V 环」并选择 LV 或 RV。容积跨度来自最大与最小容积之差。出口净量由出口流量按原始步长有符号积分。选择「查看分解」可查看两者差值对应的时段、进出口贡献与跨拍修正，并下载当前心腔的指标 JSON。只有一进一出、无房室膈扫掠且容积有变化的心腔提供差值分解。未达到周期判据时保留开放路径的功。详见[公式、采样约定与核验](../validation/literature-refresh/pressure-volume/)。

## 区分运行日志与报错日志

点击工作台顶部「日志」。0D、瞬态、0D–1D（包括参数研究和独立 1D 波形试算）、反演配置和原生反演任务、登记的反演与医学网格操作在各自页面记录事件。点击报错计数可直接查看新错误。

- 「运行日志」记录开始、求解阶段、进度、可用的数值诊断及完成状态。达到最大拍数仍未收敛、主动取消和成功退出时的警告以警告级别显示。
- 「报错日志」记录校验、作业提交、原生进程或结果读取失败。混合求解器独立排空 stdout 和 stderr，仅 stdout 可更新原生进度。失败时优先使用 stderr 末尾的错误详情，兼容只向 stdout 输出的旧程序。
- 用关键词、任务编号或模块名筛选。复制和下载只包含当前分类下的匹配记录，时间为 UTC。取消「跟随最新」可停留在正在阅读的位置。清空只影响当前分类，不删除求解结果。
- 日志保存在当前页面的内存中，每类最多 500 条，每条正文最多 2000 个字符。刷新或离开页面之前请先下载。日志按状态采样，不是完整控制台转储。请在分享前核对错误详情中的本地路径和标识。

内部候选包使用 [spdlog v1.15.3](https://github.com/gabime/spdlog/tree/6fa36017cfd5731d617e1a934f0e5ea9c4445b13) 的头文件构建 0D 原生运行记录。源码构建可设置 -DEON_SPDLOG_SOURCE_DIR 指向该版本源码根目录。GUI 按进程设置 EON_GUI_LOG，识别带 EON_RUN 前缀的记录。标准输出保持原有 JSON 协议。未配置此依赖时仍有前端状态和报错记录。

## 新手引导与科研绘图

首页提供[分步教程](static/tutorials.html)。运行服务后打开 `/tutorials.html`，从算例进入对应引导。0D、瞬态与反馈、联合建模、周期反演编辑、任务提交、结果诊断、EONOpt 报告、套件交接和证据复核各自记录引导进度。联合工作台另有参数研究引导，随局部敏感性、反演、Morris、Sobol/Jansen 切换。单独的任务提交页使用 [本地原生反演服务](phase_inverse_server.py)。引导不代替运行和验收。

- 选中模块可查看核心关系和参数含义。公式解释限定在标注的假设下，具体可选项及数值离散以求解器为准。
- 在联合画布双击 1D 血管主体、按 Enter 或点击「血管详细参数」。单次提交一段，预览直径、截面积和网格长度，应用后可撤销。历史档案只读。应用会清除失效结果，请先保存。
- 0D 波形与压力容积环、瞬态窗口、混合工作台曲线、原生反演散点均可在图旁打开「科研绘图与导出」。只读 EONOpt 报告对接受迭代记录提供纯浏览器制图。支持 PDF、EPS、SVG、EMF、TIF、PNG、JPG、WebP、GIF。GIF 为单帧，矢量文字编辑请选择 SVG。
- 同一张图最多 32 条序列、20 万个点，其中独立散点最多 1 万个。打开导出时按统一坐标界限分批提交，不抽稀、不按横轴重排。单次请求上限 1 MiB、4 万点、12 秒，最多同时运行两个绘图进程。绘图出错时请缩短时间窗、减少通道或核对组件路径。

### 动脉树与波形实验

选择 Network1D，点击「动脉树编辑与波形」。表格按血管标识独立编辑，应用时校验整棵树并记为一次可撤销操作。单击拓扑中的血管或名称可切换单段详情。显示名称只用于 0D 画布，.eon 保存别名，YAML 保持求解标识。

在独立 1D 试算中，每个外端口指定一条压力或流量波形。时间从零开始，严格递增且覆盖整个时段。普通两列 CSV 的可选表头为 time_s,value。入口流入和出口流出为正。求解器以 SI 接收数据，按 CFL、波形折点与输出区间划分子步，在子步中点插值。ports.csv 给出每个区间的起止时刻、容积平衡余差以及时间平均压力、轴向流量。请区分均值和端点瞬时值。试算不覆盖 0D 耦合条件。完整练习见[分步教程](static/tutorials.html#vessel)。

试算完成后，端口表按输入编号显示全程时间加权均压、平均轴向流量和有符号轴向净体积。给定量偏差取各区间原生均值与分段线性输入积分均值之差的最大绝对值，压力用 Pa，流量用 m³/s。容积余差显示每个输出区间余差的绝对值峰值、代数和与绝对值之和，区间内子步误差仍可能相消。各项仅供诊断，不自动判定收敛或守恒通过。

「端口 CSV」保留原生数据。「下载试算报告 (JSON)」同时保存树标识、实际试算草稿与 SI 边界输入、端口统计和原始 CSV 文本。修改输入会清除当前结果，请先下载。端口列、单位、时间网格或数值不符合请求时，工作台拒绝展示和导出，并将原因记录到报错日志。

源码构建独立试算需使用 cmake -S gui/artery 作为混合运行时入口，传入 EON_COUPLING_SOURCE_DIR、EON_CARDIO0D_SOURCE_DIR 和 EON_CARDIO1D_SOURCE_DIR，其余选项参照当前平台的候选构建工作流。运行 python gui/artery/check_wave.py 并传入 eon-multiscale 路径以检查流量符号、跨折点区间平均、压力和缺失输入。

### 源码构建绘图组件

便携候选包内置绘图组件。源码环境在仓库根目录执行以下命令。

```bash
cmake -S gui/plot -B build-plot -DCMAKE_BUILD_TYPE=Release
cmake --build build-plot --target eon-plot --config Release --parallel 3
```

[Matplot++](https://github.com/alandefreitas/matplotplusplus) 固定在 `2ccbb7ff86295bb4d3aca2938dce09ca3accb1ef`，首次配置校验归档 SHA-256。离线构建可增加 `-DFETCHCONTENT_SOURCE_DIR_EON_MATPLOT=/absolute/path/to/source` 指向同一修订。保留随包许可证。也可在启动前将 `EON_PLOT_EXE` 指向可信的可执行文件绝对路径。

交互图保留游标与现有选择。导出预览调用 Matplot++ 的 figure、axes 和 plot 接口及自定义路径后端，浏览器在同一场景上绘制坐标、中文、图例并编码文件。无需安装 Gnuplot。仅当组件未配置时使用明确标注的浏览器模式。服务只接收数值界限和坐标，不接受命令、文件名或模型配置。

运行 `python gui/test_research_tools.py` 需 PyYAML、Pillow、Playwright Chromium 和已构建的绘图组件。可用 `EON_TEST_BROWSER` 指向已安装的 Chromium，`EON_FIGURE_TEST_OUTPUT` 可指定已有目录保留九个测试文件。

## 启动

**Windows x64** 完整解压便携包，双击 `EONCardio0D-GUI.exe`。也可以在源码根目录双击 `Start-GUI.cmd`，首次启动时自动编译。参见 [Windows 构建与运行](../docs/windows.md)。

**Ubuntu 或 Debian** 在仓库根目录执行以下命令。

```bash
sudo apt-get install build-essential pkg-config libjsoncpp-dev libyaml-cpp-dev python3-yaml
make -j4 gui
```

如果已经用 CMake 构建，直接指定程序位置即可。默认打开 [本机页面](http://127.0.0.1:8765/)。终端中按 Ctrl+C 关闭服务。

```bash
python3 gui/server.py --eon build-cmake/eon-cardio0d
```

无桌面浏览器的环境可用 `make gui GUI_ARGS="--no-browser --port 8765"`，在同一台机器上打开本机页面。仅支持本机访问。

源码运行时依赖 Python 3 和 PyYAML，Windows 便携包已内置这两项依赖。网页资源已随仓库提供，无需 Node.js、前端构建步骤或在线 CDN。建议使用带鼠标的桌面浏览器。

## 三个组件搭建一个四腔心循环

1. 点击**新建**，拖入**四腔心**。它展开成 LA → MV → LV → AV 和 RA → TV → RV → PValve 两条路径。各心腔及单向瓣可独立编辑，初值取自 [mixed.yaml](../examples/mixed.yaml)。
2. 再拖入两个**二元血管 RC**。点击卡片，在右侧填写下表中的入口名称和参数。保留自动生成的模块名称。入口名称用于标识压力节点。
3. 从实心出口拖向空心入口。将 AV 连到第一段 RC，再从它连到 RA。将 PValve 连到第二段 RC，再从它连到 LA。点击**自动布局**，画布上应有 10 个模块和 10 条连线。
4. 保留默认后向欧拉法、75 bpm、每搏 800 步，点击**运行仿真**。在结果面板切换压力、流量、容积或左室 P–V 环。上述三次添加、连线、导出和求解由 [浏览器测试](test_editor.py) 覆盖。

| 组件 | 入口名称 | R (mmHg·s/mL) | C (mL/mmHg) | Vinit (mL) | 连接方向 |
| --- | --- | ---: | ---: | ---: | --- |
| 体循环 RC | AO | 1 | 1.2 | 100 | AV → RC → RA |
| 肺循环 RC | PA | 0.12 | 4 | 60 | PValve → RC → LA |

这组 RC 数值用于演示接线和计算流程。需要比较文献结果时，选择对应的内置配置并查阅[验证记录](../validation/val/README.md)。

## 四腔心的三种连线

![KS 示例中的血流、左右房室力学耦合和四腔心共用周期](screenshots/coupling.png)

点击左下角的**力学耦合**或**共用周期**可单独显隐对应连线。显隐仅作用于画布，不改变模型、仿真结果或导出的 YAML。图例中的周期由仿真设置的心率实时计算。

| 线型 | 含义与操作 |
| --- | --- |
| 蓝灰单向实线 | 血流路径。从实心圆拖到空心圆。箭头表示流量正方向。 |
| 洋红双向虚线 | 房室力学耦合。添加 Diaphragm 后，从心房和心室的菱形端口分别拖到标有“房”和“室”的方口。点选虚线可查看两端，按 Delete 断开，Ctrl+Z 撤销。 |
| 青绿时钟点线 | 两个及以上心腔共享同一心动周期 `T = 60 / hr`，各腔激活相位可不同。这是只读标注，未增加血流或力学方程。 |

切换到 **KS · 房室耦合** 可查看两对房室相互作用。Left 连接 LA 与 LV，Right 连接 RA 与 RV。每对有两条力学连线，对应 YAML 的 `atrium` 和 `ventricle`。血流仍分别经过二尖瓣和三尖瓣。Sharma 示例和拖入的四腔心默认只显示血流与共用周期。

## 已验证的公开模型

从内置模型列表顶部选择 [Shi & Hose 或 Regazzoni](../examples/verified/README.md)，可从四腔压力、容积及瓣口流量复查闭环。独立双 Hill 心腔按给定时标和指数激活。**Mynard 双 Hill** 另有间隔与心包耦合，需关联四腔力学模块。

通过“打开”可载入 `examples/verified/vascular` 的七个恒流网络。在 `C` 元件填写正的 `beta` 可启用指数型顺应性，`C` 此时表示零跨壁压下的顺应性。余弦激活心腔的 `Pactive` 可设置与激活同步的压力源。两者均使用 RK4。Windows 包的 `examples/varanis_comparison` 保留两套肺动脉阻力，详见[原文参数差异](../validation/replay/arteries/README.md)。

## Mynard 四腔耦合

左上角选择 **Mynard · 四腔耦合** 即可打开[纯 0D 示例](../examples/mynard.yaml)。中央模块用洋红双向虚线连接四个心腔。左上 LA、右上 LV、右下 RA、左下 RV 是独立的力学端口。流量仍通过蓝灰色实线连接的瓣膜和血管。选择中央模块可核对四个端口的实际心腔名称，并编辑指数心包约束参数。

- 从空白画布搭建时，添加四个激活函数为 **Mynard 双 Hill** 的心腔，并将菱形端口分别拖到中央模块的对应方口。名称与端口的对应关系由连线决定。同一心腔不能再接 KS 膈膜。此模型使用 RK4。
- 心腔预览显示自由壁弹性。心包压、间隔相互作用、房室平面和源阻参与求解。房室平面系数按 [2016 勘误](https://doi.org/10.1007/s10439-016-1564-z)设置，LA 为 0.033，RA 为 0.050，心室为 0。改名后连接通过节点编号保留，导出 YAML 时写入新的名称。
- 运行后可在波形选择器查看 `Ppc_Heart` 心包压与 `Zeta_MV` 二尖瓣开度。四个心腔均可查看压力容积环。闭环的外周回路由 0D 模块构成。

## 端口与参数

| 模块 | 连接规则 |
| --- | --- |
| Chamber、C | 压力节点，可接多条支路。心腔显示随心率和激活参数变化的 E(t) 预览。 |
| Valve、Orifice、Leaflet | 放在两个压力节点之间。分别表示单向瓣、孔口瓣和动态瓣叶。 |
| R、RL、RCR | 各有一个上游压力节点和一个下游压力节点。RCR 的中间压力节点封装在内部。 |
| RC、RCL | 自带入口储血节点和出口支路。出口直接接下游压力节点。导入也接受 RLC 别名。 |
| Junction | 无储血的分叉节点。可接正阻力和附加二次损失。`Qsource` 为外部供流，正值流入，负值流出。 |
| Pressure | 给定压力 P（mmHg），用于开环入口或出口。定压边界不储血，容积守恒检查会扣除边界累计净流入量。 |
| MynardHeart | 四腔耦合，四个端口按 la、lv、ra、rv 关联四个不同的 Mynard 心腔。 |
| MynardValve | 变面积瓣，设置面积、长度、密度、开闭系数及初始开度和流量。 |
| Bed | 压力相关微血管床，接在上下游压力节点之间。 |
| CoronaryLayer | 选择关联的四腔耦合模块、室壁区域及深度。两端接 C、RC、RCL 或定压边界，机械驱动通过模块名关联。四腔耦合模块改名会同步更新引用。 |
| Diaphragm | 房室耦合，“房”接心房，“室”接心室。每个心腔至多参与一对。 |

冠脉层使用 RK4。接在 RC 或 RCL 上时，冠脉层取该模块的入口压力节点，原有出口仍须独立连接。

箭头定义流量正方向。两段纯支路之间需要压力节点。将多个分支接在 RC 或 RCL 的入口处时，可将该段拆为 C 和 R 或 RL，再从 C 引出各条支路。需要访问 RCR 内部节点时也应显式拆分。

**仿真设置**可修改心率、步数、拍数、周期误差和积分器。Orifice、Leaflet 和 Diaphragm 要求 RK4。普通心腔的 S 和 Slope、惯性单向瓣、静态阻力 Junction 均可在独立 0D RK4 下使用。遇到开闭事件请将每拍步数加倍检查波形。积分器或参数不兼容时，点击画布上方的检查提示可查看原因。

## 保存与操作

- **打开**支持 YAML、JSON 和 .eon。YAML 请使用单文档和显式字段，不使用别名或自定义标签。导入时按连接关系布局，保留求解器参数和模块顺序。导出 YAML 时会重新排版并去掉注释。
- **导出 YAML**生成可直接交给 `eon-cardio0d` 的配置。旁边的下拉菜单可保存 **.eon 工程**，同时保留坐标与未接完的连线。浏览器自动暂存当前工程，切换模型之前可用 Ctrl+S 单独保存。
- 拖动空白处平移，滚轮缩放，F 适应画布。选中卡片或连线后按 Delete 删除，Ctrl+D 复制模块，Ctrl+Z 撤销，Ctrl+Shift+Z 重做。
- 改变拓扑或参数时清除已显示的旧结果，单纯拖动卡片会保留结果。在波形上移动指针或使用左右方向键读数。CSV 下载包含最后一拍的完整网格。

## 仿真结果与边界

Lechuga 的右心算例默认对比右心室与肺动脉压力（`P_RV`、`P_PA`）。可在下拉框中查看右房、左房定压值。定压边界没有对应的储血容积，P–V 环列表会跳过这些节点。

### 检查主动脉窦关瓣后的振荡

分别打开 **Sharma · 四腔心闭环** 和 **Sharma · 窦压校准对照**，点击运行后选择 **关瓣放大**。蓝线为主动脉窦压力 `P_AO`，红线为下游体动脉压力 `P_SA`。竖线标出发生过开放后瓣叶最终回到 0 且持续闭合的第一个时间点，早先的流量过零不会触发。窗口从其前 30 ms 至后 100 ms，保留原生网格的每一步，末拍边界处截断。

空心圆是论文图 2a 里主动脉窦压的五组谷峰估读值，未作对齐。只在配置与上述两个输入完全相同时显示。校准例改变体静脉初始储量与主动脉瓣涡旋系数，详情见[波形对照](../validation/replay/sharma-sinus/README.md)。其他具有同名 LV → AV → AO → SA 结构的完全闭合瓣叶算例可放大查看自身曲线。下载的 CSV 始终保留整拍全通道。

![Sharma 示例末拍压力](screenshots/simulation.png)

[查看放大的左心室 P–V 环](screenshots/pv.png)

在「仿真设置」的「周期收敛」中可指定连续达标拍数 `stable_cycles`，默认 1，必须为小于最多心搏数 `max_cycles` 的正整数。每拍从第 2 拍起与上一拍比较，误差低于容差则累计，未达标则清零。达到最少心搏数且满足连续达标要求时，求解器报告收敛。结果栏同时显示当前连续达标拍数和要求。清空输入框会恢复默认值，导出时省略该字段。

模型检查通过仅表示前端的参数和拓扑检查已通过。数值收敛由 C++ 求解器单独判断。KS 的两套内置配置在指定的 11 拍结束时仍未收敛，界面会明确提示并保留最后一拍。图中 Sharma 示例使用原配置。心输出量和净搏出量取决于程序能否找到 Q_AV，平均主动脉压取决于 AO 压力节点。改名会影响这些指标的显示。

图形服务在临时目录中调用原生程序，限制为 256 个模块、每拍至多 100000 步、模块数与步数的乘积不超过 1000000。单次计算限时 90 秒。接口请求上限 1 MiB。整拍预览每列最多显示 3000 个采样点，不从抽样曲线反算指标。服务在内存中最多保存最近 4 份 CSV，合计不超过 64 MiB，退出后清空。大规模批处理可导出 YAML 后使用命令行。

## 实现与测试

- [Drawflow 0.0.60](https://github.com/jerosoler/Drawflow/tree/ef8a88cdfbf2010cc0b641b94278be6db413938b) 处理节点手势和端口连线。仓库随附[原始 MIT 许可](static/vendor/LICENSE)。[画布适配](static/canvas.js)负责端口方向、箭头和缩放，[连线显示](static/channels.js)区分物理端口和心动周期标注，[模型转换](static/model.js)按节点 ID 重建压力引用，[本地服务](server.py)负责文件转换与运行。计算方程仍由 [C++ 核心](../src) 实现。
- 测试命令从根目录执行。模型测试使用 Node.js 22.7 或更高版本。浏览器测试另需 Playwright 和 Chromium。非默认构建路径可通过环境变量 `EON_EXE` 指定，已有 Chromium 可通过 `EON_CHROMIUM` 指定。

```bash
node gui/test_model.mjs
python3 -B gui/test_server.py
python3 -m pip install playwright
python3 -m playwright install chromium
python3 -B gui/test_editor.py
```

### 新增的两个闭环

- **CVSim · 六分室静息** 采用上游固定节律、无反射工况。第 24 拍的 18 条波形和 6 项积分均有[独立程序对照](../validation/replay/cvsim6/)。
- **Sharma · 联合拟合（探索）** 可核对心房激活、二尖瓣流量、左室压容环及主动脉窦振荡。每拍 40000 步，“关瓣放大”显示 5201 个样本。该例使用图示数据估计参数，详情见[联合拟合记录](../validation/replay/sharma-joint/)。


## 瞬态工作台（实验性）

保留原“运行仿真”的周期求解流程。点击“瞬态计算”将当前已接好的网络快照交给新工作台，选择 Hybrid BE/BDF2 或固定拓扑 CVSim-21 连续起搏生理模型，设置时长、输出频率和误差容差。CVSim-21 可独立设置双反射、体位角度与过渡/保持时间；这不是任意网络的自动反馈绑定。显示绝对时间全时段波形、守恒误差、事件记录，支持完整波形 CSV、事件 CSV 与摘要 JSON 下载。预览抽样不影响完整输出；瞬态完成不代表周期收敛。回落模型属于独立工程协议，不是临床验证。

先构建实验性 [统一瞬态接口](../experimental/transient-api/README.md)，然后从源码启动：

```bash
cmake -S experimental/transient-api -B build-transient -DCMAKE_BUILD_TYPE=Release
cmake --build build-transient --config Release --target eon-transient
python3 gui/server.py --eon build/eon-cardio0d --transient build-transient/eon-transient
```
Windows 使用 Release/eon-transient.exe。可通过 --transient-profile 指定本地 CVSim-21 配置；默认从接口目录读取。未安装新求解器时原 GUI 不受影响，瞬态页提示不可用。Windows 新构建的便携包包含瞬态求解器和模型模板。图形界面保留 90 秒计算上限和输出数据量限制，长时间/大规模计算请导出 JSON 后使用命令行。

工作台在配置修改后清除旧结果；计算期间冻结表单。GUI 请求共享原周期求解的运行槽，避免并发计算。Windows 资源阶段复制新服务模块与 CVSim-21 模板，支持孤立 Python 启动；新 Windows 打包目标同时编译 eon-transient.exe，新增实际解压测试验证隔离运行与短瞬态计算。

### 命名反馈工作台

选择“命名生理反馈 · 当前网络”，以表单添加显式压力节点到执行器的控制绑定。支持 HR、阻力倍率、收缩力倍率和非应力容积。绑定列表与网络快照一起导出为瞬态 JSON，不改写原周期建模画布或物理血流连线。载入解析反馈示例可查看延迟响应、守恒量和真实 phase_reset 事件。此后端仅支持原生命名反馈模块已列明的 DAE 子集，使用固定最大步长 BE；不是任意拓扑的 CVSim 反馈，也不是临床验证。已有旧版 eon-transient 需重新编译。Windows 打包附带短解析示例与本机隔离测试。

### 主画布反馈模块（实验性）

模块库新增“生理反馈控制器”，可拖放、移动、复制、撤销和保存。紫色 P（压力输出）→ 测（测量输入），控（指令输出）→ 执（参数执行端）支持拖线或依次点击。HR 控制直接绑定全局心率。右侧参数栏修改控制器或断开连接。反馈引用存储为稳定模块 ID，改名后瞬态导出按当前名称转换；删掉物理模块会断开相应控制引用。反馈控制器不会加入血流网络或传统周期 YAML；点击运行仿真/瞬态计算将完整配置发送至命名反馈瞬态后端，保存 .eon 工程可恢复控制连线。受支持的 DAE 子集和物理验证范围不变。

## 实验性 0D–1D 工作台（MULTISCALE-GUI）

从原有 GUI 顶栏选择“0D–1D 工作台”或“转入 0D–1D”（复制当前画布，不修改原工程），支持拖放模块、双端点连线、参数编辑、v2 工程保存和重新打开。有限的纯 0D v1 模块可迁移为混合草稿；RC/RCL/RLC 按原生方程拆为入口 C 与出口 R/RL，省略 V0 时保留原生零默认值；遇到不支持的本构、未支持的力学依赖则明确拒绝，原始 v1 工程仍由原工作台处理。旧周期收敛设置不会被当作新瞬态计算设置。真实原生求解需要独立构建 [EONCardioCoupling PR #17](https://github.com/saitoasukakawaii/EONCardioCoupling/pull/17)，并确认其 CI 验证通过。

```sh
export EON_MULTISCALE_COMPILER=/absolute/EONCardioCoupling/tools/multiscale_graph.py
export EON_MULTISCALE_EXE=/absolute/EONCardioCoupling/build/eon-multiscale
python3 gui/server.py
```
Windows 可使用对应环境变量；若当前 Python 不可作为子进程，显式提供 EON_MULTISCALE_PYTHON。没有真实求解器时仍可离线编辑，计算按钮禁用。任务与原 0D 计算共用并发锁，支持取消与真实进度、600 秒及 64 MiB 输出保护。结果只在成功退出及完整文件收据后开放下载。空间后处理支持原生弹性管壁压力、面积、流量、最多四个单元探针、逐帧空间分布和传播动画，另可显示接口残差及 Newton 迭代。不会使用近似压力或合成数据。黏弹性总压力尚未验收。Windows 打包阶段包含新桥接代码和网页资源，但混合求解器跨平台联合发布未验收。

支持普通弹性动脉、平衡重构渐缩动脉、静脉，以及显式外部端口的 YAML/JSON 血管树封装。树导入仅接受明确支持的原生参数及拓扑，且需匹配全局血液和求解设置。简单顺应性和 Liang 心腔可通过直接压力驱动储血模型与 1D 端口连接，不插入虚构阻力；原生 BE 对比、混合直接储血算例及联合浏览器 CI 尚待通过。内置四个算例均为合成回归案例，不代表文献波形复现或临床验收。

### 0D–1D 新手引导

在工作台首页的 **0D–1D 联合建模** 卡片中，选择 **第一次使用？开始 6 步引导**，或在混合工作台顶栏点击 **新手引导**。首次访问也会提供可关闭的邀请；可以直接继续工作，之后随时重新打开引导。引导卡片显示当前步骤，并突出对应的真实操作位置。

1. **选起点**：可从“单段血管”等内置模板开始；选择后由您点击 **载入算例**。该操作会替换当前画布，已有工程请先保存，也可以保留当前工程继续阅读引导。
2. **看模型与参数**：查看画布上的组件和连线，点击组件后在右侧核对参数。需要时使用 **适应画布** 查看完整网络。
3. **检查拓扑与设置**：核对时间、血液及耦合设置后，点击 **检查拓扑**。编译通过只表示当前模型可编译，数值收敛需在运行后另行检查；物理参数或连接改变后需要重新检查。
4. **运行原生求解**：由您明确点击 **运行原生求解** 提交任务，运行中查看进度和状态。原生程序尚未配置时，引导会说明当前按钮不可用的原因，仍可继续阅读操作流程。
5. **查看结果**：完成后查看压力、流量、面积及原生诊断；周期任务还需核对周期收敛状态。尚无可显示结果时，引导停留在可用的状态区域，不把阅读步骤当作计算完成。
6. **保存工程与证据**：使用 **保存含分组工作台** 保留模型和视觉布局。在线结果提供 **下载完整原始证据 ZIP** 时，另外保存该 ZIP；查看离线历史结果时，应保留打开的原始 ZIP。保存工程不等于保存本次原生计算证据。

**下一步**、**上一步** 和 **定位** 只帮助阅读与寻找界面位置，不自动载入模型、提交任务或下载文件。可以随时退出；退出或完成引导只记录引导的浏览状态，不代表模型或结果通过验收。历史只读证据保持原有编辑与运行限制，引导会说明可查看、可导出的内容，不会把只读工程转为可编辑工程。

### 原生血管树的守恒结点设置与迁移

可编辑导入 YAML/JSON 血管树或包含 `Network1D` 的 `.eon` 工程时，必须在该网络的原生
`solver` 中明确写入布尔值 `couplingConservativeJunctions: true`，例如：

```yaml
solver:
  Period: 0.8
  Ccfl: 0.5
  couplingConservativeJunctions: true
```

该设置控制 1D 内部结点的守恒修正路径。冻结的 1D 运行器省略该字段时默认 `false`，
因此普通工程导入器和匹配图编译器拒绝缺失、`false`、字符串或数值代用品，不会在导入或展开时
静默补成 `true`。先保留原工程与已有证据，审查旧分叉设置和受支持拓扑，确认采用此
数值路径后另存迁移版本，再执行原生拓扑编译。拒绝导入会保留当前画布。

内置封装树显式使用该设置；匹配的图编译器也对从独立血管组件生成的 1D 配置显式启用。
编辑血管参数和展开封装树应保留一致的原生 manifest。修改该设置需要新的候选验证，
不能把旧设置的数值结果改标为新设置已通过。接口流量/体积验收阈值不因迁移放宽。

历史 native ZIP 使用单独的“打开原生证据 ZIP”入口。先核对全部原始文件摘要，再完整
校验工程结构、血管参数和拓扑；仅对未设置或布尔 `false` 的旧选项保留只读兼容，
错误类型仍拒绝。界面明确显示“历史血管树只读视图”，不补值或改动原始 graph、manifest、
收据及文件摘要。可查看、导出和比较原有波形，禁用图编辑、编译、运行、在线研究、参数
方案、批次、工况和工程版本操作。比较基准不是在线标定基线。另开通过当前校验的工程、
新建工程或载入当前模板才能退出，进出只读模式均清除撤销/重做链；刷新/首页交接和
存储恢复不会放宽普通校验。只读结果档案按内容导入，与可编辑 `.eon` 工程区分，仍可
保留历史查看能力。原始 ZIP 应另行保存；另存的历史工程副本再次编辑导入时仍须迁移。

连线可点击选中后删除，或者在右侧连接管理列表选择并删除；列表适用于相邻、重叠或复杂分叉模块。直接转入的旧工程若包含不支持的生理反馈或力学参数，明确拒绝迁移，不自动删除方程。

### 多尺度拓扑预检查及 0D 后处理

配置 EON_MULTISCALE_COMPILER 后即可独立执行“检查拓扑”，无需已编译求解器。通过后显示原生 0D/1D/储血子域及各耦合接口映射，支持导出同一份 manifest；修改物理参数或连线后自动失效，求解时仍重新编译。0D 波形按原生记录换算为 mmHg、mL、mL/s，P–V 图使用相同时间戳的压力和容积配对，不补造闭合轨迹。新增封装血管树和两完整心动周期内置算例；后者不是临床数据或周期收敛证明。

### 自动周期收敛（GUI-21）

选择“自动周期收敛”或内置四腔心周期算例，指定相位数、最大拍数、连续达标拍数、相对及各 SI 绝对容差。计算结束明确显示是否收敛；最大拍数用尽仍保留真实末拍。周期结果保存末两拍全通道、原生标签及逐拍误差历史；支持同相位波形比较、0D P–V、1D 空间剖面及收敛曲线。长周期的原生 console 持续排空，只保留有界错误尾部；64 MiB 限额针对实际文件。CLI 与 GUI 共享同一求解器，不以固定时长完成冒充收敛。较大结果可下载全部 CSV，浏览器交互预览仍有单文件 8 MiB 限制。需配套 Coupling #22 的原生周期输出格式。

### MULTISCALE-GUI-22: local reference waveform comparison

After a native periodic run, select a result channel and expand the reference workbench. Import a local, unquoted two-column CSV (2–100000 rows, maximum 4 MiB), with strictly increasing `phase_s` and one quantity-specific column shown by the UI. SI and explicit display-unit columns are supported; interface inward flow is distinct from vessel flow. Enter the reference DOI or experiment identifier. The optional offset adds seconds to the reference phase; the tool never fits or rescales time automatically.

The original native final beat is linearly interpolated at reference timestamps inside the overlapping range only. The report includes sample coverage, overlap span, unweighted sample RMSE/MAE, signed simulation-minus-reference bias, maximum absolute error, matched pairs, units, channel metadata and native convergence state. No extrapolation or acceptance threshold is applied. The imported file stays in the browser. Model edits or reruns clear the comparison; changing the source, channel or offset invalidates export until recomputed. A native-output-derived browser fixture checks import and exact agreement; it is not literature validation. Actual published reference curves and acceptance criteria must be reviewed separately.

### MULTISCALE-GUI-23/24: native parameter study and EONOpt inverse

Start the existing loopback GUI with `EON_MULTISCALE_COMPILER` and `EON_MULTISCALE_EXE` configured. To enable calibration, also configure `EON_OPT_CALIBRATION` to an operator-trusted absolute path to EONOpt's `tools/calibration.py` (CI pins EONOpt c9d262f32149b38206d12cc52f93973ed44081b8). The GUI never accepts executable specifications or command/path overrides from the browser.

Run a native 0D–1D graph first. The parameter-study panel becomes available for completed transient runs, or converged periodic runs. Select 1–4 positive numeric model parameters and set physical bounds (default ±30% is only a starting point), then choose 1–4 native pressure/flow/volume/area channels. Sensitivity reuses the baseline and samples up to 24 times per channel; bounded finite differences report physical derivatives, normalized columns, and normalized RMS ranking. This is local, not Sobol or Morris global sensitivity.

For inverse, select channels and provide a two-or-more-row per channel CSV with header `channel,time_s,observed_si,sigma_si`. Channel numbers match the current ordered selection. Use actual SI observations and strictly positive uncertainty; the template deliberately leaves both empty. The bounded EONOpt Gauss–Newton callback compiles and runs the native graph for each distinct candidate; no extrapolation, no artificial waveforms. The optimizer stop reason is reported literally; "stalled" or evaluation limit does not mean converged. The residual budget is at most 48, plus at most 2 per parameter for final sensitivities; repeated exact candidates and the source baseline are reused. One shared native job slot, cancellation, 30-minute total study deadline and per-candidate output cap apply.

Results contain native observation vectors, weighted residual objectives, iteration history, sensitivity columns, graph and runtime hashes, and per-candidate native receipt hashes. Intermediate raw candidate files are removed to bound disk use. Original baseline results remain subject to the existing job retention policy. Download the calibrated graph or explicitly apply it to the current canvas; a new solve is required. No automatic save or writeback. No independent holdout, posterior uncertainty, patient/clinical validation, or distributed campaign is claimed. Analytic fixture tests exercise numerical and data contracts; a real native browser qualification is separate.

Native browser regression now requests a real sensitivity study and fits a distinct synthetic native forward trajectory (inlet resistance 0.12) through the GUI, with objective reduction and parameter recovery gates. This is a synthetic code-path qualification, not experimental validation; CI must actually pass.

The report also contains per-channel normalized RMS, column cosines and a local numerical-rank diagnostic from pivoted modified Gram–Schmidt with two reorthogonalization passes and a relative 1e-8 threshold. Rank deficiency is displayed explicitly; full rank is not global uniqueness or a posterior uncertainty estimate. Applying a non-converged optimizer result requires an explicit warning confirmation.

### MULTISCALE-GUI-26–29: imported vessel parameters and global designs

The study parameter selector now exposes positive explicit E, radii and wall thickness values inside supported imported Network1D vessel entries, by unique native vessel label. Topology, material-model type, cell counts, and connectivity are not mutable study parameters. Default bounds remain user-adjustable. Select up to 8 parameters and 8 channels (512 total observation samples); local inverse budget up to 96 residual evaluations plus final finite differences.

To enable global studies set `EON_OPT_DESIGN_CLI` to the trusted compiled `eonopt_cli` executable from EONOpt PR #2. The UI enables Morris and Sobol/Jansen when configured. The fixed operator executable generates physical sampling points, the same native 0D–1D compiler/runner evaluates them, then EONOpt computes the indices from the ordered scalar responses. No browser-supplied commands or paths. Morris uses r(d+1) rows; Sobol uses N(d+2) rows. The exact design row count must fit the declared budget and hard maximum 192; default 30-minute study deadline still applies. This is an exploratory small-budget mode, not adequate evidence of converged Sobol estimates. Repeated physical points are cached in-memory within a study.

For each observation channel, the scalar functional is its trapezoidal time mean over the selected native sample window, normalized by the maximum absolute baseline value. Each selected parameter is independent uniform in its declared physical bounds. Morris reports signed mean, mean absolute elementary effect and sample standard deviation. Sobol reports raw first and total Jansen effects without clipping negative estimates; zero variance is undefined. A report includes the exact design rows, normalized scalar responses, extracted native vectors, runtime/CLI hashes and native receipts. No calibrated graph is produced by global analysis. A future campaign interface is needed for large converged analyses and persistent raw results.

The native-browser regression runs the imported two-vessel tree with a 0D resistance and its root vessel modulus selected, checks an over-budget rejection, executes small real Morris/Sobol designs, and audits row accounting, downloadable report identity and absence of a calibrated graph. This is a code-path smoke test, not a converged sampling study.

### MULTISCALE-GUI-30–34: bounded algorithms, multi-condition inversion and Gaussian diagnostics

Configure `EON_OPT_CALIBRATION` with the EONOpt PR #3 calibration.py revision. Inverse mode selects bounded Gauss–Newton or derivative-free coordinate Pattern Search. Its mesh-size termination is distinguished from gradient convergence. Optionally provide parameter-specific independent Gaussian priors in a CSV with header `parameter,mean,sd`, using the graph parameter name and physical units; the optimizer minimizes training weighted residuals plus prior residuals. No prior is assumed unless supplied.

For a campaign, run a native baseline, choose observation channels and paste actual observations with positive SI uncertainty. Enter a unique data identifier and case name, then capture the case as train or holdout. Change the operating conditions or open another model with matching shared parameter labels/types/initial values, run its baseline, and repeat as needed. The current baseline is always training; at most two additional cases are allowed. All captured data are session-local and the server retains at most six jobs. Distinct native compiled configuration hashes, baseline IDs and user-declared data identifiers are enforced; this does not prove statistical independence. No holdout response is included in the objective or sensitivity Jacobian. Held-out baseline is reused and its fitted response is evaluated only after the fit. Budget accounts for train case count, final finite differences and holdout solve, capped at 192 native evaluations. Report contains per-case scores/observations, native receipts, and separate prior objective. Only the current calibrated graph is applied to the canvas; `calibrated_cases.json` exports all case graphs with shared final parameters and preserves each independent condition. Exact duplicate observation payloads are rejected, and each payload hash is recorded; hashes do not establish experimental independence.

The EONOpt diagnostic reports interval-normalized, measurement-weighted data Fisher information and singular values/rank, prior-augmented rank, audited physical covariance, correlations and unconstrained marginal 95% Gaussian intervals if available. Rank deficiency and inverse-audit failure suppress covariance; full rank is not global identifiability. Declared priors can regularize the local approximation without increasing data rank. A data-only covariance is not called a Bayesian posterior. Bounds, model discrepancy, unknown noise covariance and nonlinear posterior effects are not captured. No clinical validation claim.

Qualification includes analytic training/holdout separation (vary held-out target without changing fit), prior MAP and uncertainty oracles, duplicate configuration/data rejection and the native browser workflow capturing an independent synthetic boundary-condition case. Real data independence and clinical validity require external evidence. CI is required before release.

### EONOpt 反演报告

顶部“反演报告”打开独立的只读工作台。导入 EONOpt 生成的 `inverse_report.json`（schema 1，最大 16 MiB），查看初始/反演参数、局部高斯标准差和协方差、训练及留出指标、迭代记录。报告仅由浏览器本地读取，所有用户文本作为文本节点显示；不上传文件、不执行命令、不回写当前模型。参数物理单位须参考原始问题配置。终止状态和局部后验不构成临床或正式验收结论。

本地解析器测试：`node gui/test_inverse_report.mjs`。


### MULTISCALE-GUI-35–37：接口和子域守恒诊断

固定时长混合计算完成后，可展开“0D–1D 接口与体积守恒”。从原生 exchanges.csv 的端口积分体积、ledger.csv 的储量及外部流入、interfaces.csv 和 complete.json 独立重建每个接受宏步的守恒残差；显示各接口最大和累计残差、各域储量/端口/外部收支、各端口累计净流入及宏步平均流量。拒绝步数与 Newton 迭代按宏步统计，不按接口重复计数。检查重复记录、时间连续性、宏步收据和跨步端口集合；无法仅由 CSV 证明预期拓扑完整，或替代原生求解及生理验证。与原生记录的差异独立展示。JSON 使用 SI，表格使用 mL 与 mL/s。单文件 8 MiB 的预览限额仍适用，超限或记录不一致时显示不可用，原始下载保留。周期模式仍使用已有逐拍收支，不伪造宏步记录。


### MULTISCALE-GUI-38–40：混合接口定位与原生波形联动

画布将由显式端口连线构成的 0D–1D 混合接口组标为紫色虚线。未编译时显示候选组；通过原生预检查或成功求解后，利用 manifest 中每个 1D 域的外部端口编号、血管标签与入口/出口标识做一一映射。封装血管树外部节点经原生扩展标签映射；分叉组内所有 1D 端点集合必须完全吻合，否则拒绝原生映射，只保留候选组。选择接口组可突出其全部连线和端口、定位画布，并在固定时长结果中同步选择对应的原生接口。物理参数或连线修改后映射失效，重新检查或计算才恢复。紫色连线不是流向箭头。

完成的原生作业可下载其实际输入 manifest.json，摘要记录 SHA-256；运行前后核对该文件不变。未完成、失败及取消作业不公开 manifest。固定时长计算通过独立收支重建后，可选择最多四个原生域/端口，查看有符号宏步平均流量（积分净入体积除以实际步长，mL/s，正值流入域）。保留宏步间隔和反向流动，以阶梯线显示，每次最多 1000 宏步，可调整起始宏步；完整 exchanges.csv 仍可下载。不把积分流量冒充瞬时流量，也不推测质量守恒接口中各画布支路的流向。周期模式仍无逐宏步交换记录。

1D 血管选择使用原生域编号和血管标签联合标识。选择“同步压力–流量剖面”后，在同一真实采样时间、同一单元坐标显示两个独立纵轴的沿程压力（mmHg）和流量（mL/s）；帧滑块和空间播放同时更新。缺少任何压力或流量的原生记录时不画该物理量，不补零或插值。8 MiB 交互预览限制不变。未修改底层 0D/1D 数值核或其验收标准；新浏览器端功能仍需 CI 验收。


### MULTISCALE-GUI-41–43：血管树编辑与直接储血配置

选中封装血管树，右侧显示原生节点、血管标签和参考方向；可按内部血管编辑原生 SI 参数，保留外部端点及边界标记。支持等径弹性动脉、平衡重构渐缩动脉和非线性弹性静脉的现有原生字段。显示参考直径、截面积和名义 L/M；不新增未经支持的本构。修改不合规字段时拒绝提交。

“展开至主画布”保留原生扩展 ID 和外部连接，生成独立 1D 元件及内部连线，可继续拖放、改参数与重新连接。若已有有效原生拓扑预检查，则再次调用同一编译器并要求展开前后完整 manifest 一致，否则不提交展开。未编译草稿可离线展开，必须重新检查拓扑；展开不会自动重新封装，原 project_name 等非物理包装信息不再保留，建议先保存工程。连接及参数变化使旧计算结果与接口映射失效。

选择混合接口组显示直接顺应性 C / Liang 心腔的初始压力检查。显式 Junction 初压若与储血模型不一致，可由用户主动同步；不自动调整储量，不添加虚构阻力。Pressure 直接接 1D 在当前原生合同中不支持，Valve 是显式 0D 支路而非储血单元。图形预检查不替代原生编译及数值收敛检验。

新增 Node 参数、端点映射、展开 manifest 等价性及初压测试，配套 Chromium 交互回归。无需重复已验收的长算例；本阶段不修改原生数值核。


### MULTISCALE-GUI-44–46：原生耦合控制与运行诊断

“自定义原生耦合控制”默认关闭，保留原有瞬态/周期求解默认值。开启后可选择 Dense Newton 或 Sparse GMRES Newton，并设置接口绝对流量容差（m³/s）、相对流量容差、Newton/线搜索上限、GMRES restart/迭代上限和相对容差。设置保存在 v2 工程的可选 settings.coupling 对象中。图形校验、原生编译器和原生运行器均拒绝不支持的配置；原生运行器必须通过 EON_MULTISCALE_CONTROLS_1 协议检查，防止旧二进制静默忽略配置。此功能要求配套 [EONCardioCoupling PR #40](https://github.com/saitoasukakawaii/EONCardioCoupling/pull/40) 或兼容版本。压力保持型接口和串行子域试算暂时固定；未开放 PETSc、线性压力波形或未经验证的算法。

原生运行监控显示已提交时刻、接受宏步、拒绝尝试；固定时长模式另显示最近接受步长、累计接受态 1D 原生子步、最大 Newton 迭代数、累计线性迭代数及最近宏步的最大接口体积残差。周期模式只报告已提交整拍统计，不虚构整拍内子步、试算子步或实测 CFL。失败时依据原生报告的子域/端口或最大归一化 Newton 残差接口，映射并定位画布模块。最大残差不代表根因，缺少原生证据时不推测位置；失败/取消作业不公开未完成结果。参数研究仍使用其实际原生 manifest 和协议校验，候选作业日志不冒充当前画布运行诊断。

本轮新增 Node 配置测试、Python 协议和旧版拒绝测试、Chromium 保存/编译/真实求解监控回归，并固定配套原生源码提交；需等待 CI 证据后验收。


### MULTISCALE-GUI-47–48：扁平化图形与原生多位置波形

混合工作台采用白色平面面板、细边框和无阴影的 SVG 线形元件。0D 集总元件以暖色、1D 血管以蓝色、连接节点以灰色标记，紫色虚线保留混合接口语义；原生类型、端口编号、连线和拖动命中区域保持兼容。窄屏采用纵向布局。线形符号表示模块类别和参考方向，不推断实际血流方向。

在已完成作业的“同步多探针波形”选择相同物理量的最多四个 0D 或 1D 探针。血管按域号、原生名称、单元号与轴向位置标识。固定时长使用原生绝对时间，周期模式只比较原生末拍相位，未收敛时标注为诊断。压力、流量、截面积与容积不混用；积分接口流量、历史面积通道不混入瞬时场。所有选定探针必须有有限、严格递增且完全相同的原生时间网格，拒绝缺失值、重复样本和不一致网格，不自动插值或移相。图表显示单位为 mmHg、mL/s、mm²、mL，JSON 同时保留 SI 数据和原生时间、域及位置；工程变化清除旧曲线。

同一血管两个不同位置的压力探针可在用户指定的单次上升波时间窗口内计算局部 20% 阈值 PWV。阈值为各探针该窗口的最小值加 20% 幅值；仅在相邻原生样本之间线性估计向上穿越时刻。拒绝多重穿越、反向/零延迟和不大于原生采样间隔的延迟。距离使用原生轴向坐标差，不估计跨血管路径，不声称临床 PWV 或波反射、波强分解已验证。该功能属于探索性数值后处理。

Node 回归涵盖 0D/1D 同步波形、原生缺失值/时间网格、延迟已知的合成传播波及周期历史通道排除；Chromium 测试验证扁平符号、实际原生作业的跨域波形、报告导出和失效清理。原生求解器与验收阈值未改动，发布仍需通过联合 CI。


### MULTISCALE-GUI-48B/C：局部前后向波分解与波强分析

在已完成混合作业的“前后向波分解与波强分析”面板选择同一原生 1D 域、血管、单元与轴向位置。读取同步原生压力 P (Pa)、流量 Q (m³/s) 和截面积 A (m²)，以 U = Q/A 得到截面平均轴向速度 (m/s)。要求三者严格共用有限、递增的时间网格，A 必须为正；血管身份及血液密度 rho 由本次实际 manifest 核对，不使用当前编辑参数或默认密度。周期模式仅使用原生末拍相位，未收敛明确标记诊断。

用户必须手动指定正的局部波速 c (m/s)、来源与分析窗口；不自动把局部 PWV 或模型参数当作特征波速。采用常 rho*c 的局部压力–速度特征线性近似。dP± = (dP ± rho*c*dU)/2，dU+ = dP+/(rho*c)，dU- = -dP-/(rho*c)。压力和速度扰动以所选窗口首个原生样本为零，不宣称识别绝对前后向压力。前向/后向按原生血管参考坐标定义，不等于瞬时净血流方向。显示前后向压力波动峰峰值比；前向幅度接近浮点零时为未定义。该比不是分叉反射系数，不定位反射来源。

波强同时保留区间增量乘积 dP*dU (W/m²) 与按实际 dt² 归一化的量 (W/m²/s²)，前向为非负、后向为非正，区间中点仅作为绘图坐标。压缩/减压按各方向 dP 符号记录（舍入量级标记为无变化）。不自动滤波、重采样或跨周期拼接。显示压力、速度和归一化波强的最大代数重建差，并导出完整 SI 样本、区间、波速来源、密度、作业编号、探针身份及时间窗口。原始波形、参数研究和守恒诊断仍独立；项目变更清除旧报告。缺少 manifest 或有效原生输入时不可计算。

方法依据：[Parker, An introduction to wave intensity analysis (2009)](https://doi.org/10.1007/s11517-009-0439-y)；[Mynard et al., Measurement, Analysis and Interpretation of Pressure/Flow Waves in Blood Vessels (2020)](https://doi.org/10.3389/fphys.2020.01085)。本工作台采用明确的常波速、首样本基线和无滤波有限差分约定，不是对上述文献的计算复现，也不是临床验证。Node 解析回归涵盖单向与混合波、不等步长、面积变化、单位与符号、非法样本及周期数据；Chromium 复用已有原生瞬态与周期作业测试界面、导出和清理，无新增大型算例。


### MULTISCALE-GUI-49 / 52：有来源的混合算例库与事务编辑历史

顶部“算例库”支持按名称、标签、证据类别搜索。七个内置模型为数值回归模板：单段动脉、分叉/RCR、短四腔闭环、直接储血、封装血管树、两完整心搏与周期收敛。每个模板保留固定 EONCardioCoupling 源码修订的原始算例和验证范围链接，显示模块数、连线数和求解模式；不以模板身份保证当前工程数值通过或周期收敛。Boileau 等（2015）的候选基准保留论文、原作者数据集 DOI 与原生验证协议链接，缺少已验收混合模型时不允许载入，不冒充文献复现。当前没有标记为已完成文献复现的混合算例。正式文献验收仍需原始输入/波形、确定的观测位置及单位、预先声明的误差门槛和独立复算证据。

顶部“撤销 / 重做”支持 Ctrl/Cmd+Z、Ctrl/Cmd+Shift+Z、Ctrl/Cmd+Y（在文本/数字输入等编辑控件内保留浏览器原行为）。记录本页会话中完整 v2 工程的有效编辑状态：模块和连线增删、参数修改、模式切换、导入与展开血管树、同步初压、应用反演参数、新建/打开/载入模板与完成一次模块移动。首次载入作为基线，不产生虚假撤销。去重并在新编辑后丢弃重做分支，最多 64 个状态且总历史 UTF-8 序列化预算 16 MiB；若单个当前工程超过预算，只保留当前状态。取消拖动恢复原坐标，不产生新历史。历史仅在会话内保存，不写入工程、不记录运行结果。

纯布局变更的撤销/重做不改变求解配置，因此保留当前原生 manifest 与已完成结果。任何物理参数、拓扑或求解控制变化都清除旧映射、波形及报告，即使撤销回以前已求解的物理配置也不自动复活旧结果。恢复历史时重新验证 v2 工程，失败不移动历史游标。原生计算、预检查和异步工程读取期间锁定编辑/历史操作；输入字段的结构校验失败时保留最后有效状态。

Node 测试核对历史预算、事务拒绝、布局身份和重做截断；算例库测试核对所有模板的物理图和原生编译 manifest 与固定上游等价（单段血管仅画布坐标不同）。Chromium 测试覆盖搜索与未复现候选禁用、模板载入、参数/拓扑撤销、快捷键，并复用已有原生瞬态作业验证布局撤销保留结果、物理撤销不复活结果。未修改底层求解器，不新增大型计算。Windows 联合便携发布及通用混合网络层级封装另行验收。


### MULTISCALE-GUI-51A / 56：扁平化视觉分组及正交布线

在右侧“画布分组与布线”中多选至少两个未分组模块并命名。分组以细边框和标题显示，不添加任何物理元件或端口，不更改原生 v2 图的字段、连接和求解器。选中分组并启用联动移动后，拖动组内任一模块可整体平移，保留相对坐标；取消分组保留全部物理模块和连线。删除模块会清理失效组，展开已分组的封装血管树将新血管纳入原组。分组、移动、取消分组和布线模式均可撤销/重做；纯布局修改保持原生 manifest 和结果有效。当前是单层视觉分组，不支持嵌套、折叠子系统或跨层物理端口。

“保存含分组工作台”导出 schema 1 的 eon-multiscale-workspace JSON（graph 为严格 v2 原生图，layout 为独立显示信息）；“打开工程”支持此文件以及原 v1/v2。普通“保存 .eon v2”仍只写原生图，可供原生编译器直接使用，分组和布线偏好不会发送给求解 API。读取时严格校验组 ID、成员存在与唯一性、名称、布线模式；布局与工程一起进入现有有界历史。新建、加载模板或打开普通 v2 恢复默认布局。应用反演参数保留仍有效的视觉组。

默认正交布线使用端口朝外水平短线段、候选 L/Z 型路径及有限避障绕行；原生连线数量和端点身份保持不变，混合接口仍以紫色虚线表示。有限搜索不保证解决拥挤网络的所有布线，也不解决不同连线之间的交叉；找不到安全路径时显示直线虚线及失败计数，用户可移动模块重算或切换直线。超过 96 条连线的拖动采用直线预览，结束重算。新增纯 JS 布线/分组/持久化测试和 Chromium 操作回归。

### MULTISCALE-GUI-50A：Windows 可选原生混合运行时接入

原有纯 0D/瞬态 Windows x64 包继续正常构建。打包者可显式传入 `-DEON_WINDOWS_MULTISCALE_PAYLOAD=<已构建且可信的原生运行时目录>`。目录内提供 `eon-multiscale.exe`、配套 `multiscale_graph.py`、需要的 DLL、`NOTICE.txt`（源版本、构建配置、依赖和许可说明）以及 `SHA256SUMS`（每行 SHA-256、空格、平面文件名；不允许路径或重复文件）。只复制清单所列、哈希吻合的文件，不下载、不执行第三方程序，不自动构建 1D/Coupling。完整 ZIP 置于 multiscale 子目录；未指定 payload 则不包含混合运行时。哈希是完整性检查而非真实性签名；请使用可信的已构建源。

Windows bridge 只在未设置三个 EON_MULTISCALE_* 路径且完整运行时与嵌入 Python 齐备时自动发现。显式环境配置优先，不混合不完整运行时。可选 CTest windows_portable_multiscale 在真实 Windows 中复制到含非 ASCII 路径的独立目录，清除开发环境，实际从本地 HTTP API 编译/运行一个短混合算例并核对原生完成收据、manifest 和接口体积残差。Linux CI 的 staging 测试只验证清单和文件完整性，不能证明 Windows 原生二进制可运行。本阶段未提供或验收真实 Windows 混合求解器 ZIP；仍需构建并验证配套 0D/1D/Coupling ABI、动态依赖及可再分发许可。


### MULTISCALE-GUI-51B1 / 57：折叠子系统与原生端口流向播放

单层视觉分组可以折叠为扁平化子系统。折叠投影隐藏同组内部模块和连接，只为每个有跨组连接的真实端点建立一个显示代理（原 node:port 不变）；同一端点的多条跨界连线共享该代理，不合并不同物理端点。代理不参加原生图编译或求解，不允许拖拽新连接；展开后编辑内部。可拖动折叠块整体平移、保存/载入折叠状态、撤销/重做。原有 schema 1 工作台可直接读取，折叠是可选布局字段；普通 v2 .eon 导出与原生求解配置不含代理。内部边只在画布隐藏，连接管理仍列出并禁用隐藏内部连接；取消分组恢复所有模块与连接。当前仅单层分组，嵌套子系统与跨层物理端口尚未实现。

完成原生计算后可在“原生 1D 端口流向”勾选画布箭头，选择接受宏步或周期末拍相位区间，播放原生帧。首先由实际 manifest、完整混合接口映射、1D 外部节点和原生血管标签确定唯一 domain/port 与原始画布端点（包括封装血管树）。瞬态要求通过原生记录独立收支重建、端口记录完整且覆盖全部接受步；Q = inward_volume_m3 / (t1-t0)，换算 mL/s。周期模式使用明确匹配的原生 interface_inward_flow_m3_s 末拍相位区间平均量，核对原生通道、接口、端口及相位覆盖；未收敛末拍仍明确标记为诊断。零净交换不画箭头，反向流自动反转；没有相应真实端点的任意 0D 支路及混合组内部线不绘制推测方向。折叠后可见边界代理保留对应箭头，隐藏内部端点仍在数值表内。播放仅刷新独立的箭头 SVG 层，不重算布线、不改动模型。任何物理参数或拓扑修改清空旧箭头、表格和播放状态。纯视觉折叠/展开保持当前原生结果。此为完成作业的离散区间后处理，不是实时求解中流速动画、瞬时血流或粒子追踪。

新增解析/合成数据测试检验分组投影、折叠持久化、不同原生端口映射、可变时间间隔及反向/零流、缺失/重复数据和周期相位覆盖。Chromium 复用已有瞬态及周期原生案例，检查实际原始交换量符号与画布箭头一致、折叠后边界代理、保存/恢复、撤销和结果清理；不新增大型算例。不修改求解核，也不将这些功能当成生理验证或 Windows 联合发布验收。


### MULTISCALE-GUI-51B2：多层视觉子系统

允许在已有分组内创建严格子集，或选择全部子组成员及其他模块创建外层组。成员集合必须严格包含或互不相交，拒绝部分重叠、重复成员及超过九层的结构。父子关系从原始模块成员集合唯一推导，不增加原生物理图字段。外层折叠只显示最外层代理，保留内部各组折叠状态；展开外层后恢复原先子组显示。跨界代理仍按真实 node:port 唯一构建；内部连接只是隐藏。可在选中父组时联动拖动可见模块或折叠子组，按同一位移更新全部后代坐标。删除模块后删除不足两个成员的组；若子父组退化成相同成员集合，保留原外层组。导入血管树展开时在所有祖先组中替换成员。原工作台 schema 1 仍可读取，组状态随原有历史和保存/打开恢复；原生 v2 图导出无任何代理。此功能是多层视觉组织，不是可独立求解的层次物理模型。

### MULTISCALE-GUI-53 / 54：原生研究与画布联动、反演变更预览

研究报告必须属于当前原生基线作业，且参数 node、可选内部 vessel 标签、key、原始值、上下界均与当前工程对应。局部敏感性按全部训练观测归一化 RMS 或指定报告通道 RMS 显示；反演局部敏感性在终值处计算。Morris 使用指定通道 μ*，Sobol 使用指定通道 ST，保留负值、零值和未定义状态，不将不同指标或通道混合。反演可切换到相对参数变化百分比。模块或折叠组以其所含研究参数的最大绝对指标作为显示值，保留被选参数符号和数量；不会将该值当作整个子域的物理敏感性。定位按钮展开包含目标的祖先组、选中原始模块，封装血管树定位到真实内部标签。只改变视觉状态，保留当前原生计算证据。物理变更或研究报告清空时移除标记。

反演完成后显示每个真实参数的原值、候选值和相对变化，默认选择实际变化的参数；用户可取消部分参数并显式确认应用。应用时下载本次完整候选，严格核对其物理内容等于当前基线加报告声明的全部拟合值，拒绝未声明的设置、连接、模块或其他参数修改；保留当前画布坐标与分组。只写入选定参数、记录一次可撤销物理编辑并使全部旧求解/研究结果失效。部分应用得到新的模型，并非优化器评估过的完整候选，须重新原生计算。未收敛结果仍提示诊断，不声称临床适用或全局可辨识性。

新增 JS 层级和研究映射测试，覆盖外层折叠、退化清理、深度限制、封装血管参数身份、局部/全局指标、反演部分写回及篡改拒绝。Chromium 扩展现有短瞬态和 EONOpt 研究测试，另验证多层工作台保存恢复；未修改数值核、未新增大型算例。真实文献复现和 Windows 联合二进制交付仍需独立验收。


### MULTISCALE-GUI-55：命名版本与工程差异

“工程版本”可显式保存当前完整工作台（严格原生 v2 图和独立视觉布局），最多 16 个命名快照、8 MiB UTF-8 紧凑 JSON 归档。显示相对于选中版本的新增/删除模块、参数或类型变化、位置变化、连接增删、求解设置变化及视觉布局变化；不把坐标改变解释为物理修改。版本归档可手工导出/导入，导入先校验版本编号、名称、UTC 时间、完整工作台和总容量，无效归档不覆盖已有版本。归档只在本页内存中保存，需导出文件才能跨会话使用；不自动写入浏览器持久存储，不记录或恢复任何计算、研究报告、临床数据或求解收据。显式恢复选定版本后通过原生工程恢复路径清除旧结果并记录可撤销编辑。导入归档本身不修改当前工程。

### MULTISCALE-GUI-59：画布相机与导航图

中心画布具有 25%–250% 缩放、适应可见工作台、1:1 复位、Ctrl+滚轮锚点缩放、按住鼠标中键或启用平移工具拖动，以及点击/拖动导航缩略图。相机是仅显示的逻辑画布变换，不写入物理图、工作台版本或编辑历史。所有端口、正交布线、组框、血流箭头、模块拖放及嵌套组移动使用反变换后的逻辑坐标；缩放不会误改坐标或清除原生结果。缩略图显示当前可见模块/折叠块与视口范围，不模拟血管实际解剖形状。适应画布受 25% 最小缩放限制，超大网络仍可平移。

### MULTISCALE-GUI-60：真实原生 1D 单元压力/流量着色

从本次完成作业的 manifest 映射域编号、原生血管标签与原始模块（含封装树内部标签），核对单元计数、实际轴向坐标、时刻、重复和缺失通道。瞬态直接读取 fields.csv，周期只使用原生末拍压力及流量单元通道，不混入区间平均接口流量；未收敛末拍保留诊断标记。每个原生单元一个颜色像素，按单元编号和严格递增的真实坐标排序，不插值、补值、平滑或制造几何流线。压力使用全时段、全原生 1D 血管的有限数值范围（显示 mmHg）；有符号流量使用对称固定范围（显示 mL/s，蓝负、暖正、零为浅色）；灰色单元表示缺失数值。任一帧身份或通道集合不完整时拒绝整个场。独立血管默认均可着色，封装树仅绘制选定的明确内部血管；折叠块不合并虚构空间场。选定血管另有单元色带、轴向范围及该帧数值范围。此为原生离散采样后处理，非瞬时 3D CFD 或临床压力图。单元场与接受宏步/相位区间平均端口流向的时间语义不同，画布覆盖层互斥，切换会停止另一播放。物理编辑、工程恢复和重新计算清除旧场。

新增 JS 逻辑相机、命名版本、原生单元场测试；Chromium 检查缩放后的线端点、模块移动距离、工程版本恢复及现有短瞬态/周期作业着色与清理。未新增长算例、未修改原生求解核。本阶段不声称真实 Windows 联合二进制或文献复现已验收。


### MULTISCALE-GUI-61：原生 0D–1D 精确同步播放

新的共享时间轴仅使用同一次完成作业中精确相等的 1D 单元采样时刻与端口交换区间终点；瞬态只显示交集（初始时刻通常没有前一交换区间，故不匹配），周期要求末拍全部相位端点和交换区间严格对应且收敛标记一致。显示单元场、0D 点值和此前区间平均端口流量，不把后者冒充瞬时流量。可选最多四个原生 0D 通道，若无同一时刻有效样本则明确缺失；不补零、外推、重采样或自动移相。主滑块和播放时钟独立于原生求解步长，播放只是离散帧展示而非实时速度。启用共享时间轴时锁定独立场/端口播放与滑块；退出后恢复原有互斥显示策略。物理编辑、重新计算或研究任务开始时停止同步；纯布局操作不改变原生匹配。

### MULTISCALE-GUI-62A / 63A：多工况原生快照及科研计算收据

完成原生作业后可导出 native-computation-report.json。包含原生 manifest、完成收据、周期元数据（如适用）、独立瞬态收支重建（如可用）、精确同步覆盖统计、保留原生文件名以及服务器记录的原始输入图/manifest/完成收据、周期元数据和 compiler/runner/Python 的 SHA-256。原始图与 manifest 在原生计算前后核对不变，运行时身份也保持一致。摘要是原始服务器文件的字节摘要，而不是重新序列化后 JSON 的摘要；报告本身不替代原始 CSV，不是签名、临床验收或完整独立复算证明。预览受原有交互文件大小限制，缺失诊断显式为 null。

用户可显式命名并捕获每个已完成作业的一个原生观测位置/物理量（最多四个不同作业、每项 20000 个采样、8 MiB 总快照预算）。仅存本页内存，快照与当前工程结果分离，物理编辑不删除明确捕获的历史快照。不同工况必须具有相同原生域/对象/单元/轴向坐标、物理量、时间语义及严格相同时间网格，首项为基线；不自动匹配不同网格或模型的物理同源性。比较报告含原始 SI 采样、来源摘要、曲线与离散等权 bias/MAE/RMSE/最大绝对差（候选减基线），不将有限样本 RMS 当作时间积分误差。未收敛周期明确标记诊断，不允许误作稳态验证。导出 JSON 供后处理；尚未实现跨会话重新导入结果档案、不同时间网格比较或正式排版科研报告。

新增 JS 测试核对时间同步、身份拒绝、缺失点样本和精确 SI 误差；Python bridge 回归核对原始文件及运行时摘要，Chromium 复用已有短瞬态、周期末拍及双工况研究验收，不新增大型算例。未修改底层求解核；真实文献复现及 Windows 原生联合发布仍需独立验收。


### MULTISCALE-GUI-62B：不同原生时间网格的显式共同窗口比较

保留严格同网格等权 SI 离散样本误差为默认方法。显式选择共同窗口线性重建时，仍要求不同作业具有相同域、对象、单元、实际轴向坐标、物理量和瞬态/周期时间语义；必须指定完全落入所有原生记录交集的正长度窗口及允许跨越的最大原生采样间隔。拒绝缺失、重复、非有限和不递增记录，以及超出声明间隔的任何相交原生区间。不得外推、自动移相、按心率归一化相位或自动认定不同空间网格物理同源。联合分段端点来自所有作业的原生时间节点与窗口边界。对分段线性差值精确积分得到时间加权 bias、MAE（含区间内过零点）、RMSE 和最大绝对差，候选减首项基线。该误差对重建函数精确而非对未知连续物理解精确，不与默认离散指标混用。保留全部原始快照、窗口、原生采样覆盖、间隔上限、对齐方法、重建曲线及未收敛标记。

### MULTISCALE-GUI-63B：可打印离线科研报告

原生计算报告及多工况比较报告均可导出独立 HTML，内含扁平化排版、完成/收敛收据、适用时的原生收支与同步诊断、原始文件摘要、manifest 或对比指标、波形和来源。所有动态文本转义，CSP 禁用脚本及远程资源；绘图抽稀仅影响展示，不参与指标计算。可用浏览器打印为 PDF；没有引入独立 PDF 渲染器。缺失证据明确显示未提供，报告不替代完整原始 JSON/CSV，不构成临床、文献或独立数值验收。

### MULTISCALE-GUI-64：同一原生位置 P–Q–A 联合剖面

原生单元场增加截面积 area_m2，排除周期 previous-area 历史通道；非正面积与不可用数据标记缺失，不作零值填充。P、Q、A 必须共享同一域、血管、原生单元编号、轴向坐标及真实采样时刻，缺失原生单元身份或通道时拒绝联合数据。压力为原生静态压力，Q 为原生有符号流量，面积为原生截面积；三条色带采用不同且全时段固定的色标，选定单元可查询三个数值。联合剖面 SI JSON 包含作业、原生域和血管、封装树内部血管身份、瞬态/周期状态、时刻、原生坐标和完整 P/Q/A 数据；缺失数值以 null 表示，不插值或推断实际几何形状。独立场播放及共享时间轴共用这些原生样本。核心解析积分、拒绝条件、HTML 转义和联合剖面测试已注册，复用现有浏览器及短原生算例检查下载和数据身份；未修改求解核。


### MULTISCALE-GUI-66：持久化观测与原生计算档案

顶部“结果档案”在没有运行作业时也可打开。显式捕获每个完成作业的一个观测后，可保存/导入 eon-native-result-archive schema 1 JSON（最多四个作业、每项 20000 点、观测预算 8 MiB、完整档案 16 MiB）。档案包含每项的原生 SI 快照和完整计算报告；SHA-256 按 UTF-8 紧凑 JSON payload 计算。导入先检查容量、自身摘要、来源、模式、收敛状态、唯一作业、原生位置/物理量/单位、严格递增采样和文件清单；无效档案不覆盖已有内容。导入不恢复物理工程、不恢复原生求解状态，也不自动声明其计算真实或已核验。已导入快照和后续比较报告明确标记原始文件未复核。仅显式本地文件持久化，不自动向浏览器存储或网络写入研究数据。

完成的普通原生作业新增原始 graph.json 下载和每个已保留文件的原始字节长度及 SHA-256 清单（64 MiB 总预算）。提交输入图、manifest、完成收据、周期元数据摘要相互核对；下载时拒绝与完成时清单不匹配的字节。JSON/HTML 计算报告均含该清单。在同一目录保留所有原始文件及计算报告后运行：

```sh
python tools/verify_native_evidence.py --report native-computation-report.json --directory ./raw-run
```

独立 Python 工具检查允许的固定文件名、长度、摘要、原生 manifest 与完成/周期元数据一致性，拒绝缺失、篡改或链接文件。此为字节身份核验，不是数字签名、运行器真实性证明、独立数值复算或临床验收。

### MULTISCALE-GUI-50B / 65A：真实 Windows 联合构建资格门槛

Windows native mixed qualification 工作流在 Windows 2022 上用 UCRT64 GCC/GFortran 构建与当前 Linux GUI 原生 CI 相同固定修订的 EONCardio0D、EONCardio1D、EONCardioCoupling，禁用原生 CPU 调优/OpenMP，开启 strict FP。使用真实 PE 导入表递归收集 UCRT64 非系统 DLL；依赖未解析时失败。记录依赖包版本、源码修订及 SHA256SUMS，装入现有 MSVC GUI 便携 ZIP。两种编译工具链仅通过进程/文件接口交互，不直接链接 ABI。便携运行时自动发现新增启动文件清单校验，拒绝损坏或未登记 DLL。现有迁移 smoke 在非 ASCII 应用目录、清除开发 PATH 条件下运行真实短瞬态算例，检查原生完成收据、manifest、正面积、接口残差和每份原始结果摘要。仅成功后保留资格验证元数据和 ZIP 摘要，不自动发布二进制。依赖安装版本由实际 pacman 收据记录，尚非冻结可复现工具链；特别需要审核 Fortran/FFTW 等依赖再分发许可后才可发布候选。

生产级发布仍要求：Linux 混合 CI、实际 Windows 联合构建与迁移 smoke 全通过；完成依赖许可证与分发审核；独立文献复现和预声明误差门槛；复杂周期闭环和实际模型的应用范围、失败行为与交付说明。GUI 回归不能替代这些数值/部署证据。本轮不修改求解核，也不额外重复大型文献计算。


### MULTISCALE-GUI-70A / 65B：统一桌面首页与本地计算证据复核

默认启动浏览器进入 home.html；旧的根路径 / 仍是 0D 模块化工作台，原有 API、自动暂存、瞬态/混合画布交接和测试 URL 保持兼容。命令行可指定 `--workbench home|0d|mixed|transient`。首页提供 0D、0D–1D、瞬态、生理反馈、EONOpt 只读反演报告及证据复核入口，使用现有本机 API 显示编译器、原生求解器、反演和全局敏感性能力；未知状态不冒充就绪。已配置不代表计算或生产级验收通过。工作台顶部首页链接打开新标签页，避免离开当前未保存的混合模型。

首页识别明确的 JSON / .eon 文件结构，并复用目标编辑器结构校验，支持直接打开 0D v1、混合 v2 与含布局混合工作台。临时交接只在当前标签页 sessionStorage 中存储一次性工程，限制目标文件大小和五分钟有效期；目标编辑器重新验证后消费，不自动转换物理模型。0D 导入明确提示更新自动暂存草稿，若原草稿有效，则可通过撤销恢复。历史结果、版本归档、原生报告、普通 0D 配置和瞬态配置只指引到对应入口，不声称已自动载入；不自动猜测 YAML 或其他血管格式。

evidence.html 为独立只读原始文件完整性工具：选择 native-computation-report.json 和清单中的全部原始 JSON/CSV，由浏览器本地 Web Crypto 核对原始字节长度、SHA-256、原生输入图版本与 manifest/完成/周期元数据。拒绝缺失、重复、无关、改动文件与超预算数据；完整核对才可导出复核收据。报告和文件不上传、不执行求解器、不写入工程。原生结果 HTTP 下载保留实际文件名，避免多个 CSV 共用 eon-waveforms.csv。核对结果仅为文件身份及元数据一致性，不证明来源真实性、数值正确性、临床适用或文献复现。Linux/Windows 生产级发布仍需前序实际资格工作流和许可审查。新增纯 JS 路由测试、Node SHA-256 测试与 Chromium 首页及既有原生文件复核回归，不新增大型求解。


### GUI-65C：一键原生证据 ZIP 与 Windows 依赖修复

完成瞬态或周期混合作业后，“下载完整原始证据 ZIP”从本机服务取回全部原生 graph/manifest/CSV/JSON 原始字节，以及可直接供独立复核工具使用的最小 native-computation-report.json。只允许完成且非研究作业；按完成时记录的文件清单、长度、SHA-256 和原始来源摘要核对，任何缺失、被修改或不一致的文件都会拒绝整个 ZIP。使用 ZIP_STORED，不重写原生数值或补值；原始文件仍受 64 MiB 总预算，最小报告最多 16 MiB。ZIP 在交互绘图解析前即可下载，保存后不依赖服务的临时作业保留期限。最小报告不包括浏览器计算的独立瞬态审计和同步覆盖；如需这些诊断，请另行导出工作台完整报告（JSON/HTML）。复核只证明字节和元数据一致，不证明数值正确、真实性或临床适用。

Windows 首次实际资格工作流在 CMake 配置阶段失败：UCRT64 安装 Eigen 5.0.1，而固定 Cardio1D 源码查找 Eigen 3.4。修复后显式使用该上游源码已声明的 Eigen 固定修订、yaml-cpp 0.8.0 与 JsonCpp 1.9.6 固定修订，使用真正的 UCRT64 FFTW/Fortran 头文件，记录并核对依赖源码提交。未替换数值求解器、未跳过原生编译或迁移验收；新 Windows CI 仍需通过后才能确认解决整个部署链。


### GUI-65D：原生证据 ZIP 的直接复核

证据复核页支持直接选择 EON 导出的 native_evidence.zip，无需手工解压或逐个选择原始文件。只接受本服务产生的无压缩单卷 ZIP32 结构：核对中央目录与本地头、固定白名单文件名、唯一成员、长度、连续不重叠数据区及 CRC32；拒绝加密、压缩、扩展字段、额外文件、尾随字节与超预算输入。读取不写入磁盘、不上传、不执行求解器。解析成功仅代表结构可识别，必须主动执行全部原始文件复核，使用既有 SHA-256 和原生 manifest/完成/周期元数据核对。收据记录输入类型及整个 ZIP 的 SHA-256；切换逐文件模式、改换输入或失败均清除旧收据。保持原始 64 MiB 与报告 16 MiB 上限。不接受通用压缩 ZIP，也不将完整性检查当作求解正确性或临床验证。新增瞬态、周期、篡改及恶意目录结构测试，并复用既有原生浏览器算例验证一键下载后直接复核。


### MULTISCALE-GUI-69A：同类原生参数批量编辑

“批量参数”按原生模块类型、明确参数单位、视觉分组和模块/内部血管名称筛选真实物理目标。支持阻力、惯性、顺应性、心腔弹性与初始容积，以及独立/封装血管长度、单元数、半径、壁厚、杨氏模量和受支持的正值初始压力。0D RCR 的 Rp/Rd（阻力）与 1D 渐缩血管的 Rp/Rd（半径）严格隔离；只选择一种类型及一个参数，不自动转换单位、猜测对应关系或修改边界协议。最多 512 个显式目标；超出需缩小范围。支持设为统一有限正值或乘以有限正倍率，M 必须仍为 2–4000 整数且全工程原生单元不超过 20000，不自动取整。零值/负值及未明确支持的参数由单模块编辑器处理。

候选在独立图副本内生成，逐项预览原值、候选值、变化比例、目标标识及单元预算，复用原生结构与封装树检查。可选择实际原生编译器预编译候选（不执行求解）；已尝试而失败的预览不得应用，必须调整后重新预览。未配置编译器时仍可编辑草稿，明确标记仅本地结构检查。应用前核对当前图与预览基线完全一致，保持原有连接、模块身份、边界标记、坐标和视觉分组，单次原子编辑写入历史，清除本次物理结果及研究状态，不删除显式历史档案。一次撤销恢复全部修改，不恢复已失效的旧计算证据。关闭或调整预览不会写入工程；不变的候选不进入编辑历史。新增核心参数、身份、封装拓扑与预算拒绝测试，以及实际 Chromium 批量预览、取消、原生预编译、写回和撤销回归，未新增大型数值计算。


### MULTISCALE-GUI-69B：可移植的多物理参数 CSV 方案

新增“参数方案”：根据类型、参数、视觉分组与名称导出 UTF-8 BOM CSV 模板（最多 512 行、256 KiB），默认候选值等于原值。固定八列：baseline_sha256,kind,node,vessel,key,unit,expected,value。保留前七列及原数值精度，仅修改 value；可删除不需要的行，支持正十进制及科学计数法，不支持公式、带单位的文本或自动单位换算。表格软件若改变原值精度或摘要，导入将拒绝。摘要由排除坐标及视觉分组后的完整原生物理图按对象键排序计算 SHA-256，保留模块/连线顺序和所有物理设置；不是数字签名或物理等价证明。导入严格核对摘要、类型、单元、原生标签、参数键、原单位与 expected，拒绝重复行、跨类型同名参数、非有限/非正值及非整数网格。多参数候选一次性修改独立副本，按最终组合图检查全局单元预算，不受行顺序产生的中间网格预算影响。旧的同类批量编辑复用此验证器。导入成功后预览逐项变化，可原生预编译（不运行求解）；预编译失败则不能应用该预览，未编译的草稿明确不属于已验证模型。应用单次历史记录，保持布局与连接，清除旧原生结果；一次撤销恢复全部修改。新增 CSV 往返、布局独立摘要、过期方案、错误类型/单位、非法 CSV、合并预算及 Chromium 实际导入/写回回归，不新增大型算例。


### MULTISCALE-GUI-69C：命名工况定义库与独立原生任务

“工况库”允许捕获当前完整工作台，或从 CSV 参数方案将已预览候选直接保存为独立工况而不修改画布及当前结果。最多四个不同物理工况，单个原生图不超过 1 MiB，归档总量不超过 4 MiB；拒绝重复名称、相同物理图（忽略布局坐标）及超预算定义。定义可导入、导出、恢复到画布；恢复走正常工程编辑和撤销路径，不恢复旧原生结果。归档仅保存名称和完整工作台定义，不含执行状态或已完成声明。导入清空本页执行记录并明确提示需主动运行；不将归档冒充计算证据。

工况执行仅在用户明确选择并点击运行后提交一次原生作业，复用现有服务共享任务槽和真实 native compiler/runner；不自动循环运行、不自动重试、不改变当前画布或把工况结果替换为当前结果。当前页独立记录原生 ID、排队/运行/完成/失败/取消状态、周期收敛标记及 manifest 摘要；已完成、失败或取消的定义不能通过原按钮重新提交。提交响应丢失时视为未知，禁止盲目重试；已获得 ID 后轮询失败可重连同一作业，取消同样针对原 ID，以原生终态为准。页面关闭后服务可能继续已提交作业，但本页状态不会持久恢复；服务器仅短期保留原始结果，完成后应及时下载证据 ZIP。用户可以保存工况定义及原生证据分别归档。此功能不是 Slurm 调度、持久化作业队列、自动扫描全部参数方案或数值验收。新增独立状态机及实际浏览器定义捕获/恢复回归，不增加大型或重复求解。


### MULTISCALE-GUI-69D：工况提交收据与原编号恢复

保存工况时在本标签页 sessionStorage 保存定义；显式运行前生成随机 128 位原生作业 ID，计算规范化完整图 JSON 的 SHA-256（含画布坐标的提交字节），并先写入恢复记录。写入失败拒绝发送 POST。工况专用接口 /api/multiscale/campaign-jobs 绑定服务实例 ID、作业 ID 和原始 JSON 字节摘要；同一服务实例接受的 ID 不重复创建计算，原始作业清理后保留最多 4096 个小型提交身份记录，达到上限拒绝新工况而非删除旧身份。取消仅针对匹配原提交身份。普通 /api/multiscale/jobs 与研究接口保留兼容。

刷新本标签页或显式导入 eon-case-recovery.json 后，所有曾提交工况标为恢复待核实，记录不包含运行/完成声明或原始结果。重连只使用 GET 查询原服务及原作业 ID，校验返回的工程摘要、原生完成来源摘要及周期收敛状态。提交响应丢失、不存在、过期或服务重启均不自动重新提交；若原服务已更换或结果过期，可使用此前独立保存的原生证据。定义归档与恢复归档仍区分；定义归档不含提交记录，不能用于防止跨会话重复计算。显式移除终态定义将忘记其本页提交记录。会话存储只在相同浏览器标签页、原服务地址内恢复；跨会话需保存恢复文件，服务重启后不恢复数值求解过程。不是服务端磁盘持久化队列或数值重启检查点。新增 mock 进程桥接去重/过期、Node 状态机、Chrome lost POST + reload + GET-only 测试；不新增大型原生算例。

工况专用 HTTP 提交、查询和取消请求各自设 15 秒客户端超时，覆盖响应头和 JSON 正文读取；超时仅中止本次本地 HTTP 请求，不代表服务器作业取消。提交超时仍标记提交状态未知，恢复仅查询原编号；连续查询超时按原断线规则处理。不会为超时自动重发 POST。

未确认的工况提交不再只能反复查询：用户可以显式选择“封存未确认提交”。原服务在与提交共用的锁内处理原编号及图摘要；若尚未接受该编号，则建立不可重用的封存记录（计入 4096 条上限），同服务内迟到的 POST 不得启动计算；若先前已经接受，则返回原状态，不取消计算、不删除证据，过期记录仍是过期。封存超时保留原身份，可查询确认；恢复记录导入后同样需重新核实服务器返回的封存状态。不提供自动新建编号、自动重试或跨服务重启去重保证。

已核实完成且仍保留原始结果的工况可显式选择“恢复已完成工况及结果”。再次查询原服务、作业 ID 和提交摘要；获取原生证据 ZIP，核对报告、全部文件长度与 SHA-256、原始提交图、完成与周期元数据及实际原生文件链接，成功后才替换当前画布，使用已经核对的同一份数据进入现有波形、空间场、守恒、同步和观测快照工作台，不再次调用原生求解器。每个交互文件限 8 MiB，下载或完整性检查失败不替换当前工程；若后续界面绘图失败则明确清除部分结果并保留已恢复工程。服务端结果过期不能在线恢复，仍可用此前保存的 ZIP 离线复核。已保存的历史观测档案不随当前工程替换而删除。

GUI-69D5：混合工作台可直接“打开原生证据 ZIP”，即使原服务作业已过期。使用与在线恢复相同的本地 ZIP、CRC、长度、SHA-256 和报告元数据核对，再验证原始 v2 工程的物理字段没有被当前编辑器默认值改变。只有预检成功才替换当前工程；原生 ZIP 不含视觉分组，按原坐标与默认视觉布局恢复。离线原生数据可进行现有波形、空间场、守恒、同步、观测捕获和报告比较，但不生成实时作业链接、不作为参数研究基线，也不提交求解请求。报告注明离线来源，导出的历史观测档案再次导入时仍标为未重新核验原始文件。单交互文件不超过 8 MiB；过大文件继续通过独立证据工具核对。来源完整性不是数值正确性或临床验收。

GUI-69D6：在线恢复原生证据 ZIP 采用严格有界的响应流读取，不再使用整包 `arrayBuffer()`。仅接受明确、合法且在原有 ZIP 字节预算内的 Content-Length，拒绝 HTTP 内容压缩、重定向、超出声明长度、截断或中断响应；失败时取消读取并释放流锁，保留当前工程与原有结果。不改变离线文件核验、SHA-256、原生文件身份检查及 30 秒 HTTP 超时，不自动重试或启动原生计算。现有 Node 证据 ZIP 回归增加真实 Response 与合成流的成功及失败测试。

## 0D fixed-inventory phase inverse task editor (DOYLE-04G7A)

Open `/phase-inverse-job.html` from the home workbench. It is a separate
editor for the version-1 experimental `eon-phase-inverse` job schema, not
an implicit conversion from general 0D/1D project topology. Import/export
uses JSON (native CLI also reads YAML). The default analytic two-storage
example is synthetic. The network/schedule JSON editor and structured
parameter/observation tables preserve native units and scaled coordinates.
Model application is explicit, invalid imports are atomic, backend option
removal requires confirmation, and export is blocked on unapplied model
changes or invalid references/weights/bounds. Observations are paginated
25 per page without truncating the underlying list (256/4096 total-row
limits by backend; explicit trust has a 16-training-row cap).

The browser checks bounded structure, duplicate keys, finite numbers,
parameter overlap, selected native work limits and compatible options;
it does not establish periodic feasibility, numeric convergence, actual
installed backend availability, identifiability or clinical validity.
No solver launches, local storage autosaves, network submissions or file
uploads are performed. Export the exact JSON and run an independently
built CLI, first checking `eon-phase-inverse --capabilities`. The EONOpt
report reader remains a separate read-only tool. Native job execution and
phase-result visualization are subsequent work.

Targeted qualification uses the actual browser export and real native CLI
rather than a mock numerical result. No accepted historical literature
case is repeated.


## GUI-74–76：本机套件交接与候选发布证据

首页的“套件交接与发布证据”进入 `suite.html`，静态本地页面不调用
求解器、执行命令、自动发现其他服务或传输文件。

- **GUI-74**：按 EONOpt [EOPT-156B 原生计划协议](https://github.com/saitoasukakawaii/EONOpt/blob/40445726d1ce62258210403b791c51eae7cff5a5/docs/gui_inverse_plan.md)
  识别 `eonopt.inverse-plan.v1` 与请求格式。选择计划和原始 problem 后
  核对训练/留出组、绑定顺序、声明回调预算、problem 的精确字节 SHA-256
  及嵌入内容。单文件 4 MiB。计划自身的摘要仅显示，不是认证；完整
  config/request/spec 重建、原生 prepare 与运行时检查仍由上游工具完成。
  不执行外部 spec，不宣告一般联合反演兼容性。
- **GUI-75**：显式打开已由用户启动的 EONMesh（127.0.0.1:8501）
  或 EONMedImage（127.0.0.1:8502）。固定入口不探测服务、不自动提交
  工程或医学影像。网格配方候选由首页路由至交接说明；实际几何和相对
  路径必须由 EONMesh 原生解析与验证，MedImage 数据交换由其自身执行。
  不能把 3D 网格直接当作 0D–1D 网络；跨项目联合启动和真实数据
  往返尚未验收。首页也接受历史计算档案 v2 的路由。
- **GUI-76**：独立核对既有 Windows 混合短瞬态冒烟收据的结构、阈值
  与原生文件清单来源摘要；核对候选 ZIP（最多 256 MiB）与显式
  SHA-256 或 Get-FileHash 文本。不执行、不解压 ZIP，不复核
  冒烟原始数值文件。旧冒烟收据未绑定候选 ZIP 摘要，因此两个一致性
  检查不能证明同一候选包实际执行过冒烟测试。页面始终标记正式发布
  未验收：同包绑定、目标 Linux 环境、完整 GUI、跨模块端到端、
  依赖许可证和再分发审查须分别提供真实证据。

测试：`node gui/test_suite_handoff.mjs`、`node gui/test_home_router.mjs`；
既有 `gui/test_multiscale_browser.py` 增加真实本机页面、候选字节摘要
匹配/拒绝与不创建作业回归。隔离 JS 执行实际源码和测试（含 SHA-256、
编码与断言适配）分别通过 50、21 项断言；完整 Node/Chromium CI
及外部套件端到端验证未验收。无新增数值求解。


### GUI-76B：候选 ZIP 与实际冒烟收据绑定

Windows 混合冒烟 CI 现在对可信候选 ZIP 创建私有、限额内的字节副本，
同时计算 SHA-256 和长度，检查 ZIP 成员路径、类型、重复/别名冲突与
解压预算，再从该副本解包并执行原有隔离目录短瞬态测试。
仅在原有数值、收据及文件摘要门槛全部通过后生成 schema_version=2
收据；另用 Get-FileHash 核对构建目录内候选包仍然匹配。

```powershell
python tools/windows/smoke_multiscale.py --package candidate.zip --receipt mixed-windows-smoke.json
```

仅在 Windows 对可信构建产物显式执行。历史 `--bundle` 目录模式仍可用，
但不绑定任何 ZIP。浏览器核对 v2 收据声明的 SHA-256 和字节数，
旧版或缺失证据保持未绑定；错配明确显示失败。即便同包一致，也
不证明收据签名、独立数值复验、完整 GUI/跨平台或正式发布验收。
本地 ZIP 上限 256 MiB、展开上限 1 GiB、成员上限 20000；
测试脚本仅用合成归档验证身份和边界，不执行其中的二进制。


### GUI-74B/C：可信本机反演任务控制器（候选）

默认禁用。需要经过管理员审核的本地 EONOpt EOPT-156C/D 安装，
其原生 `gui_inverse_plan.py prepare` 和 `inverse_task.py` 支持
批准计划绑定、累计回调预算及仅审计恢复；当前上游候选分支尚未
作为正式依赖验收。不得用早期 156B 代替。

将 `EON_SUITE_INVERSE_REGISTRY` 环境变量指向本机可信 JSON，
示例（绝对路径、SHA-256 均须替换为真实值）：

```json
{
  "schema": "eon-suite-inverse-registry.v1",
  "python": "/absolute/venv/bin/python3.12",
  "tools": "/absolute/EONOpt/tools",
  "script_sha256": {
    "gui_inverse_plan.py": "<64 lowercase hex>",
    "inverse_task.py": "<64 lowercase hex>",
    "inverse_task_view.py": "<64 lowercase hex>"
  },
  "tasks": [{
    "id": "approved-model",
    "label": "Approved local inverse",
    "config": "/absolute/config.json",
    "request": "/absolute/request.json",
    "problem": "/absolute/problem.json",
    "root": "/absolute/new-task",
    "plan_sha256": "<approved upstream plan SHA-256>",
    "max_total_model_callbacks": 100
  }]
}
```

预先生成并批准原生计划，保证配置、spec、执行器、环境和工作目录
可信且不被并发修改；入口不是沙箱或远程计算服务。最多 8 个登记任务，
浏览器仅可提交登记 ID、固定动作和批准摘要。执行前再次读取原生
状态、原始任务绑定和累计保留预算；准备、执行、显式重试、独立复核、
仅审计恢复与视图生成均走原生 CLI，且占用本机共享计算槽。
原生锁仍由上游控制器管理，不会自动删除锁或重跑已审计任务。
GUI 进程正常关闭等待本次操作结束；不提供强制取消。刷新/重连
只读状态，应用重启后须手动核实原任务。上游审计视图输出限 4 MiB，
仅保留在本机内存及显式下载中。

测试：`python3 gui/test_suite_inverse.py` 使用注入的原生 CLI 响应，
覆盖绑定、预算、错误恢复与共享槽，不启动真实数值模型。
完整上游集成、真实数值执行和浏览器验收仍需独立通过。


### GUI-75B/C：原生医学几何与降阶网络交接（候选）

GUI 的可信医学网格入口默认禁用。将 `EON_SUITE_MESH_REGISTRY`
指向本机管理员审核的 JSON，示例：

```json
{
  "schema":"eon-suite-medical-mesh-registry.v1",
  "executable":"/absolute/venv/bin/eonmesh",
  "executable_sha256":"<64 lowercase hex>",
  "jobs":[{
    "id":"reviewed-geometry",
    "label":"Reviewed local research geometry",
    "source":"/absolute/medical-bundle",
    "output":"/absolute/new-mesh",
    "manifest_sha256":"<approved original medical manifest hash>"
  }]
}
```

使用 EONMesh main 878da9aa90d127ae9ae7f7fc7324e10ca3c3091e 已有的
medical-check/medical-build/check 合同，不复制网格生成算法。源包
需是 MedicalGeometryBundle v1（LPS/mm），输出新目录，另保存同级
`<output>.eon-medical-handoff.json`，绑定原始 manifest、几何、输出
manifest 与 CLI 摘要。原生读回失败不签发收据；不自动清理或重建失败
输出。已存在网格通过原始收据复核。管理员须保持依赖、解释器、
配置和数据可信且不可被并发修改；CLI 摘要不覆盖所有依赖。
不调用 FSI 求解器，不上传医学影像。

本地 MEDIMG network-bundle v1 目录（原生 481ec64cc825e661a1f92b06bf8c336e816d46f6）
经完整文件集合、SHA-256 和 SI 身份检查。映射严格保留相邻原始半径
样本和中心线弧长，允许一入一出和二叉树。每段原生直管/渐缩管，
要求分支内壁厚常量（数值一致性容差 1e-8 相对），显式 E、
参考压力、目标单元长度、入口 R 和每个出口 R/远端压力；
不得自动将中性 R/L/C 当作校准参数。需要用户填写瞬态设置。
候选文件保留来源摘要、分段映射和原生编译 manifest；只有成功
原生预编译后才允许交接画布，不自动运行。暂不支持非树、变壁厚、
三维全耦合或临床患者模型资格。原始网络资料必须另行保存。

测试：`node gui/test_medical_network.mjs`（CI 指定原生编译器进行
实际预编译）、`python3 gui/test_suite_medical.py`（注入 CLI 响应）。
本轮已执行实际获取的 JS 源码和测试，31项隔离断言通过；
真实 EONMesh 构建和原生编译/浏览器集成尚未验收。


### GUI-76C/D/E：Linux 候选包与发布门禁（候选）

`.github/workflows/linux-gui-candidate.yml` 构建 Ubuntu 24.04 x86-64
目标候选：当前 GUI/0D/瞬态、固定 Coupling/0D/1D 混合原生程序。
候选依赖目标机器兼容共享库及明确安装的 Python/PyYAML，
不是自包含或通用 Linux 发行包。原始包与 manifest 对应，私有 ZIP
副本中逐文件核对后只恢复明确入口的执行权限；从含空格的异地
目录启动实际本机 GUI，检查首页/默认禁用的外部入口、一次短合成
混合计算、原生完成收据、独立接口残差和原始文件 ZIP 字节摘要。
这不是完整桌面、周期、跨系统或跨模块验收。

CI 记录实际源码提交、编译器/系统包版本、Python 包清单和动态
加载器依赖，将构建环境文件摘要与候选包、原生冒烟收据绑定。
仅保留验收元数据，不上传候选二进制；所有正式发布、依赖完全锁定、
项目/上游许可确认、第三方通知和再分发审查仍须独立完成。
其他 GUI 修改后须重新针对最终候选显式触发本工作流，不能沿用
旧包的验收收据。套件页可核对原始 Linux 收据、候选 ZIP 与构建
环境字节，但未独立复演、未完成的资格项永远不显示发布通过。

测试：`python tools/linux/test_candidate.py` 为合成归档测试，
`tools/linux/smoke_candidate.py` 为真实目标环境浏览器与数值冒烟。
本轮实际获取的套件与首页测试源码在隔离 JS 环境分别通过
83、21 项断言；Python、Linux 原生构建/Chromium 和 Windows
最终同包验证仍待真实 CI。没有发布安装包或声明生产资格。


#### GUI-76C/D 候选验收加固

Linux 候选打包只收集已记录源码提交中的 tracked 文件，
拒绝 tracked 修改及缺失/空的关键 GUI 模块、编译器和运行时入口。
本机未跟踪的示例、生成文件或研究数据不进入候选包。
解包前校验完整必需文件集合、严格 manifest、文件长度/摘要及
文件与目录冲突。候选生成和私有解包的合成仓库回归均不运行二进制。

真实候选浏览器冒烟使用已完成的同一短瞬态作业：
分别下载 GUI 报告和原始证据 ZIP，独立检查成员唯一性、长度、SHA-256、
原始 manifest/完成收据与两份报告的共同身份；再在新浏览器上下文
离线打开该 ZIP，导出原作业报告，对照原生身份及独立瞬态收支。
离线阶段不得访问 live job、campaign 或 study 路由，不提交第二次
数值计算。新增收据 native.offline_reopen 仅在本次实际测试通过时写入。
历史 Linux 收据不因这一代码变更获得离线重开资格。
服务器错误日志写入本机临时文件，避免未读取 stderr 管道阻塞。

本轮实际本地 Python 执行 `tools/linux/test_candidate.py` 四项、
`tools/linux/test_native_download.py` 四项均通过，测试/生产文件的
Git blob 摘要与上传版本相同。真实候选构建、Chromium 原生计算与
离线交接仍须由 Linux CI 完成，不属于上述合成测试通过范围。
