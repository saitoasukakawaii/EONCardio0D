// Review only recorded accepted-state evidence. User limits are diagnostics,
// not solver tolerances or a release/clinical qualification decision.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const finite=Number.isFinite;
const natural=n=>Number.isSafeInteger(n)&&n>=0;
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const clone=x=>JSON.parse(JSON.stringify(x));
export const reviewLimits=Object.freeze({
    interface_step_m3:{unit:"m³",label:"单接口单步最大体积残差"},
    interface_flow_m3_s:{unit:"m³/s",label:"单接口最大宏步平均净流量"},
    domain_step_m3:{unit:"m³",label:"单域单步最大体积收支残差"},
    global_budget_m3:{unit:"m³",label:"全域累计体积收支"},
    reconstruction_m3:{unit:"m³",label:"独立重建与原生收据最大差异"}
});
export function parseReviewLimits(values){
    const out={};
    require(values&&Object.keys(values).every(k=>Object.hasOwn(reviewLimits,k)),"未知诊断阈值");
    for(const k of Object.keys(reviewLimits)){
        const raw=values[k];
        if(raw===undefined||raw===null||raw===""){out[k]=null;continue;}
        require(typeof raw==="number"||typeof raw==="string"&&/^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/.test(raw.trim()),"阈值须为明确的非负十进制数");
        const v=Number(raw);require(finite(v)&&v>=0,"阈值须为有限非负数");out[k]=v;
    }
    return out;
}
function sameSet(a,b){return a.length===b.length&&new Set(a).size===a.length&&new Set(b).size===b.length&&a.every(x=>b.includes(x));}
function validateAudit(a,manifest,receipt){
    require(a?.schema_version===1&&a.mode==="transient"&&a.accepted_steps===receipt.accepted_steps&&natural(a.accepted_steps)&&a.accepted_steps>0&&natural(a.rejected_steps)&&natural(a.max_newton_iterations),"独立收支与接受态收据不一致");
    require(Array.isArray(a.junctions)&&Array.isArray(a.domains)&&Array.isArray(a.ports),"独立收支明细缺失");
    require(sameSet(a.junctions.map(j=>j.junction),manifest.junctions.map(j=>j.name))&&sameSet(a.domains.map(d=>d.domain),manifest.domains.map((_,i)=>i)),"独立收支未覆盖原生接口或子域");
    const key=(j,d,p)=>JSON.stringify([j,d,p]);
    const expected=manifest.junctions.flatMap(j=>j.ports.map(p=>key(j.name,p.model,p.port)));
    require(sameSet(a.ports.map(p=>key(p.junction,p.domain,p.port)),expected),"独立收支端口身份与 manifest 不一致");
    const nonnegative=v=>finite(v)&&v>=0;
    require(a.junctions.every(j=>nonnegative(j.max_abs_residual)&&nonnegative(j.max_abs_flow_residual)&&finite(j.cumulative_residual))&&a.domains.every(d=>nonnegative(d.max_abs_residual)&&finite(d.cumulative_residual))&&finite(a.global_storage_minus_external_m3)&&finite(a.sum_junction_residual_m3)&&nonnegative(a.max_reported_discrepancy_m3),"独立收支包含非法数值");
}
export function reviewRunDiagnostics(report,rawLimits={},archiveSource="not_provided"){
    require(report?.format==="eon-native-computation-report"&&report.schema_version===1&&typeof report.job_id==="string"&&report.native_completion?.status==="completed"&&["transient","periodic"].includes(report.mode),"缺少已完成原生作业报告");
    require(hash(report.provenance?.manifest_sha256)&&hash(report.provenance?.source_graph_sha256)&&hash(report.provenance?.completion_sha256),"诊断缺少来源摘要");
    require(report.manifest?.version===1&&Array.isArray(report.manifest.domains)&&Array.isArray(report.manifest.junctions),"诊断缺少原生 manifest");
    const limits=parseReviewLimits(rawLimits),checks=[],facts={mode:report.mode,native_completion:"completed",native_periodic_converged:report.converged};
    function add(kind,object,value,source){
        const limit=limits[kind],valid=finite(value)&&value>=0;
        checks.push({kind,object,unit:reviewLimits[kind].unit,value:valid?value:null,limit,source,
            status:!valid?"unavailable":limit===null?"not_configured":value<=limit?"within_declared_limit":"exceeds_declared_limit"});
    }
    const unavailable=(keys,source)=>keys.forEach(k=>add(k,"未提供记录",null,source));
    let reviewNote="";
    if(report.mode==="transient"){
        require(report.converged===null&&report.native_completion.mode!=="periodic","瞬态完成状态不一致");
        const a=report.independent_transient_audit;
        if(a){
            validateAudit(a,report.manifest,report.native_completion);
            const source="independent_transient_reconstruction";
            facts.accepted_steps=a.accepted_steps;facts.rejected_steps=a.rejected_steps;facts.max_newton_iterations=a.max_newton_iterations;
            facts.cumulative_interface_net_inward_m3=a.sum_junction_residual_m3;
            for(const j of a.junctions){
                add("interface_step_m3",j.junction,j.max_abs_residual,source);
                add("interface_flow_m3_s",j.junction,j.max_abs_flow_residual,source);
            }
            for(const d of a.domains)add("domain_step_m3","domain "+d.domain,d.max_abs_residual,source);
            add("global_budget_m3","global",Math.abs(a.global_storage_minus_external_m3),source);
            add("reconstruction_m3","all records",a.max_reported_discrepancy_m3,source);
            reviewNote="独立瞬态收支已按 manifest 核对接口、域和端口覆盖；不代表时间/空间收敛或文献验证。";
        }else{
            unavailable(Object.keys(reviewLimits),"independent_transient_reconstruction_missing");
            reviewNote="独立瞬态收支未提供；不得判定守恒达标。";
        }
    }else{
        const p=report.periodic_metadata;
        require(p&&report.native_completion.mode==="periodic"&&typeof p.converged==="boolean"&&p.converged===report.converged&&p.converged===report.native_completion.converged,"周期完成收据不一致");
        require(natural(p.cycles)&&p.cycles>=1&&natural(p.max_cycles)&&p.max_cycles>=p.cycles&&natural(p.stable_cycles)&&p.stable_cycles<=p.cycles-1&&natural(p.required_stable_cycles)&&p.required_stable_cycles>=1,"周期拍数或连续达标收据无效");
        require(p.worst_scaled_error===null&&p.cycles===1||finite(p.worst_scaled_error)&&p.worst_scaled_error>=0,"周期归一化误差收据无效");
        if(p.converged)require(p.stable_cycles>=p.required_stable_cycles&&finite(p.worst_scaled_error)&&p.worst_scaled_error<=1,"周期收敛声明与最后误差不一致");
        facts.cycles=p.cycles;facts.max_cycles=p.max_cycles;facts.stable_cycles=p.stable_cycles;facts.required_stable_cycles=p.required_stable_cycles;facts.native_worst_scaled_error=p.worst_scaled_error;
        facts.native_global_budget_m3=finite(p.global_budget_m3)?p.global_budget_m3:null;
        add("global_budget_m3","native periodic budget",finite(p.global_budget_m3)?Math.abs(p.global_budget_m3):null,"native_periodic_metadata");
        unavailable(["interface_step_m3","interface_flow_m3_s","domain_step_m3","reconstruction_m3"],"not_retained_as_independent_periodic_audit");
        reviewNote="周期收敛和体积预算来自原生完成元数据；未独立重建末两拍，也未提供瞬态逐宏步收支。";
    }
    const statusCounts={within_declared_limit:0,exceeds_declared_limit:0,not_configured:0,unavailable:0};
    for(const c of checks)statusCounts[c.status]++;
    return {format:"eon-native-diagnostic-review",schema_version:1,job_id:report.job_id,archive_source:archiveSource,provenance:clone(report.provenance),limits,facts,checks,status_counts:statusCounts,
        scope:"user-declared diagnostic checks only; missing or unconfigured evidence is not a pass; not numerical, literature, clinical or release qualification",note:reviewNote};
}
