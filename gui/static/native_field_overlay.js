// Native cell fields mapped to exact graph vessel identities. No interpolated samples.
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
const number=v=>typeof v==="number"&&Number.isFinite(v)?v:typeof v==="string"&&v.trim()!==""&&Number.isFinite(Number(v))?Number(v):null;
const key=(domain,vessel)=>JSON.stringify([String(domain),vessel]);
const units={pressure_pa:{scale:1/133.322387415,unit:"mmHg",name:"原生静态压力"},flow_m3_s:{scale:1e6,unit:"mL/s",name:"原生有符号流量"},area_m2:{scale:1e6,unit:"mm²",name:"原生截面积"}};
const flags={pressure_pa:1,flow_m3_s:2,area_m2:4};
export function mapFieldVessels(graph,catalog,manifest){
    const expected=new Map();
    for(const n of graph.nodes){
        if(catalog[n.type]?.dimension!=="1d")continue;
        const vessels=n.type==="Network1D"?n.params.config.network.map(v=>({label:n.id+"__"+v.label,inner:v.label})): [{label:n.id,inner:null}];
        for(const v of vessels){check(!expected.has(v.label),"血管标签冲突");expected.set(v.label,{node:n.id,inner:v.inner});}
    }
    const result=new Map(),seen=new Set();
    check(Array.isArray(manifest?.domains),"缺少本次原生 manifest");
    for(const [domain,d] of manifest.domains.entries()){
        if(d.dimension!=="1d")continue;
        for(const v of d.config.network){
            const e=expected.get(v.label);
            check(e&&!seen.has(v.label)&&Number.isInteger(v.M)&&v.M>=2&&v.M<=4000&&Number.isFinite(v.L)&&v.L>0,"原生血管标签或网格不一致");
            seen.add(v.label);
            const id=key(domain,v.label);
            result.set(id,{id,domain:String(domain),vessel:v.label,node:e.node,inner:e.inner,M:v.M,L:v.L,x:new Float64Array(v.M).fill(NaN)});
        }
    }
    check(seen.size===expected.size&&seen.size>0,"原生血管映射不完整");
    return result;
}
export function nativeFieldFrames(graph,catalog,manifest,{fields=[],periodic=null,id}){
    const vessels=mapFieldVessels(graph,catalog,manifest),frames=new Map();
    const frame=t=>{check(t!==null&&t>=0,"无效原生采样时间");if(!frames.has(t))frames.set(t,new Map());return frames.get(t);};
    function slot(v,t){
        const f=frame(t);
        if(!f.has(v.id))f.set(v.id,{pressure_pa:new Float64Array(v.M).fill(NaN),flow_m3_s:new Float64Array(v.M).fill(NaN),area_m2:new Float64Array(v.M).fill(NaN),seen:new Uint8Array(v.M)});
        return f.get(v.id);
    }
    function cell(v,c,x){
        check(v&&Number.isInteger(c)&&c>=0&&c<v.M&&x!==null&&x>=0&&x<=v.L,"无效原生单元身份或坐标");
        check(Number.isNaN(v.x[c])||v.x[c]===x,"同一原生单元坐标改变");v.x[c]=x;
    }
    if(periodic){
        const used=new Set();
        for(const c of periodic.channels){
            if(!Object.hasOwn(units,c.kind)||c.cell===""||/_prev_a_\d+$/.test(c.channel))continue;
            const v=vessels.get(key(c.domain,c.object)),i=number(c.cell),x=number(c.x_m);
            cell(v,i,x);
            const flag=flags[c.kind],k=JSON.stringify([v.id,i,c.kind]);
            check(!used.has(k),"重复周期原生单元通道");used.add(k);
            for(const r of periodic.last){
                const s=slot(v,number(r.phase_s));check(!(s.seen[i]&flag),"重复原生相位");
                s.seen[i]|=flag;const value=number(r[c.channel]);s[c.kind][i]=value===null||c.kind==="area_m2"&&value<=0?NaN:value;
            }
        }
    }else{
        for(const r of fields){
            const v=vessels.get(key(r.domain,r.vessel)),i=number(r.cell),x=number(r.x_m);
            cell(v,i,x);const s=slot(v,number(r.time_s));check(!s.seen[i],"重复原生单元样本");s.seen[i]=7;
            for(const q of Object.keys(units)){const value=number(r[q]);s[q][i]=value===null||q==="area_m2"&&value<=0?NaN:value;}
        }
    }
    const times=[...frames.keys()].sort((a,b)=>a-b);
    check(times.length>0,"没有原生空间样本");
    const ranges={};
    for(const q of Object.keys(units))ranges[q]={min:Infinity,max:-Infinity};
    for(const v of vessels.values())check(v.x.every((x,i)=>Number.isFinite(x)&&(!i||x>v.x[i-1])),"原生网格坐标缺失或不递增");
    for(const t of times){
        const f=frames.get(t);check(f.size===vessels.size,"采样帧缺少血管");
        for(const [k,s] of f){
            check(s.seen.every(v=>v===7),"采样帧缺少压力、流量或面积单元通道");
            delete s.seen;
            for(const q of Object.keys(units))for(const value of s[q])if(Number.isFinite(value)){
                ranges[q].min=Math.min(ranges[q].min,value);ranges[q].max=Math.max(ranges[q].max,value);
            }
        }
    }
    if(Number.isFinite(ranges.flow_m3_s.min)){const m=Math.max(Math.abs(ranges.flow_m3_s.min),Math.abs(ranges.flow_m3_s.max));ranges.flow_m3_s={min:-m,max:m};}
    return {id,mode:periodic?"periodic":"transient",converged:periodic?.converged??null,vessels,frames,times,ranges};
}
export function fieldColors(value,range,quantity){
    if(!Number.isFinite(value)||!Number.isFinite(range.min)||!Number.isFinite(range.max))return [168,178,189,255];
    const t=range.max===range.min ? .5 :Math.max(0,Math.min(1,(value-range.min)/(range.max-range.min)));
    const mix=(a,b,w)=>a.map((v,i)=>Math.round(v+(b[i]-v)*w));
    const rgb=quantity==="flow_m3_s"?(t<.5?mix([36,91,156],[244,246,248],t*2):mix([244,246,248],[174,80,43],(t-.5)*2)):quantity==="area_m2"?mix([221,241,231],[22,110,87],t):mix([219,235,249],[25,70,121],t);
    return [...rgb,255];
}
export function drawNativeStrip(canvas,values,range,quantity){
    canvas.width=values.length;canvas.height=1;
    const ctx=canvas.getContext("2d"),pixels=ctx.createImageData(values.length,1);
    for(const [i,v] of values.entries())pixels.data.set(fieldColors(v,range,quantity),4*i);
    ctx.putImageData(pixels,0,0);
}
export function nativeJointProfile(data,vesselId,time){
    const v=data?.vessels.get(vesselId),values=data?.frames.get(time)?.get(vesselId);
    check(v&&values,"无同一原生血管/时刻的空间剖面");
    const rows=Array.from(v.x,(x,i)=>({cell:i,x_m:x,...Object.fromEntries(Object.keys(units).map(q=>[q,Number.isFinite(values[q][i])?values[q][i]:null]))}));
    return {schema_version:1,format:"eon-native-joint-profile",job_id:data.id,mode:data.mode,converged:data.converged,t_s:time,
        domain:v.domain,vessel:v.vessel,graph_node:v.node,inner_vessel:v.inner,
        scope:"same committed native cell samples; static pressure; no spatial interpolation",
        fixed_ranges_si:Object.fromEntries(Object.keys(units).map(q=>[q,Number.isFinite(data.ranges[q].min)?data.ranges[q]:null])),rows};
}
export function createFieldOverlay({redraw,onEnable,download}){
    const $=id=>document.getElementById(id);
    let data=null,timer=null,synchronized=false;
    const panel=$("field-overlay"),quantity=$("field-overlay-quantity"),select=$("field-overlay-vessel"),frame=$("field-overlay-frame"),enabled=$("field-overlay-enable");
    function stop(){if(timer!==null){clearInterval(timer);timer=null;}$("field-overlay-play").textContent="播放原生场";}
    function clear(){releaseSync();stop();data=null;enabled.checked=false;panel.hidden=true;select.replaceChildren();$("field-overlay-status").textContent="";$("field-overlay-strip").width=1;$("field-joint").hidden=true;$("field-joint-export").disabled=true;redraw();}
    function current(){
        if(!data||!enabled.checked)return null;
        const t=data.times[Number(frame.value)],q=quantity.value,range=data.ranges[q];
        if(!Number.isFinite(range?.min)||!Number.isFinite(range?.max))return null;
        return {data,t,q,range,frame:data.frames.get(t),selected:data.vessels.get(select.value)};
    }
    function paint(){
        if(!data)return;
        const t=data.times[Number(frame.value)],q=quantity.value,v=data.vessels.get(select.value),range=data.ranges[q],unit=units[q],values=data.frames.get(t)?.get(v?.id)?.[q];
        const readable=x=>(x*unit.scale).toPrecision(6);
        $("field-overlay-scale").textContent=Number.isFinite(range.min)?readable(range.min)+" — "+readable(range.max)+" "+unit.unit+"（全时段固定）":"无有效原生数值";
        $("field-overlay-legend").className=q==="flow_m3_s"?"field-diverging":q==="area_m2"?"field-area":"field-sequential";
        $("field-overlay-status").textContent=(data.mode==="periodic"?(data.converged?"收敛末拍":"未收敛末拍 · 仅诊断")+" · phase ":"原生采样 t=")+t.toPrecision(6)+" s · "+unit.name+" · "+(v?v.vessel+" [域 "+v.domain+"] · "+v.M+" 个单元":"");
        if(values){
            drawNativeStrip($("field-overlay-strip"),values,range,q);
            let min=Infinity,max=-Infinity,missing=0;
            for(const x of values){if(!Number.isFinite(x)){missing++;continue;}min=Math.min(min,x);max=Math.max(max,x);}
            $("field-overlay-range").textContent=(Number.isFinite(min)?readable(min)+" — "+readable(max)+" "+unit.unit:"无有效值")+" · x="+v.x[0].toPrecision(5)+"–"+v.x.at(-1).toPrecision(5)+" m · 缺失单元 "+missing;
        }
        paintJoint();redraw();
    }
    function paintJoint(){
        const panel=$("field-joint"),v=data?.vessels.get(select.value),t=data?.times[Number(frame.value)];
        panel.hidden=!v||!$("field-joint-enable").checked;$("field-joint-export").disabled=panel.hidden;
        if(panel.hidden)return;
        const profile=nativeJointProfile(data,v.id,t),values=data.frames.get(t).get(v.id),cellSelect=$("field-joint-cell");
        if(cellSelect.dataset.vessel!==v.id||cellSelect.options.length!==v.M){
            cellSelect.replaceChildren();cellSelect.dataset.vessel=v.id;
            profile.rows.forEach(r=>cellSelect.append(new Option("cell "+r.cell+" · x="+r.x_m.toPrecision(6)+" m",String(r.cell))));
        }
        const row=profile.rows[Number(cellSelect.value)];$("field-joint-values").replaceChildren();
        for(const q of Object.keys(units)){
            const unit=units[q],range=data.ranges[q],canvas=$("joint-strip-"+q);
            drawNativeStrip(canvas,values[q],range,q);
            $("joint-scale-"+q).textContent=Number.isFinite(range.min)?(range.min*unit.scale).toPrecision(6)+" — "+(range.max*unit.scale).toPrecision(6)+" "+unit.unit:"无有效值";
            const tr=document.createElement("tr");
            for(const val of [unit.name,row[q]===null?"缺失":(row[q]*unit.scale).toPrecision(7),unit.unit]){const td=document.createElement("td");td.textContent=val;tr.append(td);}
            $("field-joint-values").append(tr);
        }
        $("field-joint-time").textContent=(data.mode==="periodic"?(data.converged?"收敛末拍":"未收敛末拍 · 仅诊断")+" · phase=":"t=")+t.toPrecision(7)+" s · "+v.vessel+" [域 "+v.domain+"] · 同一原生单元坐标";
    }
    $("field-joint-enable").onchange=paintJoint;$("field-joint-cell").onchange=paintJoint;
    $("field-joint-export").onclick=()=>{if(data&&$("field-joint-enable").checked)download(nativeJointProfile(data,select.value,data.times[Number(frame.value)]),"native-joint-profile.json");};
    function configure(graph,catalog,manifest,source){
        clear();panel.hidden=false;
        try{
            data=nativeFieldFrames(graph,catalog,manifest,source);
            for(const v of data.vessels.values())select.append(new Option(v.vessel+" [域 "+v.domain+"]",v.id));
            frame.max=data.times.length-1;frame.value=0;frame.disabled=false;enabled.disabled=false;quantity.disabled=false;select.disabled=false;$("field-overlay-play").disabled=data.times.length<2;
            paint();
        }catch(e){data=null;enabled.disabled=true;frame.disabled=true;quantity.disabled=true;select.disabled=true;$("field-overlay-play").disabled=true;$("field-overlay-status").textContent="原生空间场不可用："+e.message;}
    }
    enabled.onchange=()=>{if(!enabled.checked)stop();else onEnable?.();redraw();};quantity.onchange=paint;select.onchange=paint;frame.oninput=paint;
    $("field-overlay-play").onclick=()=>{if(timer!==null){stop();return;}if(!data||data.times.length<2)return;enabled.checked=true;onEnable?.();paint();$("field-overlay-play").textContent="暂停";timer=setInterval(()=>{frame.value=(Number(frame.value)+1)%data.times.length;paint();},200);};
    function showSync(index){
        if(!data||!Number.isInteger(index)||index<0||index>=data.times.length)throw Error("无效同步单元帧");
        stop();synchronized=true;enabled.checked=true;enabled.disabled=true;frame.disabled=true;$("field-overlay-play").disabled=true;frame.value=index;paint();
    }
    function releaseSync(){
        if(!synchronized)return;stop();synchronized=false;enabled.checked=false;
        enabled.disabled=!data;frame.disabled=!data;$("field-overlay-play").disabled=!data||data.times.length<2;redraw();
    }
    function timeline(){return data?{id:data.id,mode:data.mode,converged:data.converged,times:data.times}:null;}
    return {configure,clear,stop,current,timeline,showSync,releaseSync};
}
