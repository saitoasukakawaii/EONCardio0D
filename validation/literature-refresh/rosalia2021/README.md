# Rosalia 2021 可变壁顺应性腔室

本实验复核[作者库中的一个公开组件](https://viewer.mathworks.com/addons/87342/latest/files/Library/%2BCardiovascular/variable_c_chamber.ssc)。[事先记录的范围和判据](protocol.md)区分了作者的几何参数、补充表 S1 的物性以及我们选择的测试载荷。三个参数组各做三种动态试验。所有九组在两种最细网格上都满足数值判据。没有运行 Simscape 或将这些结果计入既有整循环复现统计。

## 端口流量和几何容积

[组件接口](../../../include/eoncardio0d/experimental/hydraulic_chamber.hpp)采用 SI 单位。表压为 $p$，绝对压力 $P=p+p_a$，直径 $d=D+e$，几何容积 $V=\pi Ld^2/4$，$A=\partial V/\partial e=\pi Ld/2$。$K$ 的单位是 m/Pa。令 $B_l$ 为液体体积模量，$\alpha$ 为参考含气量，$\gamma$ 为比热比。用有效压缩系数 $b$ 写出方程

$$
g=\alpha (p_a/P)^{1/\gamma},\qquad
b=\frac{1/B_l+g/(\gamma P)}{1+g},\qquad
\dot e=\frac{K(t)p-e}{\tau}.
$$

$$
Q=Vb\,\dot p+A(1+p b)\,\dot e.
$$

正流量进入腔室。给定压力变化率可以求端口流量。给定流量时，先算壁速，再反求压力变化率。两种调用都要求正的绝对压力、直径、壁系数和增量壁贡献。所选物性适用于本次数值检验，不含空化或闭塞规律。

**输运和几何容积只在特殊条件下相等。** 对上述流量逐项求导可得

$$
Q\,dt=d[V(1+p b)]-Vp\,db.
$$

常数 $b$ 时，端口净输入等于校正后的储量变化。含气时还要计算最后一项。它是诊断量，不能再加到两项流量之和上。[单元测试](../../../tests/test_hydraulic.cpp)中设置 $p=8000+2000\cos(2\pi t)$ Pa、$e=0.008+0.002\sin(2\pi t)$ m，反推正的 $K=(e+\tau\dot e)/p$。一个周期后几何容积变化为零。纯液体时净流入在舍入误差内为零，$\alpha=0.005$ 时为 −0.00027628 mL，交换方向后变号。这是对该端口公式的检验，不能推断真实液体在闭合路径上有质量损失。

## 怎样调用

[非线性时间步](../../../include/eoncardio0d/experimental/hydraulic_step.hpp)把压力与直径增量一起推进。给定有符号源项 $q_s$、出口导纳 $G$ 和参考表压 $p_r$，计算 $Q=q_s-G(p-p_r)$。省略后两项表示纯流量驱动。示例中的数值是人为选定的台架输入。

```cpp
#include <eoncardio0d/experimental/hydraulic_step.hpp>

namespace h = eon::cardio::experimental::hydraulic;
h::Chamber cavity({.044, .07, .01, 2.2e9, .005, 1.4});
h::State initial{8000., .008};
auto input = [](double t) {
    return h::Port{1e-6, 2e-5*std::sin(6.283185307179586*t), 4e-8, 8000.};
};
auto first = h::step_after_change(cavity, initial, 0., .001, input);
auto next = h::step(cavity, first.state, .001, .001, input);
double net_ml = 1e6*(first.transport.net_m3()+next.transport.net_m3());
```

对每个[两级 L 稳定隐式 Runge–Kutta](https://tmap8.inl.gov/docs/PRs/292/site/source/timeintegrators/LStableDirk2.html)阶段，以对角步长 $a$ 消除壁增量 $\Delta e=a(Kp-e_0)/(a+\tau)$。标量方程为 $Vb\Delta p+A(1+pb)\Delta e-aQ=0$。牛顿导数包含几何和物性对压力的依赖，线搜索检查可行域及正斜率。阶段输运按相同权重累计，失败时调用者持有的状态不变。调用者应将不连续点置于时间步边界，在各侧给出单侧值。拒绝过大步长时可以细分重算。

`step_after_change` 仅用于起始或刚改变驱动的区间。根据冻结系数衰减矩阵的迹估计快速时间尺度。取首子步使步长乘衰减率不超过 0.25，再逐级合并至给定终点。从左端读取驱动的右极限，不具备通用局部误差控制。平滑区间直接用 `step`。

## 测试输入与核对结果

`block` 的几何和壁系数来自[作者库](https://www.mathworks.com/matlabcentral/fileexchange/87342-cardiovascular-library-for-lumped-parameter-modeling)的块默认值。`s2v`、`s2a` 分别取自[补充表 S2](https://advanced.onlinelibrary.wiley.com/action/downloadSupplement?doi=10.1002/adts.202000216&file=adts202000216-sup-0001-SuppMat.pdf)中 Fontan 算例的心室、心房。三者共同用 $\tau=0.01$ s、$\alpha=0.005$、$\gamma=1.4$、$p_a=101325$ Pa、测试用 $B_l=2.2$ GPa。以下偏压和激励都是验证输入，不能用作论文基线。

|组|D × L (mm)|K (m/Pa)|偏压 (Pa)|激励尺度 (Pa)|流体 C (mL/mmHg)|壁 C (mL/mmHg)|
|---|---:|---:|---:|---:|---:|---:|
|block|10 × 1000|1.2×10⁻¹²|0|3500|0.0003720|0.000002513|
|s2v|44 × 70|10⁻⁶|8000|1500|0.0006193|0.76249|
|s2a|92 × 60|1.4×10⁻⁵|800|160|0.0023456|18.15486|

以偏压 $p_*$ 和 $e_*=Kp_*$ 起步。取 $C_f=V_* b_*$、$C_w=A_*(1+p_* b_*)K$、$G=(C_f+C_w)/0.12$ 和 $q_0=2\pi(C_f+C_w)\times$ 激励尺度。表中 C 已从 SI 转成项目单位。详见[系数](scales.csv)。

- `flow` 为单周期 $q_s=q_0\sin(2\pi t)$，无出口，壁系数恒定。
- `modulated` 沿用正弦源，接参考压 $p_*$ 的出口，壁系数乘 $1+0.12[1-\cos(2\pi t)]$。
- `start` 接同一出口，恒定壁系数，流量从零跳至 $q_0$。单列最初 $12C_f/(G+C_w/\tau)$ 秒。`s2v`、`s2a` 分别覆盖 89.97 和 14.31 微秒。

[独立实现](independent.py)直接微分有效体积模量，用 SciPy Radau 另解。将相对、绝对容差一并缩小 50 倍后，压力最大变化 6.42×10⁻⁹ mmHg。[参考计算](reference.csv)记录两次解的差。下表为 8192 步并启用起始细分时，各输出节点相对较严解的最大绝对差。累计输运取源、出口、压缩和壁四项中的最大值。

|组|输入|额外子步|表压 (mmHg)|直径 (µm)|累计输运 (mL)|
|---|---|---:|---:|---:|---:|
|block|flow|0|3.49×10⁻⁷|5.71×10⁻¹¹|1.17×10⁻¹⁰|
|block|modulated|0|2.29×10⁻⁷|5.05×10⁻¹¹|1.93×10⁻¹⁰|
|block|start|0|5.20×10⁻⁷|1.11×10⁻⁹|2.05×10⁻¹⁰|
|s2v|flow|6|1.27×10⁻⁷|1.69×10⁻⁵|1.02×10⁻⁷|
|s2v|modulated|7|7.69×10⁻⁸|1.55×10⁻⁵|1.81×10⁻⁷|
|s2v|start|0|2.09×10⁻⁸|2.11×10⁻⁹|1.29×10⁻¹¹|
|s2a|flow|9|1.37×10⁻⁸|2.56×10⁻⁵|2.59×10⁻⁷|
|s2a|modulated|9|9.42×10⁻⁹|2.29×10⁻⁵|4.55×10⁻⁷|
|s2a|start|0|2.23×10⁻⁹|5.08×10⁻¹⁰|5.23×10⁻¹²|

[全部 108 组比较](errors.csv)保留了原始均匀网格以及细分后六档步长的结果。均匀 `s2v flow` 的最大压力误差从 2048 步的 2.49×10⁻⁶ 升到 8192 步的 6.45×10⁻⁶ mmHg，峰值在第一个非零采样点。首步细分后两档分别为 2.03×10⁻⁶ 和 1.27×10⁻⁷ mmHg。全部网格的端口收支残差小于 4.5×10⁻¹¹ mL，端口累计流量与几何容积变化的最大差却达 0.01952 mL。误差为采样端点的比较，没有声称连续时间误差上界。

## 在通用网络中复核小扰动

固定偏压与壁系数，在平衡点线性化。取 $s=i\omega$。端口导纳、串联电阻和复压力振幅为

$$
Y=s\left(C_f+\frac{C_w}{1+\tau s}\right),\quad
R_w=\frac{\tau}{C_w},\quad \hat p=\frac{\hat q_s}{G+Y}.
$$

`cavity.linearize(8000., 1e-6).elements("port", "lag", "wall")` 生成两个被动节点和一条阻力支路。[完整例子](forward.cpp)额外连接恒压参考与出口电阻，在 `port` 上注入周期流量。`lag` 的压差是滤波后的扰动。两个参考容积按顺应性分摊，仅合计值有物理意义，不能把辅助节点当作第二个心腔。线性储量增量由两个节点共同承担，不能直接读作几何容积增量。

- [频域对照](frequency.csv)采用第四周期，独立求第一谐波，比较端口压、滤波压、总储量、壁支路流量和出口流量。以 $s=(1-e^{-i\omega h})/h$ 代入解析式做离散对照，90 个通道与网格组合中，逐点误差除以各自连续振幅后均小于 4.0×10⁻¹⁰。相对连续复振幅的误差包含相位偏差。0.5% 限值下，256 步为 0/15，512 步为 14/15，1024 步及更细均为 15/15。每周期 8192 步时最大值为 0.032%。此结论限于本组 1 Hz 和指定载荷。
- [非线性对照](small_signal.csv)按原、半、四分之一振幅做 54 次计算。以线性解振幅归一化，8192 步的 `block` 最大压力差依次为 0.733%、0.365%、0.182%，另两组分别从 0.337% 到 0.084% 及从 0.253% 到 0.063%。小扰动等效有明确的振幅限制。

## 重算

在项目根目录运行。C++17 的核心构建即可测试组件，普通构建另注册仅用 Python 标准库的存档检查。多配置生成器请改用实际的可执行文件目录。

```sh
P=validation/literature-refresh/rosalia2021
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target test_hydraulic eon-rosalia2021
ctest --test-dir build -R hydraulic --output-on-failure
build/eon-rosalia2021 s2v flow 8192 graded > build/ventricular_scale.csv
python3 -B "$P/audit_hydraulic.py" --exe build/eon-rosalia2021
python3 -B "$P/compare.py" --exe build/eon-rosalia2021 --out build/rosalia
```

最后一项使用 NumPy 和 SciPy，重算所有端点和六份 CSV。当前记录环境为 Python 3.12、NumPy 2.5.5、SciPy 1.18.1 和 macOS arm64。不同数学库可能影响末位和相近峰值的位置。日常回归在两种最细网格上对照[653 个独立采样点](samples.csv)，覆盖前四步、均匀采样及所有网格压力误差的峰值时刻。

[原文](https://doi.org/10.1002/adts.202000216)的完整闭环驱动、初值、连线文件和参考序列未全部取得。[作者说明](https://www.mathworks.com/matlabcentral/fileexchange/87342-cardiovascular-library-for-lumped-parameter-modeling)列出 Simscape Fluids 依赖。这里没有分发作者代码，也没有用后续研究结果填补基线。
