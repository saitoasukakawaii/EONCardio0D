import {beginRun} from "./run_logs.js";
import {inspectNetwork,parameterLabels,geometrySummary} from "./network_editor.js";
import {openFigure} from "./research_plot.js";

const units={Pa:["pressure",1],mmHg:["pressure",133.322387415],"m³/s":["flow",1],"mL/s":["flow",1e-6]};
function download(text,name){
    const a=document.createElement("a");
    a.download=name;a.href=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function showSummary(out,id,body,csv,summary){
    const grid=document.createElement("div"),table=document.createElement("table");
    grid.className="artery-grid";
    table.setAttribute("aria-label","试算端口统计");
    const header=table.createTHead().insertRow();
    for(const label of ["端口","给定量","平均压力 (Pa)","平均轴向流量 (m³/s)","轴向净体积 (m³)","给定量最大绝对偏差"]){
        const th=document.createElement("th");th.scope="col";th.textContent=label;header.append(th);
    }
    const rows=table.createTBody();
    for(const p of summary.ports){
        const row=rows.insertRow(),pressure=p.prescribed==="pressure";
        const values=[p.port+(p.end==="inlet"?" 入口":" 出口"),pressure?"压力":"流量",
            p.mean_pressure_pa.toPrecision(7),p.mean_axial_flow_m3_s.toExponential(5),
            p.axial_volume_m3.toExponential(5),p.max_abs_imposed_mean_error_si.toExponential(3)+(pressure?" Pa":" m³/s")];
        for(const value of values)row.insertCell().textContent=value;
    }
    grid.append(table);
    const note=document.createElement("p");
    note.textContent="全程均值按时间加权。轴向正值表示入口流入、出口流出。偏差逐区间对比给定波形的积分均值，仅供诊断。"+
        "容积余差代数和 "+summary.signed_residual_m3.toExponential(3)+" m³，绝对值之和 "+
        summary.sum_abs_interval_residual_m3.toExponential(3)+" m³。";
    const report=document.createElement("button");
    report.textContent="下载试算报告 (JSON)";
    report.onclick=()=>download(JSON.stringify({schema:"eon.tree-wave.v1",tree:id,request:body,summary,csv}),id+"-wave-report.json");
    out.append(grid,note,report);
}

export function samples(text,duration,scale){
    const lines=text.trim().split(/\r?\n/);
    if(/^time_s\s*,\s*value$/i.test(lines[0]))lines.shift();
    const points=[];
    for(const line of lines){
        const cols=line.split(",").map(s=>s.trim());
        const [t,v]=cols.map(Number);
        if(cols.length!==2||cols.some(x=>!x)||!Number.isFinite(t)||!Number.isFinite(v*scale)||
            (points.length?t<=points.at(-1)[0]:t!==0))throw Error("须从 0 s 开始，时间严格递增，每行两个有限数值");
        points.push([t,v*scale]);
    }
    if(points.length<2||points.at(-1)[0]<duration)throw Error("波形至少两点，且须覆盖计算时长");
    return points;
}
export function treeLab(node,settings,catalog,post,apply){
    const info=inspectNetwork(node,settings,catalog),dlg=document.createElement("dialog");
    dlg.className="research-dialog artery-lab";
    dlg.setAttribute("aria-label","动脉树编辑与端口波形");
    dlg.innerHTML='<div class="research-row"><strong>动脉树编辑 · '+node.id+'</strong><button>关闭</button></div>'+
        '<h3>1　逐段编辑</h3><p>可同时修改多段。提交后保留原有端口和连接，可在画布撤销。试算使用当前草稿。</p>'+
        '<input type="search" placeholder="按血管标签筛选" aria-label="筛选血管"><div class="artery-grid"><table><thead></thead><tbody></tbody></table></div>'+
        '<p class="artery-description"></p><div class="research-row"><button id="tree-commit">应用血管修改</button><button id="tree-reset">恢复原参数</button></div>'+
        '<h3>2　独立 1D 波形试算</h3><p>试算期间断开外部 0D 元件。每个端口给定压力或流量，另一量由原生求解器计算。沿血管参考方向为正，即入口流入、出口流出。CSV 首行可写 time_s,value。分段线性插值，不循环、不外推。</p>'+
        '<div class="research-row"><label>时长 (s) <input id="tree-time" type="number" step="any" min="0" max="60"></label><label>输出区间数 <input id="tree-steps" type="number" min="1" max="10000" value="100"></label></div>'+
        '<div class="artery-ports"></div><div class="research-row"><button id="tree-solve">运行 1D 试算</button><button id="tree-save">保存试算方案</button><label>载入方案 <input type="file" accept=".json" id="tree-load"></label></div>'+
        '<p role="status"></p><div class="artery-results"></div>';
    const $=sel=>dlg.querySelector(sel),msg=$('[role=status]'),out=$(".artery-results");
    const invalidate=()=>{out.replaceChildren();msg.textContent="";};
    dlg.oninput=invalidate;
    const keys=Object.keys(parameterLabels).filter(k=>info.vessels.some(v=>k in v.params));
    const head=$("thead").insertRow();
    for(const text of ["血管 · 起点 → 终点",...keys.map(k=>parameterLabels[k])]){
        const th=document.createElement("th");th.textContent=text;head.append(th);
    }
    const rows=info.vessels.map(v=>{
        const tr=$("tbody").insertRow(),inputs={};
        tr.insertCell().textContent=v.label+" · n"+v.sn+" → n"+v.tn;
        const read=()=>Object.fromEntries(Object.entries(inputs).map(([k,e])=>[k,e.valueAsNumber]));
        const describe=()=>{
            for(const old of dlg.querySelectorAll("tr.current"))old.classList.remove("current");
            tr.classList.add("current");$(".artery-description").textContent=v.label+" · "+geometrySummary(v.kind,read());
        };
        tr.onfocusin=tr.oninput=tr.onclick=describe;
        for(const k of keys){
            const cell=tr.insertCell();
            if(!(k in v.params)){cell.textContent="—";continue;}
            const e=document.createElement("input");inputs[k]=e;
            e.type="number";e.step=k==="M"?"1":"any";e.value=e.defaultValue=v.params[k];
            e.setAttribute("aria-label",v.label+" "+k);cell.append(e);
        }
        return {v,tr,read,describe};
    });
    rows[0].describe();
    $('input[type=search]').oninput=e=>{
        e.stopPropagation();
        for(const {v,tr} of rows)tr.hidden=!v.label.toLowerCase().includes(e.target.value.trim().toLowerCase());
    };
    function draft(){
        const next=structuredClone(node);
        rows.forEach(({read},i)=>Object.assign(next.params.config.network[i],read()));
        inspectNetwork(next,settings,catalog);
        return next;
    }
    $("#tree-reset").onclick=()=>{
        for(const e of dlg.querySelectorAll("tbody input"))e.value=e.defaultValue;
        rows[0].describe();invalidate();
    };
    $("#tree-commit").onclick=()=>{
        try{apply(draft());dlg.close();}catch(e){msg.textContent=e.message;msg.scrollIntoView({block:"nearest"});}
    };
    $("#tree-time").value=settings.duration_s;
    async function readFile(e){
        const f=e.target.files[0];e.target.value="";
        if(!f||f.size>1048576)throw Error("文件须小于 1 MiB");
        return f.text();
    }
    const ports=[...info.terminals].map(([name,p])=>{
        const field=document.createElement("fieldset"),v=info.vessels.find(v=>v.id===p.node);
        field.innerHTML="<legend></legend><select aria-label='波形单位'></select> <button>预览波形</button><textarea rows='4' spellcheck='false'></textarea><input type='file' accept='.csv,.txt'>";
        const legend=field.querySelector("legend"),select=field.querySelector("select"),data=field.querySelector("textarea");
        legend.textContent=name+" · "+v.label+(p.port==="in"?" 入口":" 出口");
        data.setAttribute("aria-label",name+" 波形");
        for(const u of Object.keys(units))select.add(new Option((units[u][0]==="flow"?"流量 ":"压力 ")+u,u));
        const baseline=v.params.Pinit??v.params.Pd;
        data.value="time_s,value\n0,"+baseline+"\n"+settings.duration_s+","+baseline;
        field.querySelector("input").onchange=async e=>{
            try{data.value=await readFile(e);invalidate();}catch(err){msg.textContent=err.message;}
        };
        const wave=()=>{
            const [kind,scale]=units[select.value];
            try{return {node:Number(name.slice(1)),kind,samples:samples(data.value,$("#tree-time").valueAsNumber,scale)};}
            catch(err){throw Error(name+" · "+err.message);}
        };
        field.querySelector("button").onclick=()=>{
            try{openFigure({title:legend.textContent,xlabel:"时间 (s)",ylabel:select.value,series:[{name,p:wave().samples.map(([t,v])=>[t,v/units[select.value][1]])}]});}
            catch(e){msg.textContent=e.message;}
        };
        $(".artery-ports").append(field);
        return {name,select,data,wave};
    });
    function request(){
        const duration=$("#tree-time").valueAsNumber,steps=$("#tree-steps").valueAsNumber;
        if(!(duration>0&&duration<=60&&Number.isInteger(steps)&&steps>=1&&steps<=10000&&steps*ports.length<=100000))throw Error("时长限 0–60 s，区间数 1–10000，总计最多 10 万个端口采样");
        const config={blood:{rho:settings.rho,mu:settings.mu,sigma:.5},solver:{Period:60/settings.hr,Ccfl:settings.cfl,couplingConservativeJunctions:true},network:draft().params.config.network};
        const body={config,duration,steps,waves:ports.map(p=>p.wave())};
        if(JSON.stringify(body).length>1048576)throw Error("方案超过 1 MiB，请减少采样");
        return body;
    }
    $("#tree-save").onclick=()=>{
        try{download(JSON.stringify(request()),node.id+"-waves.json");}catch(e){msg.textContent=e.message;}
    };
    $("#tree-load").onchange=async e=>{
        try{
            const a=JSON.parse(await readFile(e));
            const expected=draft().params.config.network;
            if(JSON.stringify(a.config.network)!==JSON.stringify(expected)||a.waves.length!==ports.length||
                JSON.stringify(a.config.blood)!==JSON.stringify({rho:settings.rho,mu:settings.mu,sigma:.5})||
                JSON.stringify(a.config.solver)!==JSON.stringify({Period:60/settings.hr,Ccfl:settings.cfl,couplingConservativeJunctions:true})||
                !(a.duration>0&&a.duration<=60&&Number.isInteger(a.steps)&&a.steps>=1&&a.steps<=10000&&a.steps*ports.length<=100000))throw Error("方案与当前草稿或全局设置不一致");
            const loaded=ports.map(({name})=>{
                const w=a.waves.find(x=>"n"+x.node===name);
                if(!w||!["pressure","flow"].includes(w.kind))throw Error("端口不匹配");
                const text=w.samples.map(pair=>pair.join(",")).join("\n");
                samples(text,a.duration,1);return [w.kind==="pressure"?"Pa":"m³/s",text];
            });
            ports.forEach(({data,select},i)=>{[select.value,data.value]=loaded[i];});
            $("#tree-time").value=a.duration;$("#tree-steps").value=a.steps;invalidate();
            msg.textContent="已载入波形，使用 SI 单位。";
        }catch(err){msg.textContent=err.message;}
    };
    $("#tree-solve").onclick=async()=>{
        invalidate();
        const trace=beginRun("1D 波形",node.id+" · "+ports.length+" 个外端口");
        const controls=[...dlg.querySelectorAll("button,input,textarea,select")].slice(1);
        try{
            const body=request();controls.forEach(e=>e.disabled=true);msg.textContent="原生求解中…";
            const {csv,summary}=await post("/api/multiscale/tree-wave",body);
            if(!dlg.open||JSON.stringify(body)!==JSON.stringify(request())){
                trace.finish("试算窗口已关闭或草稿已变更，未展示结果",true);return;
            }
            if(!summary||summary.intervals!==body.steps||summary.ports?.length!==ports.length)
                throw Error("缺少端口统计，请核对工作台与运行时版本");
            const [header,...lines]=csv.trim().split(/\r?\n/),cols=header.split(","),values=lines.map(s=>s.split(",").map(Number));
            const peak=summary.peak_abs_interval_residual_m3;
            showSummary(out,node.id,body,csv,summary);
            msg.textContent="完成 "+values.length+" 个区间 · 最大区间容积余差 "+peak.toExponential(3)+" m³ · 图中时间为区间中点，压力和流量为区间均值";
            trace.finish(msg.textContent);
            const save=document.createElement("button");save.textContent="端口 CSV";save.onclick=()=>download(csv,node.id+"-ports.csv");out.append(save);
            for(const [offset,title] of [[3,"压力 (Pa)"],[4,"流量 (m³/s)"]]){
                const series=[];
                for(let j=offset;j<cols.length;j+=2)series.push({name:cols[j].split("_")[0],p:values.map(r=>[(r[0]+r[1])/2,r[j]])});
                for(let i=0;i<series.length;i+=32){
                    const b=document.createElement("button");b.textContent=title+(series.length>32?" · "+(i/32+1):"");
                    b.onclick=()=>openFigure({title:node.id+" · "+title,xlabel:"时间 (s)",ylabel:title,series:series.slice(i,i+32)});out.append(b);
                }
            }
        }catch(e){out.replaceChildren();trace.error(e);msg.textContent=e.message;}finally{controls.forEach(e=>e.disabled=false);}
    };
    $("button").onclick=()=>dlg.close();dlg.onclose=()=>dlg.remove();document.body.append(dlg);dlg.showModal();
}
