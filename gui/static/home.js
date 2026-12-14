import {routes,classifyDocument,queueProject,capabilityRows} from "./home_router.js";
import {restore as restoreZero} from "./project.js";
import {restoreGraph} from "./multiscale_model.js";
import {restoreWorkspace} from "./workspace_layout.js";
const $=id=>document.getElementById(id);
let chosen=null,checking=false;
const label=state=>state===true?"已配置":state===false?"未配置":"状态未知";
const by=(rows,id)=>rows.find(r=>r.id===id);
function drawCapabilities(rows){
    const body=$("capability-rows");body.replaceChildren();
    for(const r of rows){
        const tr=document.createElement("tr");tr.dataset.capability=r.id;
        const name=document.createElement("td"),state=document.createElement("td");name.textContent=r.label;state.textContent=label(r.state);
        state.className=r.state===true?"state-ready":r.state===false?"state-missing":"state-unknown";tr.append(name,state);body.append(tr);
    }
    $("card-zero").textContent="周期求解："+label(by(rows,"zero").state);
    $("card-transient").textContent="瞬态求解："+label(by(rows,"transient").state);
    $("card-mixed").textContent="联合求解："+label(by(rows,"mixed").state)+" · 编译："+label(by(rows,"compiler").state);
}
async function get(path){
    const c=new AbortController(),timer=setTimeout(()=>c.abort(),5000);
    try{const r=await fetch(path,{signal:c.signal,cache:"no-store"});if(!r.ok)throw Error("本机服务请求失败");return await r.json();}
    finally{clearTimeout(timer);}
}
async function refresh(){
    if(checking)return;checking=true;$("refresh-capabilities").disabled=true;
    drawCapabilities(capabilityRows({}));$("capability-status").textContent="检查本地服务…";
    try{
        const results=await Promise.allSettled(["/api/examples","/api/transient","/api/multiscale"].map(get));
        const [zero,transient,mixed]=results.map(r=>r.status==="fulfilled"?r.value:null);
        const rows=capabilityRows({zero,transient,mixed});drawCapabilities(rows);
        $("capability-status").textContent=rows.some(r=>r.state===null)?"部分能力状态未知，请重新检查或查看运行终端。":"本地能力检查完成（未执行求解）。";
    }finally{checking=false;$("refresh-capabilities").disabled=false;}
}
$("refresh-capabilities").onclick=refresh;
$("home-file").onchange=async()=>{
    const f=$("home-file").files[0];chosen=null;$("file-open").disabled=true;
    if(!f){$("file-status").textContent="请选择文件。";return;}
    $("file-status").textContent="读取本地文件…";$("home-file").disabled=true;
    try{
        if(f.size>16*1024*1024)throw Error("文件超过16 MiB，请直接使用目标工具的导入入口。");
        const doc=JSON.parse(await f.text()),route=classifyDocument(doc);
        if(route.direct){
            if(f.size>(route.target==="mixed"?1024*1024:2*1024*1024))throw Error("工程文件超过目标工作台限制");
            if(route.target==="zero")restoreZero(JSON.stringify(doc));
            else{
                const catalog=await get("/multiscale-catalog.json");
                restoreWorkspace(doc,g=>restoreGraph(g,catalog));
            }
        }
        chosen={doc,route};$("file-status").textContent=route.label+" · "+(route.direct?"结构检查通过；打开后仍由编辑器校验。":route.guide);
        $("file-open").textContent=route.direct?"打开工程":"打开对应工具";$("file-open").disabled=false;
    }catch(e){$("file-status").textContent=e.message;}finally{$("home-file").disabled=false;}
};
$("file-open").onclick=()=>{
    if(!chosen)return;const {doc,route}=chosen;
    try{
        if(route.direct&&route.target==="zero"&&!window.confirm("打开此工程将更新 0D 自动暂存草稿。原暂存工程可在新工作台撤销恢复；是否继续？"))return;
        const url=route.direct?queueProject(sessionStorage,doc):routes[route.target];
        location.assign(url);
    }catch(e){$("file-status").textContent="无法打开工程："+e.message+"；原始文件保持不变。";}
};
refresh();
