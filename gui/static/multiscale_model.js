import {validateCoupling} from "./native_controls.js";
export const defaultSettings={hr:75,duration_s:.02,macro_dt_s:.0004,max_0d_dt_s:.0002,rho:1060,mu:.004,cfl:.5,initial_pressure_pa:10000,integrator:"backward_euler",field_stride:10};
export const defaultPeriodic={phases:40,max_cycles:60,consecutive:2,relative:1e-3,pressure_abs_pa:1,flow_abs_m3_s:1e-9,volume_abs_m3:5e-9,area_abs_m2:1e-9};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const validId=x=>typeof x==="string"&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(x)&&!x.startsWith("EON_");
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
export function requireConservativeJunctions(config){
    const solver=config?.solver;
    require(object(solver)&&Object.hasOwn(solver,"couplingConservativeJunctions")&&solver.couplingConservativeJunctions===true,
        "原生血管树必须显式设置 solver.couplingConservativeJunctions=true；请先审查旧分叉求解设置并迁移，程序不会自动改写。");
}
// Only the verified historical-evidence path may use this policy. Preserve the
// absence/false state exactly; malformed legacy flags remain invalid.
export function historicalJunctionsReadOnly(config){
    require(object(config)&&(!Object.hasOwn(config,"solver")||object(config.solver)),"无效历史血管树求解设置");
    if(!Object.hasOwn(config,"solver")||!Object.hasOwn(config.solver,"couplingConservativeJunctions"))return true;
    require(typeof config.solver.couplingConservativeJunctions==="boolean","历史 couplingConservativeJunctions 必须为布尔值或未设置");
    return config.solver.couplingConservativeJunctions===false;
}
export function portsFor(n,catalog){
    if(n.type!=="Network1D")return catalog[n.type].ports;
    const c=n.params?.config;
    require(object(c)&&Array.isArray(c.network)&&c.network.length>0&&c.network.length<=256,"无效原生血管树");
    const degree=new Map();
    for(const v of c.network){
        require(object(v)&&Number.isInteger(v.sn)&&Number.isInteger(v.tn)&&v.sn>=1&&v.tn>=1&&v.sn!==v.tn,"无效原生节点编号");
        for(const j of [v.sn,v.tn])degree.set(j,(degree.get(j)||0)+1);
    }
    const ports=[...degree].filter(([,n])=>n===1).map(([j])=>j).sort((a,b)=>a-b);
    require(ports.length>0&&ports.length<=64,"原生网络需有 1–64 个外部端口");
    return ports.map(j=>"n"+j);
}
// A legacy RC/RCL/RLC consists of an inlet storage plus an outlet R/RL.
// Preserve native default values and reject unrepresented nonzero physics.
function v1(doc,catalog){
    const g=doc.graph;require(object(g)&&Array.isArray(g.nodes)&&Array.isArray(g.edges),"无效 v1 工程");
    require(g.settings?.rk4_substeps===undefined || (g.settings.rk4_substeps===1 && g.settings.integrator==="rk4"),
        "混合工作台不支持指定 RK4 子步数，请在 0D 画布运行");
    require(g.nodes.length<=256&&g.edges.length<=1024,"工程过大");
    require(g.feedback===undefined||(Array.isArray(g.feedback)&&g.feedback.length===0),"旧模型含生理反馈，不能静默删除");
    require(Object.keys(g).every(k=>["nodes","edges","settings","feedback"].includes(k)),"未知旧工程字段");
    const combined=new Set(["RC","RCL","RLC"]), reserved=new Set(),map=new Map(),nodes=[],edges=[];
    const checkName=x=>require(validId(x),"旧模块名或压力节点名不兼容："+x);
    for(const n of g.nodes){
        const d=n?.data;
        require(object(d)&&typeof d.type==="string"&&Number.isInteger(n.id)&&n.id>0&&Number.isFinite(n.x)&&Number.isFinite(n.y),"无效旧模块");
        checkName(d.name);
        require(combined.has(d.type)||(Object.hasOwn(catalog,d.type)&&catalog[d.type].dimension!=="1d"),"旧模型含尚不支持的类型："+d.type);
        const name=combined.has(d.type)?d.from:d.name;checkName(name);
        require(!reserved.has(name),"重复旧模块或压力节点名称："+name);reserved.add(name);
    }
    const unique=name=>{
        if(!reserved.has(name)){reserved.add(name);return name;}
        for(let i=1;i<1000;i++){const suffix="_branch"+i,k=name.slice(0,64-suffix.length)+suffix;if(!reserved.has(k)){reserved.add(k);return k;}}
        throw Error("无法分配唯一支路名称");
    };
    function checkFields(d,allowed,zero=[]){
        for(const [k,v] of Object.entries(d)){
            if(["type","name",...allowed].includes(k))continue;
            if(zero.includes(k)&&v===0)continue;
            throw Error("旧模块含未支持参数："+d.name+"."+k);
        }
    }
    function add(id,type,params,x,y){nodes.push({id,type,params,x,y});return {node:id,port:"p"};}
    const link=(a,b)=>edges.push({a:{...a},b:{...b}});
    for(const n of g.nodes){
        const d=n.data;
        require(!map.has(n.id),"重复旧模块 ID");
        if(combined.has(d.type)){
            const inertia=d.type!=="RC";
            checkFields(d,["from","C","Vinit","V0","R",...(inertia?["L"]:[])],["Pext","K",...(inertia?["Qinit"]:[])]);
            require(["C","Vinit","R",...(inertia?["L"]:[])].every(k=>Number.isFinite(d[k])),"组合血管缺少原生参数："+d.name);
            const p=add(d.from,"C",{C:d.C,Vinit:d.Vinit,V0:d.V0??0},n.x,n.y);
            const id=unique(d.name),type=inertia?"RL":"R",params={R:d.R};
            if(inertia)params.L=d.L;
            add(id,type,params,n.x+205,n.y+85);
            link(p,{node:id,port:"in"});
            map.set(n.id,{input:p,output:{node:id,port:"out"}});
        }else{
            const defaults=catalog[d.type].defaults,ports=catalog[d.type].ports;
            const zero={Chamber:["Pext","S","Slope"],C:["Pext","beta"],R:["K"],RL:["K","Qinit"],Valve:["L","K","Qinit"],RCR:["Pext","V0"],Junction:["Qsource"]}[d.type]??[];
            checkFields(d,Object.keys(defaults),zero);
            const required={Chamber:["Ep","Ea","Vinit","activation"],C:["C","Vinit"],Pressure:["P"],R:["R"],RL:["R","L"],Valve:["R"],RCR:["Rp","Rd","C","Vinit"],Junction:[]}[d.type];
            require(required.every(k=>Object.hasOwn(d,k)),"旧模块缺少原生参数："+d.name);
            const p={};for(const k of Object.keys(defaults))if(Object.hasOwn(d,k))p[k]=d[k];
            // In the upstream parser, absent V0 is zero even for Chamber.
            if(d.type==="C"||d.type==="Chamber")p.V0=d.V0??0;
            add(d.name,d.type,p,n.x,n.y);
            map.set(n.id,{input:{node:d.name,port:ports.length===1?"p":"in"},output:{node:d.name,port:ports.length===1?"p":"out"}});
        }
    }
    for(const e of g.edges){
        const a=map.get(e.from),b=map.get(e.to);require(a&&b&&e.port===1,"旧连线不兼容");
        link(a.output,b.input);
    }
    // Legacy canvas panning may leave negative coordinates. Translate layout
    // only; never change equations or introduce a hidden physical element.
    const dx=Math.max(0,20-Math.min(20,...nodes.map(n=>n.x))),dy=Math.max(0,20-Math.min(20,...nodes.map(n=>n.y)));
    for(const n of nodes){n.x+=dx;n.y+=dy;}
    const settings={...defaultSettings};
    for(const k of ["hr","integrator"])if(g.settings&&Object.hasOwn(g.settings,k))settings[k]=g.settings[k];
    return {version:2,nodes,edges,settings};
}
function restoreGraphWithJunctionPolicy(doc,catalog,junctionPolicy){
    require(object(doc),"无效工程");
    if(doc.version===1)doc=v1(doc,catalog);
    require(doc.version===2&&Array.isArray(doc.nodes)&&Array.isArray(doc.edges)&&doc.nodes.length<=256&&doc.edges.length<=1024,"无效 v2 工程");
    require(Object.keys(doc).every(k=>["version","nodes","edges","settings"].includes(k)),"未知工程字段");
    const ids=new Set(),nodes=doc.nodes.map((n,i)=>{
        require(object(n)&&Object.keys(n).every(k=>["id","type","params","x","y"].includes(k))&&Object.hasOwn(catalog,n.type)&&validId(n.id)&&!ids.has(n.id),"无效模块");
        ids.add(n.id);const params=n.type==="Network1D"?structuredClone(n.params):{...catalog[n.type].defaults,...n.params};
        require(n.params===undefined||object(n.params),"无效参数");
        if(n.type==="Network1D"){
            require(object(params)&&Object.keys(params).length===1&&object(params.config),"无效血管树参数");
            junctionPolicy(params.config);portsFor({type:n.type,params},catalog);
        }else{
            require(Object.keys(params).every(k=>Object.hasOwn(catalog[n.type].defaults,k)),"未知参数");
            require(Object.entries(params).every(([k,v])=>k==="activation"?["liang_ventricle","liang_atrium"].includes(v):Number.isFinite(v)),"无效参数值");
        }
        const x=n.x??(30+i%5*170),y=n.y??(40+Math.floor(i/5)*100);
        require([x,y].every(v=>Number.isFinite(v)&&v>=0&&v<=10000),"无效坐标");
        return {id:n.id,type:n.type,params,x,y};
    });
    const by=new Map(nodes.map(n=>[n.id,n])),seen=new Set();
    const edges=doc.edges.map(e=>{
        require(object(e)&&Object.keys(e).length===2&&object(e.a)&&object(e.b)&&e.a.node!==e.b.node&&[e.a,e.b].every(p=>Object.keys(p).length===2&&by.has(p.node)&&portsFor(by.get(p.node),catalog).includes(p.port)),"无效连线");
        const key=[e.a.node+":"+e.a.port,e.b.node+":"+e.b.port].sort().join("|");require(!seen.has(key),"重复连线");seen.add(key);
        return {a:{node:e.a.node,port:e.a.port},b:{node:e.b.node,port:e.b.port}};
    });
    require(doc.settings===undefined||object(doc.settings),"无效设置");
    require(Object.keys(doc.settings||{}).every(k=>k==="periodic"||k==="coupling"||Object.hasOwn(defaultSettings,k)),"未知设置");
    const settings={...defaultSettings,...doc.settings};
    require(Object.entries(settings).every(([k,v])=>k==="periodic"||k==="coupling"|| (k==="integrator"?["backward_euler","rk4"].includes(v):Number.isFinite(v))),"无效设置");
    if(Object.hasOwn(settings,"periodic")){
        const raw=settings.periodic;
        require(object(raw)&&Object.keys(raw).every(k=>Object.hasOwn(defaultPeriodic,k)),"无效周期设置");
        const p={...defaultPeriodic,...raw};
        require(Object.values(p).every(Number.isFinite),"周期设置须为有限数值");
        require(Number.isInteger(p.phases)&&p.phases>=2&&p.phases<=512&&Number.isInteger(p.max_cycles)&&p.max_cycles>=1&&p.max_cycles<=200&&Number.isInteger(p.consecutive)&&p.consecutive>=1&&p.consecutive<=20,"无效周期拍数/相位数");
        require(p.relative>=0&&p.relative<=.1&&["pressure_abs_pa","flow_abs_m3_s","volume_abs_m3","area_abs_m2"].every(k=>p[k]>0),"无效周期误差容差");
        settings.periodic=p;
    }
    if(Object.hasOwn(settings,"coupling"))settings.coupling=validateCoupling(settings.coupling);
    return {version:2,nodes,edges,settings};
}
export function restoreGraph(doc,catalog){
    return restoreGraphWithJunctionPolicy(doc,catalog,requireConservativeJunctions);
}
export function restoreHistoricalGraph(doc,catalog){
    return restoreGraphWithJunctionPolicy(doc,catalog,historicalJunctionsReadOnly);
}
