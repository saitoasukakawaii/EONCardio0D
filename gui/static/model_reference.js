// Core constitutive terms, in the same notation as the editors. Optional terms
// and coupled mechanics are identified explicitly in the accompanying text.
const storage="dV/dt = Qin − Qout";
const continuity="∂A/∂t + ∂Q/∂x = 0";
const series="入口先储血，再通过下游支路。C 决定单位压差的储量变化，R 消耗能量，L 表示血流惯性。启用 K 时压降另加 K|Q|Q。";
// Frozen 1D dependency df4f7c76: Artery.cpp, include/Artery.h and include/VeinLaw.h.
const arteryLaw="P − Pext − Pd = β (√(A/A₀) − 1)";
const models={
    Pressure:["P(t) = P 或给定波形","指定节点压力，流量由相连支路决定。P 用 mmHg 表示。"],
    UniformVessel:["R ∝ r⁻⁴，L ∝ r⁻²，C ∝ r³","等半径管段，入口储血，出口为串联的阻力和惯性。采用抛物线速度分布与线性管壁近似。半径对应所填参考跨壁压。"],
    Junction:["ΣQin + Qsource = ΣQout","无储量的节点。正 Qsource 表示从外部注入。"],
    FlowSource:["Q = q(t)","理想流量源按给定波形在两端之间输送血液。流量与压差无关，正值从入口流向出口，负值反向。"],
    Stenosis:["ΔP = (R + R_series) Q + K |Q| Q + L dQ/dt","依据 Drost 与 Drost（2025）式 3，由几何与流体参数换算 R、K、L。反流时二次压降随流向变号，无狭窄时请单独建模。"],
    C:["P − Pext = (V − V0)/C","线性储血。Vinit 给定初始储量，V0 为零跨壁压容积。若启用 β > 0，弹性压改为 −ln(1 − β(V − V0)/C)/β。"],
    Chamber:["E(t) = Ep + Ea · a(t)","自由壁弹性压为 E(t)(V − V0)。Ep 是基础弹性，Ea 调节激活幅度，a(t) 由激活函数决定。外压、黏性及心腔耦合可改变实际压力。"],
    R:["ΔP = RQ + K|Q|Q","ΔP 为入口减出口压力。R 决定线性压降，未设二次损失时 K = 0。"],
    RL:["L dQ/dt = ΔP − RQ − K|Q|Q","L 限制流量变化率，Qinit 设置初值。没有二次损失时取 K = 0。"],
    RC:[storage+"，ΔP = RQout","入口储血、出口阻力的线性部分。启用 K 时另加二次压降。时间尺度 RC 随 R 或 C 增大而增加。"],
    RCL:[storage+"，ΔP = RQ + L dQ/dt",series],
    RLC:[storage+"，ΔP = RQ + L dQ/dt",series],
    RCR:["C dPc/dt = (Pin − Pc)/Rp − (Pc − Pout)/Rd","三元 Windkessel 的固定外压形式。Rp 为近端阻力，Pc 为储血腔压力，Rd 控制远端排流。"],
    Valve:["Q = max(ΔP, 0)/R","上式适用于 L = K = 0。启用惯性或二次损失时，开放支路满足 ΔP = RQ + K|Q|Q + L dQ/dt，流量受单向约束。"],
    Orifice:["Q = CQ √max(ΔP, 0)","单向孔口。CQ 控制给定正向压差对应的流量。"],
    Leaflet:["Q = CQ [(1−cos θ)/(1−cos θref)]² sgn(ΔP) √|ΔP|","θ 是动态开角。Kp 驱动开闭，Kf 阻尼，Kb、Kv 表示流动和涡流作用。参考角用于归一化，限位角约束运动。"],
    MynardValve:["A = Amin + ζ(Amax − Amin)","ζ 是开度。Kvo、Kvc 决定开闭速度，Amin 控制关闭后的残余面积。length 与 rho 参与流体惯性。"],
    MynardHeart:["Ppc = Kpc exp((V − Vpc0)/Phi)","心包压随总容积 V 指数变化。V 包含附加容积 Vextra。Kpc 定标，Phi 决定压力对容积的敏感性。"],
    Bed:["Q = ΔP max(Pin − Pext − Pzf, 0) / [R0 (Ptm0 − Pzf)]","微循环床。R0 是参考跨壁压 Ptm0 下的阻力。入口跨壁压降至 Pzf 时导通能力降为零。"],
    CoronaryLayer:["dVa/dt = Qin − Qm，dVv/dt = Qm − Qout","动静脉两室以参考跨壁压和参考容积为基准。独立心室驱动时，组织压等于相对深度乘室压，加上挤压系数乘时变弹性。"],
    Diaphragm:["m x″ + Kf x′ + Ke x = A(Pv − Pa) + Ksta Ea − Kstv Ev","房室间机械运动。质量 m、面积 A、阻尼 Kf、刚度 Ke 采用 SI 制，压差换算为 Pa。Ea、Ev 分别表示房、室弹性。"],
    Vessel1D:[continuity+"，"+arteryLaw,"等径动脉。A₀ = πR₀²，Q 为体积流量。弹性壁刚度 β = E h₀ / [(1 − ν²) R₀]，ν 为泊松比。Pd 是参考压力。"],
    TaperedVessel1D:[continuity+"，"+arteryLaw,"渐缩动脉。A₀(x) = πR(x)²，β 随局部参考半径变化。近端 Rp 和远端 Rd 按端口方向填写。"],
    Vein1D:[continuity+"，P − Pext = K (r¹⁰ − r^(−3/2))","静脉面积比 r = A/A₀。A₀ 是零跨壁压面积。K = E(h₀/R₀)³ / [12(1 − ν²)]，ν 为泊松比。Pinit 给出初始压力。"],
    Network1D:["ΣQin = ΣQout","封装树包含多段血管和连接。无储血分叉满足流量守恒。双击选择内部血管，参考方向由起止节点决定。"]
};
export const vesselHelp={L:"沿血管中心线的长度",M:"空间离散单元数，整数 2–4000",R0:"参考截面半径，直径的一半",Rp:"入口侧参考半径",Rd:"出口侧参考半径",E:"描述材料抗变形能力",h0:"参考状态下的管壁厚度",Pd:"动脉参考压力",Pinit:"静脉初始压力"};
export function modelReference(type,mixed=false){
    const [formula,description]=mixed&&type==="Junction"?
        ["ΣQin = ΣQout","无储血连接。P_pa 是以 Pa 表示的初始压力，端口流量按连接方向计入守恒。"]:
        models[type];
    const box=document.createElement("div"),eq=document.createElement("div"),desc=document.createElement("div");
    box.className="model-reference";eq.className="model-equation";
    eq.textContent=formula;desc.textContent=description;
    box.append(eq,desc);
    if(mixed&&!type.endsWith("1D")&&type!=="Junction"){
        const units=document.createElement("div");
        units.textContent="0D · 压力 mmHg，容积 mL，时间 s";
        box.append(units);
    }
    return box;
}
