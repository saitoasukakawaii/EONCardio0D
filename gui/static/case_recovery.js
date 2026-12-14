// Recovery journals hold definitions and submission identities, not trusted
// completion claims. Reconnect is GET-only and never submits a second solve.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const exact=(x,keys)=>obj(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
export const RECOVERY_KEY="eon-native-case-recovery-v1",MAX_RECOVERY_BYTES=4*1024*1024+65536;
export const validJobId=x=>typeof x==="string"&&/^[a-f0-9]{32}$/.test(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const bytes=s=>new TextEncoder().encode(s);
const clone=x=>JSON.parse(JSON.stringify(x));
export const caseGraphJson=graph=>JSON.stringify(graph,(_,v)=>obj(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
export async function caseGraphDigest(graph,digest=async raw=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),v=>v.toString(16).padStart(2,"0")).join("")){
    const out=await digest(bytes(caseGraphJson(graph)));require(hash(out),"无法计算工况工程摘要");return out;
}
export function checkReceipt(r){
    require(exact(r,["service_id","job_id","graph_sha256"])&&validJobId(r.service_id)&&validJobId(r.job_id)&&hash(r.graph_sha256),"无效原生工况提交标识");
    return clone(r);
}
export const sameReceipt=(a,b)=>a?.service_id===b.service_id&&a?.job_id===b.job_id&&a?.graph_sha256===b.graph_sha256;
export async function makeCaseReceipt(graph,serviceId,{random=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join(""),digest}={}){
    const receipt=checkReceipt({service_id:serviceId,job_id:random(),graph_sha256:await caseGraphDigest(graph,digest)});
    require(bytes(JSON.stringify({...receipt,graph_json:caseGraphJson(graph)})).byteLength<=1024*1024,"工况提交正文超过原生服务 1 MiB 限制");
    return receipt;
}
export function recoveryJournal(definitions,receipts){
    const out={format:"eon-native-case-recovery",schema_version:1,definitions:clone(definitions),receipts:clone(receipts)};
    require(bytes(JSON.stringify(out)).byteLength<=MAX_RECOVERY_BYTES,"工况恢复记录超过容量限制");
    return out;
}
export async function validateRecoveryJournal(raw,validateDefinitions,digest){
    require(exact(raw,["format","schema_version","definitions","receipts"])&&raw.format==="eon-native-case-recovery"&&raw.schema_version===1&&Array.isArray(raw.receipts)&&raw.receipts.length<=4,"无效工况恢复文件");
    require(bytes(JSON.stringify(raw)).byteLength<=MAX_RECOVERY_BYTES,"工况恢复记录超过容量限制");
    const definitions=validateDefinitions(raw.definitions),names=new Set(),ids=new Set(),receipts=[];
    for(const entry of raw.receipts){
        require(exact(entry,["name","receipt"])&&typeof entry.name==="string"&&!names.has(entry.name),"重复或无效恢复工况");
        const c=definitions.cases.find(c=>c.name===entry.name),r=checkReceipt(entry.receipt);
        require(c&&!ids.has(r.job_id),"恢复记录的工况或作业编号不一致");
        require(await caseGraphDigest(c.workspace.graph,digest)===r.graph_sha256,"恢复记录与原工况工程摘要不一致");
        names.add(entry.name);ids.add(r.job_id);receipts.push({name:entry.name,receipt:r});
    }
    return recoveryJournal(definitions,receipts);
}
export function persistRecovery(storage,journal){
    require(storage&&typeof storage.setItem==="function","当前浏览器不支持标签页恢复存储");
    const text=JSON.stringify(journal);require(bytes(text).byteLength<=MAX_RECOVERY_BYTES,"工况恢复记录超过容量限制");
    storage.setItem(RECOVERY_KEY,text);
}
// A timeout bounds both HTTP headers and the response body. Abort the local
// request only: a timed-out POST may already have started a native job.
// Never retry here; the recovery state machine owns GET-only reconnection.
export async function campaignJsonRequest(url,options={},{
    timeoutMs=15000,fetchImpl=(...args)=>fetch(...args),decode=response=>response.json(),
    createAbort=()=>new AbortController(),schedule=(fn,ms)=>setTimeout(fn,ms),unschedule=id=>clearTimeout(id)
}={}){
    require(Number.isInteger(timeoutMs)&&timeoutMs>0&&timeoutMs<=60000,"无效工况 HTTP 超时");
    const controller=createAbort();
    let timer;
    const deadline=new Promise((_,reject)=>{
        timer=schedule(()=>{
            reject(Error("工况 HTTP 请求超时；原生作业可能仍在运行"));
            controller.abort();
        },timeoutMs);
    });
    const request=async()=>{
        const response=await fetchImpl(url,{...options,signal:controller.signal,cache:"no-store"});
        if(!response.ok){
            const result=await response.json();
            throw Error(result?.error||"工况 HTTP "+response.status);
        }
        return decode(response);
    };
    try{return await Promise.race([request(),deadline]);}
    finally{unschedule(timer);}
}
// A seal response and a status query use identical identity validation.
// "sealed" is a server assertion that the original ID was never accepted
// and now cannot start a late job in this service instance.
export function readRecoverableCaseStatus(job,receipt,mode,parseNative){
    const r=checkReceipt(receipt);
    const state=(state,message)=>({state,job_id:r.job_id,message});
    if(job?.status==="service_changed"){
        require(validJobId(job.service_id)&&job.service_id!==r.service_id,"服务实例响应不一致");
        return state("service_changed","原生服务已重启或更换；不会重新提交。请使用已保存证据。");
    }
    if(job?.status==="not_found"){
        require(job.service_id===r.service_id,"查询服务实例不一致");
        return state("submission_unknown","当前服务没有找到该提交标识；可再次查询或主动封存未接收的编号。");
    }
    require(job?.id===r.job_id&&sameReceipt(job.campaign_receipt,r),"原生作业提交身份或工程摘要不一致");
    if(job.status==="expired")return state("expired","原始作业已过保留期限；不会重新提交。");
    if(job.status==="sealed")return state("sealed","原编号未被本服务接收，已永久封存至服务关闭；迟到请求无法启动计算。");
    const native=parseNative(job,r.job_id,mode);
    if(native.state==="completed")require(job.summary?.provenance?.source_graph_sha256===r.graph_sha256,"完成收据与提交工程字节摘要不一致");
    return native;
}
// Native state is accepted only when echoed server identity and exact submitted
// graph digest match. Missing/expired receipts are not permission to rerun.
export async function executeRecoverableCase({graph,receipt,submitNow,submit,get,update,parseNative,wait=ms=>new Promise(r=>setTimeout(r,ms)),maxPolls=1800,digest}){
    const r=checkReceipt(receipt);
    require(await caseGraphDigest(graph,digest)===r.graph_sha256,"工况工程与提交标识不一致");
    const mode=graph.settings.periodic?"periodic":"transient";
    const emit=(state,message,extra={})=>{const out={state,job_id:r.job_id,message,...extra};update(out);return out;};
    const interpret=job=>{const out=readRecoverableCaseStatus(job,r,mode,parseNative);update(out);return out;};
    if(submitNow){
        emit("submitting","已记录提交标识，正在提交一次原生作业");
        try{
            const job=await submit({...r,graph_json:caseGraphJson(graph)}),out=interpret(job);
            if(!["queued","running"].includes(out.state))return out;
        }catch(e){return emit("submission_unknown","提交响应未确认；只能查询原编号："+String(e.message??e).slice(0,1000));}
    }
    let failures=0;
    for(let k=0;k<maxPolls;k++){
        try{
            const out=interpret(await get(r));
            failures=0;if(!["queued","running"].includes(out.state))return out;
        }catch(e){
            failures++;
            if(failures>=3)return emit("disconnected","查询中断；可重连同一原生作业："+String(e.message??e).slice(0,1000));
        }
        await wait(failures?2000:500);
    }
    return emit("disconnected","本次查询达到上限；可重连同一原生作业。");
}
