import {restoreGraph,defaultSettings} from "./multiscale_model.js";
const $=id=>document.getElementById(id), ns="http://www.w3.org/2000/svg";
const fetchJson=async(url,options)=>{const r=await fetch(url,options);const j=await r.json();if(!r.ok)throw Error(j.error||r.status);return j;};
const post=(url,body)=>fetchJson(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
const catalog=await fetchJson("multiscale-catalog.json");
let graph={version:2,nodes:[],edges:[],settings:{...defaultSettings}},selected=null,first=null,job=null,available=false,fieldRows=[],interfaceRows=[];
const status=s=>{$("status").textContent=s;};
const lookup=id=>graph.nodes.find(n=>n.id===id);
const same=(a,b)=>a.node===b.node&&a.port===b.port;
const portEl=p=>[...document.querySelectorAll(".port")].find(b=>b.dataset.node===p.node&&b.dataset.port===p.port);
const style=t=>({"0d":"zero","1d":"one",topology:"topology"})[catalog[t].dimension];
const svg=(tag,attrs)=>{const e=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));return e;};
function invalidate(){if(job)return;fieldRows=[];interfaceRows=[];$("plot").replaceChildren();$("links").replaceChildren();$("plot-controls").hidden=true;}
function edge(a,b){
    if(!a||!b||a.node===b.node||!lookup(a.node)||!lookup(b.node))return;
    if(!catalog[lookup(a.node).type].ports.includes(a.port)||!catalog[lookup(b.node).type].ports.includes(b.port))return;
    if(graph.edges.some(e=>same(a,e.a)&&same(b,e.b)||same(a,e.b)&&same(b,e.a)))return;
    if(graph.edges.length>=1024){status("连线达到上限");return;}
    graph.edges.push({a,b});first=null;invalidate();render();
}
function wires(){
    const layer=$("wires"),box=$("stage").getBoundingClientRect();layer.replaceChildren();
    graph.edges.forEach((e,i)=>{
        const a=portEl(e.a)?.getBoundingClientRect(),b=portEl(e.b)?.getBoundingClientRect();if(!a||!b)return;
        const line=svg("line",{x1:a.left+a.width/2-box.left,y1:a.top+a.height/2-box.top,x2:b.left+b.width/2-box.left,y2:b.top+b.height/2-box.top,class:"edge"});
        line.addEventListener("click",()=>{if(!job){graph.edges.splice(i,1);invalidate();render();}});layer.append(line);
    });
}
function render(){
    $("nodes").replaceChildren();
    $("stage").style.minWidth=Math.max(1050,...graph.nodes.map(n=>n.x+190))+"px";
    $("stage").style.minHeight=Math.max(620,...graph.nodes.map(n=>n.y+100))+"px";
    for(const n of graph.nodes){
        const e=document.createElement("div");e.className="node "+style(n.type)+(selected===n.id?" selected":"");e.style.left=n.x+"px";e.style.top=n.y+"px";
        const b=document.createElement("b"),s=document.createElement("small");b.textContent=n.id;s.textContent=n.type;e.append(b,s);
        e.addEventListener("pointerdown",ev=>{
            if(ev.target.closest("button")||job)return;
            selected=n.id;document.querySelectorAll(".node").forEach(el=>el.classList.toggle("selected",el===e));inspector();
            const a=ev.clientX,b=ev.clientY,x=n.x,y=n.y;
            e.setPointerCapture(ev.pointerId);
            e.onpointermove=m=>{n.x=Math.max(8,Math.min(10000,x+m.clientX-a));n.y=Math.max(8,Math.min(10000,y+m.clientY-b));e.style.left=n.x+"px";e.style.top=n.y+"px";wires();};
            e.onpointerup=e.onpointercancel=()=>{e.onpointermove=null;render();};
        });
        for(const p of catalog[n.type].ports){
            const btn=document.createElement("button"),ep={node:n.id,port:p};
            btn.className="port "+p+(first&&same(first,ep)?" active":"");btn.dataset.node=n.id;btn.dataset.port=p;btn.title=n.id+":"+p;btn.draggable=true;
            btn.addEventListener("dragstart",ev=>{if(job){ev.preventDefault();return;}ev.dataTransfer.setData("application/x-eon-port",JSON.stringify(ep));});
            btn.addEventListener("dragover",ev=>{if(!job)ev.preventDefault();});
            btn.addEventListener("drop",ev=>{ev.stopPropagation();ev.preventDefault();if(job)return;try{edge(JSON.parse(ev.dataTransfer.getData("application/x-eon-port")),ep);}catch{}});
            btn.addEventListener("click",()=>{if(job)return;if(first&&!same(first,ep)){edge(first,ep);first=null;}else first=first?null:ep;render();});
            e.append(btn);
        }
        $("nodes").append(e);
    }wires();inspector();
}
function field(container,k,v,change){
    const label=document.createElement("label");label.textContent=k;let input;
    if(k==="integrator"||k==="activation"){
        input=document.createElement("select");for(const a of k==="integrator"?["backward_euler","rk4"]:["liang_ventricle","liang_atrium"]){const op=document.createElement("option");op.value=a;op.textContent=a;input.append(op);}
    }else{input=document.createElement("input");input.type="number";input.step=k==="M"||k==="field_stride"?"1":"any";}
    input.value=v;input.disabled=!!job;
    input.addEventListener("change",()=>{const val=input.type==="number"?input.valueAsNumber:input.value;if(input.type==="number"&&!Number.isFinite(val)){input.value=v;return;}change(val);invalidate();});
    label.append(input);container.append(label);
}
function inspector(){
    const n=lookup(selected);$("params").replaceChildren();
    if(n)for(const [k,v] of Object.entries(n.params))field($("params"),k,v,x=>n.params[k]=x);
    else $("params").textContent="选择模块";
    $("remove").disabled=!n||!!job;$("settings").replaceChildren();
    for(const [k,v] of Object.entries(graph.settings))field($("settings"),k,v,x=>graph.settings[k]=x);
}
function add(t,x=40,y=40){
    if(job||!Object.hasOwn(catalog,t)||graph.nodes.length>=256)return;
    let k=1;while(lookup(t+k))k++;
    const id=t+k;graph.nodes.push({id,type:t,params:{...catalog[t].defaults},x:Math.max(8,x),y:Math.max(8,y)});selected=id;invalidate();render();
}
for(const [t,d] of Object.entries(catalog)){
    const e=document.createElement("button");e.className="palette-item "+style(t);e.textContent=(d.dimension==="1d"?"1D · ":"")+t;e.draggable=true;
    e.addEventListener("dragstart",ev=>ev.dataTransfer.setData("application/x-eon-module",t));
    e.addEventListener("click",()=>add(t,35+graph.nodes.length%5*170,35+Math.floor(graph.nodes.length/5)*100));$("palette").append(e);
}
$("stage").addEventListener("dragover",e=>e.preventDefault());
$("stage").addEventListener("drop",e=>{e.preventDefault();const t=e.dataTransfer.getData("application/x-eon-module"),b=$("stage").getBoundingClientRect();if(t)add(t,e.clientX-b.left,e.clientY-b.top);});
function restore(d){
    const migrated=d.version===1;
    graph=restoreGraph(d,catalog);selected=null;first=null;invalidate();render();
    if(migrated)status("已将支持的 v1 拓扑迁移为 v2 草稿。旧周期收敛设置不适用于混合时间域；请检查新时间设置后加入 1D 血管。");
}
$("new").onclick=()=>{if(!job)restore({version:2,nodes:[],edges:[]});};
$("example").onclick=async()=>{if(!job)try{restore(await fetchJson("multiscale-example.json"));}catch(e){status(e.message);}};
$("open").onclick=()=>{if(!job)$("file").click();};
$("file").onchange=async()=>{try{const f=$("file").files[0];if(job||!f)return;if(f.size>1048576)throw Error("工程文件超过 1 MiB");restore(JSON.parse(await f.text()));}catch(e){status(e.message);}finally{$("file").value="";}};
$("save").onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(graph,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="multiscale.eon";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$("remove").onclick=()=>{if(job||!selected)return;graph.nodes=graph.nodes.filter(n=>n.id!==selected);graph.edges=graph.edges.filter(e=>e.a.node!==selected&&e.b.node!==selected);first=null;selected=null;invalidate();render();};
function busy(v){$("run").disabled=v||!available;$("cancel").disabled=!v;for(const id of ["new","example","open"])$(id).disabled=v;inspector();}
function parseCSV(raw){const lines=raw.trim().split(/\r?\n/),header=lines.shift().split(",");return lines.filter(Boolean).map(l=>Object.fromEntries(l.split(",").map((v,i)=>[header[i],v])));}
function options(id,values){$(id).replaceChildren();for(const v of new Set(values)){const op=document.createElement("option");op.value=v;op.textContent=v;$(id).append(op);}}
function plot(rows,x,y,title){
    const svgEl=$("plot");svgEl.replaceChildren();
    const p=rows.map(r=>[Number(r[x]),Number(r[y])]).filter(a=>a.every(Number.isFinite));if(!p.length)return;
    let xmin=p[0][0],xmax=xmin,ymin=p[0][1],ymax=ymin;for(const [t,v] of p){xmin=Math.min(xmin,t);xmax=Math.max(xmax,t);ymin=Math.min(ymin,v);ymax=Math.max(ymax,v);}
    if(xmax===xmin)xmax=xmin+1;if(ymin===ymax){ymin-=1e-12;ymax+=1e-12;}
    const coords=p.filter((_,i)=>i%Math.max(1,Math.ceil(p.length/3000))===0||i===p.length-1);
    svgEl.append(svg("path",{d:"M65 18V148H680",stroke:"#8996a5",fill:"none"}),svg("polyline",{points:coords.map(([t,v])=>[65+615*(t-xmin)/(xmax-xmin),148-125*(v-ymin)/(ymax-ymin)].join(",")).join(" "),stroke:"#2467aa","stroke-width":2,fill:"none"}));
    for(const [a,b,t] of [[65,12,title],[3,25,ymax.toPrecision(5)],[3,148,ymin.toPrecision(5)],[65,166,xmin.toPrecision(4)+" s"],[600,166,xmax.toPrecision(4)+" s"]]){const label=svg("text",{x:a,y:b,fill:"#35465b","font-size":11});label.textContent=t;svgEl.append(label);}
}
function fieldPlot(){plot(fieldRows.filter(r=>r.vessel===$("vessel").value&&Number(r.cell)===Number($("cell").value)),"time_s",$("quantity").value,$("vessel").value+" / cell "+$("cell").value);}
for(const id of ["vessel","cell","quantity"])$(id).onchange=fieldPlot;
$("show-interface").onclick=()=>plot(interfaceRows.filter(r=>r.junction===$("junction").value),"time_s","pressure_pa","接口压力 (Pa)");
async function getResults(info){
    $("links").replaceChildren();
    for(const [name,url] of Object.entries(info.files)){
        const link=document.createElement("a");link.href=url;link.download=name;link.textContent=name;$("links").append(link);
    }
    // Bound the interactive parse; full raw files remain downloadable.
    const csv=async name=>{const r=await fetch(info.files[name]);if(!r.ok)throw Error("结果已过期");const raw=await r.text();if(raw.length>8*1024*1024)throw Error("结果过大，请下载 CSV 后处理");return raw;};
    fieldRows=parseCSV(await csv("fields.csv"));interfaceRows=parseCSV(await csv("interfaces.csv"));options("vessel",fieldRows.map(r=>r.vessel));options("junction",interfaceRows.map(r=>r.junction));$("plot-controls").hidden=false;fieldPlot();
}
async function poll(id){
    if(job!==id)return;
    try{
        const d=await fetchJson("/api/multiscale/jobs/"+id);if(job!==id)return;status(d.status+" · "+d.progress+(d.error?"\n"+d.error:""));
        if(["completed","failed","cancelled"].includes(d.status)){
            if(d.status==="completed")try{await getResults(d);}catch(e){status("completed · "+e.message);}
            job=null;busy(false);return;
        }
        setTimeout(()=>poll(id),400);
    }catch(e){status(e.message+"；状态查询重试");if(job===id)setTimeout(()=>poll(id),2000);}
}
$("run").onclick=async()=>{if(job)return;invalidate();job="submitting";busy(true);$("cancel").disabled=true;try{const d=await post("/api/multiscale/jobs",{graph});job=d.id;busy(true);poll(job);}catch(e){status(e.message);job=null;busy(false);}};
$("cancel").onclick=async()=>{if(!job||job==="submitting")return;try{await post("/api/multiscale/jobs/"+job+"/cancel",{});}catch(e){status(e.message);}};
window.addEventListener("resize",wires);
try{const d=await fetchJson("/api/multiscale");available=d.available;status(available?"原生混合求解器已配置":"可编辑工程；原生求解器尚未配置（见 GUI README）");}catch(e){status(e.message);}
restore(await fetchJson("multiscale-example.json"));busy(false);
