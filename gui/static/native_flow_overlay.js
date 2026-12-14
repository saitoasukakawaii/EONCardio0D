// Exact 1D external port identity, not a flow allocation over graph wires.
import {mixedGroups,nativeGroupMapping,endpointKey} from "./coupling_visualization.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const num=(x)=>{require(typeof x==="string"&&x.trim()!==""&&Number.isFinite(Number(x)),"无效原生交换样本");return Number(x);};
const identity=(j,d,p)=>JSON.stringify([j,String(d),String(p)]);
export function nativeTerminalPorts(graph,catalog,manifest){
    const groups=mixedGroups(graph,catalog),mapping=nativeGroupMapping(graph,catalog,manifest,groups);
    const native=new Map();
    for(const j of manifest.junctions)for(const p of j.ports){
        const d=manifest.domains[p.model];if(d.dimension!=="1d")continue;
        const node=d.ports[p.port],hits=[];
        for(const v of d.config.network){
            if(v.sn===node&&v.inlet==="external")hits.push([v.label,"in"]);
            if(v.tn===node&&v.outletType==="external")hits.push([v.label,"out"]);
        }
        require(hits.length===1,"原生 1D 端口身份不唯一");
        const key=JSON.stringify([j.name,...hits[0]]);
        require(!native.has(key),"原生 1D 端口重复");
        native.set(key,{junction:j.name,domain:p.model,port:p.port,vessel:hits[0][0],end:hits[0][1]});
    }
    const nodes=new Map(graph.nodes.map(n=>[n.id,n])),out=[],seen=new Set();
    for(const g of groups)for(const p of g.endpoints){
        const n=nodes.get(p.node);if(catalog[n.type].dimension!=="1d")continue;
        let label=n.id,end=p.port;
        if(n.type==="Network1D"){
            const id=Number(p.port.slice(1)),hits=[];
            for(const v of n.params.config.network){if(v.sn===id)hits.push([n.id+"__"+v.label,"in"]);if(v.tn===id)hits.push([n.id+"__"+v.label,"out"]);}
            require(hits.length===1,"封装血管端口身份不唯一");[label,end]=hits[0];
        }
        const k=JSON.stringify([mapping.get(g.key),label,end]),hit=native.get(k);
        require(hit&&!seen.has(k),"画布端口与本次原生 manifest 不一致");seen.add(k);
        out.push({...hit,endpoint:{...p},key:endpointKey(p),nativeKey:identity(hit.junction,hit.domain,hit.port)});
    }
    require(seen.size===native.size&&out.length>0,"原生端口映射不完整");
    return out.sort((a,b)=>a.key.localeCompare(b.key));
}
export function transientPortFrames(ports,rows,audit=null){
    const by=new Map(ports.map(p=>[p.nativeKey,p.key])),frames=new Map();
    for(const r of rows){
        const p=by.get(identity(r.junction,r.domain,r.port));if(!p)continue;
        const t0=num(r.t0_s),t1=num(r.t1_s),volume=num(r.inward_volume_m3),q=volume/(t1-t0)*1e6;
        require(t1>t0&&Number.isFinite(q),"无效原生宏步流量");
        const k=JSON.stringify([t0,t1]);
        if(!frames.has(k))frames.set(k,{t0,t1,values:new Map()});
        const f=frames.get(k);require(!f.values.has(p),"重复原生交换端口");f.values.set(p,q);
    }
    const result=[...frames.values()].sort((a,b)=>a.t0-b.t0);
    require(result.length>0&&result.every((f,i)=>f.values.size===ports.length&&(!i||f.t0===result[i-1].t1)),"原生交换记录不完整或不连续");
    if(audit)require(result.length===audit.accepted_steps&&result[0].t0===audit.t0_s&&result.at(-1).t1===audit.t1_s,"端口区间未覆盖全部接受宏步");
    return result;
}
export function periodicPortFrames(ports,periodic){
    const channels=new Map();
    for(const p of ports){
        const key="q_d"+p.domain+"_p"+p.port;
        const hits=periodic.channels.filter(c=>c.channel===key&&c.kind==="interface_inward_flow_m3_s"&&String(c.domain)===String(p.domain)&&c.junction===p.junction&&c.object===p.junction+" / port "+p.port);
        require(hits.length===1,"周期原生端口通道身份不唯一");
        channels.set(p.key,key);
    }
    let prev=0;
    const frames=periodic.last.map(r=>{
        const t1=num(r.phase_s),values=new Map();
        require(t1>prev,"周期原生相位不递增");
        for(const [p,key] of channels){const q=num(r[key])*1e6;require(Number.isFinite(q),"无效周期端口流量");values.set(p,q);}
        const f={t0:prev,t1,values};prev=t1;return f;
    });
    require(frames.length>0,"无周期末拍端口记录");
    if(periodic.period_s!==undefined)require(Number.isFinite(periodic.period_s)&&Math.abs(prev-periodic.period_s)<=1e-12*Math.max(1,periodic.period_s),"周期末拍相位未覆盖完整心搏");
    return frames;
}
export function arrowDirection(q,side){
    require(Number.isFinite(q)&&(side===1||side===-1),"无效流向");
    return q===0?0:(q>0?-side:side);
}
export function createNativeFlowOverlay({redraw,onEnable}){
    const $=id=>document.getElementById(id);
    let ports=[],frames=[],mode="",converged=null,timer=null,jobId=null,synchronized=false;
    const enabled=()=>frames.length>0&&$("flow-overlay-enable").checked;
    function stop(){if(timer!==null){clearInterval(timer);timer=null;}$("flow-overlay-play").textContent="播放端口流向";}
    function clear(){releaseSync();stop();ports=[];frames=[];mode="";converged=null;jobId=null;$("flow-overlay").hidden=true;$("flow-overlay-enable").checked=false;$("flow-overlay-table").replaceChildren();$("flow-overlay-status").textContent="";}
    function unavailable(message){clear();$("flow-overlay").hidden=false;$("flow-overlay-enable").disabled=true;$("flow-overlay-frame").disabled=true;$("flow-overlay-play").disabled=true;$("flow-overlay-status").textContent=message;redraw();}
    function configure(graph,catalog,manifest,{rows,periodic,audit,id}){
        clear();
        try{
            ports=nativeTerminalPorts(graph,catalog,manifest);
            frames=periodic?periodicPortFrames(ports,periodic):transientPortFrames(ports,rows??[],audit);
            mode=periodic?"periodic":"transient";converged=periodic?.converged??null;jobId=id??periodic?.id??null;
            $("flow-overlay").hidden=false;$("flow-overlay-enable").disabled=false;$("flow-overlay-frame").disabled=false;
            $("flow-overlay-frame").max=frames.length-1;$("flow-overlay-frame").value=0;
            $("flow-overlay-play").disabled=frames.length<2;update();
        }catch(e){unavailable("端口流向不可用："+e.message);}
    }
    function current(){return enabled()?frames[Number($("flow-overlay-frame").value)]??null:null;}
    function values(){return current()?.values??new Map();}
    function update(){
        const f=frames[Number($("flow-overlay-frame").value)],root=$("flow-overlay-table");root.replaceChildren();
        if(!f){redraw();return;}
        $("flow-overlay-status").textContent=(mode==="periodic"?(converged?"收敛末拍":"未收敛末拍，仅诊断")+" · 相位区间 ":"已接受宏步 ")+f.t0.toPrecision(6)+"–"+f.t1.toPrecision(6)+" s · "+ports.length+" 个原生 1D 端口；正值净入所属域。";
        for(const p of ports){
            const tr=document.createElement("tr"),q=f.values.get(p.key);
            for(const v of [p.endpoint.node+":"+p.endpoint.port,p.junction,q.toPrecision(6),q>0?"净入":q<0?"净出":"零交换"]){const td=document.createElement("td");td.textContent=v;tr.append(td);}root.append(tr);
        }
        redraw();
    }
    $("flow-overlay-enable").onchange=()=>{if(!enabled())stop();else onEnable?.();redraw();};
    $("flow-overlay-frame").oninput=update;
    $("flow-overlay-play").onclick=()=>{
        if(timer!==null){stop();return;}if(frames.length<2)return;
        $("flow-overlay-enable").checked=true;onEnable?.();update();$("flow-overlay-play").textContent="暂停";
        timer=setInterval(()=>{$("flow-overlay-frame").value=(Number($("flow-overlay-frame").value)+1)%frames.length;update();},200);
    };
    function showSync(index){
        if(!Number.isInteger(index)||index<0||index>=frames.length)throw Error("无效同步端口帧");
        stop();synchronized=true;$("flow-overlay-enable").checked=true;$("flow-overlay-enable").disabled=true;
        $("flow-overlay-frame").disabled=true;$("flow-overlay-play").disabled=true;$("flow-overlay-frame").value=index;update();
    }
    function releaseSync(){
        if(!synchronized)return;stop();synchronized=false;$("flow-overlay-enable").checked=false;
        $("flow-overlay-enable").disabled=!frames.length;$("flow-overlay-frame").disabled=!frames.length;$("flow-overlay-play").disabled=frames.length<2;redraw();
    }
    function timeline(){return frames.length?{id:jobId,mode,converged,intervals:frames}:null;}
    return {configure,clear,unavailable,values,stop,timeline,showSync,releaseSync};
}
