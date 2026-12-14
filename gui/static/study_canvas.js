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
    const canonical=g=>JSON.stringify(JSON.parse(physicalIdentity(g)),(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
    require(canonical(expected)===canonical(candidate),"反演候选包含未声明的物理修改或参数不匹配");
    return {rows,apply(ids){
        const selected=new Set(ids);require(selected.size>0&&[...selected].every(id=>rows.some(r=>r.id===id&&r.changed)),"请选择实际变化的反演参数");
        const next=clone(graph);
        for(const r of rows)if(selected.has(r.id))resolve(next,r)[r.key]=r.final;
        return next;
    }};
}

export function createStudyCanvas({getGraph,redraw,locate,normalizeGraph}){
    const $=id=>document.getElementById(id),el=(tag,s)=>{const n=document.createElement(tag);if(s!==undefined)n.textContent=s;return n;};
    let report=null,identity=null,metrics=null,busy=false,changed=[];
    const panel=$("study-canvas"),metric=$("study-canvas-metric"),channel=$("study-canvas-channel"),enabled=$("study-canvas-enable");
    const message=s=>{$("study-canvas-status").textContent=s;};
    function clear(){report=null;identity=null;metrics=null;changed=[];enabled.checked=false;panel.hidden=true;$("study-canvas-rows").replaceChildren();$("study-change-rows").replaceChildren();$("study-change-panel").hidden=true;message("");redraw();}
    function valid(){return report&&physicalIdentity(getGraph())===identity;}
    function draw(){
        metrics=null;$("study-canvas-rows").replaceChildren();
        try{
            if(!valid())throw Error("研究基线已失效");
            metrics=studyCanvasRows(getGraph(),report,metric.value,Number(channel.value||0));
            for(const r of metrics.rows){
                const tr=el("tr"),cell=el("td"),b=el("button","定位");
                b.type="button";b.dataset.studyParameter=r.id;b.disabled=busy;b.onclick=()=>{if(!busy&&valid())locate(r);};cell.append(b);
                tr.append(el("td",r.id),el("td",r.value===null?"未定义":r.value.toPrecision(6)),cell);$("study-canvas-rows").append(tr);
            }
            channel.disabled=busy||!(metric.value==="channel"||report.mode==="morris"||report.mode==="sobol");
            message(metrics.label+" · 模块或折叠组显示其参数最大绝对值；保留原符号，不跨通道求和。"+(report.mode==="inverse"?" 局部敏感性在反演终值处计算。":""));
        }catch(e){message(e.message);}
        redraw();
    }
    function configure(d,source){
        clear();panel.hidden=false;
        try{
            require(d.source_job===source,"研究报告不属于当前原生基线作业");
            const params=reportParameters(getGraph(),d);
            report=d;identity=physicalIdentity(getGraph());
            metric.replaceChildren();channel.replaceChildren();
            if(d.mode==="morris"||d.mode==="sobol")metric.append(new Option(d.mode==="morris"?"Morris μ*":"Sobol ST","global"));
            else{
                metric.append(new Option("全部观测 RMS","rms"),new Option("单通道 RMS","channel"));
                if(d.mode==="inverse")metric.append(new Option("反演相对变化 (%)","change"));
            }
            const series=d.mode==="morris"||d.mode==="sobol"?d.statistics:d.series;
            for(const [i,s] of (series??[]).entries()){
                const q=s.channel;channel.append(new Option((i+1)+" · "+q.object+" / "+q.quantity+(q.cell!==""?" / cell "+q.cell:""),String(i)));
            }
            if(d.mode==="inverse"){
                require(Array.isArray(d.final_parameters)&&d.final_parameters.length===params.length,"无效反演终值");
                changed=params.map((p,i)=>{const final=d.final_parameters[i];require(positive(final)&&final>=p.lower&&final<=p.upper,"反演值超出声明边界");return {...p,final,changed:final!==p.initial};});
                $("study-change-panel").hidden=false;
                for(const r of changed){
                    const tr=el("tr"),td=el("td"),ck=el("input");
                    ck.type="checkbox";ck.dataset.changeId=r.id;ck.setAttribute("aria-label","应用 "+r.id);ck.checked=r.changed;ck.disabled=busy||!r.changed;td.append(ck);
                    tr.append(td,el("td",r.id),el("td",String(r.initial)),el("td",String(r.final)),el("td",((r.final-r.initial)/r.initial*100).toPrecision(5)));
                    $("study-change-rows").append(tr);
                }
                $("study-change-note").textContent="可选部分参数；部分应用是新模型，不等于已优化候选，必须重新原生计算。"+(d.calibration?.reason!=="converged"?" 本次反演未报告收敛。":"");
            }
            enabled.checked=true;draw();
        }catch(e){report=null;identity=null;metrics=null;changed=[];enabled.checked=false;message("画布研究映射不可用："+e.message);redraw();}
    }
    const selection=()=>[...$("study-change-rows").querySelectorAll("input:checked")].map(n=>n.dataset.changeId);
    function applyCandidate(candidate,d,ids){
        require(valid()&&report===d&&d.mode==="inverse"&&!busy,"反演基线或研究状态已变化");
        return inversePreview(getGraph(),d,normalizeGraph(candidate)).apply(ids);
    }
    function marking(){
        if(!valid()||!enabled.checked||!metrics)return ()=>null;
        return ids=>{
        const candidates=metrics.rows.filter(r=>ids.includes(r.node)&&r.value!==null);
        if(!candidates.length)return null;
        const row=candidates.reduce((a,b)=>Math.abs(a.value)>=Math.abs(b.value)?a:b);
        return {value:row.value,ratio:metrics.max?Math.abs(row.value)/metrics.max:0,count:candidates.length,label:metrics.label,parameter:row.id};
        };
    }
    metric.onchange=draw;channel.onchange=draw;enabled.onchange=redraw;
    function setBusy(v){
        busy=v;enabled.disabled=v;metric.disabled=v;channel.disabled=v||!(metric.value==="channel"||report?.mode==="morris"||report?.mode==="sobol");
        for(const b of $("study-canvas-rows").querySelectorAll("button"))b.disabled=v;
        for(const ck of $("study-change-rows").querySelectorAll("input"))ck.disabled=v||!changed.some(r=>r.id===ck.dataset.changeId&&r.changed);
    }
    return {configure,clear,selection,applyCandidate,marking,setBusy};
}
