// Frozen, user-declared waveform comparison protocol. Matching thresholds
// does not establish reproduction of the paper or clinical suitability.
import {referenceUnits} from "./waveform_compare.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const clone=x=>JSON.parse(JSON.stringify(x));
const finite=Number.isFinite;
function value(v,label,{signed=false,min=0,max=Infinity}={}){
    require(typeof v==="number"||typeof v==="string"&&(signed?/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/:/^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/).test(v.trim()),"请明确填写 "+label);
    const n=Number(v);require(finite(n)&&n>=min&&n<=max,"无效 "+label);return n;
}
export function freezeReferenceProtocol({run,channel,reference,offset,limits}){
    require(run&&typeof run.id==="string"&&typeof run.converged==="boolean"&&Number.isInteger(run.cycles)&&run.cycles>=1&&finite(run.period_s)&&run.period_s>0,"缺少原生周期完成收据");
    const p=run.provenance;
    require(hash(p?.source_graph_sha256)&&hash(p.manifest_sha256)&&hash(p.completion_sha256)&&hash(p.periodic_metadata_sha256),"缺少原生周期来源摘要");
    require(channel&&typeof channel.channel==="string"&&Object.hasOwn(referenceUnits,channel.kind),"无效原生观测通道");
    require(reference&&hash(reference.sha256)&&typeof reference.source==="string"&&reference.source.trim()&&reference.source.length<=500&&typeof reference.file==="string","缺少参考数据来源或原始字节摘要");
    const unit=referenceUnits[channel.kind].label;
    return {format:"eon-reference-waveform-protocol",schema_version:1,run:{id:run.id,cycles:run.cycles,period_s:run.period_s,converged:run.converged,provenance:clone(p),source_status:run.source_status??"not_provided"},
        channel:{id:channel.channel,kind:channel.kind,object:channel.object??null,domain:channel.domain??null,cell:channel.cell??null,x_m:channel.x_m??null},
        reference:{source:reference.source.trim(),file:reference.file,sha256:reference.sha256},offset_s:value(offset,"手工偏移",{signed:true,min:-Infinity}),unit,
        limits:{max_rmse:value(limits.max_rmse,"RMSE 上限"),max_abs_error:value(limits.max_abs_error,"最大绝对误差上限"),
            min_sample_coverage:value(limits.min_sample_coverage,"最小参考点覆盖率",{min:0,max:1}),max_native_gap_s:value(limits.max_native_gap_s,"最大插值间隔")},
        scope:"user-declared protocol frozen before this comparison; not independent proof of preregistration or literature reproduction"};
}
export function evaluateReferenceProtocol(protocol,result){
    require(protocol?.format==="eon-reference-waveform-protocol"&&protocol.schema_version===1&&result?.method==="linear_native_at_reference_samples_no_extrapolation"&&result.offset_s===protocol.offset_s,"比较结果与冻结协议不一致");
    require(["rmse","max_abs_error","sample_coverage","max_native_interpolation_gap_s"].every(k=>finite(result[k])&&result[k]>=0)&&result.sample_coverage<=1,"无效对照指标");
    const l=protocol.limits;
    const checks=[["rmse",result.rmse,l.max_rmse,"max"],["max_abs_error",result.max_abs_error,l.max_abs_error,"max"],
        ["sample_coverage",result.sample_coverage,l.min_sample_coverage,"min"],["max_native_interpolation_gap_s",result.max_native_interpolation_gap_s,l.max_native_gap_s,"max"]].map(([metric,observed,limit,direction])=>({metric,observed,limit,direction,met:direction==="max"?observed<=limit:observed>=limit}));
    require(checks.every(c=>finite(c.limit)&&c.limit>=0),"无效冻结阈值");
    const all=checks.every(c=>c.met);
    return {protocol:clone(protocol),checks,criteria_met:protocol.run.converged===true&&all,
        status:protocol.run.converged!==true?"diagnostic_only_nonconverged":all?"declared_waveform_limits_met":"declared_waveform_limits_not_met",
        scope:"only this waveform, explicit limits and stated coverage; no whole-model, paper or clinical validation claim"};
}
