// Match native cell endpoint samples to completed exchange intervals.
// No nearest-neighbor alignment, extrapolation, or interpolation.
import {compareProbes,probeQuantities} from "./probe_workbench.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
export function synchronizedFrames(field,flow){
    require(field&&flow&&typeof field.id==="string"&&field.id!==""&&field.id===flow.id&&field.mode===flow.mode,"原生场和端口记录不属于同一作业与时间语义");
    require(["transient","periodic"].includes(field.mode)&&Array.isArray(field.times)&&field.times.length>0&&Array.isArray(flow.intervals)&&flow.intervals.length>0,"缺少原生同步帧");
    require(field.times.every((t,i)=>Number.isFinite(t)&&t>=0&&(!i||t>field.times[i-1])),"原生单元时刻无效");
    const ends=new Map();
    for(const [i,r] of flow.intervals.entries()){
        require(Number.isFinite(r.t0)&&Number.isFinite(r.t1)&&r.t0>=0&&r.t1>r.t0&&(!i||r.t0===flow.intervals[i-1].t1),"端口区间不完整或不连续");
        ends.set(r.t1,{portIndex:i,t0:r.t0,t1:r.t1});
    }
    const matches=[];
    field.times.forEach((t,fieldIndex)=>{const r=ends.get(t);if(r)matches.push({fieldIndex,t,...r});});
    require(matches.length>0,"没有精确相同的原生采样/区间终点");
    if(field.mode==="periodic"){
        require(field.converged===flow.converged&&matches.length===field.times.length&&matches.length===flow.intervals.length,"周期末拍相位网格或收敛状态不一致");
    }
    return {id:field.id,mode:field.mode,converged:field.converged,matches,fieldCount:field.times.length,portCount:flow.intervals.length};
}
export function exactPointValue(rows,t){
    let lo=0,hi=rows.length;
    while(lo<hi){const mid=(lo+hi)>>>1;if(rows[mid].t<t)lo=mid+1;else hi=mid;}
    return rows[lo]?.t===t?rows[lo].value_si:null;
}
export function createSynchronizedPlayback({field,flow,stopOther}){
    const $=id=>document.getElementById(id),panel=$("sync-results"),toggle=$("sync-enable"),slider=$("sync-frame"),select=$("sync-lumped");
    let sync=null,data=null,tracks=[],timer=null,busy=false,active=false;
    const msg=s=>{$("sync-status").textContent=s;};
    const element=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    function stop(){if(timer!==null){clearInterval(timer);timer=null;}$("sync-play").textContent="播放同步帧";}
    function release(){
        stop();if(active){active=false;field.releaseSync();flow.releaseSync();}
        toggle.checked=false;
    }
    function updateControls(){
        toggle.disabled=busy||!sync;slider.disabled=busy||!sync||!active;
        $("sync-play").disabled=busy||!sync||!active||sync.matches.length<2;select.disabled=busy||!sync;
    }
    function clear(){release();sync=null;data=null;tracks=[];panel.hidden=true;select.replaceChildren();$("sync-table").replaceChildren();msg("");updateControls();}
    function paint(){
        if(!sync)return;
        const r=sync.matches[Number(slider.value)];if(!r)return;
        if(active){field.showSync(r.fieldIndex);flow.showSync(r.portIndex);}
        const context=sync.mode==="periodic"?(sync.converged?"收敛末拍":"未收敛末拍 · 仅诊断")+" · phase ":"固定时长 · t=";
        msg(context+r.t.toPrecision(7)+" s · 单元/0D 瞬时样本；端口平均区间 ["+r.t0.toPrecision(7)+", "+r.t1.toPrecision(7)+"] s · 精确匹配 "+sync.matches.length+"/"+sync.fieldCount+" 个场帧，"+sync.portCount+" 个交换区间。");
        const tbody=$("sync-table");tbody.replaceChildren();
        for(const p of tracks){
            const tr=element("tr"),v=p.rows?exactPointValue(p.rows,r.t):null;
            for(const x of [p.label,p.quantity,v===null?"无同一时刻有效样本":(v*probeQuantities[p.quantity][0]).toPrecision(7),probeQuantities[p.quantity][1]])tr.append(element("td",x));
            tbody.append(tr);
        }
    }
    function chooseTracks(){
        const options=[...select.selectedOptions];
        if(options.length>4){for(const o of options.slice(4))o.selected=false;}
        tracks=[...select.selectedOptions].map(o=>{
            const {group,cell,quantity}=JSON.parse(o.value),label=o.textContent;
            try{return {label,quantity,rows:compareProbes(data,[{group,cell}],quantity).series[0].rows};}
            catch{return {label,quantity,rows:null};}
        });
        paint();
    }
    function configure(dataset){
        clear();panel.hidden=false;
        try{
            sync=synchronizedFrames(field.timeline(),flow.timeline());
            require(dataset?.id===sync.id&&dataset.mode===sync.mode,"0D 探针作业身份不一致");
            data=dataset;
            for(const g of data.groups.values())if(g.source==="0d")for(const loc of g.locations.values())for(const quantity of loc.channels.keys()){
                const o=element("option",g.name+" [域 "+g.domain+"] · "+probeQuantities[quantity][2]);
                o.value=JSON.stringify({group:g.id,cell:loc.cell,quantity});select.append(o);
            }
            if(select.options.length)select.options[0].selected=true;
            slider.max=sync.matches.length-1;slider.value=0;chooseTracks();
        }catch(e){sync=null;data=null;tracks=[];msg("同步播放不可用："+e.message);}
        updateControls();
    }
    toggle.onchange=()=>{
        if(busy||!sync){toggle.checked=false;return;}
        if(toggle.checked){stopOther();active=true;paint();}else release();
        updateControls();
    };
    slider.oninput=paint;select.onchange=chooseTracks;
    $("sync-play").onclick=()=>{
        if(timer!==null){stop();return;}
        if(!active||busy||!sync||sync.matches.length<2)return;
        $("sync-play").textContent="暂停同步帧";
        timer=setInterval(()=>{slider.value=(Number(slider.value)+1)%sync.matches.length;paint();},200);
    };
    return {configure,clear,release,summary:()=>sync?{job_id:sync.id,mode:sync.mode,matched_frames:sync.matches.length,native_field_frames:sync.fieldCount,native_exchange_intervals:sync.portCount,first_sample_s:sync.matches[0].t,last_sample_s:sync.matches.at(-1).t,alignment:"exact endpoint equality; cell/0D point sample vs preceding port interval mean"}:null,setBusy(v){busy=v;if(v)release();updateControls();}};
}
