// Domain-qualified probes of committed native results. No synthetic samples or phase shifts.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const number=v=>typeof v==="number"&&Number.isFinite(v)?v:typeof v==="string"&&v.trim()!==""&&Number.isFinite(Number(v))?Number(v):null;
const quantityInfo={pressure_pa:[1/133.322387415,"mmHg","压力"],flow_m3_s:[1e6,"mL/s","流量"],area_m2:[1e6,"mm²","截面积"],volume_m3:[1e6,"mL","容积"]};
export const probeQuantities=quantityInfo;
const key=(...parts)=>JSON.stringify(parts);
export function createProbeDataset({fields=[],lumped=[],periodic=null,id}){
    const groups=new Map();
    function group(source,domain,name){
        const id=key(source,String(domain),name);
        if(!groups.has(id))groups.set(id,{id,source,domain:String(domain),name,locations:new Map()});
        return groups.get(id);
    }
    function location(g,cell,x){
        const id=String(cell);
        if(!g.locations.has(id))g.locations.set(id,{id,cell:id,x,channels:new Map()});
        const loc=g.locations.get(id);
        require(loc.x===x,"原生探针空间坐标不一致");
        return loc;
    }
    if(periodic){
        for(const c of periodic.channels){
            if(!Object.hasOwn(quantityInfo,c.kind)||c.domain===""||/_prev_a_\d+$/.test(c.channel))continue;
            const source=c.cell===""?"0d":"1d",x=source==="1d"?number(c.x_m):null;
            if(source==="1d"&&(x===null||!/^\d+$/.test(c.cell)))continue;
            const loc=location(group(source,c.domain,c.object),c.cell,x);
            require(!loc.channels.has(c.kind),"重复原生周期通道");
            loc.channels.set(c.kind,{channel:c.channel});
        }
    }else{
        for(const r of fields){
            const x=number(r.x_m);
            if(x===null||!/^\d+$/.test(r.cell))continue;
            const loc=location(group("1d",r.domain,r.vessel),r.cell,x);
            if(!loc.channels.size)for(const q of ["pressure_pa","flow_m3_s","area_m2"])loc.channels.set(q,{rows:[]});
            // Store references to original records; do not duplicate values.
            loc.channels.get("pressure_pa").rows.push(r);
            loc.channels.get("flow_m3_s").rows.push(r);
            loc.channels.get("area_m2").rows.push(r);
        }
        for(const r of lumped){
            if(!Object.hasOwn(quantityInfo,r.quantity))continue;
            const loc=location(group("0d",r.domain,r.name),"",null);
            if(!loc.channels.has(r.quantity))loc.channels.set(r.quantity,{rows:[]});
            loc.channels.get(r.quantity).rows.push(r);
        }
    }
    return {id,mode:periodic?"periodic":"transient",converged:periodic?periodic.converged:null,groups,periodic};
}
export function compareProbes(data,probes,quantity){
    require(data&&Object.hasOwn(quantityInfo,quantity),"无效波形物理量");
    require(probes.length>=1&&probes.length<=4,"请选择 1–4 个探针");
    const [scale,unit,title]=quantityInfo[quantity],seen=new Set(),series=[];
    for(const p of probes){
        const g=data.groups.get(p.group),loc=g?.locations.get(p.cell),channel=loc?.channels.get(quantity),uid=key(p.group,p.cell);
        require(g&&loc&&channel&&!seen.has(uid),"探针重复或无对应原生通道");seen.add(uid);
        const rows=(data.periodic?data.periodic.last:channel.rows).map(r=>{
            const t=number(data.periodic?r.phase_s:r.time_s),v=number(data.periodic?r[channel.channel]:g.source==="1d"?r[quantity]:r.value_si);
            require(t!==null&&v!==null&&Number.isFinite(v*scale),"原生波形存在缺失或非有限样本");
            return {t,value_si:v,value:v*scale};
        }).sort((a,b)=>a.t-b.t);
        require(rows.length>=2&&rows.every((r,i)=>i===0||r.t>rows[i-1].t),"原生波形不足或存在重复时间");
        const name=g.name+" [域 "+g.domain+"]"+(g.source==="1d"?" / cell "+loc.cell:"");
        series.push({name,source:g.source,domain:g.domain,object:g.name,cell:loc.cell,x_m:loc.x,rows});
    }
    const times=series[0].rows.map(r=>r.t);
    require(series.every(s=>s.rows.length===times.length&&s.rows.every((r,i)=>r.t===times[i])),"探针原生时间网格不一致；不插值、不自动对齐");
    return {schema_version:1,job_id:data.id,mode:data.mode,converged:data.converged,quantity,unit,title,series};
}
// Explicit same-vessel pressure foot estimate, only in a user-chosen rising-wave window.
// Linear interpolation locates the selected 20% crossing; this is not a validated clinical PWV.
export function localPwv(report,start,end,fraction=.2){
    require(report?.quantity==="pressure_pa"&&report.series.length===2,"PWV 需要两个压力探针");
    require(Number.isFinite(start)&&Number.isFinite(end)&&end>start&&fraction===.2,"请输入有效的单次上升波时间窗口");
    let [a,b]=report.series;
    require(a.source==="1d"&&b.source==="1d"&&a.domain===b.domain&&a.object===b.object&&Number.isFinite(a.x_m)&&Number.isFinite(b.x_m)&&a.x_m!==b.x_m,"PWV 仅支持同一原生血管上的两个不同位置");
    if(a.x_m>b.x_m)[a,b]=[b,a];
    function crossing(s){
        const raw=s.rows;
        require(start>=raw[0].t&&end<=raw.at(-1).t,"时间窗口超出原生记录");
        const r=raw.filter(p=>p.t>=start&&p.t<=end);
        require(r.length>=4,"每个探针至少需要 4 个窗口内原生样本");
        let min=Infinity,max=-Infinity;for(const p of r){min=Math.min(min,p.value_si);max=Math.max(max,p.value_si);}
        require(max-min>1e-6&&r[0].value_si<min+fraction*(max-min),"窗口须从阈值以下开始且存在有效上升波");
        const threshold=min+fraction*(max-min),hits=[];
        for(let i=1;i<r.length;i++)if(r[i-1].value_si<threshold&&r[i].value_si>=threshold){
            const l=r[i-1],h=r[i];hits.push({time:l.t+(threshold-l.value_si)/(h.value_si-l.value_si)*(h.t-l.t),bracket_s:h.t-l.t,threshold_pa:threshold});
        }
        require(hits.length===1,"窗口内没有唯一向上阈值穿越");
        return hits[0];
    }
    const upstream=crossing(a),downstream=crossing(b),delay=downstream.time-upstream.time,distance=b.x_m-a.x_m;
    require(delay>0,"未检测到正向传播延迟；不报告负值或无穷 PWV");
    require(delay>Math.max(upstream.bracket_s,downstream.bracket_s),"延迟不大于原生采样间隔，不能可靠分辨");
    const speed=distance/delay;require(Number.isFinite(speed),"PWV 非有限");
    return {method:"local_20_percent_upcrossing",distance_m:distance,delay_s:delay,pwv_m_s:speed,upstream,downstream,window_s:[start,end],diagnostic_only:true};
}

export function createProbeWorkbench({plot,stop}){
    const $=id=>document.getElementById(id),panel=$("probe-workbench");
    let data=null,selected=[],lastReport=null;
    const group=$("probe-group"),cell=$("probe-cell"),quantity=$("probe-quantity"),msg=$("probe-status");
    const text=(id,s)=>{$(id).textContent=s;};
    const make=(tag,s)=>{const e=document.createElement(tag);if(s!==undefined)e.textContent=s;return e;};
    function options(select,values,preferred){
        select.replaceChildren();for(const [value,label] of values){const o=make("option",label);o.value=value;select.append(o);}
        if([...select.options].some(o=>o.value===preferred))select.value=preferred;
    }
    function clearReport(){
        lastReport=null;$("probe-plot").replaceChildren();$("probe-export").disabled=true;$("pwv-calculate").disabled=true;text("pwv-status","");
    }
    function groupOptions(){
        const q=quantity.value,prev=group.value;
        options(group,[...data.groups.values()].filter(g=>[...g.locations.values()].some(l=>l.channels.has(q))).map(g=>[g.id,(g.source==="1d"?"1D · ":"0D · ")+g.name+" [域 "+g.domain+"]"]),prev);
        cellOptions();
    }
    function cellOptions(){
        const g=data?.groups.get(group.value),q=quantity.value,prev=cell.value;
        const locations=g?[...g.locations.values()].filter(l=>l.channels.has(q)):[];
        locations.sort((a,b)=>Number(a.cell)-Number(b.cell));
        options(cell,locations.map(l=>[l.cell,g.source==="1d"?"cell "+l.cell+" · x="+l.x.toPrecision(5)+" m":"原生节点 / 支路"]),prev);
        $("probe-add").disabled=!locations.length||selected.length>=4;
    }
    function render(){
        const root=$("probe-selected");root.replaceChildren();
        for(const [i,p] of selected.entries()){
            const g=data.groups.get(p.group),l=g.locations.get(p.cell);
            const row=make("div");row.className="probe-row";
            const label=make("span",g.name+" [域 "+g.domain+"]"+(g.source==="1d"?" · cell "+l.cell+" · x="+l.x.toPrecision(5)+" m":""));
            const b=make("button","移除");b.type="button";b.setAttribute("aria-label","移除探针 "+(i+1));b.onclick=()=>{selected.splice(i,1);clearReport();render();};
            const swatch=make("span",String(i+1));swatch.className="probe-index probe-index-"+i;row.append(swatch,label,b);root.append(row);
        }
        $("probe-compare").disabled=!selected.length;
        $("probe-add").disabled=selected.length>=4||!cell.options.length;
    }
    function draw(){
        clearReport();stop();
        try{
            const report=compareProbes(data,selected,quantity.value);
            plot(report.series.map((s,i)=>({name:"探针 "+String(i+1),rows:s.rows})),"t","value",report.title+" ("+report.unit+") · 同步原生波形");
            lastReport=report;$("probe-export").disabled=false;
            const times=report.series[0].rows;
            msg.textContent=report.series.length+" 个探针 · "+times.length+" 个原生同步样本 · "+(report.mode==="periodic"?(report.converged?"收敛末拍":"未收敛末拍，仅诊断"):"固定时长原生时间轴")+"；未做插值或自动移相。";
            const s=report.series;
            $("pwv-calculate").disabled=report.quantity!=="pressure_pa"||s.length!==2||s.some(x=>x.source!=="1d")||s[0].domain!==s[1].domain||s[0].object!==s[1].object;
            $("pwv-start").value=times[0].t;$("pwv-end").value=times.at(-1).t;
        }catch(e){msg.textContent=e.message;}
    }
    function invalidate(){
        data=null;selected=[];clearReport();panel.hidden=true;$("probe-selected").replaceChildren();msg.textContent="";
    }
    function configure(source){
        invalidate();
        try{
            data=createProbeDataset(source);
            if(!data.groups.size)return;
            panel.hidden=false;groupOptions();render();
            msg.textContent=data.mode==="periodic"?"末拍原生相位；未收敛结果只作诊断。":"选择最多四个原生探针。";
        }catch(e){panel.hidden=false;msg.textContent=e.message;}
    }
    quantity.onchange=()=>{if(!data)return;selected=[];clearReport();groupOptions();render();msg.textContent="请选择相同物理量的原生探针。";};
    group.onchange=cellOptions;
    $("probe-add").onclick=()=>{
        if(!data||!cell.options.length||selected.length>=4)return;
        if(selected.some(p=>p.group===group.value&&p.cell===cell.value)){msg.textContent="该探针已选中。";return;}
        selected.push({group:group.value,cell:cell.value});clearReport();render();msg.textContent="已选择 "+selected.length+" 个探针。";
    };
    $("probe-compare").onclick=draw;
    $("probe-export").onclick=()=>{
        if(!lastReport)return;
        const url=URL.createObjectURL(new Blob([JSON.stringify(lastReport,null,2)],{type:"application/json"}));
        const a=make("a");a.href=url;a.download="native-probe-comparison.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    for(const id of ["pwv-start","pwv-end"])$(id).oninput=()=>text("pwv-status","");
    $("pwv-calculate").onclick=()=>{
        try{
            if(!lastReport)throw Error("先比较压力波形");
            const r=localPwv(lastReport,$("pwv-start").valueAsNumber,$("pwv-end").valueAsNumber);
            text("pwv-status","局部诊断 PWV "+r.pwv_m_s.toPrecision(5)+" m/s · Δx="+r.distance_m.toPrecision(5)+" m · Δt="+r.delay_s.toPrecision(5)+" s；仅 20% 上升阈值法，未完成文献/临床验收。");
        }catch(e){text("pwv-status",e.message);}
    };
    return {invalidate,configure,dataset:()=>data};
}
