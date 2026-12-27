# 机械能收支

`--energy` 在 JSON 中增加 `energy` 对象，CSV 和默认命令保持原格式。功的符号以输入为正，损耗报正值，单位为 J。方法以 [Regazzoni 等，2022，第 3.1 节](https://doi.org/10.1016/j.jcp.2022.111083)的被动储能划分为基础，扩展到压力边界、已知流量、黏性、惯性和隔膜。项目模型的适用范围与论文的 0D 模型不同。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target eon-cardio0d test_energy
build/eon-cardio0d examples/liang_biv.yaml --out build/energy --energy --pv-work
build/eon-cardio0d validation/literature-refresh/regazzoni2022/explore/inferred.json --out build/energy --energy
```

第一例可查看 `be_damping_j` 和逐腔压容功。第二例按固定时长推进 0.833 s，8330 个积分步，833 个输出点，33,320 次功率评估。它是[根据图形估计初态的探索性复算](../validation/literature-refresh/regazzoni2022/)，不代表稳定周期。

## 推荐先看三个数

1. `stored_change_j` 直接取末端总储能减起点总储能。尚未稳定、外部给流或固定观察窗都可能有显著非零值。
2. `balance_error_j` 取实际储能变化减去 `input_j − loss_j`。这里保留所有界面不匹配及离散偏差。主动输入、外部激励或局部负功均保留符号。
3. `accounted_error_j` 从上项扣除 `interface_j`，加回 `be_damping_j`，再扣除 `be_transfer_correction_j`。它衡量计入已识别项后的剩余差。必须与上两项以及步长比较一起读。即使此值接近零，界面仍可能净生能或耗能。

`integrated_storage_rate_j` 由阶段速率积分得到，独立于端点差。`max_stage_error_w` 检查瞬时储能变化率与已计入界面、黏性修正的独立功率和的最大差。`max_cumulative_error_j` 对每个已接受的子步末端计算从真实起点累计的剩余差，取绝对值最大者，避免整拍正负偏差抵消。阶段恒等式成立不能保证轨迹准确，步长收敛与外部参考仍需单独验证。

## 分项定义

以下流量用 mL/s、压力用 mmHg，所有流体功率乘 $u=133.322\times10^{-6}$ 转成 W。下标 $a,b$ 分别指支路的起点和终点。设 $v=V-V_0$。

| 输出 | 计算 |
|---|---|
| `initial_j`、`final_j` | 节点被动弹性能、支路惯性能、隔膜质量与弹簧能的端点总和。每个分项也有自己的端点值 |
| `active_j` | 各腔 $-u\int p_{\rm act}\dot V\,dt$。线性模型用 $(E-E_p)v$ 加独立激活压。混合模型用激活引起的总压差，包含被动压力被抑制的部分 |
| `external_j` | $-u\int p_{\rm ext}\dot V\,dt$，包括随时间变化的参考压 |
| `port_j` | 储腔注入、汇接点给流乘局部压力，另加压力库向网络的有符号供流功。压力库之间的旁路也有功 |
| `transfer_j` | 规定流量源 $u\int(p_b-p_a)q\,dt$，从高压向低压输送时可为负值 |
| `hydraulic_loss_j` | 线性与二次阻力按 $u\int(R+K\lvert q\rvert)q^2\,dt$，孔口、瓣叶和压依赖血管床按 $u\int(p_a-p_b)q\,dt$ |
| `viscous_loss_j` | $u\int (S+S_{\rm slope}p)\dot V^2\,dt$ |
| `tissue_j`、`damping_loss_j` | 隔膜的组织力功和机械阻尼损耗，均按 SI 单位计算 |

`input_j` 汇总主动、外压、端口、规定输运与组织功。`loss_j` 汇总水力、黏性与机械阻尼损耗。节点、支路、隔膜各数组按配置展开顺序输出。功率曲线采用有符号耗散时要对损耗取负号。

被动储能积分从零跨壁压的参考容积算起。线性关系给出 $u E_p v^2/2$，惯性给出 $uLq^2/2$。指数顺应性取 $z=\beta E_p v$，储能为 $u[z+(1-z)\log(1-z)]/(\beta^2 E_p)$。混合心腔的被动关系 $A(\exp(Bv)-1)$ 对应 $uA(\exp(Bv)-1-Bv)/B$。接近零时用级数减少相消。

**压容功的差别。** `--pv-work` 对已接受的状态求管内压路径功 $-u\int p\,dV$。其连续形式等于主动功加外压功，减去黏性损耗和被动储能变化。阶段积分与端点梯形求积还有离散差异。路径闭合修正不会加入能量平衡。

**冠脉组织压。** 由独立心室驱动的 [CoronaryLayer](coronary.md) 对动、静脉侧各存储 $u C p_{\rm tm}^2/2$，其中 $p_{\rm tm}=P_{\rm tm,ref}+(V-V_{\rm ref})/C$。组织压以 $-u\int p_{\rm im}\dot V\,dt$ 计入 `external_j`，属于对这两个血管腔的外部输入。模型没有将相反的力学功反馈给心室。三段水力耗散按实际压差和阶段流量的乘积积分，允许容积依赖阻力。狭窄惯性项按 $uLq^2/2$ 储能，串联线性阻力和狭窄二次阻力都计入该支路的 `hydraulic_loss_j`。

## 数值实现

- RK4 每个子步在四个实际阶段上按 $h(1,2,2,1)/6$ 累积。求解代数约束的迭代及接受步末的压力重构不重复计入。`substeps` 和 `evaluations` 包含波形折点拆步。单向惯性阀接触产生的投影误差留在剩余差中。
- 后向欧拉在子步末评估压力及普通支路流量。对线性储能，离散阻尼为 $u[\sum E_p(\Delta V)^2+\sum L(\Delta q)^2]/2$ 的逐步累加。规定输运在两折点之间按精确平均流量乘步末压差。黏性本构采用步末瞬时容积速率 $r$，而实际容积更新用平均速率 $\bar r$，对应修正为 $uh(S+S_{\rm slope}p)r(r-\bar r)$。平均输运精确不代表压力功精确。
- 隔膜储存 $k_e x^2/2+mw^2/2$。`fluid_sweep_j` 由液体扫掠产生，功率为 $133.322(p_b-p_a)Aw$。`pressure_force_j` 由机械加速度扣回组织力、阻尼和弹簧贡献求出。两者的有符号和是 `interface_j`。如按保守内部耦合解释，应相互抵消。[KS 对照](../validation/literature-refresh/regazzoni2022/interfaces.md)记录默认方程及单行改动试验的不同结果。
- 周期分析只重放最后一拍，包含真实拍初，逐步比对保存的状态。达到循环上限时同样报告，退出码仍为 2。固定时长分析从真实初值重放整个积分，核对首末状态，稀疏输出或未输出尾段不改变结果。额外工作量约为对应区间再求解一次，无需保存所有中间阶段。
- 本版覆盖静态阻力、狭窄、惯性阀、孔口、瓣叶的水力部分和上述储能模型。瓣叶没有单独的机械能方程。任意压力回调、袖带、Mynard 心腔及其耦合冠脉层、变面积动力阀缺少此处可用的独立分项，显式请求将报错退出。不能将局部水力损耗解释成上述系统的完整能量平衡。

## C++ 调用

```cpp
#include <eoncardio0d/energy.hpp>
#include <eoncardio0d/transient.hpp>

using namespace eon::cardio;
const auto result = simulate(cfg);
const auto energy = diagnostic::energy_balance(cfg, result);
```

固定时长配置可改用 `stream_time_course` 的 `TimeCourseSummary` 调用同名重载。传入本次求解实际使用的配置，包含边界及初值变换。`energy_balance` 不修改配置、历史或积分器状态。见[可解析测试](../tests/test_energy.cpp)及[不均匀采样积分](trace-diagnostics.md)。
