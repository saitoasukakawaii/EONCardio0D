# Tlałka 2026 实验内核

依据 [Tlałka 等，PLOS ONE 2026](https://doi.org/10.1371/journal.pone.0362073) 的方程和附件，分别提供固定时钟机械网络、含延迟的调节试验。[复跑说明、取值差异和已知超差](../../validation/literature-refresh/tlalka2026/)随实验保存。代码需 C++17，本目录不作为安装头文件导出。单位为 s、mL、mmHg。

```cpp
#include "integration.hpp"
#include "mechanics.hpp"

namespace lbnp = eon::cardio::experimental::tlalka;

int main() {
    using lbnp::Law;
    const eon::cardio::Network net(lbnp::mechanical_circuit(Law::supplement));
    const auto initial = net.initial();

    const lbnp::Model model(Law::supplement, 2);
    double volume = 0;
    const auto balance = lbnp::run(model, 2000, 10., [&](const lbnp::Snapshot& s) {
        volume += s.moved.av;
    }, 1.6, true);
    return initial.p.size() == 11 && volume > 0 && balance.drift < 1e-7 ? 0 : 1;
}
```

- [mechanics.hpp](mechanics.hpp) 依赖 `EON::Core`。周期 0.83 s，1660 步/拍，保留下身负压输入。将阀的正向和反向电导拆成 12 条主支路和 5 条双向并联支路。合计第 0、6、7、8、11 股流量时依次加回第 12 至 16 支路。比较示例见[无反馈回归](../../tests/test_tlalka.cpp)。
- [model.hpp](model.hpp) 的 `Model(law, setting, closed, single)` 支持表 4 的参数组 0、1、2 或自定义 `Gains`。`closed` 默认开启。设为 `false` 时保留传入压力滤波，八个调节状态保持初值。`single` 默认关闭，开启只对指定常量先取单精度。`Law::supplement` 采用附件的静脉壁导数，另外三种解释见[方程分支](../../validation/literature-refresh/tlalka2026/protocol.md)。
- [integration.hpp](integration.hpp) 的 `run` 从初始值重新积分，返回最大库存漂移、两静脉最大受压容积绝对值和局部细分计数。历史仅保留 5 秒，按已接受的均匀网格状态和导数做三次 Hermite 插值。拍界截步，按事件处状态更新下一拍的周期与弹性峰值。该实验不扩展通用 `Network` 的时钟或延迟语义。

## 读取观测值

`run(model, hz, seconds, observe, cap, crossings)` 在零时刻、每个网格端点、以及网格之外的拍界调用 `observe`。回调参数仅在调用期间有效。`s.beat` 对拍界右连续，`s.moved` 是自上一回调以来的 RK4 积分，包含净瓣流量和反向量的绝对值以及主动脉压力时间积分。累计量要包含 `on_grid == false` 的事件，拍界处的流量积分记入上一拍。只有导出均匀序列时才跳过这些事件。

| 下标 | `s.read.pressure` 与 `s.x` 的分室 | `s.read.flow` 的正方向 |
|---:|---|---|
| 0 | 左室 | 左室 → 主动脉 |
| 1 | 主动脉 | 主动脉 → 上身动脉 |
| 2 | 上身动脉 | 上身动脉 → 上身静脉 |
| 3 | 上身静脉 | 上身静脉 → 右房 |
| 4 | 下身动脉 | 上身动脉 → 下身动脉 |
| 5 | 下身静脉 | 下身动脉 → 下身静脉 |
| 6 | 右房 | 下身静脉 → 右房 |
| 7 | 右室 | 右房 → 右室 |
| 8 | 肺动脉 | 右室 → 肺动脉 |
| 9 | 肺静脉 | 肺动脉 → 肺静脉 |
| 10 | 左房 | 肺静脉 → 左房 |
| 11 | 传入压力滤波状态 | 左房 → 左室 |

`s.x` 的前 11 项相对于各分室初始非受压容积计量，其和为守恒库存。还原两静脉的受压容积时分别扣除 `UpperTone`、`LowerTone`。滤波状态为传入压力减 `zero_ratio` 倍主动脉压，传入压力可直接读 `s.read.afferent`。`s.x` 第 12 至 19 项依次为交感周期增量、上/下身阻力增量、左/右室最大弹性增量、迷走周期增量和两组静脉张力对应的非受压容积增量。

`hz` 建议采用已验证的 2000、4000、8000 或 16000，时长须为整步且至多 1000 秒。`cap` 默认 1.6，约束两静脉的局部衰减率与步长之积。`crossings` 默认关闭，启用时按 RK4 阶段流量符号检查五个瓣，过零处将步长细分至最多 1/64000 秒。该检测不能保证发现同一步内所有过零。奇点越界或导数过大时退回该步起点二分重算，达到深度上限即报错。局部约束没有为任意增益或时长提供全局误差保证。
