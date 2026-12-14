// Portable, explicitly saved result snapshots. The envelope hash is a
// corruption check, not authentication of a solver or a clinical claim.
import {probeQuantities} from "./probe_workbench.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const clone=x=>JSON.parse(JSON.stringify(x));
const plain=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const keys=(x,names)=>plain(x)&&Object.keys(x).length===names.length&&names.every(k=>Object.hasOwn(x,k));
const text=(s,max)=>typeof s==="string"&&s.length>0&&s.length<=max&&!/[\u0000-\u001f\u007f]/.test(s);
const id=x=>typeof x==="string"&&/^[a-f0-9]{32}$/.test(x);
const natural=x=>Number.isSafeInteger(x)&&x>=0;
const index=x=>typeof x==="string"&&/^(0|[1-9][0-9]{0,8})$/.test(x);
const bytes=x=>new TextEncoder().encode(JSON.stringify(x));
export const ARCHIVE_MAX_BYTES=16*1024*1024;
export const ARCHIVE_MAX_JOBS=4,ARCHIVE_MAX_OBSERVATIONS_PER_JOB=4;
// A native channel has a stable identity independent of its display name.
// Cell is the native location identity; changing x_m cannot create a second
// copy of the same channel within the same completed job.
export function observationKey(c){
    const l=c.location;
    return JSON.stringify([c.job_id,l.source,l.domain,l.object,l.cell,c.quantity]);
}
const allowedFiles=new Set(["graph.json","manifest.json","complete.json","interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv","periodic.json","periodic_last.csv","periodic_previous.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv"]);
function checkProvenance(p,mode){
    require(plain(p)&&["source_graph_sha256","manifest_sha256","completion_sha256"].every(k=>hash(p[k]))&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime?.[k])),"来源摘要不完整");
    if(mode==="periodic")require(hash(p.periodic_metadata_sha256),"周期元数据摘要缺失");
}
export function validateFileInventory(inventory,files,provenance,mode){
    require(plain(inventory)&&Array.isArray(files)&&files.length===new Set(files).size&&Object.keys(inventory).length===files.length,"原生文件清单不一致");
    const required=mode==="periodic"?["graph.json","manifest.json","complete.json","periodic.json","periodic_last.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv"]:["graph.json","manifest.json","complete.json","interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"];
    require(required.every(k=>files.includes(k)),"原生文件清单不完整");
    require(files.every(k=>allowedFiles.has(k)&&(required.includes(k)||mode==="periodic"&&k==="periodic_previous.csv")),"不支持的原生文件名");
    let total=0;
    for(const k of files){
        const v=inventory[k];require(keys(v,["bytes","sha256"])&&natural(v.bytes)&&hash(v.sha256),"无效原生文件摘要");
        total+=v.bytes;
    }
    require(total<=64*1024*1024,"原生文件清单超过预算");
    require(inventory["graph.json"].sha256===provenance.source_graph_sha256&&inventory["manifest.json"].sha256===provenance.manifest_sha256&&inventory["complete.json"].sha256===provenance.completion_sha256,"原始来源摘要与文件清单不一致");
    if(mode==="periodic")require(inventory["periodic.json"].sha256===provenance.periodic_metadata_sha256,"周期文件摘要不一致");
    return clone(inventory);
}
function validateReport(r,c){
    require(r?.format==="eon-native-computation-report"&&r.schema_version===1&&r.job_id===c.job_id&&r.mode===c.mode&&r.converged===c.converged&&r.native_completion?.status==="completed","历史报告和快照身份不一致");
    require(r.manifest?.version===1&&Array.isArray(r.manifest.domains)&&r.manifest.domains.length<=256&&Array.isArray(r.manifest.junctions)&&r.manifest.junctions.length<=512,"历史 manifest 无效");
    checkProvenance(r.provenance,r.mode);
    require(JSON.stringify(r.provenance)===JSON.stringify(c.provenance),"历史报告来源与快照不一致");
    if(c.mode==="periodic")require(r.native_completion.mode==="periodic"&&r.native_completion.converged===c.converged&&r.periodic_metadata?.converged===c.converged,"周期完成状态不一致");
    else require(r.native_completion.mode!=="periodic"&&r.periodic_metadata===null,"瞬态完成状态不一致");
    validateFileInventory(r.native_file_inventory,r.retained_native_files,r.provenance,r.mode);
    // Exact manifest domain and native cell label for a 1D observation.
    if(c.location.source==="1d"){
        const d=r.manifest.domains[Number(c.location.domain)],matches=d?.config?.network?.filter(v=>v.label===c.location.object)??[];
        require(d?.dimension==="1d"&&matches.length===1&&Number.isInteger(matches[0].M)&&Number(c.location.cell)<matches[0].M&&finite(matches[0].L)&&c.location.x_m<=matches[0].L,"原生血管/单元与历史 manifest 不一致");
    }else require(["0d","storage"].includes(r.manifest.domains[Number(c.location.domain)]?.dimension),"集总域身份不一致");
}
export function validateArchivePayload(payload,{schemaVersion=1}={}){
    require(schemaVersion===1||schemaVersion===2,"不支持的结果档案版本");
    const maxEntries=schemaVersion===1?ARCHIVE_MAX_JOBS:ARCHIVE_MAX_JOBS*ARCHIVE_MAX_OBSERVATIONS_PER_JOB;
    require(keys(payload,["entries"])&&Array.isArray(payload.entries)&&payload.entries.length<=maxEntries,"无效结果档案结构");
    require(bytes(payload).byteLength<=ARCHIVE_MAX_BYTES,"结果档案超过16 MiB");
    require(bytes(payload.entries.map(e=>e?.snapshot)).byteLength<=8*1024*1024,"档案观测快照超过8 MiB");
    const names=new Set(),jobs=new Map(),observations=new Set();
    for(const entry of payload.entries){
        require(keys(entry,["snapshot","report"]),"结果档案必须含快照和原生报告");
        const c=entry.snapshot;
        require(keys(c,["name","job_id","mode","converged","provenance","quantity","unit","location","rows"])&&text(c.name,64)&&c.name===c.name.trim()&&id(c.job_id)&&!names.has(c.name),"无效或重复工况身份");
        names.add(c.name);
        require(c.mode==="transient"?c.converged===null:c.mode==="periodic"&&typeof c.converged==="boolean","无效收敛状态");
        require(Object.hasOwn(probeQuantities,c.quantity)&&c.unit===probeQuantities[c.quantity][1],"物理量或单位不一致");
        checkProvenance(c.provenance,c.mode);
        const l=c.location;
        require(keys(l,["source","domain","object","cell","x_m"])&&index(l.domain)&&text(l.object,128),"观测位置无效");
        require(l.source==="1d"?index(l.cell)&&finite(l.x_m)&&l.x_m>=0:l.source==="0d"&&l.cell===""&&l.x_m===null,"观测单元身份无效");
        require(l.source==="1d"?["pressure_pa","flow_m3_s","area_m2"].includes(c.quantity):c.quantity!=="area_m2","观测物理量与域不一致");
        require(Array.isArray(c.rows)&&c.rows.length>=2&&c.rows.length<=20000&&c.rows.every((r,i)=>keys(r,["t","value_si"])&&finite(r.t)&&r.t>=0&&finite(r.value_si)&&finite(r.value_si*probeQuantities[c.quantity][0])&&(!i||r.t>c.rows[i-1].t)),"无效、重复或缺失原生采样");
        validateReport(entry.report,c);
        const observation=observationKey(c),previous=jobs.get(c.job_id);
        require(!observations.has(observation),"重复原生观测通道");observations.add(observation);
        if(previous){
            require(schemaVersion===2&&previous.count<ARCHIVE_MAX_OBSERVATIONS_PER_JOB,"单个作业观测数超过限制");
            require(JSON.stringify(previous.report)===JSON.stringify(entry.report),"同一原生作业的报告不一致");previous.count++;
        }else{
            require(jobs.size<ARCHIVE_MAX_JOBS,"原生作业数超过限制");jobs.set(c.job_id,{count:1,report:entry.report});
        }
    }
    return clone(payload);
}
export async function archiveSha(payload,digest=async raw=>new Uint8Array(await crypto.subtle.digest("SHA-256",raw))){
    const result=await digest(bytes(payload));require(result.length===32,"无效 SHA-256 实现");
    return [...result].map(v=>v.toString(16).padStart(2,"0")).join("");
}
export async function makeResultArchive(payload,digest){
    const entries=payload?.entries;
    const schemaVersion=Array.isArray(entries)&&new Set(entries.map(e=>e?.snapshot?.job_id)).size<entries.length?2:1;
    const safe=validateArchivePayload(payload,{schemaVersion}),envelope={format:"eon-native-result-archive",schema_version:schemaVersion,payload:safe,sha256:await archiveSha(safe,digest)};
    require(bytes(envelope).byteLength<=ARCHIVE_MAX_BYTES,"结果档案超过16 MiB");
    return envelope;
}
export async function readResultArchive(envelope,digest){
    require(keys(envelope,["format","schema_version","payload","sha256"])&&envelope.format==="eon-native-result-archive"&&(envelope.schema_version===1||envelope.schema_version===2)&&hash(envelope.sha256),"不支持的结果档案");
    require(bytes(envelope).byteLength<=ARCHIVE_MAX_BYTES,"结果档案超过16 MiB");
    require(await archiveSha(envelope.payload,digest)===envelope.sha256,"档案 SHA-256 校验失败");
    return validateArchivePayload(envelope.payload,{schemaVersion:envelope.schema_version});
}
