import {logEvent,logJob} from "./run_logs.js";
import {verifyNetworkFiles,buildMedicalGraph,NETWORK_BYTES} from "./medical_network.js";
import {restoreGraph} from "./multiscale_model.js";
import {queueProject} from "./home_router.js";
const $=id=>document.getElementById(id);
const decode=raw=>JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
const digest=async raw=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),b=>b.toString(16).padStart(2,"0")).join("");
async function request(path,body=null){
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
    try{
        const r=await fetch(path,{cache:"no-store",signal:controller.signal,...(body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})}),data=await r.json();
        if(!r.ok)throw Error(data.error??"本机请求失败");return data;
    }finally{clearTimeout(timer);}
}
const meshPath="/api/suite/medical-mesh",select=$("med-mesh-select");
let state=null,pending=false,refreshing=false,unknown=false,timer=null;
function selected(){return state?.jobs.find(j=>j.id===select.value);}
function meshRender(){
    const old=select.value;select.replaceChildren(new Option("选择已登记医学几何",""));
    for(const j of state?.jobs??[])select.append(new Option(j.label,j.id));
    if([...select.options].some(o=>o.value===old))select.value=old;
    const job=selected(),last=job?.last,blocked=pending||refreshing||unknown||!!state?.active||!state?.available||!job;
    if(job&&last)logJob("医学网格",{id:job.id,state:last.ok?"completed":"failed",stage:last.action,error:last.error});
    select.disabled=pending||refreshing||!!state?.active;
    $("med-mesh-refresh").disabled=pending||refreshing;
    for(const a of ["check-source","build","recheck"])$("med-mesh-"+a).disabled=blocked||(a==="build"&&(!last?.ok||last.action!=="check-source"||last.output_exists));
    $("med-mesh-status").textContent=unknown?"HTTP 状态未确认；只读取服务，不自动重发。":state?.active?"原生操作进行中："+state.active.action:
        !state?.available?(state?.configuration_error??"未启用可信医学网格登记表。"):last?.ok?"原生 "+last.action+" 完成；不代表 FSI/临床验收。":last?"操作未通过："+last.error:"先核对原始几何，再显式生成新网格。";
    $("med-mesh-result").textContent=job?JSON.stringify({approved_manifest_sha256:job.manifest_sha256,last},null,2):"";
}
async function meshRefresh(){
    if(pending||refreshing)return;refreshing=true;meshRender();
    try{state=await request(meshPath);unknown=false;}catch(e){logEvent("医学网格",e,"error");unknown=true;}
    finally{refreshing=false;meshRender();}
    if(timer)clearTimeout(timer);timer=null;if(state?.active||unknown)timer=setTimeout(meshRefresh,2000);
}
async function meshAction(action){
    const j=selected();if(!j||$("med-mesh-"+action).disabled)return;
    if(action==="build"&&!window.confirm("使用原生 medical-build 生成已登记的新网格？原始医学包："+j.manifest_sha256+"；不运行 CFD/FSI，不覆盖原文件。"))return;
    logEvent("医学网格",action,"info",j.id);
    pending=true;meshRender();
    try{await request(meshPath,{job_id:j.id,action,manifest_sha256:j.manifest_sha256});}catch(e){logEvent("医学网格",e,"error");unknown=true;}
    finally{pending=false;await meshRefresh();}
}
select.onchange=meshRender;$("med-mesh-refresh").onclick=meshRefresh;
for(const a of ["check-source","build","recheck"])$("med-mesh-"+a).onclick=()=>meshAction(a);
meshRefresh();

let ticket=0,verified=null,candidate=null,compiled=null,working=false;
const msg=s=>{$("med-network-status").textContent=s;};
function invalidate(){candidate=null;compiled=null;$("med-network-preview").textContent="";buttons();}
function buttons(){
    $("med-network-build").disabled=working||!verified;
    $("med-network-compile").disabled=working||!candidate;
    $("med-network-download").disabled=working||!candidate;
    $("med-network-open").disabled=working||!compiled;
}
$("med-network-files").onchange=async()=>{
    const seq=++ticket;verified=null;invalidate();working=true;buttons();
    try{
        const files=[...$("med-network-files").files];
        if(!files.length||files.length>3||files.reduce((n,f)=>n+f.size,0)>NETWORK_BYTES)throw Error("请选择限额内的完整网络包目录");
        const entries=[],roots=new Set();
        for(const f of files){const parts=f.webkitRelativePath.split("/");if(parts.length!==2||!parts[0])throw Error("网络包必须为单层目录");roots.add(parts[0]);entries.push({path:parts[1],bytes:new Uint8Array(await f.arrayBuffer())});}
        if(roots.size!==1)throw Error("不可混合多个网络包");
        const v=await verifyNetworkFiles(entries,{digest,decode});if(seq!==ticket)return;verified=v;
        msg("已核对原始网络包文件摘要；"+v.network.branches.length+" 条原始分支。尚未转换或求解。");
    }catch(e){if(seq===ticket)msg(e.message);}
    finally{if(seq===ticket){working=false;buttons();}}
};
$("med-network-options").oninput=()=>{ticket++;working=false;invalidate();msg(verified?"显式设置已修改，请重新预览。":"先选择网络目录。");};
$("med-network-build").onclick=async()=>{
    if(!verified||working)return;
    const seq=++ticket,input=verified,optionsText=$("med-network-options").value;invalidate();working=true;buttons();
    try{
        const options=JSON.parse(optionsText),built=buildMedicalGraph(input.network,options),catalog=await request("/multiscale-catalog.json");
        const graph=restoreGraph(built.graph,catalog);if(seq!==ticket)return;
        candidate={...built,graph,source_manifest_sha256:input.manifest_sha256,source_network_sha256:input.network_sha256,options};
        $("med-network-preview").textContent=JSON.stringify({segments:built.segments.length,total_cells:built.total_cells,modules:graph.nodes.length,scope:built.scope},null,2);
        msg("本地原生候选结构检查通过，尚未原生预编译。");
    }catch(e){if(seq===ticket)msg(e.message);}
    finally{if(seq===ticket){working=false;buttons();}}
};
$("med-network-compile").onclick=async()=>{
    if(!candidate||working)return;const seq=++ticket,old=candidate;compiled=null;working=true;buttons();
    try{
        const response=await request("/api/multiscale/compile",{graph:old.graph});
        if(response.manifest?.version!==1||!Array.isArray(response.manifest.domains)||!Array.isArray(response.manifest.junctions)||!response.manifest.junctions.length)throw Error("原生编译收据无效");
        if(seq!==ticket)return;compiled={candidate:old,manifest:response.manifest};
        msg("原生拓扑预编译通过；未运行求解，仍需数值验证。");
    }catch(e){if(seq===ticket)msg(e.message);}
    finally{if(seq===ticket){working=false;buttons();}}
};
function download(data,name){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"})),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$("med-network-download").onclick=()=>{
    if(!candidate||working)return;
    download({format:"eon-medical-reduced-network-candidate",schema_version:1,...candidate,native_precompile:compiled?.manifest??null},"medical-native-candidate.json");
};
$("med-network-open").onclick=()=>{
    if(!compiled||working)return;
    if(!window.confirm("仅交接已预编译的降阶图形工程；原医学网络及转换收据须另外保存。不会自动求解。"))return;
    try{location.assign(queueProject(sessionStorage,compiled.candidate.graph));}catch(e){msg(e.message);}
};
buttons();
