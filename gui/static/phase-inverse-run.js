import {logJob,logEvent} from "./run_logs.js";
import {parseJob,LIMIT} from "./phase_inverse_job.js";
const $=id=>document.getElementById(id);
const active=s=>s==="running"||s==="cancelling";
const names={running:"运行中",cancelling:"正在请求取消",converged:"收敛",unconverged:"未收敛或重采样未完成",failed:"失败",cancelled:"已取消",interrupted:"中断（不自动重算）",invalid_receipt:"收据无效"};
let session=null,record=null,storageKey="",jobs=[],busy=false,retry=false,refreshing=false;
function message(s){$("status").textContent=s;}
function save(next){
    // Persist before a POST, not after. If storage fails, do not launch.
    sessionStorage.setItem(storageKey,JSON.stringify(next));
    record=next;
}
function controls(){
    const pending=record?.pending===true,hasActive=jobs.some(j=>active(j.state));
    $("sampling").hidden=!$("bootstrap").checked;
    $("sampling").disabled=busy||pending;
    $("bootstrap").disabled=busy||pending;
    const needsFile=!(pending&&record.parent);
    $("submit").disabled=!session||busy||(needsFile&&!$("job").files[0])||hasActive||(pending&&!retry);
    $("submit").textContent=pending?(record.parent?"按原 ID 重试恢复":"按原 ID 重试同一文件"):"检查并启动新作业";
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
        if(j.bootstrap){
            const info=document.createElement("div"),p=j.progress;
            info.textContent="Bootstrap · "+j.bootstrap.workers+" 线程 · σ "+j.bootstrap.sigma+" · 种子 "+j.bootstrap.seed;
            state.append(info);
            if(p){
                const bar=document.createElement("progress");
                bar.max=p.total;bar.value=p.completed;bar.setAttribute("aria-label","Bootstrap 进度");
                state.append(bar,document.createTextNode(" "+p.completed+"/"+p.total+" · 恢复 "+p.restored));
            }
            if(j.parent)state.append(document.createElement("br"),"来源 "+j.parent);
            if(j.error)state.append(document.createElement("br"),j.error);
            if(j.checkpoint_error)state.append(document.createElement("br"),"检查点文件异常，无法恢复");
            if(j.checkpointed&&["cancelled","failed","interrupted"].includes(j.state)){
                const resume=button("从检查点恢复（"+j.checkpoint_samples+" 个样本待校验）",()=>resumeJob(j));
                resume.disabled=busy||record?.pending||jobs.some(x=>active(x.state));
                actions.append(resume);
            }
        }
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
function readOptions(job){
    if(!$("bootstrap").checked)return null;
    const b=Object.fromEntries(["sigma","count","seed","workers"].map(k=>[k,$(k).valueAsNumber]));
    if(Number.isFinite(b.sigma)&&b.sigma>0&&Number.isInteger(b.count)&&b.count>=100&&b.count<=2000&&
        Number.isInteger(b.seed)&&b.seed>=0&&b.seed<=4294967295&&
        Number.isInteger(b.workers)&&b.workers>=1&&b.workers<=16&&
        job.variables.length<=16&&job.observations.filter(o=>o.role==="training").length<=64&&
        job.backend!=="eonopt_matrix_free_trust")return b;
    throw Error("请检查正数 σ、样本数、种子、线程数及显式反演规模限制");
}
function matches(j,r){
    return j.job_id===r.id&&j.job_sha256===r.sha&&(j.parent??null)===(r.parent??null)&&
        Boolean(j.bootstrap)===Boolean(r.options)&&(!r.options||
        ["sigma","count","seed","workers"].every(k=>j.bootstrap[k]===r.options[k]));
}
async function resumeJob(previous){
    if(busy)return;
    const next=previous?{parent:previous.job_id,sha:previous.job_sha256,
        options:{...previous.bootstrap},id:crypto.randomUUID().replaceAll("-",""),pending:true}:record;
    if(previous){
        const answer=window.prompt("从已提交的完整分组恢复到新任务。请输入工作线程数（1–16）",String(next.options.workers));
        if(answer===null)return;
        if(!/^(?:[1-9]|1[0-6])$/.test(answer)){message("工作线程数须为 1–16 的整数。");return;}
        next.options.workers=Number(answer);
    }else if(!window.confirm("按原 ID 重试恢复请求？"))return;
    busy=true;retry=false;draw();
    try{
        save(next);
        const j=await (await request("/api/jobs/"+next.id+"/resume",{method:"POST",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({parent:next.parent,workers:next.options.workers})})).json();
        if(!matches(j,next))throw Error("恢复任务身份不一致");
        save({...next,pending:false});message("恢复作业已接收："+j.job_id);
    }catch(e){message("未确认恢复："+e.message+"。请按原 ID 核对。");}
    finally{busy=false;await refresh();draw();}
}
async function submit(){
    if(busy||!session||$("submit").disabled)return;
    if(record?.pending&&record.parent)return resumeJob(null);
    busy=true;retry=retry&&record?.pending;controls();
    try{
        const file=$("job").files[0];
        if(!file||file.size>LIMIT)throw Error("需要不超过 1 MiB 的原生任务 JSON");
        const raw=await file.arrayBuffer();
        const job=parseJob(new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw));
        const options=record?.pending?record.options:readOptions(job);
        const hash=await sha(raw);
        if(record?.pending&&(!retry||record.sha!==hash))throw Error("原 ID 只允许重试完全相同的任务字节");
        if(!window.confirm(record?.pending?"确认按原 ID 重试已确认不存在的同一任务？":(options?"确认启动 "+options.count+" 次 Bootstrap 重拟合？":"确认启动一次原生反演？")))return;
        const id=record?.pending?record.id:crypto.randomUUID().replaceAll("-","");
        save({id,sha:hash,pending:true,options});retry=false;
        controls();
        const headers={"Content-Type":"application/json"};
        if(options)headers["X-EON-Bootstrap"]=JSON.stringify(options);
        const j=await (await request("/api/jobs/"+id+(options?"/bootstrap":""),{method:"POST",headers,body:raw})).json();
        if(!matches(j,record))throw Error("服务返回的任务身份不一致");
        save({...record,pending:false});
        message("已接收原任务："+(names[j.state]??j.state));
    }catch(e){logEvent("原生反演",e,"error");message("未确认提交成功："+e.message+"。若存在待核对 ID，请先按原 ID 查询；不要新建替代作业。");}
    finally{busy=false;await refresh();draw();}
}
async function reconnect(){
    if(!session||busy||!record)return;
    busy=true;retry=false;controls();
    try{
        const j=await (await request("/api/jobs/"+record.id)).json();
        if(!matches(j,record))throw Error("原任务身份无法核对");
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
$("bootstrap").onchange=controls;$("job").onchange=controls;$("submit").onclick=submit;$("reconnect").onclick=reconnect;$("refresh").onclick=refresh;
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
        if(record?.pending){
            $("bootstrap").checked=!!record.options;
            if(record.options)for(const k of ["sigma","count","seed","workers"])$(k).value=record.options[k];
        }
        session=s;message(record?.pending?"上次提交状态未确认，请按原 ID 核对。":"已连接本机服务；等待明确操作。");
        await refresh();
    }catch(e){logEvent("原生反演",e,"error");message("无法连接或恢复本机服务："+e.message);}
    controls();
}
connect();
// Read-only status polling: never issues a POST or retries submission.
setInterval(()=>{if(!document.hidden&&!busy&&jobs.some(j=>active(j.state)))refresh();},2000);
