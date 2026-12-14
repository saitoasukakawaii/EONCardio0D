// Real native model study, no browser-side physics or optimizer.
const PARAMETERS={R:["R"],RL:["R","L"],Valve:["R"],C:["C"],Chamber:["Ep","Ea"],
    RCR:["Rp","Rd","C"],Vessel1D:["E","R0","h0"],TaperedVessel1D:["E","Rp","Rd","h0"],Vein1D:["E","R0","h0"]};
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
    if(lines.length>256)throw Error("观测最多 256 个采样点");
    const series=selected.map(c=>({channel:c.channel,samples:[]}));
    for(const line of lines){
        const cells=line.split(",").map(s=>s.trim());
        if(cells.length!==4||!(/^[1-4]$/.test(cells[0])))throw Error("无效观测行或通道编号");
        const s=series[Number(cells[0])-1];if(!s)throw Error("通道编号超出已选通道");
        const [t,v,sigma]=cells.slice(1).map(num);
        if(sigma<=0||(s.samples.length&&t<=s.samples.at(-1)[0]))throw Error("标准差须为正，且每通道时间严格递增");
        s.samples.push([t,v,sigma]);
    }
    if(series.some(s=>s.samples.length<2))throw Error("每通道至少两个观测");
    return series;
}
export function createStudyWorkbench({submit,plot,resetPlot,applyGraph,fetchJson}){
    const $=id=>document.getElementById(id),el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    let source=null,channels=[],parameters=[],inverseAvailable=false,running=false,report=null,candidateURL=null;
    const state=s=>{$("study-status").textContent=s;};
    function clearReport(){
        const had=report!==null;report=null;candidateURL=null;$("study-output").hidden=true;if(had)resetPlot();$("study-apply").disabled=true;
        $("study-rows").replaceChildren();$("study-sensitivity").replaceChildren();$("study-history").replaceChildren();$("study-downloads").replaceChildren();
    }
    function selection(){
        return [...$("study-channels").selectedOptions].map(o=>channels[Number(o.value)]);
    }
    function update(){
        const inverse=$("study-mode").value==="inverse";
        $("study-targets").hidden=!inverse;
        $("study-run").disabled=running||!source||!channels.length||(inverse&&!inverseAvailable);
        $("study-apply").disabled=running||!candidateURL||report?.mode!=="inverse";
        $("study-mode").querySelector('[value="inverse"]').disabled=!inverseAvailable;
        for(const n of $("study-config").querySelectorAll("input,select,textarea,button"))if(n.id!=="study-run")n.disabled=running||(n.id==="study-template"&&!inverse);
        $("study-mode").querySelector('[value="inverse"]').disabled=!inverseAvailable;
        const selected=selection();
        $("study-channel-map").textContent=selected.map((s,i)=>(i+1)+": "+channelLabel(s.channel)+" · "+s.points[0][0]+"–"+s.points.at(-1)[0]+" s").join("\n");
    }
    function invalidate(){source=null;channels=[];parameters=[];clearReport();$("study-workbench").hidden=true;$("study-target-csv").value="";$("study-params").replaceChildren();$("study-channels").replaceChildren();update();}
    function configure(info,graph,data){
        invalidate();
        $("study-workbench").hidden=false;
        if(data.periodic&&!data.periodic.converged){state("原生周期尚未收敛；请先收敛再开展敏感性或反演。");return;}
        source=info.id;channels=collectChannels(data);
        for(const n of graph.nodes)for(const key of PARAMETERS[n.type]||[]){
            const x=n.params[key];if(!Number.isFinite(x)||x<=0)continue;
            parameters.push({node:n.id,key,initial:x});
            const tr=el("tr"),check=el("input");check.type="checkbox";check.setAttribute("aria-label",n.id+"."+key);
            const lo=el("input"),hi=el("input");for(const input of [lo,hi]){input.type="number";input.step="any";input.required=true;}
            lo.value=x*.7;hi.value=x*1.3;lo.setAttribute("aria-label",n.id+"."+key+" lower");hi.setAttribute("aria-label",n.id+"."+key+" upper");
            for(const item of [check,el("span",n.id+"."+key),el("span",String(x)),lo,hi]){const td=el("td");td.append(item);tr.append(td);}
            $("study-params").append(tr);
        }
        channels.forEach((s,i)=>{const o=el("option",channelLabel(s.channel));o.value=String(i);$("study-channels").append(o);});
        if(channels.length)$("study-channels").options[0].selected=true;
        state("原生基线已就绪。选择 1–4 个参数与 1–4 个观测通道；默认边界为基线 ±30%，请按实际物理范围修改。");update();
    }
    $("study-template").onclick=()=>{
        try{
            const selected=selection();if(selected.length<1||selected.length>4)throw Error("选择 1–4 个观测通道");
            // Empty values intentionally require the user to supply actual targets.
            $("study-target-csv").value="channel,time_s,observed_si,sigma_si\n"+selected.flatMap((s,i)=>sampleTimes(s.points,12).map(t=>[i+1,t,"",""].join(","))).join("\n");
            state("已生成时间与通道模板；请填入实际 SI 观测值和严格为正的标准差，不会自动生成参考数据。");
        }catch(e){state(e.message);}
    };
    $("study-channels").onchange=()=>{clearReport();$("study-target-csv").value="";update();};
    $("study-mode").onchange=()=>{clearReport();update();};
    $("study-config").addEventListener("input",e=>{clearReport();});
    $("study-config").addEventListener("change",e=>{if(e.target.id==="study-channels"||e.target.id==="study-mode")return;clearReport();});
    $("study-run").onclick=async()=>{
        if(running||!source)return;clearReport();
        try{
            const mode=$("study-mode").value,selected=selection();
            if(selected.length<1||selected.length>4)throw Error("选择 1–4 个观测通道");
            const chosen=[];
            [...$("study-params").rows].forEach((tr,i)=>{
                const [ck,lo,hi]=tr.querySelectorAll("input");if(!ck.checked)return;
                const p=parameters[i],lower=num(lo.value),upper=num(hi.value);
                if(!(lower>0&&lower<=p.initial&&p.initial<=upper&&lower<upper))throw Error("参数边界必须为正且包含基线");
                chosen.push({node:p.node,key:p.key,lower,upper});
            });
            if(chosen.length<1||chosen.length>4)throw Error("选择 1–4 个参数");
            const series=mode==="inverse"?parseTargets($("study-target-csv").value,selected):selected.map(s=>({channel:s.channel,samples:sampleTimes(s.points).map(t=>[t])}));
            const study={mode,parameters:chosen,series,budget:num($("study-budget").value),iterations:num($("study-iterations").value),fd_step:num($("study-step").value)};
            state("提交原生参数研究…");await submit(source,study);
        }catch(e){state("研究提交失败："+e.message);}
    };
    function plotReport(){
        if(!report)return;
        const idx=Number($("study-result-channel").value),s=report.series[idx];
        const offset=report.series.slice(0,idx).reduce((n,x)=>n+x.samples.length,0);
        const rows=(values)=>s.samples.map((p,i)=>({t:p[0],y:values[offset+i]}));
        const curves=[{name:"基线",rows:rows(report.initial_values_si)}];
        if(report.mode==="inverse"){
            curves.push({name:"反演",rows:rows(report.final_values_si)},{name:"观测",rows:s.samples.map(p=>({t:p[0],y:p[1]}))});
        }
        plot(curves,"t","y",channelLabel(s.channel)+" · SI");
    }
    $("study-result-channel").onchange=plotReport;
    $("study-apply").onclick=async()=>{
        if(running||!candidateURL||!report||report.mode!=="inverse")return;
        const warning=report.calibration?.reason!=="converged"?"反演未报告收敛；当前参数仅供诊断。\n":"";
        if(!window.confirm(warning+"将本次反演的参数应用到画布？原生结果将失效。请保存原工程。"))return;
        try{const url=candidateURL,d=await fetchJson(url);if(url!==candidateURL||running)return;applyGraph(d);}catch(e){state(e.message);}
    };
    function row(body,cells){const tr=el("tr");for(const value of cells)tr.append(el("td",value));body.append(tr);}
    function render(info,d){
        clearReport();report=d;$("study-output").hidden=false;
        const reason=d.calibration?.reason;
        $("study-result-summary").textContent=(d.mode==="inverse"?"反演停止原因："+reason+" · 目标函数 "+fmt(d.objective_initial)+" → "+fmt(d.objective_final):"局部敏感性分析完成")+" · 新原生求解 "+d.native_evaluations+" 次 · 基线复用";
        for(const [i,p] of d.parameters.entries())row($("study-rows"),[p.node+"."+p.key,fmt(d.initial_parameters[i]),fmt(d.final_parameters[i]),fmt(p.lower),fmt(p.upper)]);
        const rank=d.local_rank;$("study-rank").textContent="局部数值秩 "+rank.rank+"/"+rank.parameters+(rank.rank<rank.parameters?" · 参数可能不可区分，建议增添独立观测或重新选择参数。":" · 当前局部矩阵满秩，不代表全局唯一。");
        const cols=d.sensitivity_columns.slice().sort((a,b)=>b.rms_normalized-a.rms_normalized),max=Math.max(...cols.map(c=>c.rms_normalized),1e-30);
        for(const c of cols){const tr=el("tr"),v=el("td",fmt(c.rms_normalized)),bar=el("progress");bar.max=max;bar.value=c.rms_normalized;bar.setAttribute("aria-label",c.parameter+" normalized RMS sensitivity");const td=el("td");td.append(bar);tr.append(el("td",c.parameter),v,td);$("study-sensitivity").append(tr);}
        for(const t of d.calibration?.trace||[])row($("study-history"),[String(t.iteration),fmt(t.objective),t.parameters.map(fmt).join(", ")]);
        $("study-result-channel").replaceChildren();d.series.forEach((s,i)=>{const o=el("option",channelLabel(s.channel));o.value=String(i);$("study-result-channel").append(o);});
        for(const [name,url] of Object.entries(info.files)){const a=el("a",name);a.href=url;a.download=name;$("study-downloads").append(a,document.createTextNode(" "));}
        candidateURL=info.files["calibrated_graph.json"];state("研究完成；局部误差与敏感性不是临床验证或全局可辨识性结论。");update();plotReport();
    }
    return {configure,invalidate,render,setBusy(v){running=v;update();},setInverse(v){inverseAvailable=v;update();}};
}
