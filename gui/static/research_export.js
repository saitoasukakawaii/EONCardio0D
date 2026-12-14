// Export only completed archive comparisons, not new solver results.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const units={pressure_pa:"Pa",flow_m3_s:"m3/s",area_m2:"m2",volume_m3:"m3"};
const metrics=["bias_si","mae_si","rmse_si","max_abs_si"];
const finite=Number.isFinite;
const MAX_CSV=32*1024*1024;
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
export function researchViews(report){
    require(report?.schema_version===1&&["eon-native-run-comparison","eon-native-synchronized-panel-comparison","eon-native-spatial-probe-comparison"].includes(report.format),"不支持的科研比较报告");
    const views=report.format==="eon-native-run-comparison"?[report]:report.panels??report.probes;
    require(Array.isArray(views)&&views.length>=1&&views.length<=4,"无效科研比较通道数");
    for(const p of views){
        require(p.format==="eon-native-run-comparison"&&p.schema_version===1&&Object.hasOwn(units,p.quantity)&&["transient","periodic"].includes(p.mode),"无效比较物理量或时间语义");
        require(Array.isArray(p.cases)&&p.cases.length>=2&&p.cases.length<=4&&p.cases[0].job_id===p.baseline_job_id&&new Set(p.cases.map(c=>c.job_id)).size===p.cases.length,"无效比较作业身份");
        require(Array.isArray(p.metrics)&&p.metrics.length===p.cases.length-1&&new Set(p.metrics.map(m=>m.job_id)).size===p.metrics.length&&p.metrics.every(m=>p.cases.slice(1).some(c=>c.job_id===m.job_id)&&metrics.every(k=>finite(m[k]))),"无效比较误差指标");
        for(const c of p.cases){
            require(c.quantity===p.quantity&&c.mode===p.mode&&hash(c.provenance?.manifest_sha256)&&hash(c.provenance?.source_graph_sha256)&&c.location&&JSON.stringify(c.location)===JSON.stringify(p.location),"原生观测身份或来源不一致");
            require(Array.isArray(c.rows)&&c.rows.length>=2&&c.rows.length<=20000&&c.rows.every((r,i)=>finite(r.t)&&r.t>=0&&finite(r.value_si)&&(!i||r.t>c.rows[i-1].t)),"无效原生观测采样");
        }
    }
    return views;
}
function source(p,c){return p.archive_sources?.find(s=>s.job_id===c.job_id)?.source??"not_provided";}
function identity(p,c){return [c.job_id,c.name,c.provenance.manifest_sha256,c.provenance.source_graph_sha256,source(p,c),c.converged===null?"not_applicable":String(c.converged)];}
const fields=["job_id","observation","manifest_sha256","graph_sha256","source_status","periodic_converged"];
const prefix=["report_format","channel_index","mode","time_semantics","alignment","quantity","si_unit","source","domain","object","cell","x_m"];
function common(report,p,i){const l=p.location;return [report.format,i+1,p.mode,p.mode==="periodic"?"native_last_cycle_phase_s":"native_absolute_time_s",p.alignment??report.alignment??"exact_native_grid",p.quantity,units[p.quantity],l.source,l.domain,l.object,l.cell,l.x_m];}
// Quote every text field; neutralize spreadsheet formulas, including after whitespace.
function csvCell(v){
    if(v===null||v===undefined)return "";
    if(typeof v==="number"){require(finite(v),"非有限 CSV 数值");return String(v);}
    let s=String(v);
    if(/^[\s\uFEFF]*[=+@-]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;
    return '"'+s.replace(/"/g,'""')+'"';
}
function csvWriter(header){
    const chunks=[],encoder=new TextEncoder();let bytes=0;
    function add(row){const line=row.map(csvCell).join(",")+"\r\n";bytes+=encoder.encode(line).byteLength;require(bytes<=MAX_CSV,"CSV 超过 32 MiB 预算；请缩小观测或工况范围");chunks.push(line);}
    add(header);return {add,finish:()=>chunks.join("")};
}
export function comparisonMetricsCsv(report){
    const views=researchViews(report);
    const out=csvWriter([...prefix,...fields.map(x=>"baseline_"+x),...fields.map(x=>"candidate_"+x),"comparison_samples","window_start_s","window_end_s","max_allowed_native_gap_s","metric_convention",...metrics]);
    for(const [i,p] of views.entries()){
        const base=p.cases[0];
        for(const m of p.metrics){
            const c=p.cases.find(c=>c.job_id===m.job_id);
            out.add([...common(report,p,i),...identity(p,base),...identity(p,c),p.samples,p.window_s?.[0],p.window_s?.[1],p.max_allowed_native_gap_s,p.metric_convention,...metrics.map(k=>m[k])]);
        }
    }
    return out.finish();
}
export function comparisonSamplesCsv(report){
    const views=researchViews(report),out=csvWriter([...prefix,...fields,"sample_kind","sample_index","time_s","value_si"]);
    for(const [i,p] of views.entries())for(const c of p.cases){
        const fixed=[...common(report,p,i),...identity(p,c),"original_native_observation"];
        for(const [j,row] of c.rows.entries())out.add([...fixed,j,row.t,row.value_si]);
    }
    return out.finish();
}
