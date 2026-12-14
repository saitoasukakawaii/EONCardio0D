import {researchViews} from "./research_export.js";
// Offline, printable HTML generated from an existing native evidence report.
// All dynamic text is escaped; no active content, remote resources or URLs.
const escape=s=>String(s??"未提供").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const cell=x=>"<td>"+escape(x)+"</td>";
const fmt=x=>typeof x==="number"&&Number.isFinite(x)?x.toPrecision(7):x===null||x===undefined?"未提供":String(x);
function table(headers,rows){
    return "<table><thead><tr>"+headers.map(h=>"<th>"+escape(h)+"</th>").join("")+"</tr></thead><tbody>"+rows.map(r=>"<tr>"+r.map(cell).join("")+"</tr>").join("")+"</tbody></table>";
}
function pairs(obj){return table(["字段","值"],Object.entries(obj??{}).map(([k,v])=>[k,typeof v==="object"&&v!==null?JSON.stringify(v):fmt(v)]));}
function page(title,body){
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; base-uri \'none\'; form-action \'none\'"><title>'+escape(title)+'</title><style>'+
        'html{background:#edf1f5;color:#233247;font:14px/1.6 system-ui,"Microsoft YaHei",sans-serif}body{box-sizing:border-box;max-width:1000px;margin:24px auto;padding:32px;background:white}h1{font-size:25px;margin:0 0 8px}h2{font-size:16px;border-bottom:1px solid #cbd5e1;padding-bottom:6px;margin:26px 0 12px}p{margin:8px 0}.muted{color:#52647a}.lead{border-left:3px solid #155d9a;padding-left:12px}table{width:100%;border-collapse:collapse;font-size:12px;margin:10px 0}th,td{border:1px solid #d2dce6;padding:6px 8px;text-align:left;overflow-wrap:anywhere;vertical-align:top}th{background:#f2f5f8}td{font-variant-numeric:tabular-nums}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:11px/1.45 monospace;background:#f5f7fa;padding:10px}svg{width:100%;height:auto;border:1px solid #d2dce6}footer{margin-top:24px;border-top:1px solid #cbd5e1;padding-top:8px;font-size:11px;color:#52647a}@media print{html{background:white}body{max-width:none;margin:0;padding:0}h2{break-after:avoid}thead{display:table-header-group}tr{break-inside:avoid}pre{background:white}svg{break-inside:avoid}@page{size:A4;margin:15mm}}'+
        '</style></head><body><header><h1>'+escape(title)+'</h1><p class="muted">EONCardio · 0D–1D 原生数值计算 · 离线报告</p></header>'+body+'<footer>由完成作业的原生报告生成；无临床适用性、文献复现或独立物理验证声明。浏览器可打印为 PDF，原始 JSON/CSV 仍是复算依据。</footer></body></html>';
}
export function computationHtml(report){
    if(report?.format!=="eon-native-computation-report"||report.schema_version!==1)throw Error("无效原生计算报告");
    const status=report.mode==="periodic"?(report.converged?"周期已收敛":"周期未收敛 · 仅诊断"):"固定时长完成（不表示周期稳态）";
    const audit=report.independent_transient_audit,meta=report.periodic_metadata;
    let body='<p class="lead">'+escape(status)+'</p><h2>1. 作业身份</h2>'+pairs({job_id:report.job_id,mode:report.mode,scope:report.scope})+
        '<h2>2. 原生完成收据</h2>'+pairs(report.native_completion)+
        '<h2>3. 周期状态</h2>'+(meta?pairs(meta):'<p>不适用或未提供。</p>')+
        '<h2>4. 独立瞬态收支</h2>';
    if(audit){
        body+=pairs(Object.fromEntries(Object.entries(audit).filter(([k,v])=>!Array.isArray(v))));
        body+=table(["原生接口","最大绝对残差 (m³)","累计残差 (m³)"],(audit.junctions??[]).map(j=>[j.junction,fmt(j.max_abs_residual),fmt(j.cumulative_residual)]));
        body+=table(["原生子域","储量变化 (m³)","端口净入 (m³)","其他净入 (m³)","累计残差 (m³)"],(audit.domains??[]).map(d=>[d.domain,fmt(d.storage_change),fmt(d.port_inward),fmt(d.external_inward),fmt(d.cumulative_residual)]));
    }else body+='<p>独立瞬态收支未提供；不推断守恒通过。</p>';
    body+='<h2>5. 同步覆盖</h2>'+(report.synchronization?pairs(report.synchronization):'<p>未提供精确匹配证据。</p>')+
        '<h2>6. 原生配置概览</h2>'+pairs({domains:report.manifest.domains.length,junctions:report.manifest.junctions.length,...report.manifest.settings})+
        table(["域编号","维度","原生端口数"],report.manifest.domains.map((d,i)=>[i,d.dimension,Array.isArray(d.ports)?d.ports.length:"未提供"]))+
        '<h2>7. 原始文件字节摘要</h2>'+pairs(report.provenance)+'<p class="muted">摘要指向服务器记录的原始字节，不是本页重新序列化的 JSON 摘要；不是数字签名。</p>'+
        '<h2>8. 已保留文件与原始字节摘要</h2>'+table(["文件名","字节数","SHA-256"],(report.retained_native_files??[]).map(x=>[x,report.native_file_inventory?.[x]?.bytes??"未提供",report.native_file_inventory?.[x]?.sha256??"未提供"]))+
        '<h2>附录：完整原生 manifest</h2><pre>'+escape(JSON.stringify(report.manifest,null,2))+'</pre>';
    return page("原生混合计算报告",body);
}
function chart(series,unit){
    const colors=["#245b9c","#ae502b","#16775c","#7444a0"];
    let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
    for(const s of series)for(const p of s.rows){if(!Number.isFinite(p.t)||!Number.isFinite(p.value))throw Error("无效报告曲线");xmin=Math.min(xmin,p.t);xmax=Math.max(xmax,p.t);ymin=Math.min(ymin,p.value);ymax=Math.max(ymax,p.value);}
    if(!(xmax>xmin))return "<p>无可绘制时间跨度。</p>";
    if(ymax===ymin){const p=Math.max(1e-12,Math.abs(ymin)*1e-6);ymin-=p;ymax+=p;}
    const traces=series.map((s,i)=>{
        const stride=Math.max(1,Math.ceil(s.rows.length/1500)),points=s.rows.filter((_,j)=>j%stride===0||j===s.rows.length-1).map(p=>[65+610*(p.t-xmin)/(xmax-xmin),175-145*(p.value-ymin)/(ymax-ymin)].map(x=>x.toFixed(3)).join(",")).join(" ");
        return '<polyline points="'+points+'" stroke="'+colors[i%4]+'" stroke-width="1.8" fill="none"/>';
    }).join("");
    return '<svg viewBox="0 0 700 205" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="原生比较波形"><path d="M65 20V175H675" fill="none" stroke="#94a3b8"/>'+traces+
        '<g font-size="10" fill="#475569"><text x="5" y="30">'+escape(fmt(ymax))+'</text><text x="5" y="175">'+escape(fmt(ymin))+'</text><text x="65" y="195">'+escape(fmt(xmin))+' s</text><text x="675" y="195" text-anchor="end">'+escape(fmt(xmax))+' s</text><text x="350" y="15" text-anchor="middle">'+escape(unit)+'</text></g></svg>'+
        '<p>'+series.map((s,i)=>'<span style="color:'+colors[i%4]+'">■ '+escape(s.name)+'</span>').join("　")+'</p><p class="muted">仅绘图抽稀；所有误差由完整比较数据计算。</p>';
}
export function comparisonHtml(report){
    if(report?.format!=="eon-native-run-comparison"||report.schema_version!==1)throw Error("无效原生比较报告");
    const aligned=report.alignment==="piecewise_linear_common_window";
    const body='<p class="lead">'+(aligned?"分段线性重建的共同窗口时间加权比较":"严格同原生网格的离散样本比较")+'</p>'+
        (report.unconverged_periodic?'<p>包含未收敛末拍，仅供诊断。</p>':'')+
        '<h2>1. 对比约定</h2>'+pairs({baseline:report.baseline_name,quantity:report.quantity,mode:report.mode,location:report.location,metric_convention:report.metric_convention,samples:report.samples,window_s:report.window_s,max_allowed_native_gap_s:report.max_allowed_native_gap_s})+
        '<h2>2. 波形</h2>'+chart(report.series,report.unit)+
        '<h2>3. SI 误差指标</h2>'+table(["工况","Bias","MAE","RMSE","最大绝对差"],report.metrics.map(m=>[m.name,...[m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si].map(fmt)]))+
        (aligned?'<h2>4. 原生采样覆盖</h2>'+table(["作业","原生点数","相交原生区间","最大原生间隔 (s)"],report.coverage.map(c=>[c.job_id,c.native_samples,c.intersecting_native_intervals,fmt(c.max_native_gap_s)]))+'<p>积分对分段线性重建精确；不代表真实连续解的误差。不外推、不自动移相。</p>':'')+
        '<h2>来源收据</h2>'+table(["工况","作业 ID","原生 manifest SHA-256","周期收敛","来源状态"],report.cases.map(c=>[c.name,c.job_id,c.provenance.manifest_sha256,c.converged===null?"不适用":String(c.converged),report.archive_sources?.find(s=>s.job_id===c.job_id)?.source??"未提供"]));
    return page("多工况原生观测比较报告",body);
}

export function researchComparisonHtml(report){
    const views=researchViews(report);
    if(report.format==="eon-native-run-comparison")return comparisonHtml(report);
    const spatial=report.format==="eon-native-spatial-probe-comparison";
    let body='<p class="lead">'+(spatial?"多空间探针离散原生误差报告":"多物理量同步原生采样报告")+'</p>'+
        '<p>仅作数值诊断；严格共同原生时间网格，不插值、不移相。'+(spatial?"仅代表已归档的离散单元，不代表全血管误差。":"")+'</p>'+
        (report.unconverged_periodic?'<p>包含未收敛末拍，仅供诊断。</p>':'')+
        '<h2>比较约定</h2>'+pairs({mode:report.mode,baseline_job_id:report.baseline_job_id,job_ids:report.job_ids,time_semantics:report.time_semantics,alignment:report.alignment,samples:report.times_s.length,start_s:report.times_s[0],end_s:report.times_s.at(-1),target:report.target,spatial_scope:report.spatial_scope})+
        '<h2>匹配覆盖</h2>'+table(["作业","捕获数","匹配数","未匹配或排除"],report.coverage.map(c=>[c.job_id,c.captured_cells??c.captured_channels,c.matched_cells??c.common_channels,JSON.stringify(c.unmatched_cells??c.excluded_channels)]));
    if(report.selected_frame)body+='<h2>选择的原生采样帧</h2>'+pairs({sample_index:report.selected_frame.sample_index,t_s:report.selected_frame.t_s})+
        table(["作业","观测","物理量","位置","SI 原值","来源状态"],report.selected_frame.observations.map(o=>[o.job_id,o.name,o.quantity,JSON.stringify(o.location),fmt(o.value_si),o.source]));
    for(const [i,p] of views.entries()){
        body+='<h2>通道 '+(i+1)+'：'+escape(p.quantity)+' · '+escape(p.location.object)+'</h2>'+pairs({location:p.location,unit:p.unit,samples:p.samples,metric_convention:p.metric_convention})+
            chart(p.series,p.unit)+table(["候选观测","Bias (SI)","MAE (SI)","RMSE (SI)","最大绝对差 (SI)"],p.metrics.map(m=>[m.name,...[m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si].map(fmt)]))+
            table(["观测","作业","manifest SHA-256","原生工程 SHA-256","周期收敛","来源状态"],p.cases.map(c=>[c.name,c.job_id,c.provenance.manifest_sha256,c.provenance.source_graph_sha256,c.converged===null?"不适用":String(c.converged),p.archive_sources?.find(s=>s.job_id===c.job_id)?.source??"未提供"]));
    }
    return page(spatial?"多空间探针原生对照报告":"多物理量原生同步对照报告",body);
}
