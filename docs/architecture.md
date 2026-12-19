# EONCardio0D 架构审查与迁移

本次审查以 [f7b6626](https://github.com/saitoasukakawaii/EONCardio0D/tree/f7b6626fcbb5312e84d9032d8e1c4be82cd4736e) 为基线。范围包括生产 C++ 求解器、两种输入格式、周期与瞬态驱动、命令行、构建和验证入口。图形界面按服务与文件契约验证，实验性 DAE、隐式反馈与残差网络做了接口回归。未对所有研究分支重新定标。

**最重要的修正是让压力方程与容积更新使用同一条支路流量公式。** 原版在 Mynard 心腔直连袖带可变电阻时，用恒定电阻求心腔压力，再用瞬时容积修正后的电阻推进血流。新旧两版在普通算例上可以输出完全相同的波形，只有专门组合这两种元件才能测出该缺陷。

## 发现与处理

| 优先级 | 风险和证据 | 处理与回归 |
|---|---|---|
| 高 | 袖带与左室直连，推进 1 ms 后将流量代回左室压力方程，原版残差为 0.381058 mmHg | [支路定律](../src/branch_laws.hpp) 同时返回流量和两个压力偏导。MSVC 下修正后残差为 0，[测试](../tests/test_model.cpp) 限值为 1e−9 mmHg |
| 高 | 手工修改已展开的冠脉支路或节点时，运行期专用方程可能覆盖用户改动。仅凭端口名替换 RCR 也可能删除非线性储血节点 | [冠脉端口](../src/coronary.cpp) 核对展开值及额外连接。[RCR 变换](../src/replacement.cpp) 先检查力学耦合、非线性参数、同名通道和储库容量，失败时原配置保持不变 |
| 高 | 后向欧拉接收 RK4 旧状态会携带上一步的平均流量，后处理可能用错积分量。黏性压力方程还可能在奇异分支给出零残差 | [状态入口](../src/network.cpp) 检查机械状态。后向欧拉仅返回本步适用的量，两种积分器都拒绝 `1 − Slope × dV/dt ≤ 0`。见 [restart 测试](../tests/test_model.cpp) |
| 中 | 只有 Junction 注入或抽取时，求解器已计量外部交换，但 CLI 摘要缺少 `boundary_net_ml` | [CLI 契约测试](../tests/test_cli.py) 覆盖两拍 ±2 mL/s、结束容积 14 和 6 mL、退出码 2、CSV 列顺序和标准输出 |
| 中 | YAML 标量类型由字段名和模型定义分别维护，显式浮点标签可被计数器接受 | [文档适配器](../src/config_document.cpp) 保留标量的合法解释，由[模型展开](../src/config.cpp) 选择类型。[配置测试](../tests/test_config.cpp) 覆盖 `007` 标识符、别名、重复键、类型和回滚 |
| 中 | 每个 RK4 子阶段反复分配矩阵和向量，每个瞬态分段都重新构造网络 | [步进工作区](../src/stepper.hpp) 归本次调用所有。[模拟驱动](../src/simulation.cpp) 只更新分段允许改变的边界值。周期、瞬态及重新逐步求解的结果见[混合边界测试](../tests/test_transient.cpp) |

## 依赖方向与状态所有权

```mermaid
flowchart TD
    GUI["GUI 服务"] --> CLI["命令行 main.cpp"]
    CLI --> IO["配置读取 config_document.cpp"]
    IO --> Schema["字段与模块展开 config.cpp"]
    CPP["直接 C++ 组网"] --> Model["Config → Network / model.cpp"]
    Schema --> Model
    Model --> Run["周期与瞬态 simulation.cpp"]
    Run --> Step["每次模拟独立的 Stepper"]
    Step --> BE["后向欧拉 network.cpp"]
    Step --> RK["RK4 各阶段 rk4.cpp"]
    RK --> Heart["心腔压力与冠脉 mynard.cpp / coronary.cpp"]
    BE --> Laws["共享支路定律 branch_laws.hpp"]
    RK --> Laws
    Heart --> Laws
    Run --> Output["结果与诊断 cli_output.cpp"]
```

- **构造期**　[model.cpp](../src/model.cpp) 验证激活律、节点、连接、浮置 Junction、机械端口与初态条件，生成整数索引。冠脉内部端口归对应的层管理，修改其电阻、顺应性或参考量时需同步重新展开。
- **积分期**　公开的 `Network::step` 仍以旧状态为只读输入。批量模拟单独持有工作区，RK4 的四组斜率、约束 Newton 系统和内嵌的心腔 Newton 系统相互独立。每次试算都重新计算代数状态。周期驱动先比较相位，再交换当前与已消费的上一拍样本，避免覆盖尚未使用的数据。
- **边界与守恒**　分段驱动只在自己的网络副本上修改指定压力和 Junction 注入量。首段覆盖在初始化前生效，以后按绝对时间推进，未覆盖的值持续有效。外部净流量等于注入量加流入系统的边界流量、减流出系统的边界流量。两个定压端之间的支路不计入储量变化。RK4 用阶段加权流量，后向欧拉用步末流量。保留两种驱动原来的求和次序。
- **输出期**　[main.cpp](../src/main.cpp) 负责选项、模式和退出码，[cli_output.cpp](../src/cli_output.cpp) 负责文件名、表头、波形及 JSON。袖带输出直接遍历瞬态样本。GUI 继续调用同一个 CLI。

## 接入与升级

| 用途 | 头文件 | CMake 目标 |
|---|---|---|
| 组网、替换 RCR、单步、周期模拟 | [core.hpp](../include/eoncardio0d/core.hpp) | `EON::Core` |
| 绝对时间分段模拟、离线诊断 | [transient.hpp](../include/eoncardio0d/transient.hpp)、[diagnostics.hpp](../include/eoncardio0d/diagnostics.hpp) | `EON::Core` |
| 上述能力及 YAML、JSON、文件读取 | [cardio.hpp](../include/eoncardio0d/cardio.hpp)，按需添加瞬态和诊断头 | `EON::Cardio0D` |

两个静态库使用同一组核心目标文件。完整静态库仍包含全部核心实现，既有直接链接 `libeoncardio0d.a` 的脚本无需再附加第二个核心库。使用 CMake 时按需选择一个目标。单独构建无解析器版本可运行以下命令。

```sh
cmake -S . -B build-core -DEON_CORE_ONLY=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build-core --config Release --parallel 4
ctest --test-dir build-core -C Release --output-on-failure
```

**需要重新编译下游 C++ 程序。** `Network` 私有布局发生变化，`simulate_transient` 的实现从头文件移到库中。此前只包含瞬态或诊断头却调用 `load_config` 的程序需要显式包含 `cardio.hpp`。使用旧版手写源文件清单的构建脚本建议改为链接目标。命令行选项、退出码和已有波形列保持不变。此前被忽略的非法模型参数现在可能抛出异常。

EONStudio 当前固定在旧提交。其打包脚本会按源码字串插入波形边界和 Liang 扩展。升级依赖时需要同步检查 `packaging/zero_boundaries.py`、`packaging/reflect_parameters.py` 和 `native/liang/EONCardio0D*.patch`。节点声明已移入 `core.hpp`，构造在 `model.cpp`，格式转换与输出分别在 `config_document.cpp` 和 `cli_output.cpp`。本次未修改 EONStudio，也未验证升级补丁后的便携包。

## 回归结果

基线与候选均使用 yaml-cpp 0.8.0 和 JsonCpp 1.9.6。Windows x64 使用 MSVC 19.35 Release 严格浮点，Ubuntu 24.04 使用 GCC 13.3。两种环境分别与各自的基线比较。

| 检查 | 实测结果 |
|---|---|
| 完整构建，含 GUI 服务与 Unicode 路径 | Windows 和 Ubuntu 各 15/15 项 CTest 通过 |
| 无解析器构建 | Windows 4/4 项通过，GNU Make 的核心测试通过 |
| 同工具链逐字节回归 | 每个平台 38 个输入，退出码及 76 份 CSV / JSON 全部一致，见[校验值](../validation/next/architecture-replay.csv) |
| KS 简化与完整例 | 原有 YAML、JSON 共 4 个固定 11 拍输入均返回 2，保留末拍。其余 34 个输入返回 0 |
| 独立验证 | 冠脉示例总容积漂移最大 1.71e−11 mL。脉动 Windkessel 方波 8 项数值检查、DAE 适配测试和独立实验模块 2 项测试通过 |
| [VAL](../validation/val/README.md) 在 Ubuntu 上的完整数值流程 | 数值 68/68，论文定量对照 8/28，探索性指标 10/15。原始阈值和历史分类保持不变 |

**跨平台限制。** Windows 上的完整 VAL 运行在 `ks_simple_extended` 停止。基线与候选均在 60 拍达到上限，最差通道 `Q_AV` 误差 0.02532856，超过 0.001。该延长例两版 CSV 和 JSON 字节相同。Ubuntu 在第 21 拍达到 0.00063437。现有[跨平台浮点回归](windows.md#跨平台浮点回归)记录了孔口律对微小扰动的敏感性，尚不能把差异定位到单条指令。不能用单平台的一致性推断跨平台逐位相同或论文定量复现。

在同一环境构建两版 CLI 后，从当前源码根目录运行。变量 `BEFORE` 与 `AFTER` 指向对应的可执行文件。周期算例会打开诊断，两个袖带算例使用完整绝对时间。Bjørdalsbakke 输入仅检查通用 CLI 的行为，专用方程仍以原有验证程序为准。

```sh
python3 -B tools/compare_solvers.py "$BEFORE" > before.json
python3 -B tools/compare_solvers.py "$AFTER" --reference before.json > after.json
python3 -B validation/val/run.py --eon "$AFTER" --out results/val-review --numerical-only
python3 -B validation/replay/archive_check.py
python3 -B validation/next/check_impact.py
```

原始 [registry.json](../validation/next/registry.json) 继续记录历史证据。新的[影响审查条目](../validation/next/impact_profiles.json) 同时校验历史路径和拆出的实现文件。旧登记表未记录新文件，因此额外比对其 Git 对象哈希。三个原始 CRLF 数据文件保留归档字节。该检查只确认来源与审查范围。

## 性能测量

使用同一份 [benchmark_solver.cpp](../tools/benchmark_solver.cpp) 分别编译链接两版 MSVC Release 库。每项预热一次、计时七次，取中位数。计时含组网、求解、结果保存到内存及释放，排除配置文件解析和磁盘导出。周期例只调整最少及最多拍数到 10，保留时间分辨率。瞬态例每段一步，每毫秒切换一次注入方向。

| 工作负载 | 基线 ms | 候选 ms | 耗时下降 |
|---|---:|---:|---:|
| mixed，后向欧拉 | 12.982 | 10.292 | 20.7% |
| ks_full，RK4 | 262.343 | 168.199 | 35.9% |
| mynard，RK4 与心腔约束 | 575.029 | 330.281 | 42.6% |
| 10000 段 Junction 注入与抽取 | 40.744 | 4.760 | 88.3% |

用 `cmake --build build --config Release --target benchmark_solver` 构建，随后在仓库根目录执行生成的程序。计时受编译器、CPU 和系统负载影响。上述改进适用于 `simulate` 和 `simulate_transient` 的连续调用路径，手动反复调用单步接口不会跨调用保存工作区。

## 后续优先级

1. **统一下游扩展入口。** 为 EONStudio 的时变边界设计明确的时间采样接口，补充跨仓升级测试，再移除源码字串替换。当前分段常量接口无法表达其全部插值行为。
2. **针对大网络测量线性求解开销。** 后向欧拉仍构造稠密矩阵，RK4 压力约束仍使用有限差分。先测量节点数、约束数与分解耗时，再决定稀疏求解或解析导数的适用范围。
3. **降低超长瞬态的存储需求。** 当前仍保留所有样本。若需要长时监测，可在守恒核算后提供逐样本回调，并保证写出失败可见。周期求解仍只保留末拍。
