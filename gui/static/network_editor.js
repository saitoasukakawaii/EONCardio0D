// Mirror the supported native compiler subset; the compiler remains authoritative.
import {requireConservativeJunctions,historicalJunctionsReadOnly,restoreHistoricalGraph} from "./multiscale_model.js";
export function requireValid(ok,message){if(!ok)throw Error(message);}

export function validName(s){return typeof s==="string"&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(s)&&!s.startsWith("EON_");}

export function object(v){return v!==null&&typeof v==="object"&&!Array.isArray(v);}

export function fieldsOnly(o,keys){return object(o)&&Object.keys(o).every(k=>keys.includes(k));}

export function near(a,b){return Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=1e-12*Math.max(Math.abs(a),Math.abs(b));}

export function validateVesselParams(kind,params,catalog){
    const defaults=catalog[kind]?.defaults;
    requireValid(defaults&&["Vessel1D","TaperedVessel1D","Vein1D"].includes(kind),"不支持的血管本构");
    requireValid(fieldsOnly(params,Object.keys(defaults))&&Object.keys(defaults).every(k=>Object.hasOwn(params,k)),"缺少或包含未知原生血管参数");
    for(const [k,v] of Object.entries(params)){
        requireValid(typeof v==="number"&&Number.isFinite(v)&&(k==="Pd"||v>0),"无效血管参数 "+k);
        if(k==="M")requireValid(Number.isInteger(v)&&v>=2&&v<=4000,"M 必须为 2–4000 的整数");
    }
    return params;
}

function inspectNetworkWithJunctionPolicy(node,settings,catalog,junctionPolicy){
    requireValid(node?.type==="Network1D"&&validName(node.id)&&fieldsOnly(node.params,["config"]),"无效封装血管树");
    const c=node.params.config;
    requireValid(fieldsOnly(c,["project_name","blood","solver","network"]),"不支持的原生网络字段");
    const blood=Object.hasOwn(c,"blood")?c.blood:{},solver=Object.hasOwn(c,"solver")?c.solver:{};
    requireValid(fieldsOnly(blood,["rho","mu","sigma"])&&fieldsOnly(solver,["Period","Ccfl","couplingConservativeJunctions"]),"不支持的全局血液/求解字段");
    junctionPolicy(c);
    const read=(o,k,d)=>Object.hasOwn(o,k)?o[k]:d;
    for(const k of ["rho","mu"])requireValid(near(read(blood,k,settings[k]),settings[k])&&settings[k]>0,"血管树 "+k+" 与全局设置不一致");
    requireValid(read(blood,"sigma",.5)===.5&&settings.hr>0&&settings.cfl>0&&near(read(solver,"Period",60/settings.hr),60/settings.hr)&&near(read(solver,"Ccfl",settings.cfl),settings.cfl),"血管树泊松比、周期或 CFL 与当前原生合同不一致");
    requireValid(Array.isArray(c.network)&&c.network.length>=1&&c.network.length<=256,"无效血管列表");
    const labels=new Set(),byNode=new Map(),vessels=[];
    const add=(j,p)=>{if(!byNode.has(j))byNode.set(j,[]);byNode.get(j).push(p);};
    for(const v of c.network){
        requireValid(object(v)&&validName(v.label)&&!labels.has(v.label),"无效或重复血管标签");labels.add(v.label);
        const id=node.id+"__"+v.label;requireValid(validName(id),"展开后的原生血管 ID 过长或无效");
        const {sn,tn}=v;requireValid([sn,tn].every(j=>Number.isInteger(j)&&j>=1&&j<=2*c.network.length)&&sn!==tn,"无效原生端点");
        let kind="Vessel1D",extra=[];
        if(v.vesselType==="vein"){kind="Vein1D";extra=["vesselType","Pd"];requireValid(read(v,"Pd",0)===0,"静脉 Pd 必须为零");}
        else if(Object.hasOwn(v,"Rp")||Object.hasOwn(v,"Rd")){kind="TaperedVessel1D";extra=["wellBalancedArtery"];requireValid(v.wellBalancedArtery===true,"渐缩动脉必须明确使用平衡重构");}
        else requireValid(!v.wellBalancedArtery,"不支持的重构选项");
        const keys=Object.keys(catalog[kind].defaults);
        requireValid(fieldsOnly(v,["label","sn","tn","inlet","outletType",...extra,...keys]),"血管 "+v.label+" 包含未支持字段");
        const params=Object.fromEntries(keys.map(k=>[k,v[k]]));validateVesselParams(kind,params,catalog);
        vessels.push({id,label:v.label,kind,sn,tn,params});
        add(sn,{node:id,port:"in"});add(tn,{node:id,port:"out"});
    }
    const ids=[...byNode.keys()].sort((a,b)=>a-b);
    requireValid(ids.every((j,i)=>j===i+1),"原生节点编号必须连续");
    const terminals=new Map(),internal=[];
    for(const j of ids){
        const ps=byNode.get(j);
        if(ps.length===1)terminals.set("n"+j,ps[0]);
        else{
            const ins=ps.filter(p=>p.port==="in").length,outs=ps.length-ins;
            requireValid((outs===1&&ins>=1&&ins<=3)||(outs===2&&ins===1),"节点 "+j+" 的原生分叉度数不支持");
            for(const p of ps.slice(1))internal.push({a:ps[0],b:p});
        }
    }
    requireValid(terminals.size>=1&&terminals.size<=64,"原生外部端口数量不支持");
    for(const v of c.network)for(const [k,j] of [["inlet",v.sn],["outletType",v.tn]])requireValid(terminals.has("n"+j)?v[k]==="external":!Object.hasOwn(v,k),"血管 "+v.label+" 的原生边界标记不匹配");
    return {vessels,terminals,internal,nodeIds:ids};
}
export function inspectNetworkForView(node,settings,catalog,legacyView){
    return legacyView?inspectNetworkWithJunctionPolicy(node,settings,catalog,historicalJunctionsReadOnly):inspectNetwork(node,settings,catalog);
}

export function inspectNetwork(node,settings,catalog){
    return inspectNetworkWithJunctionPolicy(node,settings,catalog,requireConservativeJunctions);
}
// Explicit read-only evidence normalization, never used by editable imports.
// Validate every supported field, vessel and topology while preserving the
// original legacy junction choice. Byte/hash checks are performed by its caller.
export function restoreEvidenceGraph(doc,catalog){
    const graph=restoreHistoricalGraph(doc,catalog),legacyNetworks=[];
    for(const node of graph.nodes)if(node.type==="Network1D"){
        inspectNetworkWithJunctionPolicy(node,graph.settings,catalog,historicalJunctionsReadOnly);
        if(historicalJunctionsReadOnly(node.params.config))legacyNetworks.push(node.id);
    }
    return {graph,readOnly:legacyNetworks.length>0,legacyNetworks};
}

export function updateNetworkVessel(node,label,params,settings,catalog){
    const before=inspectNetwork(node,settings,catalog),v=before.vessels.find(v=>v.label===label);
    requireValid(v,"血管标签不存在");validateVesselParams(v.kind,params,catalog);
    const next=JSON.parse(JSON.stringify(node));
    Object.assign(next.params.config.network.find(n=>n.label===label),params);
    inspectNetwork(next,settings,catalog);return next;
}

export function expandNetwork(graph,id,catalog){
    const node=graph.nodes.find(n=>n.id===id),info=inspectNetwork(node,graph.settings,catalog);
    const others=graph.nodes.filter(n=>n.id!==id),names=new Set(others.map(n=>n.id));
    requireValid(others.length+info.vessels.length<=256&&graph.edges.length+info.internal.length<=1024,"展开后超过工程容量");
    requireValid(info.vessels.every(v=>!names.has(v.id)),"展开 ID 与现有模块冲突");
    const occupied=others.map(n=>({x:n.x,y:n.y,w:n.type==="Network1D"?200:165,h:n.type==="Network1D"?1500:90}));
    const expanded=info.vessels.map(v=>{
        let pos=null;
        for(let i=0;i<2000;i++){
            const x=30+(i%10)*210,y=35+Math.floor(i/10)*115;if(x>10000||y>10000)break;
            if(!occupied.some(p=>x<p.x+p.w+12&&x+177>p.x&&y<p.y+p.h+12&&y+102>p.y)){pos={x,y};break;}
        }
        requireValid(pos,"找不到安全的展开布局");occupied.push({...pos,w:165,h:90});return {id:v.id,type:v.kind,params:{...v.params},...pos};
    });
    const map=p=>{if(p.node!==id)return {...p};const a=info.terminals.get(p.port);requireValid(a,"外部连线端口无法映射");return {...a};};
    const result={...graph,nodes:graph.nodes.flatMap(n=>n.id===id?expanded:[n]),edges:[...graph.edges.map(e=>({a:map(e.a),b:map(e.b)})),...info.internal.map(e=>({a:{...e.a},b:{...e.b}}))]};
    const keys=new Set();
    for(const e of result.edges){const k=[e.a.node+":"+e.a.port,e.b.node+":"+e.b.port].sort().join("|");requireValid(e.a.node!==e.b.node&&!keys.has(k),"展开产生重复或自连接");keys.add(k);}
    return result;
}

export function storageAssessment(graph,group){
    const nodes=new Map(graph.nodes.map(n=>[n.id,n])),attached=(group?.endpoints??[]).map(p=>({p,n:nodes.get(p.node)})).filter(x=>x.n);
    const storage=attached.filter(({p,n})=>p.port==="p"&&["C","Chamber","Pressure"].includes(n.type)),initializers=attached.filter(({n})=>n.type==="Junction");
    const out={kind:"branch",message:"通过 0D 支路与 1D 交换压力和流量；支路可为 R、RL、RCR 或 Valve。",pressurePa:null,junctionId:null,mismatchPa:null};
    if(storage.length>1||initializers.length>1)return {...out,kind:"invalid",message:"同一混合接口只允许一个储血/定压节点和一个显式初压 Junction。"};
    if(!storage.length)return out;
    const n=storage[0].n,p=n.params;
    if(n.type==="Pressure")return {...out,kind:"invalid",message:"当前原生接口不支持 Pressure 直接连接 1D；请显式使用真实物理支路，不自动插入阻力。"};
    let elastance;
    if(n.type==="C"){
        if(!(Number.isFinite(p.C)&&p.C>0))return {...out,kind:"invalid",message:"顺应性 C 必须为正。"};elastance=1/p.C;
    }else{
        const hr=graph.settings.hr,T=60/hr,tv=.714*(-.33*T*T+.69*T+.029),ta=.6*tv,tau=(30.2*Math.exp(-hr/81.2)+31.4)*.001;
        if(!(hr>0&&tv>0&&tv<T&&2*ta<T&&ta+.05<T&&p.Ep>0&&p.Ea>0&&["liang_atrium","liang_ventricle"].includes(p.activation)))return {...out,kind:"invalid",message:"Liang 心腔激活时间或弹性参数不满足原生约束。"};
        const age=ta+.05,activation=p.activation==="liang_atrium"?(age<2*ta?.5*(1-Math.cos(Math.PI*age/ta)):0):Math.exp(-(T-tv)/tau);elastance=p.Ep+p.Ea*activation;
    }
    const pressurePa=133.322387415*elastance*(p.Vinit-p.V0);
    if(!(Number.isFinite(pressurePa)&&p.Vinit>0&&Number.isFinite(p.V0)))return {...out,kind:"invalid",message:"无效储血初态。"};
    const j=initializers[0]?.n,mismatchPa=j?j.params.P_pa-pressurePa:null;
    return {...out,kind:"storage",nodeId:n.id,pressurePa,junctionId:j?.id??null,mismatchPa,consistent:mismatchPa===null||Math.abs(mismatchPa)<1e-6,message:n.id+" · "+(n.type==="C"?"直接顺应性储血":"Liang 心腔直接储血")+"；初始压力由储量和弹性确定，不添加虚构阻力。"};
}

export const parameterLabels={L:"L · 长度 (m)",M:"M · 单元数",R0:"R0 · 参考半径 (m)",Rp:"Rp · 近端半径 (m)",Rd:"Rd · 远端半径 (m)",E:"E · 杨氏模量 (Pa)",h0:"h0 · 壁厚 (m)",Pd:"Pd · 参考压力 (Pa)",Pinit:"Pinit · 初始压力 (Pa)"};
export const vesselLaw={Vessel1D:"弹性等径动脉",TaperedVessel1D:"弹性渐缩动脉 · 平衡重构",Vein1D:"非线性弹性静脉"};
export function geometrySummary(kind,p){
    const r=[p.R0??p.Rp,p.R0??p.Rd];
    if(![p.L,p.M,p.h0,...r].every(v=>Number.isFinite(v)&&v>0))return "几何参数无效";
    return vesselLaw[kind]+" · 直径 "+r.map(x=>(2000*x).toPrecision(5)).join(" → ")+" mm · 参考截面积 "+r.map(x=>(Math.PI*x*x*1e6).toPrecision(5)).join(" → ")+" mm² · 名义 L/M = "+(1000*p.L/p.M).toPrecision(5)+" mm · h0 = "+(1000*p.h0).toPrecision(5)+" mm";
}
export function treeLayout(info){
    // Directed reference orientation, not a claim of actual flow direction.
    const incoming=new Map(info.nodeIds.map(j=>[j,0])),next=new Map(info.nodeIds.map(j=>[j,[]]));
    for(const v of info.vessels){incoming.set(v.tn,incoming.get(v.tn)+1);next.get(v.sn).push(v.tn);}
    const level=new Map(info.nodeIds.map(j=>[j,0])),queue=info.nodeIds.filter(j=>incoming.get(j)===0),visited=new Set();
    for(let i=0;i<queue.length;i++){const j=queue[i];visited.add(j);for(const k of next.get(j)){level.set(k,Math.max(level.get(k),level.get(j)+1));incoming.set(k,incoming.get(k)-1);if(incoming.get(k)===0)queue.push(k);}}
    // Networks with cycles retain a readable deterministic grid for residual nodes.
    const columns=new Map(),positions=new Map();let residual=Math.max(0,...level.values())+1;
    for(const j of info.nodeIds){const d=visited.has(j)?level.get(j):residual+Math.floor((j-1)/8);const row=columns.get(d)??0;columns.set(d,row+1);positions.set(j,{x:40+125*d,y:32+64*row});}
    return {positions,width:Math.max(260,...[...positions.values()].map(p=>p.x+75)),height:Math.max(120,...[...positions.values()].map(p=>p.y+38))};
}

export function renderNetworkEditor(container,node,settings,catalog,{selectedLabel,onSelect,onApply,onExpand,disabled=false,legacyView=false}){
    if(legacyView)disabled=true;
    const el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
    const ns="http://www.w3.org/2000/svg",svg=(tag,attrs)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
    const intro=el("p","封装血管树 · 原生端口编号与参考方向；箭头不代表计算流向。");container.append(intro);
    let info;
    try{info=inspectNetworkForView(node,settings,catalog,legacyView);}catch(e){const p=el("p","内部编辑不可用："+e.message+"。原始配置保留，请修复全局设置或重新导入。");p.setAttribute("role","alert");container.append(p);return;}
    const chosen=info.vessels.find(v=>v.label===selectedLabel)??info.vessels[0];
    const layout=treeLayout(info),viewport=el("div");viewport.className="tree-preview";
    const diagram=svg("svg",{width:layout.width,height:layout.height,viewBox:"0 0 "+layout.width+" "+layout.height,role:"img","aria-label":"血管树参考拓扑"});
    const defs=svg("defs",{}),marker=svg("marker",{id:"tree-arrow",viewBox:"0 0 10 10",refX:9,refY:5,markerWidth:5,markerHeight:5,orient:"auto-start-reverse"});marker.append(svg("path",{d:"M0 0L10 5L0 10z",fill:"#556b83"}));defs.append(marker);diagram.append(defs);
    for(const v of info.vessels){
        const a=layout.positions.get(v.sn),b=layout.positions.get(v.tn),dx=b.x-a.x,dy=b.y-a.y,length=Math.hypot(dx,dy)||1;
        const path=svg("line",{x1:a.x+dx/length*10,y1:a.y+dy/length*10,x2:b.x-dx/length*12,y2:b.y-dy/length*12,stroke:v===chosen?"#8b48b5":"#556b83","stroke-width":v===chosen?4:2,"marker-end":"url(#tree-arrow)"});
        const title=svg("title",{});title.textContent=v.label+" · n"+v.sn+" → n"+v.tn;path.append(title);diagram.append(path);
        const label=svg("text",{x:(a.x+b.x)/2,y:(a.y+b.y)/2-7,"text-anchor":"middle","font-size":10,fill:"#273b50"});label.textContent=v.label.length>18?v.label.slice(0,16)+"…":v.label;diagram.append(label);
        for(const part of [path,label]){
            part.style.cursor="pointer";
            part.onclick=()=>{if(!disabled||legacyView)onSelect(v.label);};
        }
    }
    for(const j of info.nodeIds){const p=layout.positions.get(j),terminal=info.terminals.has("n"+j);diagram.append(svg("circle",{cx:p.x,cy:p.y,r:8,fill:terminal?"#fff1eb":"#e3efff",stroke:terminal?"#a75c38":"#557b9b","stroke-width":terminal?2:1}));const text=svg("text",{x:p.x,y:p.y+23,"text-anchor":"middle","font-size":11,fill:"#273b50"});text.textContent="n"+j;diagram.append(text);}
    viewport.append(diagram);container.append(viewport);
    const label=el("label","内部血管"),select=el("select");select.id="tree-vessel";select.disabled=disabled&&!legacyView;
    for(const v of info.vessels){const o=el("option",v.label+" · n"+v.sn+" → n"+v.tn);o.value=v.label;select.append(o);}select.value=chosen.label;select.onchange=()=>onSelect(select.value);label.append(select);container.append(label);
    const heading=el("p",geometrySummary(chosen.kind,chosen.params));heading.id="tree-geometry";container.append(heading);
    const form=el("form");form.id="tree-parameters";
    for(const [k,v] of Object.entries(chosen.params)){
        const l=el("label",parameterLabels[k]??k),input=el("input");input.type="number";input.step=k==="M"?"1":"any";input.value=v;input.required=true;input.name=k;input.dataset.treeParam=k;input.disabled=disabled;l.append(input);form.append(l);
    }
    const feedback=el("p");feedback.id="tree-edit-feedback";feedback.setAttribute("role","status");
    const apply=el("button","应用内部血管参数");apply.id="tree-apply";apply.type="submit";apply.disabled=disabled;form.append(apply);
    form.onsubmit=e=>{e.preventDefault();if(disabled)return;try{const params=Object.fromEntries([...form.querySelectorAll("input")].map(i=>[i.name,i.valueAsNumber]));validateVesselParams(chosen.kind,params,catalog);onApply(chosen.label,params);}catch(err){feedback.textContent=err.message;}};
    container.append(form,feedback);
    const note=el("p","内部参数编辑保留原始连接和边界。展开会把每段血管变成主画布元件，可重新连线；不会自动重封装。请先保存工程备份。");container.append(note);
    const expand=el("button","展开至主画布");expand.id="tree-expand";expand.type="button";expand.disabled=disabled;expand.onclick=()=>{if(!disabled)onExpand();};container.append(expand);
}
