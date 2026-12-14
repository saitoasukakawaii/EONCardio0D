// Explicit in-session scenario library. Only an operator-selected case runs.
// Archive files contain definitions, NEVER restored execution claims.
import {parameterBaseline} from "./parameter_plan.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const clone=x=>JSON.parse(JSON.stringify(x));
const bytes=x=>new TextEncoder().encode(JSON.stringify(x)).byteLength;
const caseName=x=>typeof x==="string"&&x===x.trim()&&x.length>=1&&x.length<=64&&!/[\u0000-\u001f\u007f]/.test(x);
const id=x=>typeof x==="string"&&/^[a-f0-9]{32}$/.test(x);
export const MAX_CAMPAIGN_BYTES=4*1024*1024,MAX_CAMPAIGN_CASES=4;
const envelope=cases=>({format:"eon-native-case-campaign",schema_version:1,cases});
export function validateCampaign(raw,normalize){
    require(exact(raw,["format","schema_version","cases"])&&raw.format==="eon-native-case-campaign"&&raw.schema_version===1&&Array.isArray(raw.cases)&&raw.cases.length<=MAX_CAMPAIGN_CASES,"无效工况定义归档");
    require(bytes(raw)<=MAX_CAMPAIGN_BYTES,"工况归档超过 4 MiB");
    const names=new Set(),physical=new Set();
    const cases=raw.cases.map(c=>{
        require(exact(c,["name","workspace"])&&caseName(c.name)&&!names.has(c.name),"无效或重复工况名称");
        require(c.workspace?.format==="eon-multiscale-workspace"&&c.workspace.schema_version===1,"缺少原始工作台工程");
        const workspace=normalize(clone(c.workspace));
        require(bytes(workspace.graph)<=1024*1024,"单个原生工程超过 1 MiB");
        const identity=parameterBaseline(workspace.graph);
        require(!physical.has(identity),"存在相同物理工况；不重复建立计算任务");
        names.add(c.name);physical.add(identity);
        return {name:c.name,workspace};
    });
    const result=envelope(cases);require(bytes(result)<=MAX_CAMPAIGN_BYTES,"规范化工况归档超过 4 MiB");
    return clone(result);
}
export function createCampaignStore(normalize){
    let cases=[];
    const execution=new Map();
    function add(name,workspace){
        const validated=validateCampaign(envelope([...cases,{name:name.trim(),workspace}]),normalize);
        cases=validated.cases;
    }
    function remove(name){cases=cases.filter(c=>c.name!==name);execution.delete(name);}
    function load(raw){
        const validated=validateCampaign(raw,normalize);
        cases=validated.cases;execution.clear();
    }
    function setExecution(name,run){
        require(cases.some(c=>c.name===name),"工况不存在");
        execution.set(name,clone(run));
    }
    return {add,remove,load,setExecution,list:()=>cases.map(c=>({name:c.name,mode:c.workspace.graph.settings.periodic?"periodic":"transient",nodes:c.workspace.graph.nodes.length,execution:clone(execution.get(c.name)??{state:"ready"})})),
        get:name=>{const c=cases.find(c=>c.name===name);return c?clone(c):null;},
        execution:name=>clone(execution.get(name)??{state:"ready"}),
        archive:()=>clone(envelope(cases))};
}
const terminal=new Set(["completed","failed","cancelled"]);
export function nativeCaseStatus(job,jobId,mode){
    require(job?.id===jobId&&id(jobId)&&["queued","running","completed","failed","cancelled"].includes(job.status),"原生作业身份或状态不一致");
    const out={state:job.status,job_id:jobId,message:String(job.error||job.progress||job.status).slice(0,2000)};
    if(job.status==="completed"){
        const s=job.summary;
        require(s?.mode===mode&&s.native_file_inventory&&s.provenance?.manifest_sha256&&/^[a-f0-9]{64}$/.test(s.provenance.manifest_sha256),"完成作业缺少本次原生证据");
        require(mode!=="periodic"||typeof s.converged==="boolean","周期收敛状态缺失");
        out.converged=mode==="periodic"?s.converged:null;
        out.manifest_sha256=s.provenance.manifest_sha256;
    }
    return out;
}
// Submission is attempted ONCE. A lost POST response is ambiguous; never
// silently submit again. Reconnect polls the same known job ID only.
export async function executeNativeCase({workspace,previous,submit,get,update,wait=ms=>new Promise(r=>setTimeout(r,ms)),maxPolls=1800}){
    const mode=workspace.graph.settings.periodic?"periodic":"transient";
    let jobId=previous.job_id??null;
    if(previous.state==="ready"){
        update({state:"submitting",message:"正在提交一次原生作业"});
        try{
            const response=await submit(workspace.graph);
            require(id(response?.id),"未收到有效原生作业编号");
            jobId=response.id;
        }catch(e){
            const out={state:"submission_unknown",message:"提交状态不确定；不会自动重试："+String(e.message??e).slice(0,1000)};
            update(out);return out;
        }
    }else require(["disconnected","queued","running"].includes(previous.state)&&id(jobId),"该工况不可重新提交；已有作业或终态记录");
    update({state:"queued",job_id:jobId,message:"查询原生作业"});
    let failures=0;
    for(let k=0;k<maxPolls;k++){
        try{
            const out=nativeCaseStatus(await get(jobId),jobId,mode);
            update(out);failures=0;
            if(terminal.has(out.state))return out;
        }catch(e){
            failures++;
            if(failures>=3){
                const out={state:"disconnected",job_id:jobId,message:"状态查询中断；作业可能仍在运行。可重新连接同一编号。"+String(e.message??e).slice(0,1000)};
                update(out);return out;
            }
        }
        await wait(failures?2000:500);
    }
    const out={state:"disconnected",job_id:jobId,message:"已达到本次查询上限；可重新连接同一原生作业。"};
    update(out);return out;
}
export function createCaseCampaign({getWorkspace,normalize,isLocked,available,withLock,submit,get,cancel,restore,download}){
    const $=id=>document.getElementById(id),dialog=$("campaign-dialog"),store=createCampaignStore(normalize),select=$("campaign-select");
    let pending=false,cancelling=false,activeName=null;
    const msg=s=>{$("campaign-status").textContent=s;};
    const locked=()=>pending||isLocked();
    const label=s=>({ready:"未运行",submitting:"提交中",queued:"已排队",running:"运行中",completed:"完成",failed:"失败",cancelled:"已取消",disconnected:"连接中断",submission_unknown:"提交状态未知"})[s]??"未知";
    function render(){
        const selected=select.value;
        select.replaceChildren(new Option("选择一个工况",""));
        const entries=store.list(),tbody=$("campaign-rows");tbody.replaceChildren();
        for(const c of entries){
            select.append(new Option(c.name,c.name));
            const e=c.execution,tr=document.createElement("tr");tr.dataset.caseName=c.name;
            for(const v of [c.name,c.mode==="periodic"?"周期":"瞬态",String(c.nodes),label(e.state)+(e.state==="completed"&&c.mode==="periodic"?(e.converged?" · 已收敛":" · 未收敛"):""),e.job_id??"—",e.message??""]){
                const td=document.createElement("td");td.textContent=v;tr.append(td);
            }
            const td=document.createElement("td");
            if(e.state==="completed"){
                const link=document.createElement("a");link.href="/api/multiscale/jobs/"+e.job_id+"/evidence.zip";link.download="native_evidence.zip";link.textContent="原生证据 ZIP";link.title="服务器仅短期保留作业，请及时下载";td.append(link);
            }
            tr.append(td);tbody.append(tr);
        }
        if(entries.some(c=>c.name===selected))select.value=selected;
        const run=store.execution(select.value),has=!!store.get(select.value),busy=locked();
        $("campaign-count").textContent=entries.length+"/"+MAX_CAMPAIGN_CASES+" 个工况（定义可保存；执行记录仅本页）";
        $("campaign-name").disabled=busy;$("campaign-add").disabled=busy||entries.length>=MAX_CAMPAIGN_CASES||!$("campaign-name").value.trim();
        select.disabled=pending;$("campaign-close").disabled=pending;
        $("campaign-remove").disabled=busy||!has||["queued","running","disconnected","submission_unknown"].includes(run.state);
        $("campaign-restore").disabled=busy||!has;
        $("campaign-run").disabled=busy||!has||!available()||run.state!=="ready";
        $("campaign-reconnect").disabled=busy||!has||!["disconnected","queued","running"].includes(run.state)||!id(run.job_id);
        const active=activeName?store.execution(activeName):run;
        $("campaign-cancel").disabled=cancelling||!id(active.job_id)||!["queued","running","disconnected"].includes(active.state);
        $("campaign-export").disabled=busy||!entries.length;
        $("campaign-import").disabled=busy||entries.some(c=>["queued","running","disconnected","submission_unknown"].includes(c.execution.state));
        $("campaign-file").disabled=$("campaign-import").disabled;
    }
    function open(){if(isLocked())return;msg("");render();dialog.showModal();}
    function capture(name,workspace){
        require(!locked(),"已有原生任务或编辑操作");
        store.add(name,workspace);render();select.value=name.trim();render();
    }
    $("campaign-open").onclick=open;
    $("campaign-close").onclick=()=>{if(!pending)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(pending)e.preventDefault();});
    $("campaign-name").oninput=render;select.onchange=render;
    $("campaign-add").onclick=()=>{
        try{capture($("campaign-name").value,getWorkspace());$("campaign-name").value="";render();msg("已保存当前物理工况；未执行求解。");}catch(e){msg(e.message);}
    };
    $("campaign-remove").onclick=()=>{
        if(locked()||$("campaign-remove").disabled)return;
        store.remove(select.value);render();msg("已移除定义和本页记录；未删除服务器原始文件。");
    };
    $("campaign-restore").onclick=()=>{
        if(locked()||!select.value)return;const c=store.get(select.value);
        try{restore(c.workspace,"恢复工况 "+c.name);dialog.close();}catch(e){msg(e.message);}
    };
    async function run(){
        if(locked()||!select.value)return;
        const c=store.get(select.value),previous=store.execution(c.name);
        if(previous.state==="ready"&&!available())return;
        if(!["ready","queued","running","disconnected"].includes(previous.state))return;
        pending=true;activeName=c.name;render();
        try{
            await withLock(()=>executeNativeCase({workspace:c.workspace,previous,submit,get,update:e=>{store.setExecution(c.name,e);msg(c.name+" · "+e.message);render();}}));
        }catch(e){msg(String(e.message??e));}
        finally{pending=false;activeName=null;render();}
    }
    $("campaign-run").onclick=run;$("campaign-reconnect").onclick=run;
    $("campaign-cancel").onclick=async()=>{
        const name=activeName??select.value,e=store.execution(name);
        if(cancelling||!id(e.job_id)||!["queued","running","disconnected"].includes(e.state))return;
        cancelling=true;render();
        try{await cancel(e.job_id);msg("已请求取消；以同一原生作业的最终状态为准。");}
        catch(err){msg("取消请求未确认："+err.message);}
        finally{cancelling=false;render();}
    };
    $("campaign-export").onclick=()=>{if(!locked())download(store.archive(),"eon-case-campaign.json",false);};
    $("campaign-import").onclick=()=>{if(!$("campaign-import").disabled)$("campaign-file").click();};
    $("campaign-file").onchange=async()=>{
        const f=$("campaign-file").files[0];$("campaign-file").value="";
        if(!f||$("campaign-import").disabled)return;
        if(store.list().length&&!window.confirm("导入替换工况定义与本页执行记录；已保存的原生文件不变。继续？"))return;
        pending=true;render();
        try{require(f.size<=MAX_CAMPAIGN_BYTES,"工况归档超过 4 MiB");const raw=JSON.parse(await f.text());require(!isLocked(),"工程正在运行");store.load(raw);msg("工况定义已导入；不继承任何完成或收敛声明。");}
        catch(e){msg("导入失败："+e.message);}
        finally{pending=false;render();}
    };
    return {refresh:()=>{if(dialog.open)render();},capture,open};
}
