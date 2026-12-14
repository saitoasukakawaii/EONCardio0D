# 首版内部科研生产使用：运行与模型支持矩阵

修订 1，2026-12-14。本说明用于私有交付的 EON 0D–1D GUI，与[用户指南](production-user-guide.md)共同使用。
“支持”指下列明确路径可用于内部科研，并按本次输入和原始结果验收；目录中有组件、模板能编译或短 smoke 通过，不等于任意组合均已数值验证。
本文不宣布尚未生成、取回和复核的内部封装包已经通过。最终可安装包的字节数、SHA-256、实际 checkout、环境与签发结论，以对应[内部交付记录](internal-delivery.md)为准。

## 1. 版本和证据必须对应

独立 0D/瞬态程序随 GUI checkout 构建；混合程序使用以下固定源锁，不能任意拼接另一版本的 DLL、compiler、runner 或 Python：[源锁](../tools/release/native-source-lock.json)。

- Coupling/compiler：`be54ad768ef8e9fbf027c253bf4fe74c5f212427`；显式守恒结点变更见已合并 [Coupling #88][c88]。
- 嵌入 0D：`01d285332ca03dda19558f3aeb7b230e3ce13f57`；嵌入 1D：`df4f7c765270efc3cefe40e0a614ce08832d5869`。
- GUI [#167][p167] 合入受限进程与打包保护；[#170][p170] 合入守恒导入、历史只读、原始证据与纯运行库容器检查。后二者的包身份不能沿用旧收据。
- PR #170 最后受测 head 为 `5e4d1be6f8e30a73a70a04c047ffeb48e2ad0f57`，合并提交为 `e2c8db3d85f7cef363bf751ca449a589d0fe6a81`；实际 CI merge checkout 以各收据为准。

现有该候选的 [Linux][linux]、[Windows][windows]、[混合浏览器][browser]和[瞬态 GUI][transient] CI 成功；它们不自动验收之后修改过的包。
历史仅保留摘要的候选仍保持原有 `release_qualified=false`。新的私有交付必须实际保留完整安装字节和原始证据，不能仅提供将过期的 CI 链接。

## 2. 操作系统与部署路径

| 环境 | 已观察的运行路径 | 首版使用范围 |
| --- | --- | --- |
| Ubuntu 24.04 x86_64 | 同一候选 ZIP 在开发宿主机浏览器及独立纯运行库容器中执行；容器无编译器、非 root、无外网，三后端 loader 与短计算通过 [Linux][linux] | 按依赖清单准备 Python、PyYAML、共享库，从完整目录运行 `./START.sh --workbench mixed`；这是有主机依赖的科研包 |
| Windows Server 2022 x64 CI | 完整便携包的 launcher、专用 Python、三后端与原始结果检查通过 [Windows][windows] | 解压全部文件后运行 `EONCardio0D-GUI.exe --workbench mixed`；不能只复制 EXE |
| 物理 Windows 11 工作站 | 尚无本说明对应的实体机器安装实测 | 不声明已实测；在该机器投入使用前，须记录安装、加载和受限算例的接收验收 |
| macOS / 其他 Linux 发行版、架构 | 既有 Mac core 组件测试不等于 GUI 包安装测试 | 不属于本版已验收的 GUI 交付环境 |

浏览器证据来自自动化 Chromium 路径；不外推为所有浏览器兼容。服务只监听 `127.0.0.1`，在同机浏览器访问控制台给出的网址，不作为多人远程计算服务部署。

## 3. 工作台与模型支持矩阵

| 运行路径 | 首版可使用范围 | 必须核对的结果与限制 |
| --- | --- | --- |
| 独立 0D 工作台 / `eon-cardio0d` | 基础集总模型的编辑、导入、原生求解、P/Q/V/P–V 和 CSV；优先使用已有登记的固定配置 | 保留原配置的 BE 或 RK4 选择及对应模型证据，不能直接互换。当前同包检查直接覆盖稳态阻力 P/Q 解析解；不能据此承诺所有 0D 模块组合 |
| 混合固定时长 / `eon-multiscale` | 下列六个固定时长模板及图编译器能明确表达的受限拓扑 | `completed` 仅表示指定时间推进完成；还须检查实际初末时间、接受步数、原始 P/Q/A 和接口/库存收支，不表示周期稳态 |
| 混合 periodic | 四腔心动静脉闭环模板，经同相位全状态比较；独立 native 收敛及未收敛控制通过 [周期资格][periodic] | 周期为 `60/hr`；最后两拍和 `periodic.json/history/labels` 必须一致。达到 `max_cycles` 后仍未收敛，只能保留为未收敛诊断 |
| 封装 `Network1D` | 明确外部端点、几何/材料和全局血液/时钟一致的受限原生网络 | 必须为布尔 `solver.couplingConservativeJunctions: true`；接受的类型/拓扑见下一节，编译通过仍需逐模型验收 |
| 历史原生证据 ZIP | 旧选项缺失或明确为布尔 `false` 的封装血管树，可在专用入口原样只读查看 | 先验 CRC、长度、SHA-256、元数据与拓扑；不能运行、编译、编辑或建立在线研究/工况基线，见第 6 节 |
| 瞬态工作台 / `eon-transient` | 首版仅把短 Hybrid RC 作为三后端同包安装和解析反算的受限验收路径 | 登记例为 R=3、C=2、源压 10、初容积 1，运行 1 s、129 样本；`V(t)=20−19exp(−t/6)` mL。完成瞬态不表示周期收敛，不推广到任意反馈/事件模型 |
| MONO、反演/优化、FSI、影像/网格、其他实验后端 | 可以保留独立工具入口和原有证据，但不自动纳入本版统一生产范围 | 必须另订模型、环境、数据与验收规范；Opt 归档通过也不等于实际 GUI 反演、真实测量或新包获批 [Opt #36][o36] |

独立 0D 的扩展字段（如复杂心肌、冠脉、动态瓣叶、反射等）和 CVSim-21 实验入口不能仅凭页面可见取得本说明的通用支持。已有专项证据仍只约束其原始配置、积分器和版本。

## 4. 混合目录的表达边界

| 目录组件 | 可表达的配置 | 证据边界 |
| --- | --- | --- |
| `Pressure`、`R`、`RL`、`Valve`、`RCR`、`C`、`Chamber`、`Junction` | 使用混合目录声明的参数；腔室 activation 仅 `liang_atrium` / `liang_ventricle` | 不能把独立 0D 的其他字段直接带入混合图。`RL` 等有入口不代表全部参数组合已有独立数值资格 |
| `Vessel1D`、`TaperedVessel1D`、`Vein1D` | 均匀弹性动脉、显式平衡重构的渐缩动脉及目录中的静脉壁律 | 原生输出的内部压力限已支持的静态壁律；黏弹性内压、未声明物理字段及任意材料扩展不在此路径 |
| `Network1D` | 导入后先展开，再按同维度结点分域；端点名为 `n<原生结点号>` | 外端必须明确 external；内部连接限 1→1/2/3 或 2→1。渐缩导入要求 `wellBalancedArtery: true`，不静默丢弃未知参数 |

混合图必须至少有一个 0D/1D 接口；纯 0D 使用独立工作台。直接储血接 1D 仅支持 `C/Chamber`，初始压力须与储血状态相符；规定压力不能直接贴在 1D 接口上，应使用物理支路。
无储血的内部 0D 结点要求 BE。所有新生成的实际 1D 域都会显式选守恒结点路径；不能把该开关的默认缺失概括为所有旧模型必然不守恒。
守恒路径的短分叉对照、面积/流量/符号/选项篡改拒绝检查见 [Coupling #88][c88] 与[原始 native CI][native]；这项验证不放宽原始阈值，也不代替文献长算例。

## 5. 七个内置混合模板的用途

七项均标记为 **synthetic 数值回归模板**；[目录元数据](../gui/static/case_library.js)与[目录/编译一致性测试](../gui/test_case_library.mjs)保留其来源。Boileau 条目仍是不可加载的文献候选，不能因为组件文献证据已通过就改称 GUI 复现。

| 模板 ID | 固定配置与覆盖点 | 不可据此声称 |
| --- | --- | --- |
| `example` | 0.004 s；单段弹性动脉、两端 0D 阻力，端口与 P/Q/A | 生理波形或周期稳态 |
| `bifurcation` | 0.004 s；渐缩、分叉、两个 RCR 负载与收支 | 原文献 B4 的几何、边界或波形复现 |
| `closed_loop` | 0.008 s；四腔心、瓣、动脉/静脉短窗口 | 完整心搏或闭环周期收敛 |
| `direct_storage` | 0.004 s；顺应性储血直接耦合动脉 | 任意复杂心肌或直接规定压边界 |
| `imported_tree` | 0.004 s；两血管串联封装树，导入/展开/原生映射 | 任意大树、影像派生网络已验证 |
| `two_beat_closed_loop` | 1.6 s，75 bpm 下两完整心搏；运输与闭合库存 | 两拍就已收敛 |
| `periodic_closed_loop` | 40 相位，最多 60 拍，连续 2 次比较达标；全状态周期判定 | 生理正常性、稳定性谱或空间/时间网格收敛 |

前六项原生执行与独立收支检查见 [native CI][native]；完整周期收敛与一拍不收敛控制见[周期 CI][periodic]。真实浏览器另覆盖两拍未收敛显示、结果导出/重开、导入拒绝和取消等操作[浏览器 CI][browser]；不能把该浏览器短运行说成完整周期资格。

## 6. 用户运行、迁移与验收动作

1. 记录完整包身份和环境，选模板或已有登记配置；核对单位、方向、初值、积分器，先保存输入，再检查拓扑/编译。
2. 旧可编辑 `Network1D` 缺失/false/字符串/数字/null 的守恒选项均拒绝；保留原文件，审查后显式选布尔 true，另存迁移图并建立新运行证据，不能改旧 ZIP 摘要来“通过”。
3. 历史 ZIP 只读允许查看波形/空间场、观测比较和报告；禁用编辑、编译、运行、在线 study、batch/campaign 与工况/工程版本存储。进出只读清空撤销/重做；新建或打开通过当前校验的工程才回到可执行路径。
4. 运行后分别核对完成、周期收敛和数值检查；保留失败、未收敛与拒绝理由。更改物理输入或运行器身份后旧结果不能作为新图的有效结果，移动画布位置本身不改变物理身份。
5. 下载原生证据 ZIP/独立 0D CSV/瞬态 waveform 与 events CSV，并离线重开核对。报告图和 `.eon` 工程不能代替原始输出；混合端口流是接受窗口积分体积除以时长，正值表示流入该域，不能当作步末瞬时流。
6. 刷新或超时先按原任务身份查询；服务重启不是数值检查点续算。同步 0D/瞬态不具备混合作业同样的取消/恢复 API，不能把断开网页当作求解器已停止。

图编译保护包括展开后最多 256 节点、1024 连线、每血管 2–4000 单元、总计 20000 单元；固定时长宏窗口预算 100000，周期预算 200000，另有输出采样预算。这些是拒绝保护，不是已验证规模或性能承诺。
混合作业当前有 600 s 时限及 64 MiB 输出预算；同步 0D/瞬态有 90 s 时限和单流 1 MiB 控制台保护。保存规则与失败恢复按[用户指南](production-user-guide.md)，不降低容差、拼接不同运行或覆盖原始失败材料。

## 7. 原文献/组件证据如何使用

| 证据 | 已独立覆盖的原始范围 | 对本 GUI 的可继承部分 |
| --- | --- | --- |
| B2 / B4 [原 campaign][b24] | 原作者 FVM P/Q、注册空间/宏时间细化、BE RCR 递推及 signed 库存；B2 144 万、B4 384 万接受窗口 | 支持对应数值组件；原 Coupling 为 `57e40987…`，1D 为 `bdcadfe7…`，不重新标成当前 GUI 二进制 |
| B3 [恢复 campaign][b3]、[独立复核 #86][c86] | 实测 merge `782fa74e…` 的 288 万窗口、原输入不变、压自由度种子修正后的恢复；原始失败仍留存 | 支持相关 BE 修正；不得仅复用 PR head 或失败部分输出冒充恢复结果 |
| VAL-10b [原始资格][val10b] | `f721db02…`、同一 0D `01d28533…` / 1D `df4f7c76…` 的七血管、四腔心、双区域合成闭环；26 拍、437 通道、40 相位独立复核 | 支持登记的周期/守恒机制；不是任意网络、Mynard 全循环复现、原生全场能量或离散化收敛的通用证明 |

B2/B3/B4 使用规定流量入口及每注册宏窗口一次 `trialStep`；GUI 由 `Cardio1DAdapter` 施加压力命令并用 `trialWindow` 做 CFL 子循环。B4 还显式使用平衡重构，普通 `Vessel1D` 不隐含该设置。
文献 1D `bdcadfe7…` 比 GUI 固定 `df4f7c76…` 多局部时间等可选 API；未启用选项的普通同步方程连续性是组件依据，不等于两个二进制或驱动相同。配置的 CFL 也不等于已测每个接受子步的 CFL。
既有通过且输入未受影响的 B2/B3/B4/VAL-10b 原始证据应复用，不为刷新日期重复长求解；新增拓扑、参数、壁律或驱动的结论须有相应独立验证。详细映射见 [Coupling 守恒路径说明][mapping]。
Opt [#36][o36] 的归档重放和[既有成功组件 CI][optci]保持其原始源范围及 `production_release_approved=false`；不纳入本版默认反演验收。部分 PR 的 Mac 未执行取消状态也不能改称所有 CI 全绿。

## 8. 一次内部交接的最低记录

交接人需一并保存：完整原包与摘要、四个源版本、运行库/OS 清单、原始输入、任务/完成/周期状态、原始数值文件、独立审核收据和本指南版本；接收人核对原包摘要并在目标环境完成范围内的接收验证。
数值通过、包可安装、私有字节已保存和最终签发分别记录。本说明仅针对内部科研，不作临床有效性或公开二进制再分发许可声明；尚未完成的封装/取回/签发步骤保持未验收。

[p167]: https://github.com/saitoasukakawaii/EONCardio0D/pull/167
[p170]: https://github.com/saitoasukakawaii/EONCardio0D/pull/170
[linux]: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49320200176
[windows]: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49320200168
[browser]: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49320200172
[transient]: https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49320200255
[c88]: https://github.com/saitoasukakawaii/EONCardioCoupling/pull/88
[native]: https://github.com/saitoasukakawaii/EONCardioCoupling/actions/runs/49314325553
[periodic]: https://github.com/saitoasukakawaii/EONCardioCoupling/actions/runs/49314325692
[c86]: https://github.com/saitoasukakawaii/EONCardioCoupling/pull/86
[b24]: https://github.com/saitoasukakawaii/EONCardioCoupling/actions/runs/49273332580
[b3]: https://github.com/saitoasukakawaii/EONCardioCoupling/actions/runs/49299538071
[val10b]: https://github.com/saitoasukakawaii/EONCardioCoupling/actions/runs/49273847436
[mapping]: https://github.com/saitoasukakawaii/EONCardioCoupling/blob/be54ad768ef8e9fbf027c253bf4fe74c5f212427/docs/gui-conservative-junctions.md
[o36]: https://github.com/saitoasukakawaii/EONOpt/pull/36
[optci]: https://github.com/saitoasukakawaii/EONOpt/actions/runs/49305018438/job/151707048478
