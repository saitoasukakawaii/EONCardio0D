import {RECOVERY_KEY,MAX_RECOVERY_BYTES,checkReceipt,recoveryJournal,validateRecoveryJournal,persistRecovery,makeCaseReceipt,executeRecoverableCase,readRecoverableCaseStatus} from "./case_recovery.js";
// Explicit in-session scenario library. Only an operator-selected case runs.
// Archive files contain definitions, NEVER restored execution claims.
import {parameterBaseline} from "./parameter_plan.js";
import {batchKinds,batchFields,batchTargets} from "./batch_editor.js";
import {parseSweepValues,buildParameterSweep,pendingCampaignQueue,executeSequentialQueue} from "./parameter_sweep.js";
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
    function previewAdd(items){
        require(Array.isArray(items)&&items.length>=1&&items.length<=MAX_CAMPAIGN_CASES,"无效候选工况列表");
        return validateCampaign(envelope([...cases,...items]),normalize);
    }
    function addMany(items){const validated=previewAdd(items);commit(validated.cases,new Map(receipts));}
    function add(name,workspace){addMany([{name:name.trim(),workspace}]);}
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
    return {add,addMany,previewAdd,remove,load,loadRecovery,registerReceipt,setExecution,journal,receipt:name=>receipts.has(name)?clone(receipts.get(name)):null,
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
const reconnectable=new Set(["recovered","disconnected","queued","running","submission_unknown","submitting"]);
export function createCaseCampaign({getWorkspace,catalog,normalize,isLocked,available,serviceId,withLock,submit,get,cancel,seal,reopenResult,restore,download,storage=()=>sessionStorage}){
    const $=id=>document.getElementById(id),dialog=$("campaign-dialog"),select=$("campaign-select");
    let pending=false,cancelling=false,activeName=null,recoveryIssue="",queueActive=false,queueStop=false,sweepPreview=null;
    const sweepKind=$("campaign-sweep-kind"),sweepField=$("campaign-sweep-field"),sweepTarget=$("campaign-sweep-target");
    const sweepMsg=s=>{$("campaign-sweep-status").textContent=s;};
    const store=createCampaignStore(normalize,journal=>{require(!recoveryIssue,"请先处理已有标签页恢复记录");persistRecovery(storage(),journal);});
    const msg=s=>{$("campaign-status").textContent=s;};
    const locked=()=>pending||isLocked();
    const unresolved=()=>store.list().some(c=>reconnectable.has(c.execution.state));
    function clearSweep(){sweepPreview=null;$("campaign-sweep-rows").replaceChildren();sweepMsg("候选仅为草稿；预览后可一次性加入工况库。");}
    function sweepCurrent(){return !!sweepPreview&&sweepPreview.workspace===JSON.stringify(getWorkspace())&&sweepPreview.archive===JSON.stringify(store.archive());}
    function refreshSweepTargets(){
        clearSweep();sweepTarget.replaceChildren();
        if(sweepKind.value&&sweepField.value)for(const t of batchTargets(getWorkspace().graph,catalog,sweepKind.value,sweepField.value))
            sweepTarget.append(new Option(t.label+" · "+t.value,t.id));
    }
    function refreshSweepFields(){
        sweepField.replaceChildren();
        for(const f of batchFields(sweepKind.value,catalog))sweepField.append(new Option(f.key+" ("+f.unit+")",f.key));
        refreshSweepTargets();
    }
    function initSweep(){
        sweepKind.replaceChildren(new Option("选择模块类型",""));
        for(const k of batchKinds(catalog))sweepKind.append(new Option(k,k));
        $("campaign-sweep-prefix").value="";$("campaign-sweep-values").value="";refreshSweepFields();
    }
    const label=s=>({ready:"未运行",submitting:"提交中",queued:"已排队",running:"运行中",completed:"完成",failed:"失败",cancelled:"已取消",disconnected:"连接中断",submission_unknown:"提交状态未知",recovered:"恢复待核实",expired:"结果已过期",sealed:"未接收 · 已封存",service_changed:"服务已更换"})[s]??"未知";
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
        $("campaign-reopen").disabled=blocked||cancelling||!has||!store.receipt(select.value)||run.state!=="completed";
        $("campaign-run").disabled=blocked||!has||!available()||!id(serviceId())||run.state!=="ready"||!!store.receipt(select.value)||unresolved();
        $("campaign-reconnect").disabled=blocked||!has||!store.receipt(select.value)||!reconnectable.has(run.state);
        $("campaign-seal").disabled=blocked||cancelling||!has||!store.receipt(select.value)||!["recovered","submission_unknown","disconnected","submitting"].includes(run.state);
        const active=activeName?store.execution(activeName):run;
        $("campaign-cancel").disabled=!!recoveryIssue||cancelling||(pending&&!activeName)||!id(active.job_id)||!["queued","running","disconnected"].includes(active.state);
        $("campaign-export").disabled=busy||!entries.length;
        $("campaign-export-recovery").disabled=busy||!entries.length;
        $("campaign-import").disabled=blocked||unresolved();
        $("campaign-import-recovery").disabled=blocked||unresolved();
        $("campaign-file").disabled=$("campaign-import").disabled;
        $("campaign-recovery-file").disabled=$("campaign-import-recovery").disabled;
        for(const el of [sweepKind,sweepField,sweepTarget,$("campaign-sweep-prefix"),$("campaign-sweep-values")])el.disabled=blocked||entries.length>=MAX_CAMPAIGN_CASES-1;
        $("campaign-sweep-preview").disabled=blocked||entries.length>=MAX_CAMPAIGN_CASES-1||!sweepTarget.value||!$("campaign-sweep-prefix").value.trim()||!$("campaign-sweep-values").value.trim();
        $("campaign-sweep-add").disabled=blocked||!sweepCurrent();
        let plan=null;try{plan=pendingCampaignQueue(entries,name=>store.receipt(name));}catch{}
        $("campaign-queue-run").disabled=blocked||!available()||!id(serviceId())||!plan?.ready.length||cancelling;
        $("campaign-queue-stop").disabled=!queueActive||queueStop;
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
    function open(){if(isLocked())return;msg("");initSweep();render();dialog.showModal();}
    function capture(name,workspace){
        require(!locked()&&!recoveryIssue,"已有任务、编辑操作或恢复存储错误");
        store.add(name,workspace);render();select.value=name.trim();render();
    }
    $("campaign-open").onclick=open;
    $("campaign-close").onclick=()=>{if(!pending)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(pending)e.preventDefault();});
    $("campaign-name").oninput=render;select.onchange=render;
    sweepKind.onchange=()=>{refreshSweepFields();render();};sweepField.onchange=()=>{refreshSweepTargets();render();};
    sweepTarget.onchange=()=>{clearSweep();render();};
    for(const id of ["campaign-sweep-prefix","campaign-sweep-values"])$(id).oninput=()=>{clearSweep();render();};
    $("campaign-sweep-preview").onclick=()=>{
        if($("campaign-sweep-preview").disabled)return;clearSweep();
        try{
            const workspace=getWorkspace(),archive=JSON.stringify(store.archive()),p=buildParameterSweep(workspace,catalog,{prefix:$("campaign-sweep-prefix").value.trim(),kind:sweepKind.value,key:sweepField.value,targetId:sweepTarget.value,values:parseSweepValues($("campaign-sweep-values").value)});
            store.previewAdd(p.cases);
            sweepPreview={...p,workspace:JSON.stringify(workspace),archive};
            for(const r of p.rows){
                const tr=document.createElement("tr");
                for(const v of [r.name,r.target,r.key,r.unit,r.baseline,r.value,r.changed?"修改":"基线",r.total_cells]){const td=document.createElement("td");td.textContent=String(v);tr.append(td);}
                $("campaign-sweep-rows").append(tr);
            }
            sweepMsg(p.cases.length+" 个候选均通过本地类型和网格预算检查；尚未原生编译或计算。");
        }catch(e){clearSweep();sweepMsg(e.message);}
        render();
    };
    $("campaign-sweep-add").onclick=()=>{
        if($("campaign-sweep-add").disabled)return;
        try{
            require(sweepCurrent(),"扫描预览已过期，请重新生成");const n=sweepPreview.cases.length;
            store.addMany(sweepPreview.cases);clearSweep();sweepMsg("已原子保存 "+n+" 个工况定义；未提交任何求解任务。");
        }catch(e){sweepMsg(e.message);}
        render();
    };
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
    $("campaign-reopen").onclick=async()=>{
        if($("campaign-reopen").disabled)return;
        const name=select.value,c=store.get(name),receipt=store.receipt(name);
        if(!c||!receipt||!window.confirm("恢复此工况及已完成的原生结果？将替换当前画布与当前结果，保留历史档案；不重新求解。"))return;
        pending=true;render();
        try{
            await withLock(async()=>{
                const info=await get(receipt);
                const out=readRecoverableCaseStatus(info,receipt,c.workspace.graph.settings.periodic?"periodic":"transient",nativeCaseStatus);
                store.setExecution(name,out);
                if(out.state!=="completed"){msg(out.message);return;}
                msg("正在核对原生文件，尚未更改画布…");
                await reopenResult(c.workspace,receipt,info,name);
                dialog.close();
            });
        }catch(e){msg("恢复失败："+String(e.message??e));}
        finally{pending=false;render();}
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
    $("campaign-queue-run").onclick=async()=>{
        if($("campaign-queue-run").disabled)return;
        let plan;
        try{plan=pendingCampaignQueue(store.list(),name=>store.receipt(name));}catch(e){msg(e.message);return;}
        if(!plan.ready.length||!window.confirm("按工况库顺序串行运行 "+plan.ready.length+" 个尚未提交工况？已确认完成的 "+plan.reused.length+" 个工况跳过；失败、未收敛或提交不明将停止。"))return;
        const service=serviceId();
        pending=true;queueActive=true;queueStop=false;render();
        try{
            const out=await withLock(async()=>executeSequentialQueue({
                names:plan.ready,shouldStop:()=>queueStop,
                runOne:async name=>{
                    require(available()&&serviceId()===service&&!unresolved(),"原生服务变化或存在未核实作业，停止队列");
                    const c=store.get(name);require(c&&store.execution(name).state==="ready"&&!store.receipt(name),"队列工况不再是未提交状态");
                    activeName=name;select.value=name;render();
                    const receipt=await makeCaseReceipt(c.workspace.graph,service);
                    if(queueStop)return {state:"stopped_before_submit"};
                    // Persist before POST. No retry on an ambiguous response.
                    store.registerReceipt(name,receipt);
                    return executeRecoverableCase({graph:c.workspace.graph,receipt,submitNow:true,submit,get,parseNative:nativeCaseStatus,
                        update:e=>{store.setExecution(name,e);msg("串行队列 · "+name+" · "+e.message);render();}});
                }
            }));
            msg("队列 "+(out.state==="completed"?"完成":out.state==="stopped"?"已停止":"已阻止")+"；本次完成 "+out.completed.length+" 项，跳过既有完成工况 "+plan.reused.length+" 项"+(out.blocked_case?"；停止于 "+out.blocked_case+" ("+out.native_state+")":"")+"。不自动重试或恢复后续提交。");
        }catch(e){msg("队列停止："+String(e.message??e));}
        finally{pending=false;queueActive=false;queueStop=false;activeName=null;render();}
    };
    $("campaign-queue-stop").onclick=()=>{if(queueActive){queueStop=true;render();msg("已请求停止后续提交；当前原生作业不会自动取消。");}};
    $("campaign-cancel").onclick=async()=>{
        const name=activeName??select.value,e=store.execution(name),receipt=store.receipt(name);
        if($("campaign-cancel").disabled||!receipt||!id(e.job_id))return;
        if(queueActive)queueStop=true;
        cancelling=true;render();
        try{await cancel(receipt);msg("已请求取消；以原提交身份的最终状态为准。");}
        catch(err){msg("取消请求未确认："+err.message);}
        finally{cancelling=false;render();}
    };
    $("campaign-seal").onclick=async()=>{
        if($("campaign-seal").disabled)return;
        const name=select.value,c=store.get(name),receipt=store.receipt(name);
        if(!c||!receipt||!window.confirm("若原编号尚未被当前服务接收，将永久封存该编号，阻止迟到的旧请求启动计算。若原作业已被接收，只返回原状态，不取消作业。是否继续？"))return;
        pending=true;render();
        try{
            await withLock(async()=>{
                const response=await seal(receipt);
                const out=readRecoverableCaseStatus(response,receipt,c.workspace.graph.settings.periodic?"periodic":"transient",nativeCaseStatus);
                store.setExecution(name,out);
                msg(out.state==="sealed"?out.message:"未创建新作业；原状态："+out.message);
            });
        }catch(e){msg("封存未确认；保留原提交身份："+String(e.message??e));}
        finally{pending=false;render();}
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
