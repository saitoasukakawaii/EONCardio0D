import {logEvent} from "./run_logs.js";
import {openFigure} from "./research_plot.js";
// Real native model study, no browser-side physics or optimizer.
const PARAMETERS={R:["R"],RL:["R","L"],Valve:["R"],C:["C"],Chamber:["Ep","Ea"],
    RCR:["Rp","Rd","C"],Vessel1D:["E","R0","h0"],TaperedVessel1D:["E","Rp","Rd","h0"],Vein1D:["E","R0","h0"]};
const MAX_PARAMETERS=8,MAX_CHANNELS=8;
const GLOBAL=new Set(["morris","sobol"]);
const parameterName=p=>p.node+(p.vessel?"/"+p.vessel:"")+"."+p.key;
export function collectParameters(graph){
    const result=[];
    for(const n of graph.nodes){
        const add=(params,kind,vessel)=>{
            for(const key of PARAMETERS[kind]||[]){
                const x=params?.[key];if(!Number.isFinite(x)||x<=0)continue;
                result.push({node:n.id,key,initial:x,...(vessel?{vessel}:{})});
            }
        };
        if(n.type==="Network1D"){
            const vessels=n.params?.config?.network;
            if(!Array.isArray(vessels))continue;
            const counts=new Map();
            for(const v of vessels)counts.set(v?.label,(counts.get(v?.label)||0)+1);
            for(const v of vessels){
                if(typeof v?.label!=="string"||!v.label||counts.get(v.label)!==1)continue;
                const kind=v.vesselType==="vein"?"Vein1D":("Rp" in v||"Rd" in v)?"TaperedVessel1D":"Vessel1D";
                add(v,kind,v.label);
            }
        }else add(n.params,n.type);
    }
    return result;
}
export function designRows(mode,parameters,samples){
    if(!GLOBAL.has(mode)||!Number.isInteger(parameters)||parameters<1||parameters>MAX_PARAMETERS||!Number.isInteger(samples)||samples<(mode==="morris"?2:4)||samples>64)throw Error("无效全局采样配置");
    return samples*(parameters+(mode==="morris"?1:2));
}
const KINDS=new Set(["pressure_pa","flow_m3_s","volume_m3","area_m2","interface_pressure_pa","interface_inward_flow_m3_s"]);
const num=s=>{if(typeof s==="string"&&!/^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/.test(s.trim()))throw Error("存在空值或非十进制数值");const v=Number(s);if(!Number.isFinite(v))throw Error("数值必须有限");return v;};
const descriptor=(source,domain,object,cell,quantity,channel="")=>({source,domain,object,cell,quantity,channel});
const channelLabel=c=>c.object+" · "+c.quantity+(c.cell!==""?" · cell "+c.cell:"")+(c.domain!==""?" [域 "+c.domain+"]":"");
const fmt=v=>Number(v).toPrecision(6);

export function collectChannels({fields=[],lumped=[],interfaces=[],periodic=null}){
    const channels=new Map();
    function add(c,t,v){
        if(!KINDS.has(c.quantity)||[t,v].some(x=>x===undefined||x===""))return;
        const time=Number(t),value=Number(v);
        if(!Number.isFinite(time)||!Number.isFinite(value))return;
        const key=JSON.stringify(c);
        if(!channels.has(key))channels.set(key,{channel:c,points:[]});
        channels.get(key).points.push([time,value]);
    }
    if(periodic){
        for(const c of periodic.channels)for(const r of periodic.last)
            add(descriptor("periodic",c.domain,c.object,c.cell,c.kind,c.channel),r.phase_s,r[c.channel]);
    }else{
        for(const r of fields)for(const q of ["pressure_pa","flow_m3_s","area_m2"])
            add(descriptor("field",r.domain,r.vessel,r.cell,q),r.time_s,r[q]);
        for(const r of lumped)add(descriptor("lumped",r.domain,r.name,"",r.quantity),r.time_s,r.value_si);
        for(const r of interfaces)add(descriptor("interface","",r.junction,"","interface_pressure_pa"),r.time_s,r.pressure_pa);
    }
    return [...channels.values()].filter(s=>s.points.length>=2&&s.points.every((p,i)=>i===0||p[0]>s.points[i-1][0]));
}
export function sampleTimes(points,max=24){
    const n=Math.min(max,points.length);
    return Array.from({length:n},(_,i)=>points[Math.round(i*(points.length-1)/(n-1))][0]);
}
export function parseTargets(text, selected){
    if(text.length>128*1024)throw Error("观测 CSV 超过 128 KiB");
    const lines=text.replace(/^\uFEFF/,"").trim().split(/\r?\n/);
    if(lines.shift().trim()!=="channel,time_s,observed_si,sigma_si")throw Error("观测 CSV 表头应为 channel,time_s,observed_si,sigma_si");
    if(lines.length>512)throw Error("观测最多 512 个采样点");
    const series=selected.map(c=>({channel:c.channel,samples:[]}));
    for(const line of lines){
        const cells=line.split(",").map(s=>s.trim());
        if(cells.length!==4||!(/^[1-8]$/.test(cells[0])))throw Error("无效观测行或通道编号");
        const s=series[Number(cells[0])-1];if(!s)throw Error("通道编号超出已选通道");
        const [t,v,sigma]=cells.slice(1).map(num);
        if(sigma<=0||(s.samples.length&&t<=s.samples.at(-1)[0]))throw Error("标准差须为正，且每通道时间严格递增");
        s.samples.push([t,v,sigma]);
    }
    if(series.some(s=>s.samples.length<2))throw Error("每通道至少两个观测");
    return series;
}
export function createStudyWorkbench({submit,plot,resetPlot,applyGraph,fetchJson,canvas}){
    const $=id=>document.getElementById(id),el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    let source=null,channels=[],parameters=[],inverseAvailable=false,globalAvailable=false,running=false,report=null,candidateURL=null;
    // Deliberate in-memory case registry across baseline reruns; server validates source retention.
    let cases=[];
    const state=s=>{$("study-status").textContent=s;};
    function clearReport(){
        const had=report!==null;report=null;candidateURL=null;canvas?.clear();$("study-output").hidden=true;if(had)resetPlot();$("study-apply").disabled=true;
        $("study-rows").replaceChildren();$("study-sensitivity").replaceChildren();$("study-history").replaceChildren();$("study-downloads").replaceChildren();$("study-global-results").hidden=true;$("study-global-table").replaceChildren();$("study-case-results").replaceChildren();$("study-fisher").replaceChildren();$("study-covariance").replaceChildren();$("study-correlation").replaceChildren();$("study-intervals").replaceChildren();$("study-diagnostics").hidden=true;$("study-case-panel").hidden=true;
    }
    function selection(){
        return [...$("study-channels").selectedOptions].map(o=>channels[Number(o.value)]);
    }
    function editSelection(action){
        if(running||!source)return;
        const rows=[...$("study-params").rows],percent=$("study-percent").valueAsNumber;
        if(action==="all"&&rows.filter(tr=>!tr.hidden||tr.querySelector("input").checked).length>MAX_PARAMETERS){
            state("合计超过 8 个参数，请缩小筛选范围。");return;
        }
        if(action==="bounds"&&!(percent>=.1&&percent<=99)){state("范围须在 0.1% 到 99% 之间");return;}
        rows.forEach((tr,i)=>{
            const [ck,lo,hi]=tr.querySelectorAll("input");
            if(action==="all"&&!tr.hidden)ck.checked=true;
            if(action==="clear")ck.checked=false;
            if(action==="bounds"&&ck.checked){
                lo.value=parameters[i].initial*(1-percent/100);
                hi.value=parameters[i].initial*(1+percent/100);
            }
        });
        clearReport();updateCost();
    }
    $("study-select-visible").onclick=()=>editSelection("all");
    $("study-reset-selection").onclick=()=>editSelection("clear");
    $("study-bounds").onclick=()=>editSelection("bounds");
    function selectedCount(){
        return [...$("study-params").rows].filter(tr=>tr.querySelector("input[type=checkbox]").checked).length;
    }
    function updateCost(){
        const mode=$("study-mode").value,p=selectedCount();
        const chosen=selection(),summary=["参数 "+p+"/8","通道 "+chosen.length+"/8"];
        const invalid=[];
        [...$("study-params").rows].forEach((tr,i)=>{
            const [ck,lo,hi]=tr.querySelectorAll("input");
            const bad=ck.checked&&!(lo.valueAsNumber>0&&lo.valueAsNumber<=parameters[i].initial&&
                hi.valueAsNumber>=parameters[i].initial&&hi.valueAsNumber>lo.valueAsNumber);
            tr.classList.toggle("study-invalid",bad);
            if(bad)invalid.push(tr.dataset.parameter);
        });
        if(invalid.length)summary.push("范围须为正并包含基线 · "+invalid.join("、"));
        if(!GLOBAL.has(mode)&&p){
            const n=2*p+(mode==="inverse"?Number($("study-budget").value):0);
            summary.push("本地差分每组最多 "+(2*p)+" 次扰动，含优化预算上限 "+n+" 次参数评估");
        }
        if(mode==="inverse"&&chosen.length){
            try{
                const targets=parseTargets($("study-target-csv").value,chosen);
                summary.push(targets.reduce((n,s)=>n+s.samples.length,0)+" 个观测");
                targets.forEach((s,i)=>{
                    const points=chosen[i].points;
                    if(s.samples[0][0]<points[0][0]||s.samples.at(-1)[0]>points.at(-1)[0])summary.push("通道 "+(i+1)+" 超出基线时段");
                });
            }catch(e){summary.push(e.message);}
        }
        $("study-preflight").textContent=summary.join(" · ");
        if(!GLOBAL.has(mode)){$("study-design-cost").textContent="";return;}
        try{
            const rows=designRows(mode,p,num($("study-samples").value)),budget=num($("study-budget").value);
            $("study-design-cost").textContent=rows+" 个设计点；最多 "+rows+" 次新原生求解"+(rows>budget||rows>192?" · 超出预算":" · 重复点及基线可复用");
        }catch(e){$("study-design-cost").textContent="请选择参数及有效采样数";}
    }
    function renderCases(){
        $("study-cases").replaceChildren();
        for(const [i,c] of cases.entries()){
            const tr=el("tr");
            for(const value of [c.name,c.role==="train"?"训练":"留出",c.data_id,c.source_job.slice(0,8),String(c.series.length)])tr.append(el("td",value));
            const td=el("td"),button=el("button","移除");button.type="button";button.disabled=running;
            button.onclick=()=>{cases.splice(i,1);clearReport();update();};
            td.append(button);tr.append(td);$("study-cases").append(tr);
        }
        $("study-campaign-note").textContent=cases.length?"已捕获 "+cases.length+" 个其他工况；当前基线始终为训练工况。不同工况需使用相同共享参数初值。":"尚未捕获其他工况；可执行单工况反演。";
    }
    function update(){
        const mode=$("study-mode").value,inverse=mode==="inverse",global=GLOBAL.has(mode);
        $("study-global-config").hidden=!global;
        $("study-levels-label").hidden=mode!=="morris";
        $("study-budget").max=global?"192":"96";
        $("study-targets").hidden=!inverse;
        $("study-inverse-config").hidden=!inverse;
        $("study-capture").disabled=running||!source||!inverse||cases.length>=2;
        renderCases();
        $("study-run").disabled=running||!source||!channels.length||(inverse&&!inverseAvailable)||(global&&!globalAvailable);
        $("study-apply").disabled=running||!candidateURL||report?.mode!=="inverse"||(canvas&&!canvas.selection().length);
        $("study-mode").querySelector('[value="inverse"]').disabled=!inverseAvailable;
        for(const n of $("study-config").querySelectorAll("input,select,textarea,button"))if(n.id!=="study-run"&&n.id!=="study-capture"&&!n.closest("#study-cases"))n.disabled=running||(n.id==="study-template"&&!inverse);
        $("study-mode").querySelector('[value="inverse"]').disabled=!inverseAvailable;
        for(const op of $("study-mode").options)if(GLOBAL.has(op.value))op.disabled=!globalAvailable;
        updateCost();
        const selected=selection();
        $("study-channel-map").textContent=selected.map((s,i)=>(i+1)+": "+channelLabel(s.channel)+" · "+s.points[0][0]+"–"+s.points.at(-1)[0]+" s").join("\n");
    }
    function invalidate(){source=null;channels=[];parameters=[];clearReport();$("study-workbench").hidden=true;$("study-target-csv").value="";$("study-current-data-id").value="";$("study-case-name").value="";$("study-priors").value="";$("study-param-filter").value="";$("study-params").replaceChildren();$("study-channels").replaceChildren();update();}
    function configure(info,graph,data){
        invalidate();
        $("study-workbench").hidden=false;
        if(data.periodic&&!data.periodic.converged){state("原生周期尚未收敛；请先收敛再开展敏感性或反演。");return;}
        source=info.id;channels=collectChannels(data);
        parameters=collectParameters(graph);
        for(const p of parameters){
            const x=p.initial,name=parameterName(p);
            const tr=el("tr"),check=el("input");check.type="checkbox";check.setAttribute("aria-label",name);
            tr.dataset.parameter=name;
            const lo=el("input"),hi=el("input");for(const input of [lo,hi]){input.type="number";input.step="any";input.required=true;}
            lo.value=x*.7;hi.value=x*1.3;lo.setAttribute("aria-label",name+" lower");hi.setAttribute("aria-label",name+" upper");
            for(const item of [check,el("span",name),el("span",String(x)),lo,hi]){const td=el("td");td.append(item);tr.append(td);}
            $("study-params").append(tr);
        }
        channels.forEach((s,i)=>{const o=el("option",channelLabel(s.channel));o.value=String(i);$("study-channels").append(o);});
        if(channels.length)$("study-channels").options[0].selected=true;
        state("原生基线已就绪。选择 1–8 个参数与 1–8 个观测通道；默认边界为基线 ±30%，请按实际物理范围修改。");update();
    }
    $("study-capture").onclick=()=>{
        if(running||!source||cases.length>=2)return;
        try{
            const selected=selection();if(selected.length<1||selected.length>MAX_CHANNELS)throw Error("选择 1–8 个观测通道");
            const name=$("study-case-name").value.trim(),data_id=$("study-current-data-id").value.trim(),role=$("study-case-role").value;
            if(!name||name==="current"||name.length>128||!data_id||data_id.length>128)throw Error("请填写唯一工况名和数据标识");
            if(cases.some(c=>c.name===name||c.data_id===data_id||c.source_job===source))throw Error("工况名、数据标识及基线必须不同");
            const series=parseTargets($("study-target-csv").value,selected);
            cases.push({name,role,source_job:source,data_id,series:structuredClone(series)});
            clearReport();update();state("已捕获工况。请修改边界条件或载入另一工况并重新执行原生基线；保留共享参数初值。");
        }catch(e){state(e.message);}
    };
    function priorsFor(chosen){
        const text=$("study-priors").value.trim(),result=chosen.map(()=>null);
        if(!text)return result;
        const rows=text.split(/\r?\n/),names=chosen.map(parameterName);
        if(rows.shift().trim()!=="parameter,mean,sd")throw Error("先验表头须为 parameter,mean,sd");
        if(rows.length>chosen.length)throw Error("先验数量超过选定参数");
        for(const row of rows){
            const cols=row.split(",").map(s=>s.trim());
            if(cols.length!==3)throw Error("先验每行须有三列");
            const i=names.indexOf(cols[0]);
            if(i<0||result[i]!==null)throw Error("未知或重复先验参数："+cols[0]);
            const mean=num(cols[1]),sd=num(cols[2]);if(sd<=0)throw Error("先验标准差须为正");
            result[i]=[mean,sd];
        }
        return result;
    }
    $("study-template").onclick=()=>{
        try{
            const selected=selection();if(selected.length<1||selected.length>MAX_CHANNELS)throw Error("选择 1–8 个观测通道");
            // Empty values intentionally require the user to supply actual targets.
            $("study-target-csv").value="channel,time_s,observed_si,sigma_si\n"+selected.flatMap((s,i)=>sampleTimes(s.points,12).map(t=>[i+1,t,"",""].join(","))).join("\n");
            clearReport();updateCost();
            state("已生成时间与通道模板；请填入实际 SI 观测值和严格为正的标准差，不会自动生成参考数据。");
        }catch(e){state(e.message);}
    };
    $("study-channels").onchange=()=>{clearReport();$("study-target-csv").value="";update();};
    $("study-mode").onchange=()=>{clearReport();if(GLOBAL.has($("study-mode").value))$("study-budget").value="192";else if(Number($("study-budget").value)>96)$("study-budget").value="96";update();};
    $("study-param-filter").oninput=()=>{const q=$("study-param-filter").value.toLowerCase();for(const tr of $("study-params").rows)tr.hidden=!tr.dataset.parameter.toLowerCase().includes(q);};
    $("study-config").addEventListener("input",e=>{if(e.target.id==="study-param-filter")return;clearReport();updateCost();});
    $("study-config").addEventListener("change",e=>{if(e.target.id==="study-channels"||e.target.id==="study-mode")return;clearReport();});
    $("study-run").onclick=async()=>{
        if(running||!source)return;clearReport();
        try{
            const mode=$("study-mode").value,selected=selection();
            if(selected.length<1||selected.length>MAX_CHANNELS)throw Error("选择 1–8 个观测通道");
            const chosen=[];
            [...$("study-params").rows].forEach((tr,i)=>{
                const [ck,lo,hi]=tr.querySelectorAll("input");if(!ck.checked)return;
                const p=parameters[i],lower=num(lo.value),upper=num(hi.value);
                if(!(lower>0&&lower<=p.initial&&p.initial<=upper&&lower<upper))throw Error("参数边界必须为正且包含基线");
                chosen.push({node:p.node,key:p.key,lower,upper,...(p.vessel?{vessel:p.vessel}:{})});
            });
            if(chosen.length<1||chosen.length>MAX_PARAMETERS)throw Error("选择 1–8 个参数");
            const series=mode==="inverse"?parseTargets($("study-target-csv").value,selected):selected.map(s=>({channel:s.channel,samples:sampleTimes(s.points).map(t=>[t])}));
            const study={mode,parameters:chosen,series,budget:num($("study-budget").value),iterations:num($("study-iterations").value),fd_step:num($("study-step").value)};
            if(mode==="inverse"){
                study.inverse_options={algorithm:$("study-algorithm").value,priors:priorsFor(chosen)};
                if(cases.length){
                    const data_id=$("study-current-data-id").value.trim();
                    if(!data_id||data_id.length>128||cases.some(c=>c.data_id===data_id||c.source_job===source))throw Error("当前训练工况须与捕获工况使用不同基线及数据标识");
                    study.data_id=data_id;study.cases=structuredClone(cases);
                    const train=1+cases.filter(c=>c.role==="train").length,held=cases.length-train+1;
                    const cost=train*(study.budget+2*chosen.length)+held;
                    if(cost>192)throw Error("联合研究最多 192 次原生计算，请降低评估预算");
                }
            }
            if(GLOBAL.has(mode)){
                const samples=num($("study-samples").value),seed=num($("study-seed").value),levels=num($("study-levels").value);
                const rows=designRows(mode,chosen.length,samples);
                if(rows>study.budget||rows>192)throw Error("采样设计超出原生计算预算");
                study.design={samples,seed,levels};
            }
            state("提交原生参数研究…");await submit(source,study);
        }catch(e){logEvent("参数研究",e,"error");state("研究提交失败："+e.message);}
    };
    function plotReport(){
        if(!report||GLOBAL.has(report.mode))return;
        const parts=$("study-result-channel").value.split(":").map(Number);
        const caseReport=parts.length===2?report.case_reports[parts[0]]:report,idx=parts.at(-1),s=caseReport.series[idx];
        if(!s)return;
        const offset=caseReport.series.slice(0,idx).reduce((n,x)=>n+x.samples.length,0);
        const rows=(values)=>s.samples.map((p,i)=>({t:p[0],y:values[offset+i]}));
        const curves=[{name:"基线",rows:rows(caseReport.initial_values_si)}];
        if(report.mode==="inverse"){
            curves.push({name:"反演",rows:rows(caseReport.final_values_si)},{name:"观测",rows:s.samples.map(p=>({t:p[0],y:p[1]}))});
        }
        const actions=$("study-chart-actions"),summary=$("study-fit-summary");
        actions.replaceChildren();summary.textContent="";
        function chart(name,title,xlabel,ylabel,series){
            const b=el("button",name);b.type="button";
            b.onclick=()=>openFigure({title,xlabel,ylabel,series});actions.append(b);
        }
        const title=(caseReport.name?caseReport.name+" · ":"")+channelLabel(s.channel);
        const cols=caseReport.sensitivity_columns;
        if(cols?.every(c=>Array.isArray(c.normalized)&&c.normalized.length>=offset+s.samples.length)){
            const series=cols.map(c=>({name:c.parameter,p:s.samples.map(([t],i)=>[t,c.normalized[offset+i]])}));
            const rms=line=>Math.hypot(...line.p.map(p=>p[1]))/Math.sqrt(line.p.length);
            series.sort((a,b)=>rms(b)-rms(a));
            summary.textContent="当前通道归一化 RMS 排序 · "+series.map(l=>l.name+" "+fmt(rms(l))).join(" > ");
            chart("逐时敏感性",title,"时间 (s)","归一化灵敏度",series);
        }
        if(report.mode==="inverse"){
            const errors=curves.slice(0,2).map(c=>({name:c.name,p:c.rows.map(({t,y},i)=>[t,y-s.samples[i][1]])}));
            const rmse=l=>Math.hypot(...l.p.map(p=>p[1]))/Math.sqrt(l.p.length);
            summary.textContent+="　当前通道 RMSE (SI) "+fmt(rmse(errors[0]))+" → "+fmt(rmse(errors[1]));
            chart("残差对比",title,"时间 (s)","预测 − 观测 (SI)",errors);
            if(s.samples.every(p=>p[2]>0))chart("标准化残差",title,"时间 (s)","残差 / σ",errors.map(l=>({
                name:l.name,p:l.p.map(([t,v],i)=>[t,v/s.samples[i][2]])})));
            const trace=report.calibration?.trace||[];
            if(trace.length)chart("优化历程","反演目标函数","迭代次数","目标函数",[{name:"目标函数",p:trace.map(t=>[t.iteration,t.objective])}]);
        }
        plot(curves,"t","y",(caseReport.name?caseReport.name+" · ":"")+channelLabel(s.channel)+" · SI");
    }
    $("study-result-channel").onchange=plotReport;
    $("study-change-rows").addEventListener("change",update);
    $("study-apply").onclick=async()=>{
        if(running||!candidateURL||!report||report.mode!=="inverse")return;
        const current=report,ids=canvas?.selection();
        if(canvas&&!ids.length)return;
        const warning=report.calibration?.reason!=="converged"?"反演未报告收敛；当前参数仅供诊断。\n":"";
        if(!window.confirm(warning+"将"+(canvas?ids.length+" 项选定反演参数":"本次反演参数")+"应用到画布？部分应用不是已验证的完整候选。旧原生结果将失效，请重新计算。"))return;
        try{
            const url=candidateURL,d=await fetchJson(url);
            if(url!==candidateURL||report!==current||running)return;
            if(canvas&&JSON.stringify(ids)!==JSON.stringify(canvas.selection()))throw Error("参数选择已变化，请重新确认");
            applyGraph(canvas?canvas.applyCandidate(d,current,ids):d);
        }catch(e){state(e.message);}
    };
    function row(body,cells){const tr=el("tr");for(const value of cells)tr.append(el("td",value));body.append(tr);}
    function matrix(id,values,names,heat){
        const table=$(id);table.replaceChildren();
        const head=el("tr");head.append(el("th","参数"));for(const n of names)head.append(el("th",n));table.append(head);
        const max=Math.max(...values.flat().map(Math.abs),1e-300);
        for(const [i,r] of values.entries()){
            const tr=el("tr");tr.append(el("th",names[i]));
            for(const v of r){const td=el("td",fmt(v));if(heat){const intensity=Math.min(1,Math.abs(v)/max);td.style.backgroundColor=v<0?"rgba(180,85,45,"+(intensity*.3)+")":"rgba(50,115,180,"+(intensity*.3)+")";}tr.append(td);}
            table.append(tr);
        }
    }
    function renderDiagnostics(d){
        const info=d.inverse_diagnostics;if(!info)return;
        $("study-diagnostics").hidden=false;
        if(!Array.isArray(info.singular_values)){
            $("study-diagnostic-summary").textContent="当前 EONOpt 未提供 SVD/协方差诊断，请配置新版 calibration.py。";return;
        }
        const names=d.parameters.map(parameterName),post=info.posterior;
        $("study-diagnostic-summary").textContent="数据 SVD 秩 "+info.data_rank+"/"+info.dimension+" · 增广秩 "+info.augmented_rank+
            " · Jacobian 条件数 "+(info.condition_jacobian===null?"未定义":fmt(info.condition_jacobian))+
            " · 奇异值 "+info.singular_values.map(fmt).join(", ")+" · 协方差状态 "+info.posterior_status+
            (info.active_bounds?.length?" · 存在活跃边界，局部高斯未考虑截断":"");
        matrix("study-fisher",info.fisher_unit,names,false);
        if(!post)return;
        matrix("study-covariance",post.covariance_physical,names,false);
        matrix("study-correlation",post.correlation,names,true);
        for(const [i,n] of names.entries()){
            const interval=post.marginal_95_unconstrained[i];
            row($("study-intervals"),[n,fmt(post.standard_deviation[i]),fmt(interval[0]),fmt(interval[1])]);
        }
        $("study-diagnostic-summary").textContent+=" · "+(post.prior_sd.some(v=>v!==null)?"含高斯先验":"仅数据局部协方差")+
            " · "+(info.optimizer_reason==="converged"?"优化器报告收敛":"优化器未报告梯度收敛，区间仅作诊断");
    }
    function render(info,d){
        $("study-chart-actions").replaceChildren();$("study-fit-summary").textContent="";
        clearReport();report=d;$("study-output").hidden=false;canvas?.configure(d,source);
        if(GLOBAL.has(d.mode)){
            $("study-global-results").hidden=false;
            $("study-local-results").hidden=true;
            $("study-result-summary").textContent=(d.mode==="morris"?"Morris 全局筛选":"Sobol/Jansen 全局敏感性")+" · "+d.design_rows+" 个设计点 · "+d.native_evaluations+" 次新原生求解 · "+d.cached_rows+" 个复用点";
            $("study-global-scope").textContent="独立均匀参数分布；逐通道时间平均值 / 基线峰值。有限采样探索性结果，不代表收敛；Sobol 估计可出现负值，不截断。";
            const morris=d.mode==="morris";
            $("study-global-head").replaceChildren();
            for(const h of (morris?["通道","参数","μ","μ*","σ"]:["通道","参数","一阶 S1","总效应 ST","状态"]))$("study-global-head").append(el("th",h));
            const show=v=>v===null?"未定义":fmt(v);
            for(const s of d.statistics)for(const i of d.parameter_names.map((_,i)=>i).sort((a,b)=>{
                const score=morris?s.mean_absolute:s.total;
                return (score[b]??-Infinity)-(score[a]??-Infinity);
            })){
                row($("study-global-table"),morris?[channelLabel(s.channel),d.parameter_names[i],show(s.mean[i]),show(s.mean_absolute[i]),show(s.standard_deviation[i])]:
                    [channelLabel(s.channel),d.parameter_names[i],show(s.first[i]),show(s.total[i]),s.status==="computed"?"有限样本":"零方差"]);
            }
            for(const [name,url] of Object.entries(info.files)){const a=el("a",name);a.href=url;a.download=name;$("study-downloads").append(a,document.createTextNode(" "));}
            resetPlot();state("全局研究完成；下载报告获取原始设计点、统计与计算收据。");update();return;
        }
        $("study-local-results").hidden=false;
        const reason=d.calibration?.reason;
        $("study-result-summary").textContent=(d.mode==="inverse"?"反演停止原因："+reason+" · 算法 "+(d.algorithm||"gauss_newton")+" · 训练数据目标函数 "+fmt(d.objective_initial)+" → "+fmt(d.objective_final):"局部敏感性分析完成")+" · 新原生求解 "+d.native_evaluations+" 次 · 基线复用";
        for(const [i,p] of d.parameters.entries())row($("study-rows"),[parameterName(p),fmt(d.initial_parameters[i]),fmt(d.final_parameters[i]),fmt(p.lower),fmt(p.upper)]);
        if(d.mode==="inverse")$("study-result-summary").textContent+=" · 先验目标 "+fmt(d.prior_objective_initial??0)+" → "+fmt(d.prior_objective_final??0);
        const rank=d.local_rank;$("study-rank").textContent="局部数值秩 "+rank.rank+"/"+rank.parameters+(rank.rank<rank.parameters?" · 参数可能不可区分，建议增添独立观测或重新选择参数。":" · 当前局部矩阵满秩，不代表全局唯一。");
        const cols=d.sensitivity_columns.slice().sort((a,b)=>b.rms_normalized-a.rms_normalized),max=Math.max(...cols.map(c=>c.rms_normalized),1e-30);
        for(const c of cols){const tr=el("tr"),v=el("td",fmt(c.rms_normalized)),bar=el("progress");bar.max=max;bar.value=c.rms_normalized;bar.setAttribute("aria-label",c.parameter+" normalized RMS sensitivity");const td=el("td");td.append(bar);tr.append(el("td",c.parameter),v,td);$("study-sensitivity").append(tr);}
        for(const t of d.calibration?.trace||[])row($("study-history"),[String(t.iteration),fmt(t.objective),t.parameters.map(fmt).join(", ")]);
        $("study-result-channel").replaceChildren();
        if(d.case_reports){
            $("study-case-panel").hidden=false;
            d.case_reports.forEach((c,j)=>{
                row($("study-case-results"),[c.name,c.role==="train"?"训练":"留出",c.data_id,fmt(c.objective_initial),fmt(c.objective_final)]);
                c.series.forEach((s,i)=>{const o=el("option",c.name+" · "+channelLabel(s.channel));o.value=j+":"+i;$("study-result-channel").append(o);});
            });
        }else d.series.forEach((s,i)=>{const o=el("option",channelLabel(s.channel));o.value=String(i);$("study-result-channel").append(o);});
        renderDiagnostics(d);
        for(const [name,url] of Object.entries(info.files)){const a=el("a",name);a.href=url;a.download=name;$("study-downloads").append(a,document.createTextNode(" "));}
        candidateURL=info.files["calibrated_graph.json"];state("研究完成；局部误差与敏感性不是临床验证或全局可辨识性结论。");update();plotReport();
    }
    return {configure,invalidate,render,setBusy(v){running=v;canvas?.setBusy(v);update();},setInverse(v){inverseAvailable=v;update();},setGlobal(v){globalAvailable=v;update();}};
}
