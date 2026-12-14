// A bounded explicit sweep; each candidate is rebuilt from the same
// unmodified physical workspace. No solver call, Cartesian explosion, or
// implicit unit conversion.
import {batchFields,batchTargets,prepareParameterChanges} from "./batch_editor.js";
import {parameterBaseline} from "./parameter_plan.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const clone=x=>JSON.parse(JSON.stringify(x));
export const MAX_SWEEP_VALUES=4;
export function parseSweepValues(text){
    require(typeof text==="string"&&text.length<=256,"扫描值文本超限");
    const parts=text.split(",").map(s=>s.trim());
    require(parts.length>=2&&parts.length<=MAX_SWEEP_VALUES&&parts.every(s=>/^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/.test(s)),"请输入 2–4 个逗号分隔的正十进制值，不支持公式");
    const values=parts.map(Number);
    require(values.every(v=>Number.isFinite(v)&&v>0)&&new Set(values).size===values.length,"扫描值必须有限、为正且互不重复");
    return values;
}
export function buildParameterSweep(workspace,catalog,{prefix,kind,key,targetId,values}){
    require(workspace?.format==="eon-multiscale-workspace"&&workspace.schema_version===1&&workspace.graph?.version===2,"缺少原始工作台");
    require(typeof prefix==="string"&&prefix===prefix.trim()&&prefix.length>=1&&prefix.length<=48&&!/[\u0000-\u001f\u007f]/.test(prefix),"扫描名称前缀须为 1–48 字符");
    require(Array.isArray(values)&&values.length>=2&&values.length<=MAX_SWEEP_VALUES&&values.every(v=>Number.isFinite(v)&&v>0)&&new Set(values).size===values.length,"无效扫描值");
    const field=batchFields(kind,catalog).find(f=>f.key===key);
    require(field,"无效扫描参数或单位");
    const t=batchTargets(workspace.graph,catalog,kind,key).find(t=>t.id===targetId);
    require(t,"扫描参数目标不存在或身份不匹配");
    const base=parameterBaseline(workspace.graph),identities=new Set(),cases=[],rows=[];
    for(const [i,value] of values.entries()){
        const edit={kind,key,node:t.node,vessel:t.vessel,unit:field.unit,expected:t.value,value};
        const p=prepareParameterChanges(workspace.graph,catalog,[edit]),identity=parameterBaseline(p.candidate);
        require(!identities.has(identity),"扫描产生相同物理工况");identities.add(identity);
        const name=prefix+"-"+String(i+1).padStart(2,"0");
        cases.push({name,workspace:{...clone(workspace),graph:p.candidate}});
        rows.push({name,target:t.label,kind,key,unit:field.unit,baseline:t.value,value,changed:p.changed>0,total_cells:p.total_cells});
    }
    require(parameterBaseline(workspace.graph)===base,"扫描过程中物理基线发生变化");
    return {cases,rows};
}
// The queue never retries a receipt, never auto-resumes after a reload, and
// never launches the next case while an earlier result is ambiguous.
export function pendingCampaignQueue(entries,receiptFor){
    require(Array.isArray(entries)&&entries.length<=4&&new Set(entries.map(c=>c.name)).size===entries.length,"无效工况队列");
    const ready=[],reused=[];
    for(const c of entries){
        const r=receiptFor(c.name),e=c.execution;
        if(e?.state==="ready"&&!r){ready.push(c.name);continue;}
        if(e?.state==="completed"&&r&&e.job_id===r.job_id&&(c.mode!=="periodic"||e.converged===true)){reused.push(c.name);continue;}
        throw Error("工况 "+c.name+" 尚未确认完成/收敛或已有未解决提交；请先核实，不自动重跑");
    }
    return {ready,reused};
}
export async function executeSequentialQueue({names,runOne,shouldStop=()=>false}){
    require(Array.isArray(names)&&names.length>=1&&names.length<=4&&new Set(names).size===names.length&&names.every(n=>typeof n==="string"&&n.length>0),"无效待运行工况列表");
    const completed=[];
    for(const name of names){
        if(shouldStop())return {state:"stopped",completed,remaining:names.slice(completed.length)};
        const out=await runOne(name);
        // Native completion and, where relevant, periodic convergence
        // are required before progressing. Never submit on failure/unknown.
        if(out?.state!=="completed"||out.converged===false)return {state:"blocked",blocked_case:name,native_state:out?.state??"unknown",completed,remaining:names.slice(completed.length+1)};
        completed.push(name);
    }
    return {state:"completed",completed,remaining:[]};
}
