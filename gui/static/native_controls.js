// Optional controls use exactly the bounded native manifest schema.
export const controlBounds={
    abs_flow_tol_m3_s:[1e-16,1e-6,false],rel_flow_tol:[0,1e-2,false],
    max_iterations:[1,100,true],max_backtracks:[1,32,true],
    gmres_restart:[1,128,true],gmres_max_iterations:[1,2000,true],gmres_relative_tol:[1e-14,1e-2,false]
};
export function defaultCoupling(periodic=false){
    return {linear_solver:"dense",abs_flow_tol_m3_s:periodic?1e-13:1e-12,rel_flow_tol:periodic?1e-9:1e-8,
        max_iterations:24,max_backtracks:16,gmres_restart:30,gmres_max_iterations:300,gmres_relative_tol:1e-10};
}
export function validateCoupling(raw){
    if(!raw||typeof raw!=="object"||Array.isArray(raw))throw Error("无效耦合设置");
    for(const [k,v] of Object.entries(raw)){
        if(k==="linear_solver"){if(!["dense","sparse_gmres"].includes(v))throw Error("不支持的原生线性求解器");continue;}
        if(!Object.hasOwn(controlBounds,k))throw Error("未知耦合设置 "+k);
        const [lo,hi,integer]=controlBounds[k];
        if(typeof v!=="number"||!Number.isFinite(v)||v<lo||v>hi||(integer&&!Number.isInteger(v)))throw Error("无效耦合设置 "+k);
    }
    return {...raw};
}
export function diagnosticLines(d){
    if(!d)return ["当前原生运行器尚未返回扩展诊断。"];
    const f=x=>Number(x).toExponential(5);
    const lines=[(d.mode==="periodic"?"已提交心搏":"已完成时间窗口")+" "+d.current+"/"+d.total,
        "已接受宏步 "+d.accepted_steps+" · 拒绝尝试 "+d.rejected_steps,
        "已提交时刻 "+f(d.time_s)+" s"];
    if(d.mode==="transient")lines.push("最近接受宏步 "+f(d.last_dt_s)+" s · 累计接受态 1D 子步 "+d.native_1d_substeps,
        "最大 Newton 迭代 "+d.max_newton_iterations+" · 累计线性迭代 "+d.linear_iterations,
        "最近接受宏步最大接口体积残差 "+f(d.last_residual_m3)+" m³"+(d.worst_junction?" · "+d.worst_junction:""));
    else lines.push("周期模式仅报告已提交整拍，不报告未提交的子步。");
    return lines;
}
export function failureCandidates(topology,location,graph){
    if(!topology||!location)return {junction:null,nodes:[]};
    const matches=Number.isInteger(location.domain)&&Number.isInteger(location.port)?(topology.junctions??[]).filter(j=>j.ports.some(p=>p.model===location.domain&&p.port===location.port)):[];
    const junction=location.worst_residual_junction??(matches.length===1?matches[0].name:null);
    const domain=topology.domains?.[location.domain],labels=new Set();
    if(domain?.dimension==="0d")for(const m of domain.config.modules??[])labels.add(m.name);
    if(domain?.dimension==="storage")labels.add(domain.config.name);
    if(domain?.dimension==="1d")for(const v of domain.config.network??[])labels.add(v.label);
    const nodes=graph.nodes.filter(n=>labels.has(n.id)||n.type==="Network1D"&&n.params.config.network.some(v=>labels.has(n.id+"__"+v.label))).map(n=>n.id);
    return {junction,nodes};
}
