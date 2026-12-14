import {RECOVERY_KEY,MAX_RECOVERY_BYTES,checkReceipt,recoveryJournal,validateRecoveryJournal,persistRecovery,makeCaseReceipt,executeRecoverableCase} from "./case_recovery.js";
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
export function createCampaignStore(normalize,save=()=>{}){
    let cases=[],receipts=new Map();
    const execution=new Map();
    const journal=(items=cases,records=receipts)=>recoveryJournal(envelope(items),items.filter(c=>records.has(c.name)).map(c=>({name:c.name,receipt:records.get(c.name)})));
    function commit(items,records){save(journal(items,records));cases=items;receipts=records;}
    function add(name,workspace){
        const validated=validateCampaign(envelope([...cases,{name:name.trim(),workspace}]),normalize);
        commit(validated.cases,new Map(receipts));
    }
    function remove(name){
        const next=new Map(receipts);next.delete(name);
        commit(cases.filter(c=>c.name!==name),next);execution.delete(name);
    }
    function load(raw){
        const validated=validateCampaign(raw,normalize);
        commit(validated.cases,new Map());execution.clear();
    }
    async function loadRecovery(raw,digest){
        const checked=await validateRecoveryJournal(raw,d=>validateCampaign(d,normalize),digest);
        commit(checked.definitions.cases,new Map(checked.receipts.map(e=>[e.name,e.receipt])));
        execution.clear();
        for(const e of checked.receipts)execution.set(e.name,{state:"recovered",job_id:e.receipt.job_id,message:"已恢复提交标识；尚未向原生服务核实。"});
    }
    function registerReceipt(name,receipt){
        require(cases.some(c=>c.name===name)&&!receipts.has(name),"工况已存在提交记录");
        const r=checkReceipt(receipt);
        require(![...receipts.values()].some(x=>x.job_id===r.job_id),"原生作业编号重复");
        const next=new Map(receipts);next.set(name,r);
        // Synchronous persistence MUST succeed before a POST is allowed.
        commit(cases,next);
        execution.set(name,{state:"submitting",job_id:r.job_id,message:"原生提交标识已保存"});
    }
    function setExecution(name,run){
        require(cases.some(c=>c.name===name),"工况不存在");
        execution.set(name,clone(run));
    }
    return {add,remove,load,loadRecovery,registerReceipt,setExecution,journal,receipt:name=>receipts.has(name)?clone(receipts.get(name)):null,
        list:()=>cases.map(c=>({name:c.name,mode:c.workspace.graph.settings.periodic?"periodic":"transient",nodes:c.workspace.graph.nodes.length,execution:clone(execution.get(c.name)??{state:"ready"})})),
        get:name=>{const c=cases.find(c=>c.name===name);return c?clone(c):null;},
        execution:name=>clone(execution.get(name)??{state:"ready"}),
        archive:()=>clone(envelope(cases))};
}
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
const reconnectable=new Set(["recovered","disconnected","queued","running","submission_unknown","submitting"]);
export function createCaseCampaign({getWorkspace,normalize,isLocked,available,serviceId,withLock,submit,get,cancel,restore,download,storage=()=>sessionStorage}){
    const $=id=>document.getElementById(id),dialog=$("campaign-dialog"),select=$("campaign-select");
    let pending=false,cancelling=false,activeName=null,recoveryIssue="";
    const store=createCampaignStore(normalize,journal=>{require(!recoveryIssue,"请先处理已有标签页恢复记录");persistRecovery(storage(),journal);});
    const msg=s=>{$("campaign-status").textContent=s;};
    const locked=()=>pending||isLocked();
    const unresolved=()=>store.list().some(c=>reconnectable.has(c.execution.state));
    const label=s=>({ready:"未运行",submitting:"提交中",queued:"已排队",running:"运行中",completed:"完成",failed:"失败",cancelled:"已取消",disconnected:"连接中断",submission_unknown:"提交状态未知",recovered:"恢复待核实",expired:"结果已过期",service_changed:"服务已更换"})[s]??"未知";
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
        const run=store.execution(select.value),has=!!store.get(select.value),busy=locked(),blocked=busy||!!recoveryIssue;
        $("campaign-count").textContent=entries.length+"/"+MAX_CAMPAIGN_CASES+" 个工况 · 提交前保存恢复标识";
        $("campaign-storage-status").textContent=recoveryIssue?"恢复记录不可用："+recoveryIssue+"；暂时禁止修改及提交。":"本标签页恢复记录启用；可导出恢复 JSON，重开时需重新查询原生服务。";
        $("campaign-reset-recovery").disabled=busy||!recoveryIssue;
        $("campaign-name").disabled=blocked;$("campaign-add").disabled=blocked||entries.length>=MAX_CAMPAIGN_CASES||!$("campaign-name").value.trim();
        select.disabled=pending;$("campaign-close").disabled=pending;
        $("campaign-remove").disabled=blocked||!has||reconnectable.has(run.state);
        $("campaign-restore").disabled=blocked||!has;
        $("campaign-run").disabled=blocked||!has||!available()||!id(serviceId())||run.state!=="ready"||!!store.receipt(select.value)||unresolved();
        $("campaign-reconnect").disabled=blocked||!has||!store.receipt(select.value)||!reconnectable.has(run.state);
        const active=activeName?store.execution(activeName):run;
        $("campaign-cancel").disabled=!!recoveryIssue||cancelling||!id(active.job_id)||!["queued","running","disconnected"].includes(active.state);
        $("campaign-export").disabled=busy||!entries.length;
        $("campaign-export-recovery").disabled=busy||!entries.length;
        $("campaign-import").disabled=blocked||unresolved();
        $("campaign-import-recovery").disabled=blocked||unresolved();
        $("campaign-file").disabled=$("campaign-import").disabled;
        $("campaign-recovery-file").disabled=$("campaign-import-recovery").disabled;
    }
    async function recover(){
        pending=true;render();
        try{
            const raw=storage().getItem(RECOVERY_KEY);
            if(raw!==null){
                require(new TextEncoder().encode(raw).byteLength<=MAX_RECOVERY_BYTES,"标签页恢复记录超过容量限制");
                await store.loadRecovery(JSON.parse(raw));
                msg("已恢复工况定义与原提交标识；请重连核实，不自动提交。");
            }
        }catch(e){recoveryIssue=String(e.message??e);msg("未覆盖原恢复记录。");}
        finally{pending=false;render();}
    }
    function open(){if(isLocked())return;msg("");render();dialog.showModal();}
    function capture(name,workspace){
        require(!locked()&&!recoveryIssue,"已有任务、编辑操作或恢复存储错误");
        store.add(name,workspace);render();select.value=name.trim();render();
    }
    $("campaign-open").onclick=open;
    $("campaign-close").onclick=()=>{if(!pending)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(pending)e.preventDefault();});
    $("campaign-name").oninput=render;select.onchange=render;
    $("campaign-add").onclick=()=>{
        try{capture($("campaign-name").value,getWorkspace());$("campaign-name").value="";render();msg("已保存当前物理工况及标签页恢复定义；未执行求解。");}catch(e){msg(e.message);}
    };
    $("campaign-remove").onclick=()=>{
        if($("campaign-remove").disabled)return;
        if(store.receipt(select.value)&&!window.confirm("移除工况将忘记其本页提交标识；已保存的原始证据不变。继续？"))return;
        try{store.remove(select.value);render();msg("已移除定义和本页记录；未删除服务器原始文件。");}catch(e){msg(e.message);}
    };
    $("campaign-restore").onclick=()=>{
        if($("campaign-restore").disabled)return;const c=store.get(select.value);
        try{restore(c.workspace,"恢复工况 "+c.name);dialog.close();}catch(e){msg(e.message);}
    };
    async function run(submitNow){
        if(locked()||recoveryIssue||!select.value)return;
        const c=store.get(select.value),previous=store.execution(c.name);
        if(submitNow?previous.state!=="ready"||!!store.receipt(c.name)||unresolved()||!available()||!id(serviceId()):!store.receipt(c.name)||!reconnectable.has(previous.state))return;
        pending=true;activeName=c.name;render();
        try{
            await withLock(async()=>{
                let receipt=store.receipt(c.name);
                if(submitNow){receipt=await makeCaseReceipt(c.workspace.graph,serviceId());store.registerReceipt(c.name,receipt);}
                await executeRecoverableCase({graph:c.workspace.graph,receipt,submitNow,submit,get,parseNative:nativeCaseStatus,
                    update:e=>{store.setExecution(c.name,e);msg(c.name+" · "+e.message);render();}});
            });
        }catch(e){msg(String(e.message??e));}
        finally{pending=false;activeName=null;render();}
    }
    $("campaign-run").onclick=()=>run(true);$("campaign-reconnect").onclick=()=>run(false);
    $("campaign-cancel").onclick=async()=>{
        const name=activeName??select.value,e=store.execution(name),receipt=store.receipt(name);
        if($("campaign-cancel").disabled||!receipt||!id(e.job_id))return;
        cancelling=true;render();
        try{await cancel(receipt);msg("已请求取消；以原提交身份的最终状态为准。");}
        catch(err){msg("取消请求未确认："+err.message);}
        finally{cancelling=false;render();}
    };
    $("campaign-export").onclick=()=>{if(!$("campaign-export").disabled)download(store.archive(),"eon-case-campaign.json",false);};
    $("campaign-export-recovery").onclick=()=>{if(!$("campaign-export-recovery").disabled)download(store.journal(),"eon-case-recovery.json",false);};
    $("campaign-import").onclick=()=>{if(!$("campaign-import").disabled)$("campaign-file").click();};
    $("campaign-import-recovery").onclick=()=>{if(!$("campaign-import-recovery").disabled)$("campaign-recovery-file").click();};
    async function importFile(input,recovery){
        const f=input.files[0];input.value="";
        if(!f||locked()||recoveryIssue||unresolved())return;
        if(store.list().length&&!window.confirm("导入替换工况定义及本页记录；已保存的原生文件不变。继续？"))return;
        pending=true;render();
        try{
            require(f.size<=(recovery?MAX_RECOVERY_BYTES:MAX_CAMPAIGN_BYTES),"工况归档超过容量限制");
            const raw=JSON.parse(await f.text());require(!isLocked(),"工程正在运行");
            if(recovery){await store.loadRecovery(raw);msg("恢复记录已导入；请重连核实原提交身份。");}
            else{store.load(raw);msg("工况定义已导入；不继承任何完成或收敛声明。");}
        }catch(e){msg("导入失败："+e.message);}
        finally{pending=false;render();}
    }
    $("campaign-file").onchange=()=>importFile($("campaign-file"),false);
    $("campaign-recovery-file").onchange=()=>importFile($("campaign-recovery-file"),true);
    $("campaign-reset-recovery").onclick=()=>{
        if(!recoveryIssue||locked()||!window.confirm("丢弃无法读取的标签页恢复记录？原生作业可能仍在运行；请先另行核实，避免重复提交。"))return;
        try{storage().removeItem(RECOVERY_KEY);recoveryIssue="";store.load(envelope([]));msg("旧恢复记录已明确丢弃。");}catch(e){recoveryIssue=String(e.message??e);msg(recoveryIssue);}finally{render();}
    };
    return {refresh:()=>{if(dialog.open)render();},capture,open,recover};
}
