# EONCardio0D

EONCardio0D 是一个 C++17 纯 0D 心血管集总参数网络求解器。可以用 JSON 指定血管、心腔和瓣膜，也可以直接在 C++ 中组装子循环。仓库提供静态库、命令行程序和四套闭环算例，运行时无需 Python。

## 快速开始

在 Ubuntu 或 Debian 上使用 GNU Make 和 JsonCpp 1.9.x 构建。

```bash
sudo apt-get install build-essential pkg-config libjsoncpp-dev
git clone https://github.com/saitoasukakawaii/EONCardio0D.git
cd EONCardio0D
make -j4
make test
./build/eon-cardio0d examples/mixed.json --out results
```

程序将末次心搏的波形写入 `results/mixed.csv`，将收敛状态、容积漂移、每搏输出量和平均压力写入 `results/mixed.json`。CSV 的第一列是周期内时间，后续 `P_`、`V_`、`Q_` 列分别给出压力、容积和流量。采样时刻从第一步末至周期末。不同模型应使用不同文件名或输出目录，同名输出会覆盖。

也可使用 CMake 3.16 及以上版本。使用独立目录可以避免与 Make 构建混用。

```bash
cmake -S . -B build-cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build-cmake --parallel 4
(cd build-cmake && ctest --output-on-failure)
```

自定义 JsonCpp 安装位置时，Make 支持 `JSON_CFLAGS` 和 `JSON_LIBS`。CMake 优先查找 JsonCpp 的配置包，其次查询 pkg-config。编译器需支持 C++17 的标准文件系统库。

## 先运行哪一个算例

| 配置 | 结构 | 节点 / 支路 | 收敛心搏数 | 心输出量 (L/min) | 平均主动脉压 (mmHg) |
|---|---|---:|---:|---:|---:|
| [mixed](examples/mixed.json) | 四心腔、四瓣、混合血管床 | 10 / 10 | 26 | 5.349 | 89.49 |
| [mixed_r](examples/mixed_r.json) | 将外周 RCR 换成 R | 9 / 9 | 26 | 5.443 | 91.07 |
| [liang_biv](examples/liang_biv.json) | 双心室、上半身和下半身并联 | 16 / 17 | 32 | 5.456 | 81.18 |
| [liang_fontan](examples/liang_fontan.json) | 基线 Fontan、上下腔静脉接肺循环 | 15 / 16 | 20 | 3.437 | 56.20 |

四例默认心率均为 75 次/分，每搏 800 步，步长 1 ms。可用 `--steps N` 和 `--cycles N` 分别修改每搏步数和心搏上限。退出码 0 表示已达周期判据，1 表示配置、数值或文件错误，2 表示达到周期上限仍未收敛，保留最后一搏并在 JSON 中明确标记。

```bash
./build/eon-cardio0d examples/liang_biv.json
./build/eon-cardio0d examples/liang_fontan.json
./build/eon-cardio0d examples/mixed.json --replace-rcr bed SV --out results/swap
./build/compose_cardio
```

第三条命令把外周血管床 `bed` 的两个电阻合并，将被删除的储血节点的初始容积和零压容积转移到 `SV`。本例的直流阻力保持为 0.88 mmHg·s/mL，模型总容积保持为 1336 mL，局部顺应性随内部节点移除。最后一条命令直接在 C++ 中组装并核对两种模型，见 [examples/compose.cpp](examples/compose.cpp)。

## 组合自己的模型

先在 [mixed.json](examples/mixed.json) 中查看同名端口的连接关系。全网使用 mmHg、mL、s。箭头按 `from` 到 `to` 规定流量正方向，普通支路允许反向流动。

| 模块 | 主要参数 | 展开规则 |
|---|---|---|
| C | C, Vinit | 在 name 处储血，基础弹性为 1/C |
| Chamber | Ep, Ea, activation, Vinit | 使用心房或心室时变弹性，可选 S、Slope |
| R | from, to, R | 代数支路，可选二次损失系数 K |
| RL | from, to, R, L | 惯性支路，保留前一步流量 |
| Valve | from, to, R | 单向支路，可选 L、K |
| RC | from, to, C, Vinit, R | 在入口 from 创建储血节点，出口接 R |
| RCL / RLC | from, to, C, Vinit, R, L | 在入口 from 创建储血节点，出口接 RL |
| RCR | from, to, Rp, C, Vinit, Rd | 两电阻之间的储血节点名为 name，支路名以 .in 和 .out 结尾 |
| Junction | name | 无储血的压力节点，当前只允许接线性纯阻力支路 |

各模块均需 `type`、`name`。储血节点可指定零压容积 `V0` 和恒定外压 `Pext`，默认均为零。惯性支路可指定 `Qinit`。每份顺应性只登记一次。以主动脉分叉为例，先建一个 AO 的 C，再用两条 RL 分别连接上半身和下半身。若创建两个以 AO 为入口的 RCL，程序会报告重复储血节点。

心腔激活函数可选 `liang_atrium` 和 `liang_ventricle`。Ep 是基础弹性，Ea 是主动幅值。CO 和每搏量摘要使用名为 AV 的主动脉瓣，肺动脉瓣使用 PValve。平均压摘要识别 AO、PA、LA、RA、SVC、IVC。自定义名称的其他节点和支路也完整输出到波形文件。

## C++ 接口

将仓库作为 CMake 子目录引入后，链接 `EON::Cardio0D`。完整 API 见 [cardio.hpp](include/eoncardio0d/cardio.hpp)。

```cpp
#include <eoncardio0d/cardio.hpp>

int main() {
    using namespace eon::cardio;
    Config cfg = load_config("examples/mixed.json");
    const Result result = simulate(cfg);
    return result.converged ? 0 : 2;
}
```

要单独推进时间步，可构造 `Network net(cfg)`，用 `auto y = net.initial()` 初始化，再调用 `y = net.step(t_new, h, y)`。第一个参数是新时刻。求解失败时，原来的状态仍可用于诊断或缩小步长。

## 求解方法

- [config.cpp](src/config.cpp) 检查 JSON，将复合模块展开为储血节点和输运支路。组装完后，数值内核只访问节点、支路和连接关系。
- [network.cpp](src/network.cpp) 实现一致初始化、后向欧拉离散、局部消元、解析切线和压力 Newton 迭代。节点守恒采用容积增量，等容收缩时心室可在零流量下升压。
- [simulation.cpp](src/simulation.cpp) 比较相邻两搏同相位的压力、容积和流量。每个变量用当前周期绝对峰值与 1 的较大者归一化，所有变量的最大相对差小于 tol 时停止。
- [main.cpp](src/main.cpp) 处理命令行、波形和摘要文件。

对储血节点和输运支路分别使用以下方程，其中 B 的每一列在起点取 +1，在终点取 −1。

$$
\dot{V}+B Q=0,\qquad
P-P_{ext}=E(t)(V-V_0)+(S_0+sP)\dot V
$$

$$
B^T P=R Q+L\dot Q+K Q|Q|
$$

每个时间步先用新时刻压力消去容积增量和支路流量，再通过全局节点守恒求解压力。单向瓣使用含历史惯性项的驱动力 $z=\Delta P+LQ^n/h$，在 $z\leq 0$ 时关闭。无惯性瓣退化为按压差开启。压力系统使用带缩放选主元的稠密直接解法，适合小型闭环。

## 验证范围

[原生测试](tests/test_cardio.cpp) 覆盖双储血节点衰减、RC/RCL/RCR、惯性瓣关断、等容收缩、黏弹性、非线性损失、汇合点、错误输入及四套周期解。回归测试核对主动脉压、心输出量、周期数、各节点容积平衡和瓣膜流向。四例的 Python 原型与 C++ 输出对照见 [验证记录](docs/validation.md)。

Liang 两例参考论文的拓扑与参数。两例的初始分配由示例指定，模型跟踪的总容积为 1650 mL，不能直接解读为人体全血量。双心室例平均主动脉压为 81.18 mmHg，论文表 2 的平均体动脉压为 93.9 mmHg。该差异仍需标定研究。当前仅支持固定拓扑、恒定外压和固定心率的纯 0D 闭环，未实现 1D 耦合、动态瓣口面积或患者个体标定。

## 参考文献

- [Liang et al., 2009](https://doi.org/10.1016/j.jbiomech.2009.01.010) · 图 1b 和式 (4)–(9)，多级外周分室与时变弹性。
- [Liang et al., 2014](https://doi.org/10.1152/ajpheart.00245.2014) · 图 1–2、式 (1)–(10)、表 1–2、附录 A1–A42，双心室与 Fontan 网络。
- [Rabineau et al., 2021](https://doi.org/10.3389/fphys.2021.734311) · 图 3 和式 (20)–(21)，外周血管的集总拓扑。RCR 按图 3A 保留内部储血节点。
