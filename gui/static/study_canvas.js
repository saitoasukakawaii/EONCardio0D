// Exact native study parameter identity and read-only canvas metric mapping.
import {collectParameters} from "./parameter_study.js";
import {physicalIdentity} from "./graph_history.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const name=p=>p.node+(p.vessel?"/"+p.vessel:"")+"."+p.key;
const positive=x=>typeof x==="number"&&Number.isFinite(x)&&x>0;
const clone=x=>JSON.parse(JSON.stringify(x));
export function reportParameters(graph,report){
    require(report?.schema===1&&["sensitivity","inverse","morris","sobol"].includes(report.mode)&&Array.isArray(report.parameters)&&report.parameters.length>=1&&report.parameters.length<=8,"无效原生研究参数报告");
    const available=new Map(collectParameters(graph).map(p=>[name(p),p])),seen=new Set();
    require(Array.isArray(report.initial_parameters)&&report.initial_parameters.length===report.parameters.length,"基线参数数量不一致");
    return report.parameters.map((p,i)=>{
        const id=name(p),base=available.get(id),initial=report.initial_parameters[i];
        require(base&&base.node===p.node&&base.vessel===p.vessel&&base.key===p.key&&!seen.has(id),"报告参数身份未知或重复");
        require(positive(initial)&&base.initial===initial&&positive(p.lower)&&positive(p.upper)&&p.lower<=initial&&initial<=p.upper&&p.lower<p.upper,"研究报告与当前原生基线不一致");
        seen.add(id);return {...base,id,lower:p.lower,upper:p.upper};
    });
}
export function studyCanvasRows(graph,report,metric="rms",channel=0){
    const params=reportParameters(graph,report);
    require(Number.isInteger(channel)&&channel>=0,"无效观测通道");
    let values,label;
    if(report.mode==="morris"||report.mode==="sobol"){
        require(Array.isArray(report.statistics)&&channel<report.statistics.length&&JSON.stringify(report.parameter_names)===JSON.stringify(params.map(p=>p.id)),"全局参数顺序不一致");
        const s=report.statistics[channel];
        if(report.mode==="morris"){values=s.mean_absolute;label="Morris μ*";}
        else{values=s.total;label="Sobol 总效应 ST";}
    }else if(metric==="change"){
        require(report.mode==="inverse"&&Array.isArray(report.final_parameters)&&report.final_parameters.length===params.length,"反演结果缺失");
        values=params.map((p,i)=>{const v=report.final_parameters[i];require(positive(v)&&v>=p.lower&&v<=p.upper,"反演值超出声明边界");return (v-p.initial)/p.initial*100;});
        label="反演变化 (%)";
    }else{
        require(Array.isArray(report.sensitivity_columns)&&report.sensitivity_columns.length===params.length,"局部敏感性列数不一致");
        const cols=new Map(report.sensitivity_columns.map(c=>[c.parameter,c]));
        require(cols.size===params.length&&params.every(p=>cols.has(p.id)),"局部敏感性参数身份不一致");
        values=params.map(p=>metric==="channel"?cols.get(p.id).channel_rms?.[channel]:cols.get(p.id).rms_normalized);
        label=metric==="channel"?"通道归一化 RMS":"归一化 RMS";
    }
    require(Array.isArray(values)&&values.length===params.length&&values.every(v=>v===null||typeof v==="number"&&Number.isFinite(v)),"研究指标缺失或非有限");
    const rows=params.map((p,i)=>({...p,value:values[i]}));
    // Color scale represents magnitude only. Keep signed Sobol and changes.
    let max=0;for(const r of rows)if(r.value!==null)max=Math.max(max,Math.abs(r.value));
    return {rows,label,max};
}
export function inversePreview(graph,report,candidate){
    require(report.mode==="inverse","仅反演报告可应用参数");
    const params=reportParameters(graph,report);
    require(Array.isArray(report.final_parameters)&&report.final_parameters.length===params.length,"反演参数数量不一致");
    const expected=clone(graph);
    const resolve=(g,p)=>{
        const n=g.nodes.find(n=>n.id===p.node);require(n,"模块不存在");
        if(p.vessel){const hits=n.params?.config?.network?.filter(v=>v.label===p.vessel)??[];require(hits.length===1,"血管身份不唯一");return hits[0];}
        return n.params;
    };
    const rows=params.map((p,i)=>{
        const final=report.final_parameters[i];require(positive(final)&&final>=p.lower&&final<=p.upper,"反演值超出声明边界");
        resolve(expected,p)[p.key]=final;
        return {...p,final,changed:final!==p.initial,relative_percent:(final-p.initial)/p.initial*100};
    });
    // Native result may have different canvas coordinates, but must be the
    // exact physical baseline with only the declared fit parameters changed.
    require(physicalIdentity(expected)===physicalIdentity(candidate),"反演候选包含未声明的物理修改或参数不匹配");
    return {rows,apply(ids){
        const selected=new Set(ids);require(selected.size>0&&[...selected].every(id=>rows.some(r=>r.id===id&&r.changed)),"请选择实际变化的反演参数");
        const next=clone(graph);
        for(const r of rows)if(selected.has(r.id))resolve(next,r)[r.key]=r.final;
        return next;
    }};
}
