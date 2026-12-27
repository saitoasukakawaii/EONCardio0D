import {classifySuiteDocument} from "./suite_handoff.js";
// Fixed destinations for the local EON application. File shape is routing,
// not native validation; each editor must still validate the entire project.
export const routes=Object.freeze({home:"/home.html",zero:"/",mixed:"/multiscale.html",transient:"/transient.html",inverse:"/inverse-report.html",phaseInverse:"/phase-inverse-job.html",evidence:"/evidence.html",suite:"/suite.html"});
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const bytes=x=>new TextEncoder().encode(JSON.stringify(x)).byteLength;
const projectLimit=2*1024*1024,mixedLimit=1024*1024;
export function classifyDocument(d){
    require(object(d),"不支持的文件结构");
    const suite=classifySuiteDocument(d);
    if(suite)return {...suite,target:"suite",direct:false};
    if(d.format==="eon-multiscale-workspace"&&d.schema_version===1&&d.graph?.version===2)
        return {kind:"mixed-workspace",target:"mixed",label:"0D–1D 含布局工作台",direct:true};
    if(["eon-native-case-campaign","eon-native-case-recovery"].includes(d.format)&&d.schema_version===1)
        return {kind:d.format,target:"mixed",label:d.format==="eon-native-case-recovery"?"原生工况恢复记录":"多工况定义",direct:false,guide:"进入 0D–1D 工作台的工况库，使用对应导入入口；不自动提交。"};
    if(d.format==="eon-native-result-archive"&&[1,2].includes(d.schema_version))
        return {kind:"result-archive",target:"mixed",label:"历史计算结果档案",direct:false,guide:"打开混合工作台后，点击顶部“结果档案”，再选择此文件。"};
    if(d.format==="eon-multiscale-revisions"&&d.schema_version===1)
        return {kind:"revision-archive",target:"mixed",label:"工程版本归档",direct:false,guide:"打开混合工作台后，在“工程版本”中导入此归档。"};
    if(d.format==="eon-native-computation-report"&&d.schema_version===1)
        return {kind:"computation-report",target:"evidence",label:"原生计算报告",direct:false,guide:"在证据复核页选择报告及对应全部原始文件。"};
    if(d.version===2&&Array.isArray(d.nodes)&&Array.isArray(d.edges))
        return {kind:"mixed-graph",target:"mixed",label:"0D–1D 原生 v2 工程",direct:true};
    if((d.version===1 || (d.version===2 && Array.isArray(d.graph?.boundaries) && d.graph.boundaries.length)) &&
        object(d.graph)&&Array.isArray(d.graph.nodes)&&Array.isArray(d.graph.edges))
        return {kind:"zero-project",target:"zero",label:d.version===2?"0D 周期边界 v2 工程":"0D 模块化 v1 工程",direct:true};
    if(Array.isArray(d.modules)&&d.modules.every(object))
        return {kind:"zero-config",target:"zero",label:"0D 原生模块配置",direct:false,guide:"在 0D 工作台点击“打开”，选择原始 JSON 或 YAML，由求解器配置解析器校验。"};
    if(d.schema_version===1&&typeof d.inventory_ml==="number"&&
       ["nodes","branches","phases","variables","observations"].every(k=>Array.isArray(d[k])))
        return {kind:"phase-inverse-job",target:"phaseInverse",label:"0D 周期反演任务",direct:false,guide:"打开反演任务编辑器，再显式导入此 JSON；不自动运行或转换模型。"};
    if(d.schema_version===1&&typeof d.backend==="string"&&object(d.model)&&object(d.controls))
        return {kind:"transient-config",target:"transient",label:"瞬态求解配置",direct:false,guide:"打开瞬态工作台查看对应后端；当前不自动迁移完整瞬态配置。"};
    throw Error("无法识别文件类型。请选择对应工作台的原始导入入口；不自动猜测报告或血管网络格式。");
}
const handoffKey=target=>"eon-home-project-v1-"+target;
export function queueProject(storage,document,now=Date.now()){
    const route=classifyDocument(document);
    require(route.direct,"此文件须在对应工作台显式导入");
    const limit=route.target==="mixed"?mixedLimit:projectLimit;
    require(bytes(document)<=limit,"工程超过目标工作台文件大小限制");
    require(Number.isFinite(now),"无效交接时间");
    const payload={schema_version:1,target:route.target,created_ms:now,document};
    storage.setItem(handoffKey(route.target),JSON.stringify(payload));
    return routes[route.target];
}
export function takeProject(storage,target,now=Date.now()){
    require(["zero","mixed"].includes(target),"无效工作台目标");
    const key=handoffKey(target),raw=storage.getItem(key);
    if(raw===null)return null;
    storage.removeItem(key);
    require(new TextEncoder().encode(raw).byteLength<=projectLimit+4096,"工程交接超过大小限制");
    const p=JSON.parse(raw);
    require(object(p)&&p.schema_version===1&&p.target===target&&Number.isFinite(p.created_ms)&&p.created_ms<=now&&now-p.created_ms<=5*60*1000,"工程交接无效或已过期");
    const route=classifyDocument(p.document);
    require(route.direct&&route.target===target&&bytes(p.document)<=(target==="mixed"?mixedLimit:projectLimit),"交接文件与工作台不匹配");
    return p.document;
}
export function capabilityRows({zero,transient,mixed}){
    const flag=(data,key)=>typeof data?.[key]==="boolean"?data[key]:null;
    const rows=[
        {id:"zero",label:"0D 周期求解器",state:flag(zero,"solver")},
        {id:"transient",label:"0D 瞬态求解器",state:flag(transient,"available")},
        {id:"compiler",label:"0D–1D 原生图编译器",state:flag(mixed,"compiler_available")},
        {id:"mixed",label:"0D–1D 联合求解器",state:flag(mixed,"available")},
        {id:"inverse",label:"混合参数反演",state:flag(mixed,"inverse_available")},
        {id:"global",label:"混合全局敏感性",state:flag(mixed,"global_available")}
    ];
    // An inconsistent endpoint must not advertise a dependent feature as ready.
    const get=id=>rows.find(r=>r.id===id);
    for(const [id,parent] of [["mixed","compiler"],["inverse","mixed"],["global","mixed"]])
        if(get(id).state===true&&get(parent).state!==true)get(id).state=null;
    return rows;
}
