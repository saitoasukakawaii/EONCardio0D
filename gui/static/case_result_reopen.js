// Reopen the retained original run; never submit or infer results.
import {caseGraphJson,checkReceipt,campaignJsonRequest} from "./case_recovery.js";
import {readNativeEvidenceZip,MAX_EVIDENCE_ZIP_BYTES} from "./native_evidence_zip.js";
import {verifyEvidence} from "./native_evidence_verifier.js";
import {validateFileInventory} from "./portable_result_archive.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const canonical=x=>JSON.stringify(x,(_,v)=>v!==null&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const same=(a,b)=>canonical(a)===canonical(b);
const MAX_INTERACTIVE=8*1024*1024;
export async function fetchRetainedCaseZip(jobId){
    require(/^[a-f0-9]{32}$/.test(jobId),"无效原生作业编号");
    return campaignJsonRequest("/api/multiscale/jobs/"+jobId+"/evidence.zip",{},{
        timeoutMs:30000,decode:async response=>{
            const length=Number(response.headers.get("Content-Length"));
            require(Number.isSafeInteger(length)&&length>0&&length<=MAX_EVIDENCE_ZIP_BYTES,"原生证据 ZIP 长度无效或超过预算");
            const raw=await response.arrayBuffer();
            require(raw.byteLength===length,"原生证据 ZIP 下载不完整");
            return raw;
        }
    });
}
export async function prepareRetainedCase({workspace,receipt,info,readZip=fetchRetainedCaseZip,parseZip=readNativeEvidenceZip,verify=verifyEvidence}){
    const r=checkReceipt(receipt),s=info?.summary,mode=workspace.graph.settings.periodic?"periodic":"transient";
    require(info?.id===r.job_id&&info.status==="completed"&&same(info.campaign_receipt,r)&&s?.mode===mode&&s.provenance?.source_graph_sha256===r.graph_sha256&&s.manifest_sha256===s.provenance?.manifest_sha256,"保留作业与原提交身份不一致");
    require(mode!=="periodic"||typeof s.converged==="boolean","缺少周期收敛状态");
    const inventory=validateFileInventory(s.native_file_inventory,Object.keys(info.files??{}),s.provenance,mode);
    for(const [name,item] of Object.entries(inventory)){
        require(info.files[name]==="/api/multiscale/jobs/"+r.job_id+"/"+name,"原生文件链接与作业身份不一致");
        require(item.bytes<=MAX_INTERACTIVE,"原生交互文件超过 8 MiB，请使用证据 ZIP 离线分析："+name);
    }
    const bundle=parseZip(await readZip(r.job_id)),report=bundle.report;
    require(report?.job_id===r.job_id&&report.mode===mode&&report.converged===(mode==="periodic"?s.converged:null)&&same(report.provenance,s.provenance)&&same(report.native_file_inventory,inventory),"原生证据报告与服务作业收据不一致");
    if(mode==="periodic")require(report.periodic_metadata?.cycles===s.cycles,"原生周期拍数不一致");
    // Cache exactly the bytes being verified. No second fetch after the
    // canvas changes; a later server eviction cannot mix different runs.
    const texts=new Map(),decoder=new TextDecoder("utf-8",{fatal:true});
    const files=bundle.files.map(f=>({name:f.name,size:f.size,arrayBuffer:async()=>{
        const raw=await f.arrayBuffer();texts.set(f.name,decoder.decode(raw));return raw;
    }}));
    await verify(report,files);
    require(texts.size===Object.keys(inventory).length&&Object.keys(inventory).every(k=>texts.has(k)),"原生交互文件未完整读取");
    require(texts.get("graph.json")===caseGraphJson(workspace.graph),"原始提交图与工况定义不一致");
    return {info,json:name=>{require(texts.has(name),"缺少已核对 JSON："+name);return JSON.parse(texts.get(name));},csv:name=>{require(texts.has(name),"缺少已核对 CSV："+name);return texts.get(name);}};
}
