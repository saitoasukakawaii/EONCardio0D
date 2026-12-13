# EONCardio0D 可视化建模

在本机浏览器中拖入心脏、瓣膜和血管，连接端口，编辑参数，直接调用仓库中的 C++17 求解器。首次打开时载入 Sharma 四腔心闭环。点击左上方的模型名称，可切换 14 个内置模型。Lechuga 的 4 个肺循环算例来自论文图 4 的重新拟合，定压 RA、LA 是开放边界，详见[复算说明](../validation/lechuga/README.md)。

![四腔心闭环与左室时变弹性](screenshots/editor.png)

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

**仿真设置**可修改心率、步数、拍数、周期误差和积分器。Orifice、Leaflet 和 Diaphragm 要求 RK4。惯性单向瓣、Junction 和非零心腔黏性要求后向欧拉法。积分器或参数不兼容时，点击画布上方的检查提示可查看原因。

## 保存与操作

- **打开**支持 YAML、JSON 和 .eon。YAML 请使用单文档和显式字段，不使用别名或自定义标签。导入时按连接关系布局，保留求解器参数和模块顺序。导出 YAML 时会重新排版并去掉注释。
- **导出 YAML**生成可直接交给 `eon-cardio0d` 的配置。旁边的下拉菜单可保存 **.eon 工程**，同时保留坐标与未接完的连线。浏览器自动暂存当前工程，切换模型之前可用 Ctrl+S 单独保存。
- 拖动空白处平移，滚轮缩放，F 适应画布。选中卡片或连线后按 Delete 删除，Ctrl+D 复制模块，Ctrl+Z 撤销，Ctrl+Shift+Z 重做。
- 改变拓扑或参数时清除已显示的旧结果，单纯拖动卡片会保留结果。在波形上移动指针或使用左右方向键读数。CSV 下载包含最后一拍的完整网格。

## 仿真结果与边界

Lechuga 的右心算例默认对比右心室与肺动脉压力（`P_RV`、`P_PA`）。可在下拉框中查看右房、左房定压值。定压边界没有对应的储血容积，P–V 环列表会跳过这些节点。

![Sharma 示例末拍压力](screenshots/simulation.png)

[查看放大的左心室 P–V 环](screenshots/pv.png)

模型检查通过仅表示前端的参数和拓扑检查已通过。数值收敛由 C++ 求解器单独判断。KS 的两套内置配置在指定的 11 拍结束时仍未收敛，界面会明确提示并保留最后一拍。图中 Sharma 示例使用原配置。心输出量和净搏出量取决于程序能否找到 Q_AV，平均主动脉压取决于 AO 压力节点。改名会影响这些指标的显示。

图形服务在临时目录中调用原生程序，限制为 256 个模块、每拍至多 100000 步、模块数与步数的乘积不超过 1000000。单次计算限时 90 秒。接口请求上限 1 MiB。图表每列最多显示 3000 个采样点，不从抽样曲线反算指标。服务在内存中最多保存最近 4 份 CSV，合计不超过 64 MiB，退出后清空。大规模批处理可导出 YAML 后使用命令行。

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
