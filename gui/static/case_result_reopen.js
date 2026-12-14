// Reopen the retained original run; never submit or infer results.
import {caseGraphJson,checkReceipt,campaignJsonRequest} from "./case_recovery.js";
import {readNativeEvidenceZip,MAX_EVIDENCE_ZIP_BYTES} from "./native_evidence_zip.js";
import {verifyEvidence} from "./native_evidence_verifier.js";
import {validateFileInventory} from "./portable_result_archive.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const canonical=x=>JSON.stringify(x,(_,v)=>v!==null&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const same=(a,b)=>canonical(a)===canonical(b);
const MAX_INTERACTIVE=8*1024*1024;
export async function readBoundedCaseZipResponse(response){
    const stream=response.body;
    let reader=null,complete=false;
    try{
        const header=response.headers.get("Content-Length"),encoding=response.headers.get("Content-Encoding");
        const length=Number(header);
        require(typeof header==="string"&&/^[1-9][0-9]*$/.test(header)&&Number.isSafeInteger(length)&&length>=22&&length<=MAX_EVIDENCE_ZIP_BYTES,"原生证据 ZIP 长度无效或超过预算");
        require(encoding===null||encoding.trim().toLowerCase()==="identity","原生证据 ZIP 不允许 HTTP 内容压缩");
        require(stream&&typeof stream.getReader==="function","原生证据 ZIP 缺少可读取响应流");
        reader=stream.getReader();
        // Allocate exactly the declared, bounded byte count. Do not call
        // arrayBuffer(): a broken length or decoded body could exceed it.
        const raw=new Uint8Array(length);
        let offset=0;
        for(;;){
            const {done,value}=await reader.read();
            if(done)break;
            require(value instanceof Uint8Array&&value.byteLength>0,"原生证据 ZIP 响应块无效");
            require(value.byteLength<=length-offset,"原生证据 ZIP 超出声明长度");
            raw.set(value,offset);offset+=value.byteLength;
        }
        require(offset===length,"原生证据 ZIP 下载不完整");
        complete=true;
        return raw.buffer;
    }finally{
        if(!complete){
            // Best effort only: a broken transport must not hold the UI
            // indefinitely while waiting for cancellation to settle.
            try{Promise.resolve((reader??stream)?.cancel()).catch(()=>{});}catch{}
        }
        if(reader)reader.releaseLock();
    }
}
export async function fetchRetainedCaseZip(jobId){
    require(/^[a-f0-9]{32}$/.test(jobId),"无效原生作业编号");
    return campaignJsonRequest("/api/multiscale/jobs/"+jobId+"/evidence.zip",{redirect:"error"},{
        timeoutMs:30000,decode:readBoundedCaseZipResponse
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
    const loaded=await readVerifiedCaseBundle(bundle,inventory,verify);
    require(loaded.csv("graph.json")===caseGraphJson(workspace.graph),"原始提交图与工况定义不一致");
    return {info,...loaded};
}
// Cache only the actual bytes being verified. No second fetch after the
// editor changes. Both the retained-job and offline ZIP paths use this.
async function readVerifiedCaseBundle(bundle,inventory,verify){
    const report=bundle.report,texts=new Map(),decoder=new TextDecoder("utf-8",{fatal:true});
    for(const [name,item] of Object.entries(inventory)){
        require(item.bytes<=MAX_INTERACTIVE,"原生交互文件超过 8 MiB，请使用证据复核工具或离线 CSV 分析："+name);
    }
    const files=bundle.files.map(f=>({name:f.name,size:f.size,arrayBuffer:async()=>{
        const raw=await f.arrayBuffer();texts.set(f.name,decoder.decode(raw));return raw;
    }}));
    await verify(report,files);
    require(texts.size===Object.keys(inventory).length&&Object.keys(inventory).every(k=>texts.has(k)),"原生交互文件未完整读取");
    return {json:name=>{require(texts.has(name),"缺少已核对 JSON："+name);return JSON.parse(texts.get(name));},csv:name=>{require(texts.has(name),"缺少已核对 CSV："+name);return texts.get(name);}};
}
const physicalGraph=graph=>({version:graph.version,settings:graph.settings,nodes:graph.nodes.map(({x,y,...n})=>n),edges:graph.edges});
export async function prepareOfflineCase({raw,normalize,restoreView,parseZip=readNativeEvidenceZip,verify=verifyEvidence}){
    require((typeof normalize==="function")!==(typeof restoreView==="function"),"须明确选择一个原生工程或只读证据验证器");
    const bundle=parseZip(raw),report=bundle.report;
    const loaded=await readVerifiedCaseBundle(bundle,bundle.inventory,verify),original=loaded.json("graph.json");
    // Keep the original identity outside the normalizer's reach, including
    // normalizers that mutate their argument while filling defaults.
    const input=structuredClone(original);
    const view=restoreView?restoreView(input):{graph:normalize(input),readOnly:false};
    require(view&&typeof view.readOnly==="boolean","无效原生证据视图策略");
    const graph=view.graph;
    // Do not infer missing historical physical defaults from the current
    // software. Only the optional display coordinates may be normalized.
    require(original.version===2&&same(physicalGraph(original),physicalGraph(graph)),"原始工程缺少明确物理参数或与当前编辑器不兼容；不能静默补充历史模型");
    const mode=Object.hasOwn(graph.settings,"periodic")?"periodic":"transient";
    require(mode===report.mode,"原始工程求解模式与证据报告不一致");
    if(mode==="periodic")require(Number.isInteger(report.periodic_metadata?.cycles)&&report.periodic_metadata.cycles>=1,"无效原生周期拍数");
    // Presence markers, never live URLs. Only the existing verified cache
    // can supply data, and an offline record is not an active solver job.
    const info={id:report.job_id,status:"completed",offline:true,legacy_read_only:view.readOnly,files:Object.fromEntries(report.retained_native_files.map(name=>[name,true])),
        summary:{mode,converged:report.converged,cycles:report.periodic_metadata?.cycles,manifest_sha256:report.provenance.manifest_sha256,provenance:report.provenance,native_file_inventory:bundle.inventory}};
    return {info,graph,...loaded};
}
