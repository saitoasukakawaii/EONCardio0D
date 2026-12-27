# Rosalia 2021 组件复核方案

本页记录在数值计算前已读取的来源、范围和判据。只核查纯 0D 方程。不复用作者源文件或运行第三方模型。

1. [Rosalia 等的论文](https://doi.org/10.1002/adts.202000216)和[补充材料](https://advanced.onlinelibrary.wiley.com/action/downloadSupplement?doi=10.1002/adts.202000216&file=adts202000216-sup-0001-SuppMat.pdf)描述以可变壁顺应性为输入的腔室。补充表 S1 给出相对含气量 0.005、比热比 1.4 和黏弹性时间常数 0.01 s。表 S2 的另一种拓扑给出心室直径 4.4 cm、长度 7 cm、壁系数 `10⁻⁶ m/Pa`，心房直径 9.2 cm、长度 6 cm、壁系数 `1.4×10⁻⁵ m/Pa`。这里仅将其用作几何与系数量级检验，不能与论文基线混用。
2. [作者库 v1.0.0](https://www.mathworks.com/matlabcentral/fileexchange/87342-cardiovascular-library-for-lumped-parameter-modeling)列明 Simscape Fluids 依赖。[公开目录](https://viewer.mathworks.com/addons/87342/latest/files/Library/%2BCardiovascular)包含组件源码及图标。[可变顺应性组件](https://viewer.mathworks.com/addons/87342/latest/files/Library/%2BCardiovascular/variable_c_chamber.ssc)公开了状态、初值、物性和端口方程。块默认几何为直径 0.01 m、长 1 m，默认壁系数为 `1.2×10⁻¹² m/Pa`，大气压力 101325 Pa，初始表压和直径增量为 0。液体体积模量由外部域决定，本研究明确使用独立测试值 2.2 GPa。组件内部变量的初始猜测不能替代液体物性。
3. 用独立的 C++17 实现检查给定压力与给定流量两种求值方向。压力阶跃后的恒压解须同时满足解析直径变化和端口净输入。含气量为零时相对参考压力的流体储量可以直接求导。含气量非零时检查完整端口表达式与几何体积差的区别。不能将图中压容环的横轴自动视作积分器的端口流量积分。
4. 做流量驱动和外接阻力的动态算例，分别使用作者块默认值和表 S2 的两组量级，包含固定及周期性变化的壁系数。参考解用独立的 SI 方程和 SciPy Radau。检查步长减半、初态、全程最大差、内外流量账和非物理输入的拒绝。最细网格的压力、直径和累计输运误差限分别为 0.01 mmHg、1 µm 和 0.001 mL。若采用瞬间阶跃，单列起始层，不能删除超限点。
5. 在固定偏压、固定壁系数下，将小扰动等效为流体顺应性并联一条阻容串联支路。把等效网络放入项目原有求解器，以谐波解析解和扰动振幅减半检查独立性。周期输入的离散传递误差限 0.5%，另查几何、量纲与库存。等效网络只描述小扰动。

上述项目是组件和解析极限验证。作者库的公开目录没有显示完整基线的连接文件、全部驱动和输出序列。MIT 仓储可读到[稿件元数据](https://dspace.mit.edu/entities/publication/edd86eff-cf81-4f96-93eb-0aeccf3a7cd1)，本次直接获取正文文件时返回 405。后续论文的参数、目标和模型结果分别建立来源记录，不用于补填 2021 年基线。
