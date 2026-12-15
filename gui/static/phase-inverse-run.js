import {logJob,logEvent} from "./run_logs.js";
import {parseJob,LIMIT} from "./phase_inverse_job.js";
const $=id=>document.getElementById(id);
const active=s=>s==="running"||s==="cancelling";
const names={running:"运行中",cancelling:"正在请求取消",converged:"收敛",unconverged:"未收敛诊断",failed:"失败",cancelled:"已取消",interrupted:"中断（不自动重算）",invalid_receipt:"收据无效"};
let session=null,record=null,storageKey="",jobs=[],busy=false,retry=false,refreshing=false;
function message(s){$("status").textContent=s;}
function save(next){
    // Persist before a POST, not after. If storage fails, do not launch.
    sessionStorage.setItem(storageKey,JSON.stringify(next));
    record=next;
}
function controls(){
    const pending=record?.pending===true,hasActive=jobs.some(j=>active(j.state));
    $("submit").disabled=!session||busy||!$("job").files[0]||hasActive||(pending&&!retry);
    $("submit").textContent=pending?"按原 ID 重试同一文件":"检查并启动新作业";
    $("reconnect").disabled=!session||busy||!record;
    $("refresh").disabled=!session||busy||refreshing;
    $("current").textContent=record?("最近原 ID："+record.id+(pending?" · 提交状态待核对":"")):"本标签页未提交作业";
}
async function request(path,options={}){
    const r=await fetch(path,{...options,cache:"no-store",headers:{"X-EON-Session":session.token,...options.headers}});
    if(!r.ok){let msg="HTTP "+r.status;try{msg=(await r.json()).error??msg;}catch{}const e=Error(msg);e.status=r.status;throw e;}
    return r;
}
function cell(tr,value){
    const td=document.createElement("td");td.textContent=String(value??"");tr.append(td);return td;
}
function button(text,fn){
    const b=document.createElement("button");b.type="button";b.textContent=text;b.disabled=busy;b.onclick=fn;return b;
}
function draw(){
    const root=$("jobs");root.replaceChildren();
    for(const j of [...jobs].sort((a,b)=>(b.submitted_at??0)-(a.submitted_at??0))){
        logJob("原生反演",j);
        const tr=document.createElement("tr");cell(tr,j.job_id);cell(tr,j.backend);
        cell(tr,j.submitted_at?new Date(j.submitted_at*1000).toLocaleString():"");
        const state=cell(tr,names[j.state]??j.state);if(j.error)state.title=j.error;
        const actions=cell(tr,"");if(j.state==="running")actions.append(button("请求取消",()=>cancelJob(j.job_id)));
        const files=cell(tr,"");
        for(const name of j.files??[])files.append(button(name,()=>download(j.job_id,name)));
        root.append(tr);
    }
    controls();
}
async function refresh(){
    if(!session||refreshing)return;
    refreshing=true;controls();
    try{jobs=(await (await request("/api/jobs")).json()).jobs;draw();}
    catch(e){logEvent("原生反演",e,"error");message("读取任务失败；请刷新或重启本机服务后重新连接："+e.message);}
    finally{refreshing=false;controls();}
}
async function sha(raw){
    const hash=await crypto.subtle.digest("SHA-256",raw);
    return [...new Uint8Array(hash)].map(x=>x.toString(16).padStart(2,"0")).join("");
}
async function submit(){
    if(busy||!session||$("submit").disabled)return;
    busy=true;retry=retry&&record?.pending;controls();
    try{
        const file=$("job").files[0];
        if(!file||file.size>LIMIT)throw Error("需要不超过 1 MiB 的原生任务 JSON");
        const raw=await file.arrayBuffer();
        parseJob(new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw));
        const hash=await sha(raw);
        if(record?.pending&&(!retry||record.sha!==hash))throw Error("原 ID 只允许重试完全相同的任务字节");
        if(!window.confirm(record?.pending?"确认按原 ID 重试已确认不存在的同一任务？":"确认启动一次原生反演？"))return;
        const id=record?.pending?record.id:crypto.randomUUID().replaceAll("-","");
        save({id,sha:hash,pending:true});retry=false;
        controls();
        const j=await (await request("/api/jobs/"+id,{method:"POST",headers:{"Content-Type":"application/json"},body:raw})).json();
        if(j.job_id!==id||j.job_sha256!==hash)throw Error("服务返回的任务身份不一致");
        save({id,sha:hash,pending:false});
        message("已接收原任务："+(names[j.state]??j.state));
    }catch(e){logEvent("原生反演",e,"error");message("未确认提交成功："+e.message+"。若存在待核对 ID，请先按原 ID 查询；不要新建替代作业。");}
    finally{busy=false;await refresh();draw();}
}
async function reconnect(){
    if(!session||busy||!record)return;
    busy=true;retry=false;controls();
    try{
        const j=await (await request("/api/jobs/"+record.id)).json();
        if(j.job_id!==record.id||j.job_sha256!==record.sha)throw Error("原任务身份无法核对");
        save({...record,pending:false});
        message("原任务已找到："+(names[j.state]??j.state)+"。没有重新提交。");
    }catch(e){
        logEvent("原生反演",e,"error",record.id);
        if(e.status===404&&record.pending){retry=true;message("本工作目录确认不存在该 ID；可明确重试同一文件与 ID，不会自动提交。");}
        else message("原任务仍未核对："+e.message+"；不会自动重试。");
    }finally{busy=false;await refresh();draw();}
}
async function cancelJob(id){
    if(busy||!window.confirm("请求取消原生作业 "+id+"？已完成结果不会回滚。"))return;
    busy=true;draw();
    try{const j=await (await request("/api/jobs/"+id+"/cancel",{method:"POST",body:""})).json();
        message("服务返回状态："+(names[j.state]??j.state)+"。以最终收据为准。");
    }catch(e){logEvent("原生反演",e,"error");message("取消状态未确认："+e.message+"；请刷新原任务。");}
    finally{busy=false;await refresh();draw();}
}
async function download(id,name){
    if(busy)return;
    busy=true;draw();
    try{
        const response=await request("/api/jobs/"+id+"/files/"+name);
        const url=URL.createObjectURL(await response.blob()),a=document.createElement("a");
        a.href=url;a.download=id+"-"+name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){logEvent("原生反演",e,"error");message("文件未发布或核验失败："+e.message);}
    finally{busy=false;draw();}
}
$("job").onchange=controls;$("submit").onclick=submit;$("reconnect").onclick=reconnect;$("refresh").onclick=refresh;
async function connect(){
    try{
        const response=await fetch("/api/session",{cache:"no-store"});
        if(!response.ok)throw Error("非本地反演服务");
        const s=await response.json();
        if(!/^[a-f0-9]{32}$/.test(s.workspace_id)||typeof s.token!=="string")throw Error("无效服务身份");
        storageKey="eon-phase-inverse-task:"+s.workspace_id;
        const saved=sessionStorage.getItem(storageKey);
        record=saved?JSON.parse(saved):null;
        if(record&&(!/^[a-f0-9]{32}$/.test(record.id)||!/^[a-f0-9]{64}$/.test(record.sha)||typeof record.pending!=="boolean"))throw Error("本标签页任务记录无效；不会启动新作业");
        session=s;message(record?.pending?"上次提交状态未确认，请按原 ID 核对。":"已连接本机服务；等待明确操作。");
        await refresh();
    }catch(e){logEvent("原生反演",e,"error");message("无法连接或恢复本机服务："+e.message);}
    controls();
}
connect();
// Read-only status polling: never issues a POST or retries submission.
setInterval(()=>{if(!document.hidden&&!busy&&jobs.some(j=>active(j.state)))refresh();},2000);
