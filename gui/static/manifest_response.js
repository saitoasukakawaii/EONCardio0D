// Literal differences in compiled native manifests. This is a descriptive
// association with archived responses, not parameter sensitivity or causality.
import {researchViews} from "./research_export.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const plain=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const clone=x=>JSON.parse(JSON.stringify(x));
const canonical=x=>JSON.stringify(x,(_,v)=>plain(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const equal=(a,b)=>canonical(a)===canonical(b);
const own=(o,k)=>Object.hasOwn(o,k);
const field=(x,k)=>own(x,k)?[true,x[k]]:[false,null];
const identityFields=(x,keys)=>keys.map(k=>field(x,k));
const pointer=(p,k)=>p+"/"+String(k).replace(/~/g,"~0").replace(/\//g,"~1");
const MAX_DIFFS=512,MAX_DIFF_BYTES=4*1024*1024;
function validateManifest(m){
    require(plain(m)&&m.version===1&&plain(m.settings)&&Array.isArray(m.domains)&&m.domains.length<=256&&Array.isArray(m.junctions)&&m.junctions.length<=512,"缺少受支持的原生 manifest");
    for(const d of m.domains){
        require(plain(d)&&["0d","1d","storage"].includes(d.dimension)&&plain(d.config)&&Array.isArray(d.ports),"无效原生域或端口");
        if(d.dimension==="0d")require(Array.isArray(d.config.modules)&&d.config.modules.every(x=>plain(x)&&typeof x.name==="string"&&typeof x.type==="string")&&new Set(d.config.modules.map(x=>x.name)).size===d.config.modules.length,"无效 0D 模块身份");
        if(d.dimension==="1d")require(Array.isArray(d.config.network)&&d.config.network.every(x=>plain(x)&&typeof x.label==="string")&&new Set(d.config.network.map(x=>x.label)).size===d.config.network.length,"无效 1D 血管身份");
        if(d.dimension==="storage")require(typeof d.config.name==="string"&&typeof d.config.type==="string","无效储血域身份");
    }
    require(m.junctions.every(j=>plain(j)&&typeof j.name==="string"&&Array.isArray(j.ports))&&new Set(m.junctions.map(j=>j.name)).size===m.junctions.length,"无效接口身份");
}
function structure(m){
    return {
        domains:m.domains.map(d=>({
            dimension:d.dimension,ports:d.ports,
            objects:d.dimension==="0d"?d.config.modules.map(n=>identityFields(n,["name","type","from","to"])):
                d.dimension==="1d"?d.config.network.map(n=>identityFields(n,["label","sn","tn","vesselType","wellBalancedArtery","inlet","outletType"])):
                identityFields(d.config,["name","type"])
        })),
        junctions:m.junctions.map(j=>identityFields(j,["name","ports","storage_initial"]))
    };
}
export function diffNativeManifests(before,after){
    validateManifest(before);validateManifest(after);
    const lhs=structure(before),rhs=structure(after),sameStructure=equal(lhs,rhs);
    const changes=[];let visits=0;
    function push(path,category,a,b,ap,bp){
        require(changes.length<MAX_DIFFS,"原生配置差异超过 512 项，请直接核对原始 manifest");
        const both=ap&&bp&&typeof a==="number"&&typeof b==="number"&&Number.isFinite(a)&&Number.isFinite(b);
        const delta=both?b-a:null,pct=both&&a!==0?(b-a)/Math.abs(a)*100:null;
        changes.push({path,category,kind:!ap?"added":!bp?"removed":"changed",before:ap?clone(a):null,after:bp?clone(b):null,
            before_present:ap,after_present:bp,delta_native:both&&Number.isFinite(delta)?delta:null,relative_percent:both&&Number.isFinite(pct)?pct:null});
    }
    function walk(a,b,path,category,depth=0,ap=true,bp=true){
        require(++visits<=100000&&depth<=32&&path.length<=2048,"原生配置差异超出遍历预算");
        if(ap&&bp&&equal(a,b))return;
        if(ap&&bp&&plain(a)&&plain(b)){
            for(const k of [...new Set([...Object.keys(a),...Object.keys(b)])].sort())walk(a[k],b[k],pointer(path,k),category,depth+1,own(a,k),own(b,k));
            return;
        }
        // Match only the explicitly anchored native arrays. Other arrays are
        // atomic field replacements, not positionally matched physical values.
        if(ap&&bp&&Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&
            (path==="/domains"||path==="/junctions"||/^\/domains\/\d+\/config\/(modules|network)$/.test(path))){
            for(let i=0;i<a.length;i++)walk(a[i],b[i],pointer(path,i),category,depth+1);
            return;
        }
        push(path,category,a,b,ap,bp);
    }
    walk(before.settings,after.settings,"/settings","compiled_settings");
    if(sameStructure){
        walk(before.domains,after.domains,"/domains","matched_native_domain_fields");
        walk(before.junctions,after.junctions,"/junctions","matched_native_junction_fields");
    }else{
        if(!equal(before.domains,after.domains))push("/domains","unmatched_structure",before.domains,after.domains,true,true);
        if(!equal(before.junctions,after.junctions))push("/junctions","unmatched_structure",before.junctions,after.junctions,true,true);
    }
    for(const k of [...new Set([...Object.keys(before),...Object.keys(after)])].sort()){
        if(["version","settings","domains","junctions"].includes(k))continue;
        walk(before[k],after[k],pointer("",k),"other_compiled_fields",0,own(before,k),own(after,k));
    }
    require(new TextEncoder().encode(JSON.stringify(changes)).byteLength<=MAX_DIFF_BYTES,"原生配置差异超过 4 MiB 预算");
    return {native_structure_matched:sameStructure,structure_scope:"ordered native domain/port/module/vessel/junction identities; not proof of physical equivalence",changes};
}
function validateReport(r,id){
    require(r?.format==="eon-native-computation-report"&&r.schema_version===1&&r.job_id===id&&r.native_completion?.status==="completed"&&["transient","periodic"].includes(r.mode),"缺少已完成原生作业报告");
    const p=r.provenance;
    require(hash(p?.source_graph_sha256)&&hash(p.manifest_sha256)&&hash(p.completion_sha256)&&plain(p.runtime)&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime[k])),"缺少原生计算来源摘要");
    validateManifest(r.manifest);
}
export function buildManifestResponseComparison({reports,jobIds,baselineJobId,sourceStates={},response=null}){
    require(reports instanceof Map&&Array.isArray(jobIds)&&jobIds.length>=2&&jobIds.length<=4&&new Set(jobIds).size===jobIds.length&&jobIds.includes(baselineJobId),"无效配置比较作业选择");
    const ordered=[baselineJobId,...jobIds.filter(id=>id!==baselineJobId)],base=reports.get(baselineJobId);
    for(const id of ordered)validateReport(reports.get(id),id);
    require(ordered.every(id=>reports.get(id).mode===base.mode),"瞬态与周期输入不可混作响应比较");
    const evidence=id=>{
        const r=reports.get(id);
        return {job_id:id,mode:r.mode,converged:r.converged,provenance:clone(r.provenance),archive_source:sourceStates[id]??"not_provided"};
    };
    let responseRows=[];
    if(response){
        const views=researchViews(response);
        for(const p of views){
            require(p.baseline_job_id===baselineJobId&&p.cases.length===ordered.length&&p.cases.every((c,i)=>c.job_id===ordered[i]&&equal(c.provenance,reports.get(c.job_id).provenance)&&c.mode===base.mode&&c.converged===reports.get(c.job_id).converged),"响应报告与当前所选作业或来源不一致");
            for(const m of p.metrics)responseRows.push({job_id:m.job_id,name:m.name,quantity:p.quantity,location:clone(p.location),alignment:p.alignment??"exact_native_grid",
                samples:p.samples,window_s:p.window_s??null,metric_convention:p.metric_convention,bias_si:m.bias_si,mae_si:m.mae_si,rmse_si:m.rmse_si,max_abs_si:m.max_abs_si,
                baseline_source:p.archive_sources?.find(s=>s.job_id===baselineJobId)?.source??"not_provided",candidate_source:p.archive_sources?.find(s=>s.job_id===m.job_id)?.source??"not_provided"});
        }
    }
    const candidates=ordered.slice(1).map(id=>{
        const r=reports.get(id),d=diffNativeManifests(base.manifest,r.manifest);
        require(base.provenance.manifest_sha256!==r.provenance.manifest_sha256||d.changes.length===0,"相同 manifest 摘要对应不同编译内容");
        return {candidate:evidence(id),...d,graph_digest_changed:base.provenance.source_graph_sha256!==r.provenance.source_graph_sha256,
            manifest_digest_changed:base.provenance.manifest_sha256!==r.provenance.manifest_sha256,runtime_equal:equal(base.provenance.runtime,r.provenance.runtime),
            response_metrics:responseRows.filter(x=>x.job_id===id)};
    });
    const result={format:"eon-native-manifest-response-comparison",schema_version:1,baseline:evidence(baselineJobId),job_ids:ordered,
        parameter_scope:"literal compiled manifest values in original native units; not source graph mapping or inferred physical equivalence",
        relative_convention:"100 * (candidate - baseline) / abs(baseline); null for zero or nonnumeric baseline",
        response_scope:"descriptive association only; no causal attribution, sensitivity derivative, literature or clinical validation",
        response_format:response?.format??null,diagnostic_only:true,candidates};
    require(new TextEncoder().encode(JSON.stringify(result)).byteLength<=16*1024*1024,"配置和响应报告超过 16 MiB 预算");
    return result;
}
