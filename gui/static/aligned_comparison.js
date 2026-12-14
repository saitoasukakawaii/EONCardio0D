// Explicit common-window comparison of piecewise-linear native point samples.
// Integral metrics are exact for the reconstruction, not the unknown physical waveform.
import {probeQuantities} from "./probe_workbench.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const clone=x=>JSON.parse(JSON.stringify(x));
const MAX_POINTS=20000;
function validate(cases){
    require(Array.isArray(cases)&&cases.length>=2&&cases.length<=4,"请选择2–4个工况");
    const base=cases[0],ids=new Set(),names=new Set();
    require(Object.hasOwn(probeQuantities,base.quantity)&&["transient","periodic"].includes(base.mode),"无效物理量或时间语义");
    for(const c of cases){
        require(typeof c.job_id==="string"&&c.job_id&&!ids.has(c.job_id)&&typeof c.name==="string"&&c.name.trim()&&!names.has(c.name),"需要不同作业和名称");
        ids.add(c.job_id);names.add(c.name);
        require(c.mode===base.mode&&c.quantity===base.quantity&&JSON.stringify(c.location)===JSON.stringify(base.location),"工况原生位置、物理量或时间语义不一致");
        require(hash(c.provenance?.manifest_sha256),"缺少原生 manifest 摘要");
        require(Array.isArray(c.rows)&&c.rows.length>=2&&c.rows.length<=MAX_POINTS&&c.rows.every((r,i)=>finite(r.t)&&r.t>=0&&finite(r.value_si)&&(!i||r.t>c.rows[i-1].t)),"原生波形存在缺失或非递增时刻");
    }
    return base;
}
export function commonTimeWindow(cases){
    validate(cases);
    const start=Math.max(...cases.map(c=>c.rows[0].t)),end=Math.min(...cases.map(c=>c.rows.at(-1).t));
    require(end>start,"没有正长度的共同原生时间区间");
    return {start,end};
}
function linearAt(rows,t){
    let lo=0,hi=rows.length-1;
    require(t>=rows[0].t&&t<=rows[hi].t,"禁止外推");
    while(hi-lo>1){const m=(lo+hi)>>>1;if(rows[m].t<=t)lo=m;else hi=m;}
    const a=rows[lo],b=rows[hi];
    if(a.t===t)return a.value_si;if(b.t===t)return b.value_si;
    const w=(t-a.t)/(b.t-a.t),v=(1-w)*a.value_si+w*b.value_si;
    require(finite(v),"插值溢出");return v;
}
export function compareReconstructedRuns(cases,{start,end,maxGap}){
    const base=validate(cases),overlap=commonTimeWindow(cases);
    require(finite(start)&&finite(end)&&start>=overlap.start&&end<=overlap.end&&end>start,"比较窗口必须完全位于共同原生区间");
    require(finite(maxGap)&&maxGap>0,"必须指定允许跨越的最大原生采样间隔 (s)");
    const duration=end-start;
    require(finite(duration)&&duration>0,"无效窗口时长");
    const grid=new Set([start,end]),coverage=[];
    for(const c of cases){
        let largest=0,intervals=0;
        for(let i=1;i<c.rows.length;i++){
            const a=c.rows[i-1],b=c.rows[i];
            if(b.t<=start||a.t>=end)continue;
            const gap=b.t-a.t;largest=Math.max(largest,gap);intervals++;
            require(gap<=maxGap,"工况 "+c.name+" 的原生采样间隔超过声明上限");
        }
        for(const r of c.rows)if(r.t>start&&r.t<end)grid.add(r.t);
        coverage.push({job_id:c.job_id,native_samples:c.rows.length,intersecting_native_intervals:intervals,max_native_gap_s:largest});
    }
    const times=[...grid].sort((a,b)=>a-b),sampled=cases.map(c=>times.map(t=>linearAt(c.rows,t)));
    const metrics=cases.slice(1).map((c,k)=>{
        const ds=sampled[k+1].map((v,i)=>v-sampled[0][i]);
        require(ds.every(finite),"差值溢出");
        let mean=0,mae=0,ms=0,max=0;
        for(let i=1;i<times.length;i++){
            const a=ds[i-1],b=ds[i],w=(times[i]-times[i-1])/duration;
            const aa=Math.abs(a),bb=Math.abs(b),cross=(a<0&&b>0)||(a>0&&b<0);
            // Integral of the linear difference and its square; split |d| at a zero crossing.
            const absMean=cross?(aa*(aa/(aa+bb))+bb*(bb/(aa+bb)))/2:(aa/2+bb/2);
            mean+=w*(a/2+b/2);mae+=w*absMean;ms+=w*(a*a+a*b+b*b)/3;
            max=Math.max(max,aa,bb);
        }
        const out={job_id:c.job_id,name:c.name,bias_si:mean,mae_si:mae,rmse_si:Math.sqrt(Math.max(0,ms)),max_abs_si:max};
        require([out.bias_si,out.mae_si,out.rmse_si,out.max_abs_si].every(finite),"时间积分误差溢出");
        return out;
    });
    const [scale,unit]=probeQuantities[base.quantity];
    require(sampled.every(v=>v.every(x=>finite(x*scale))),"显示单位换算溢出");
    return {schema_version:1,format:"eon-native-run-comparison",alignment:"piecewise_linear_common_window",mode:base.mode,quantity:base.quantity,unit,
        location:clone(base.location),baseline_job_id:base.job_id,baseline_name:base.name,window_s:[start,end],max_allowed_native_gap_s:maxGap,coverage,
        metric_convention:"time-weighted exact integrals of piecewise-linear candidate minus baseline in SI; not native discrete metrics",
        diagnostic_only:true,unconverged_periodic:cases.some(c=>c.mode==="periodic"&&!c.converged),samples:times.length,
        metrics,cases:clone(cases),series:cases.map((c,k)=>({name:c.name,rows:times.map((t,i)=>({t,value:sampled[k][i]*scale}))}))};
}
