// Local verification of downloaded original bytes; never contact the solver.
import {validateFileInventory} from "./portable_result_archive.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const canonical=x=>JSON.stringify(x,(_,v)=>object(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const same=(a,b)=>canonical(a)===canonical(b);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const MAX_BYTES=64*1024*1024;
export function checkEvidenceReport(report){
    require(report?.format==="eon-native-computation-report"&&report.schema_version===1&&typeof report.job_id==="string"&&/^[a-f0-9]{32}$/.test(report.job_id),"不是支持的原生计算报告");
    require(["transient","periodic"].includes(report.mode),"无效原生运行模式");
    const p=report.provenance;
    require(object(p)&&["source_graph_sha256","manifest_sha256","completion_sha256"].every(k=>hash(p[k]))&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime?.[k])),"报告缺少来源摘要");
    require(report.manifest?.version===1&&Array.isArray(report.manifest.domains)&&Array.isArray(report.manifest.junctions)&&report.native_completion?.status==="completed","缺少完成收据或 manifest");
    if(report.mode==="periodic")require(hash(p.periodic_metadata_sha256)&&typeof report.converged==="boolean"&&report.periodic_metadata?.converged===report.converged&&report.native_completion.mode==="periodic"&&report.native_completion.converged===report.converged,"周期完成状态不一致");
    else require(report.converged===null&&report.periodic_metadata===null&&report.native_completion.mode!=="periodic","瞬态完成状态不一致");
    return validateFileInventory(report.native_file_inventory,report.retained_native_files,p,report.mode);
}
export async function sha256Bytes(raw){
    const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",raw));
    return Array.from(digest,v=>v.toString(16).padStart(2,"0")).join("");
}
export async function verifyEvidence(report,files,{digest=sha256Bytes,onFile=()=>{},decode=raw=>JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw))}={}){
    const inventory=checkEvidenceReport(report),expected=Object.keys(inventory).sort(),byName=new Map();
    for(const file of files){
        require(file&&typeof file.name==="string"&&Object.hasOwn(inventory,file.name),"不是本次报告登记的文件："+String(file?.name));
        require(!byName.has(file.name),"重复文件："+file.name);
        require(Number.isSafeInteger(file.size)&&file.size===inventory[file.name].bytes,"文件长度不匹配："+file.name);
        byName.set(file.name,file);
    }
    require(byName.size===expected.length,"缺少文件："+expected.filter(n=>!byName.has(n)).join("、"));
    require([...byName.values()].reduce((s,f)=>s+f.size,0)<=MAX_BYTES,"原始文件超过64 MiB");
    const checked=[],json=new Map();
    for(const name of expected){
        const raw=await byName.get(name).arrayBuffer(),item=inventory[name];
        require(raw.byteLength===item.bytes,"文件读取后长度改变："+name);
        require(await digest(raw)===item.sha256,"SHA-256 不匹配："+name);
        if(name.endsWith(".json")){
            require(raw.byteLength<=16*1024*1024,"原生 JSON 超过复核限制："+name);
            json.set(name,decode(raw));
        }
        checked.push({name,bytes:item.bytes,sha256:item.sha256});onFile(name);
    }
    require(json.get("graph.json")?.version===2,"原生输入图版本不一致");
    require(same(json.get("manifest.json"),report.manifest),"报告 manifest 与原始内容不一致");
    require(same(json.get("complete.json"),report.native_completion),"报告完成收据与原始内容不一致");
    if(report.mode==="periodic")require(same(json.get("periodic.json"),report.periodic_metadata),"报告周期元数据与原始内容不一致");
    return {format:"eon-native-browser-file-verification",schema_version:1,job_id:report.job_id,mode:report.mode,converged:report.converged,
        status:"byte_identity_and_report_metadata_matched",matched_files:checked.length,matched_bytes:checked.reduce((s,f)=>s+f.bytes,0),files:checked,
        scope:"local file consistency only; not a signature, native numerical revalidation, or clinical qualification"};
}
