// Local pressure-velocity wave analysis on synchronized committed native samples.
// Parker (2009), doi:10.1007/s11517-009-0439-y; constant local rho*c approximation.
import {compareProbes} from "./probe_workbench.js";

const check=(ok,message)=>{if(!ok)throw Error(message);};
const finite=(...xs)=>xs.every(Number.isFinite);
const positive=x=>Number.isFinite(x)&&x>0;
const quantities=["pressure_pa","flow_m3_s","area_m2"];

export function nativeWaveInput(data,probe,manifest){
    const g=data?.groups.get(probe?.group),loc=g?.locations.get(probe?.cell);
    check(g?.source==="1d"&&loc&&quantities.every(k=>loc.channels.has(k)),"请选择含原生 P、Q、A 的同一 1D 位置");
    check(/^\d+$/.test(g.domain),"无效原生域编号");
    const domain=manifest?.domains?.[Number(g.domain)],cfg=domain?.config;
    check(domain?.dimension==="1d"&&Array.isArray(cfg?.network)&&cfg.network.filter(v=>v.label===g.name).length===1,"不能从本次原生 manifest 唯一确认血管");
    const rho=cfg.blood?.rho;
    check(positive(rho),"缺少本次原生 manifest 的有效血液密度");
    const [p,q,a]=quantities.map(k=>compareProbes(data,[probe],k).series[0].rows);
    check(p.length===q.length&&p.length===a.length&&p.every((r,i)=>r.t===q[i].t&&r.t===a[i].t),"原生压力、流量和面积的时间网格不一致");
    const samples=p.map((r,i)=>{const area=a[i].value_si,flow=q[i].value_si;
        check(positive(area)&&finite(r.t,r.value_si,flow),"原生面积须为正且所有样本有限");
        const velocity=flow/area;check(finite(velocity),"平均轴向速度非有限");
        return {t:r.t,pressure_pa:r.value_si,flow_m3_s:flow,area_m2:area,velocity_m_s:velocity};
    });
    return {job_id:data.id,mode:data.mode,converged:data.converged,domain:g.domain,vessel:g.name,cell:loc.cell,x_m:loc.x,rho_kg_m3:rho,samples};
}

export function analyzeLocalWaves(input,{waveSpeed,source,start,end}){
    check(input&&positive(input.rho_kg_m3)&&positive(waveSpeed),"血液密度和局部波速必须为有限正值");
    check(typeof source==="string"&&source.trim().length>0&&source.length<=256,"请输入局部波速来源（最多256字符）");
    check(finite(start,end)&&start<end,"请输入有效分析时间窗口");
    const raw=input.samples;
    check(Array.isArray(raw)&&raw.length>=3&&raw.every((s,i)=>finite(s.t,s.pressure_pa,s.flow_m3_s,s.velocity_m_s)&&positive(s.area_m2)&&(i===0||s.t>raw[i-1].t)),"缺少严格递增的有限 P、Q、A 样本");
    check(start>=raw[0].t&&end<=raw.at(-1).t,"时间窗口超出原生记录");
    const rows=raw.filter(r=>r.t>=start&&r.t<=end);
    check(rows.length>=3,"窗口内至少需要3个原生采样点");
    const z=input.rho_kg_m3*waveSpeed;check(positive(z),"无效特征阻抗 rho*c");
    const p0=rows[0].pressure_pa,u0=rows[0].velocity_m_s;
    const samples=[],intervals=[];
    let minF=0,maxF=0,minB=0,maxB=0,maxPClosure=0,maxUClosure=0,maxIClosure=0;
    for(const s of rows){
        const p=s.pressure_pa-p0,u=s.velocity_m_s-u0,zu=z*u;
        const pf=.5*(p+zu),pb=.5*(p-zu),uf=pf/z,ub=-pb/z;
        check(finite(p,u,pf,pb,uf,ub),"压力/速度波分解非有限");
        samples.push({...s,pressure_change_pa:p,forward_pressure_change_pa:pf,backward_pressure_change_pa:pb,
            velocity_change_m_s:u,forward_velocity_change_m_s:uf,backward_velocity_change_m_s:ub});
        minF=Math.min(minF,pf);maxF=Math.max(maxF,pf);minB=Math.min(minB,pb);maxB=Math.max(maxB,pb);
        maxPClosure=Math.max(maxPClosure,Math.abs((pf+pb)-p));
        maxUClosure=Math.max(maxUClosure,Math.abs((uf+ub)-u));
    }
    function kind(dp,tol){return Math.abs(dp)<=tol?"none":dp>0?"compression":"decompression";}
    for(let i=1;i<rows.length;i++){
        const a=rows[i-1],b=rows[i],dt=b.t-a.t;
        const dp=b.pressure_pa-a.pressure_pa,du=b.velocity_m_s-a.velocity_m_s;
        const pf=.5*(dp+z*du),pb=.5*(dp-z*du),uf=pf/z,ub=-pb/z;
        const net=dp*du,forward=pf*uf,backward=pb*ub;
        const rateNet=(dp/dt)*(du/dt),rateF=(pf/dt)*(uf/dt),rateB=(pb/dt)*(ub/dt);
        check(positive(dt)&&finite(pf,pb,uf,ub,net,forward,backward,rateNet,rateF,rateB),"波强非有限；检查采样间隔及局部波速");
        const tol=32*Number.EPSILON*Math.max(1,Math.abs(dp),Math.abs(z*du));
        maxIClosure=Math.max(maxIClosure,Math.abs((rateF+rateB)-rateNet));
        intervals.push({t:a.t+dt/2,t0_s:a.t,t1_s:b.t,dt_s:dt,dP_pa:dp,dU_m_s:du,
            dP_forward_pa:pf,dP_backward_pa:pb,dU_forward_m_s:uf,dU_backward_m_s:ub,
            intensity_net_w_m2:net,intensity_forward_w_m2:forward,intensity_backward_w_m2:backward,
            rate_net_w_m2_s2:rateNet,rate_forward_w_m2_s2:rateF,rate_backward_w_m2_s2:rateB,
            forward_kind:kind(pf,tol),backward_kind:kind(pb,tol)});
    }
    const forwardRange=maxF-minF,backwardRange=maxB-minB;
    const tol=64*Number.EPSILON*Math.max(1,forwardRange,backwardRange);
    const ratio=forwardRange>tol?backwardRange/forwardRange:null;
    check(finite(forwardRange,backwardRange,maxPClosure,maxUClosure,maxIClosure)&&(ratio===null||finite(ratio)),"非有限波形诊断");
    return {schema_version:1,method:"constant_local_pressure_velocity_characteristic",diagnostic_only:true,
        job_id:input.job_id,mode:input.mode,converged:input.converged,probe:{domain:input.domain,vessel:input.vessel,cell:input.cell,x_m:input.x_m},
        rho_kg_m3:input.rho_kg_m3,wave_speed_m_s:waveSpeed,wave_speed_source:source.trim(),impedance_pa_s_m:z,
        requested_window_s:[start,end],sample_window_s:[rows[0].t,rows.at(-1).t],baseline:{pressure_pa:p0,velocity_m_s:u0},
        time_convention:"native_sample_time_and_interval_midpoint",units:{pressure:"Pa",velocity:"m/s",intensity:"W/m^2",rate_intensity:"W/m^2/s^2"},
        summary:{forward_pressure_range_pa:forwardRange,backward_pressure_range_pa:backwardRange,backward_forward_pressure_range_ratio:ratio,
            max_pressure_closure_pa:maxPClosure,max_velocity_closure_m_s:maxUClosure,max_rate_intensity_closure_w_m2_s2:maxIClosure},
        samples,intervals};
}

export function createWaveWorkbench({plot,stop}){
    const $=id=>document.getElementById(id),panel=$("wave-workbench"),group=$("wave-group"),cell=$("wave-cell");
    let dataset=null,manifest=null,input=null,report=null;
    const message=s=>{$("wave-status").textContent=s;};
    const option=(value,label)=>{const o=document.createElement("option");o.value=value;o.textContent=label;return o;};
    const fields=["wave-speed","wave-speed-source","wave-start","wave-end","wave-rate-kind"];
    function clearReport(){
        report=null;$("wave-export").disabled=true;$("wave-pressure-plot").replaceChildren();$("wave-intensity-plot").replaceChildren();
        $("wave-summary").textContent="";
    }
    function invalidate(){
        dataset=null;manifest=null;input=null;clearReport();panel.hidden=true;group.replaceChildren();cell.replaceChildren();$("wave-run").disabled=true;message("");
    }
    function chooseCell(){
        clearReport();input=null;$("wave-run").disabled=true;$("wave-density").textContent="";
        $("wave-speed").value="";$("wave-speed-source").value="";
        try{
            if(!dataset||!manifest||!cell.options.length)return;
            input=nativeWaveInput(dataset,{group:group.value,cell:cell.value},manifest);
            $("wave-density").textContent=input.rho_kg_m3+" kg/m³ · 来自本次原生 manifest";
            $("wave-start").value=input.samples[0].t;$("wave-end").value=input.samples.at(-1).t;
            $("wave-run").disabled=false;
            message(input.mode==="periodic"?(input.converged?"原生收敛末拍相位":"原生未收敛末拍，仅供诊断"):"原生固定时长采样；P、Q、A 同位置同步");
        }catch(e){message(e.message);}
    }
    function chooseGroup(){
        cell.replaceChildren();const g=dataset?.groups.get(group.value);
        if(g)for(const loc of [...g.locations.values()].sort((a,b)=>Number(a.cell)-Number(b.cell))){
            if(quantities.every(k=>loc.channels.has(k)))cell.append(option(loc.cell,"cell "+loc.cell+" · x="+loc.x.toPrecision(5)+" m"));
        }
        chooseCell();
    }
    function configure(data,compiled){
        invalidate();dataset=data;manifest=compiled;if(!data)return;
        panel.hidden=false;
        if(!manifest){message("本次原生 manifest 不可用，无法确认血液密度和探针身份。");return;}
        for(const g of data.groups.values())if(g.source==="1d"&&[...g.locations.values()].some(l=>quantities.every(k=>l.channels.has(k))))group.append(option(g.id,g.name+" [域 "+g.domain+"]"));
        if(!group.options.length){message("没有可用的原生 1D P/Q/A 探针。");return;}chooseGroup();
    }
    group.onchange=chooseGroup;cell.onchange=chooseCell;
    for(const id of fields)$(id).oninput=()=>{clearReport();message("分析设置已修改，请重新计算。");};
    $("wave-run").onclick=()=>{
        if(!input)return;clearReport();stop();
        try{
            const r=analyzeLocalWaves(input,{waveSpeed:$("wave-speed").valueAsNumber,source:$("wave-speed-source").value,start:$("wave-start").valueAsNumber,end:$("wave-end").valueAsNumber});
            const p=[["总压力变化","pressure_change_pa"],["前向 ΔP","forward_pressure_change_pa"],["后向 ΔP","backward_pressure_change_pa"]];
            const rate=$("wave-rate-kind").value==="rate",suffix=rate?"rate_":"intensity_",unit=rate?"W/m²/s²":"W/m²",keyEnd=rate?"_w_m2_s2":"_w_m2";
            plot(p.map(([name,k])=>({name,rows:r.samples.map(s=>({t:s.t,value:s[k]/133.322387415}))})),"t","value","局部压力扰动 (mmHg) · 窗口首样本为零","wave-pressure-plot");
            plot([["净波强","net"],["前向波强","forward"],["后向波强","backward"]].map(([name,k])=>({name,rows:r.intervals.map(s=>({t:s.t,value:s[suffix+k+keyEnd]}))})),"t","value","原生区间中点 · "+unit,"wave-intensity-plot");
            report=r;$("wave-export").disabled=false;
            const s=r.summary,f=x=>x.toExponential(4);
            $("wave-summary").textContent="波速 "+r.wave_speed_m_s+" m/s · "+r.samples.length+" 个样本 · 后向/前向压力波动幅度比 "+(s.backward_forward_pressure_range_ratio===null?"未定义":s.backward_forward_pressure_range_ratio.toPrecision(5))+"（非分叉反射系数）\n压力重建最大差 "+f(s.max_pressure_closure_pa)+" Pa · 速度重建最大差 "+f(s.max_velocity_closure_m_s)+" m/s · 归一化波强重建最大差 "+f(s.max_rate_intensity_closure_w_m2_s2)+" W/m²/s²";
            message((r.mode==="periodic"&&!r.converged?"未收敛末拍；":"")+"探索性局部常波速分解完成，非文献或临床验证。");
        }catch(e){message(e.message);}
    };
    $("wave-export").onclick=()=>{
        if(!report)return;
        const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
        const a=document.createElement("a");a.href=url;a.download="native-local-wave-analysis.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    return {configure,invalidate};
}
