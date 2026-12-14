import {validateFileInventory,validateArchivePayload,makeResultArchive,readResultArchive,ARCHIVE_MAX_BYTES,ARCHIVE_MAX_JOBS,ARCHIVE_MAX_OBSERVATIONS_PER_JOB,observationKey} from "./portable_result_archive.js";
import {commonTimeWindow,compareReconstructedRuns} from "./aligned_comparison.js";
import {computationHtml,comparisonHtml,researchComparisonHtml} from "./printable_report.js";
import {comparisonMetricsCsv,comparisonSamplesCsv} from "./research_export.js";
import {buildManifestResponseComparison} from "./manifest_response.js";
import {reviewRunDiagnostics,reviewLimits} from "./run_diagnostics.js";
// Explicit, bounded run snapshots and auditable discrete same-grid comparisons.
import {compareProbes,probeQuantities} from "./probe_workbench.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const clone=x=>JSON.parse(JSON.stringify(x));
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const MAX_POINTS=20000,MAX_CASES=ARCHIVE_MAX_JOBS,MAX_OBSERVATIONS=ARCHIVE_MAX_JOBS*ARCHIVE_MAX_OBSERVATIONS_PER_JOB,MAX_BYTES=8*1024*1024;
const size=x=>new TextEncoder().encode(JSON.stringify(x)).byteLength;
function provenance(summary){
    const p=summary?.provenance;
    require(p&&hash(p.source_graph_sha256)&&hash(p.manifest_sha256)&&p.manifest_sha256===summary.manifest_sha256&&hash(p.completion_sha256)&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime?.[k])),"缺少有效原生计算来源收据");
    if(summary.mode==="periodic")require(hash(p.periodic_metadata_sha256),"缺少原生周期元数据摘要");
    return clone(p);
}
export function buildRunReport(info,manifest,receipt,{audit=null,periodic=null,sync=null}={}){
    require(info?.status==="completed"&&typeof info.id==="string"&&info.id&&["transient","periodic"].includes(info.summary?.mode),"仅已完成原生作业可生成报告");
    const mode=info.summary.mode,p=provenance(info.summary);
    require(manifest?.version===1&&Array.isArray(manifest.domains)&&Array.isArray(manifest.junctions)&&receipt?.status==="completed","缺少本次原生 manifest 或完成收据");
    if(mode==="periodic"){
        require(receipt.mode==="periodic"&&typeof periodic?.converged==="boolean"&&periodic.converged===receipt.converged&&periodic.converged===info.summary.converged&&periodic.cycles===info.summary.cycles,"周期收敛收据不一致");
    }else{
        require(receipt.mode!=="periodic","瞬态收据类型不一致");
        if(audit)require(audit.mode==="transient"&&audit.accepted_steps===receipt.accepted_steps,"独立收支与完成收据不一致");
    }
    return {schema_version:1,format:"eon-native-computation-report",job_id:info.id,mode,
        converged:mode==="periodic"?periodic.converged:null,
        scope:info.legacy_read_only?"read-only historical network evidence; original junction settings and file identities preserved; not an online computation or calibration baseline":info.offline?"offline original file consistency checked; numerical diagnostics only; not a live job, signature, clinical or literature validation claim":"numerical diagnostics only; no clinical or literature validation claim",
        ...(info.offline?{result_source:"offline_verified_native_evidence"}:{}),
        provenance:p,manifest:clone(manifest),native_completion:clone(receipt),
        periodic_metadata:periodic?clone(periodic):null,
        independent_transient_audit:audit?clone(audit):null,
        synchronization:sync?clone(sync):null,
        retained_native_files:Object.keys(info.files??{}).sort(),
        native_file_inventory:info.summary.native_file_inventory?validateFileInventory(info.summary.native_file_inventory,Object.keys(info.files??{}),p,mode):null};
}
export function captureRun(report,dataset,probe,quantity,name){
    require(report?.format==="eon-native-computation-report"&&dataset?.id===report.job_id&&dataset.mode===report.mode&&dataset.converged===report.converged,"快照与完成作业身份不一致");
    require(typeof name==="string"&&name.trim().length>0&&name.length<=64,"工况名称须为1–64字符");
    const r=compareProbes(dataset,[probe],quantity),s=r.series[0];
    require(s.rows.length<=MAX_POINTS,"快照超过 20000 个原生采样点，请下载原始 CSV");
    return {name:name.trim(),job_id:report.job_id,mode:report.mode,converged:report.converged,
        provenance:clone(report.provenance),quantity,unit:r.unit,
        location:{source:s.source,domain:s.domain,object:s.object,cell:s.cell,x_m:s.x_m},
        rows:s.rows.map(({t,value_si})=>({t,value_si}))};
}
export function compareRuns(cases){
    require(Array.isArray(cases)&&cases.length>=2&&cases.length<=MAX_CASES,"请选择2–4个已完成作业快照");
    const base=cases[0],seen=new Set(),names=new Set();
    require(Object.hasOwn(probeQuantities,base.quantity)&&["transient","periodic"].includes(base.mode),"无效物理量或时间语义");
    const times=base.rows.map(r=>r.t);
    require(times.length>=2&&times.length<=MAX_POINTS&&times.every((t,i)=>finite(t)&&(!i||t>times[i-1])),"无效原生比较时间网格");
    for(const c of cases){
        require(typeof c.name==="string"&&c.name.trim()&&typeof c.job_id==="string"&&c.job_id&&!seen.has(c.job_id)&&!names.has(c.name),"须为不同作业和名称");seen.add(c.job_id);names.add(c.name);
        require(c.mode===base.mode&&c.quantity===base.quantity&&equal(c.location,base.location),"工况的原生域、物理量、位置或时间语义不同");
        require(c.rows.length===times.length&&c.rows.every((r,i)=>r.t===times[i]&&finite(r.value_si)),"原生时间网格或数值不一致；不插值、不自动移相");
        require(hash(c.provenance?.manifest_sha256),"缺少原生 manifest 摘要");
    }
    const [scale,unit]=probeQuantities[base.quantity];
    const metrics=cases.slice(1).map(c=>{
        let sum=0,squares=0,abs=0,max=0;
        for(let i=0;i<times.length;i++){
            const d=c.rows[i].value_si-base.rows[i].value_si;
            sum+=d;abs+=Math.abs(d);squares+=d*d;max=Math.max(max,Math.abs(d));
        }
        const out={job_id:c.job_id,name:c.name,bias_si:sum/times.length,mae_si:abs/times.length,rmse_si:Math.sqrt(squares/times.length),max_abs_si:max};
        require([out.bias_si,out.mae_si,out.rmse_si,out.max_abs_si].every(finite),"比较指标溢出");
        return out;
    });
    return {schema_version:1,format:"eon-native-run-comparison",mode:base.mode,quantity:base.quantity,unit,
        location:clone(base.location),baseline_job_id:base.job_id,baseline_name:base.name,
        metric_convention:"unweighted native sample differences in SI, candidate minus baseline",
        diagnostic_only:true,unconverged_periodic:cases.some(c=>c.mode==="periodic"&&!c.converged),samples:times.length,
        metrics,cases:clone(cases),series:cases.map(c=>({name:c.name,rows:c.rows.map(r=>({t:r.t,value:r.value_si*scale}))}))};
}

// Selection changes only the comparison view, not the archived runs.
export function selectComparisonCases(cases,selectedIds,baselineId){
    require(Array.isArray(cases)&&cases.length<=MAX_CASES&&Array.isArray(selectedIds)&&selectedIds.length>=2&&selectedIds.length<=MAX_CASES,"请选择 2–4 个已捕获工况");
    const known=new Map(cases.map(c=>[c.job_id,c])),ids=new Set(selectedIds);
    require(known.size===cases.length&&ids.size===selectedIds.length&&selectedIds.every(id=>known.has(id))&&ids.has(baselineId),"比较工况或基准作业身份无效");
    return [known.get(baselineId),...cases.filter(c=>c.job_id!==baselineId&&ids.has(c.job_id))];
}

// Select at most one channel from each independent native job. The
// existing comparison kernels still reject unlike locations/quantities.
export function selectObservationCases(cases,selectedKeys,baselineKey){
    require(Array.isArray(cases)&&cases.length<=MAX_OBSERVATIONS&&Array.isArray(selectedKeys)&&selectedKeys.length>=2&&selectedKeys.length<=MAX_CASES,"请选择 2–4 个不同作业的观测");
    const known=new Map(cases.map(c=>[observationKey(c),c])),keys=new Set(selectedKeys);
    require(known.size===cases.length&&keys.size===selectedKeys.length&&selectedKeys.every(k=>known.has(k))&&keys.has(baselineKey),"比较观测或基准身份无效");
    const chosen=[known.get(baselineKey),...cases.filter(c=>observationKey(c)!==baselineKey&&keys.has(observationKey(c)))];
    require(new Set(chosen.map(c=>c.job_id)).size===chosen.length,"每个原生作业只能选一个观测进行同一比较");
    return chosen;
}
export function defaultObservationSelection(cases){
    const jobs=new Set(),keys=[];
    for(const c of cases)if(!jobs.has(c.job_id)){jobs.add(c.job_id);keys.push(observationKey(c));}
    return keys;
}
// Build a strict, common-native-grid panel report from already captured runs.
// The selected observations choose jobs, not the quantities to display.
const panelKey=c=>JSON.stringify([c.quantity,c.location.source,c.location.domain,c.location.object,c.location.cell,c.location.x_m]);
export function buildSynchronizedPanels(cases,jobIds,baselineJobId){
    require(Array.isArray(cases)&&cases.length<=MAX_OBSERVATIONS&&Array.isArray(jobIds)&&jobIds.length>=2&&jobIds.length<=MAX_CASES,"请选择 2–4 个不同原生作业");
    const ids=new Set(jobIds);
    require(ids.size===jobIds.length&&ids.has(baselineJobId),"同步比较作业或基准身份无效");
    const ordered=[baselineJobId,...jobIds.filter(id=>id!==baselineJobId)];
    const groups=ordered.map(id=>cases.filter(c=>c.job_id===id));
    require(groups.every(g=>g.length>=1&&g.length<=ARCHIVE_MAX_OBSERVATIONS_PER_JOB),"原生作业观测缺失或超限");
    const mode=groups[0][0].mode;
    require(["transient","periodic"].includes(mode)&&groups.every(g=>g.every(c=>c.mode===mode&&c.converged===g[0].converged&&equal(c.provenance,g[0].provenance))),"原生时间语义或同一作业来源不一致");
    const maps=groups.map(g=>new Map(g.map(c=>[panelKey(c),c])));
    require(maps.every((m,i)=>m.size===groups[i].length),"重复原生面板通道");
    const keys=[...maps[0].keys()].filter(k=>maps.every(m=>m.has(k)));
    require(keys.length>=2,"同步分屏至少需要两个所有选中作业共同的原生观测通道");
    const panels=keys.map(k=>compareRuns(maps.map(m=>m.get(k))));
    const times=panels[0].cases[0].rows.map(r=>r.t);
    require(times.every(t=>t>=0)&&panels.every(p=>p.cases.every(c=>c.rows.length===times.length&&c.rows.every((r,i)=>r.t===times[i]))),"各面板原生时间网格不一致；同步分屏不插值、不移相");
    require(panels.every(p=>p.series.every(s=>s.rows.every(r=>finite(r.value)))),"同步面板显示单位换算溢出");
    return {format:"eon-native-synchronized-panel-comparison",schema_version:1,mode,baseline_job_id:baselineJobId,job_ids:ordered,
        time_semantics:mode==="periodic"?"native_last_cycle_phase_s":"native_absolute_time_s",alignment:"exact_shared_native_grid",diagnostic_only:true,
        unconverged_periodic:panels.some(p=>p.unconverged_periodic),times_s:times,
        coverage:ordered.map((id,i)=>({job_id:id,captured_channels:groups[i].length,common_channels:keys.length,excluded_channels:groups[i].length-keys.length})),
        panels};
}
export function synchronizedPanelFrame(report,index){
    require(report?.format==="eon-native-synchronized-panel-comparison"&&report.schema_version===1&&Number.isInteger(index)&&index>=0&&index<report.times_s.length,"无效同步原生采样编号");
    const t=report.times_s[index];
    return {sample_index:index,t_s:t,observations:report.panels.flatMap(p=>p.cases.map((c,i)=>({
        job_id:c.job_id,name:c.name,quantity:p.quantity,unit:p.unit,location:clone(p.location),value_si:c.rows[index].value_si,value:p.series[i].rows[index].value,
        source:p.archive_sources?.find(s=>s.job_id===c.job_id)?.source??"not_provided"
    })))};
}

// Spatial comparisons use discrete, explicitly archived probes, never
// interpolate between cells or infer that a partially observed vessel is complete.
const spatialKey=c=>JSON.stringify([c.location.domain,c.location.object,c.quantity]);
const spatialQuantity=q=>["pressure_pa","flow_m3_s","area_m2"].includes(q);
const spatialValid=c=>c?.location?.source==="1d"&&spatialQuantity(c.quantity)&&typeof c.location.domain==="string"&&typeof c.location.object==="string"&&/^(0|[1-9][0-9]{0,8})$/.test(c.location.cell)&&finite(c.location.x_m)&&c.location.x_m>=0;
function spatialGroups(cases,jobIds,baselineJobId){
    require(Array.isArray(cases)&&cases.length<=MAX_OBSERVATIONS&&Array.isArray(jobIds)&&jobIds.length>=2&&jobIds.length<=MAX_CASES,"请选择 2–4 个不同原生作业");
    const ids=new Set(jobIds);
    require(ids.size===jobIds.length&&ids.has(baselineJobId),"空间比较作业或基准身份无效");
    const ordered=[baselineJobId,...jobIds.filter(id=>id!==baselineJobId)];
    const groups=ordered.map(id=>cases.filter(c=>c.job_id===id));
    require(groups.every(g=>g.length>=1&&g.length<=ARCHIVE_MAX_OBSERVATIONS_PER_JOB),"原生作业观测缺失或超限");
    const mode=groups[0][0].mode;
    require(["transient","periodic"].includes(mode)&&groups.every(g=>g.every(c=>c.mode===mode&&c.converged===g[0].converged&&equal(c.provenance,g[0].provenance))),"原生时间语义或同一作业来源不一致");
    return {ordered,groups,mode};
}
function spatialMatches(groups,key){
    const rows=groups.map(g=>g.filter(c=>spatialValid(c)&&spatialKey(c)===key));
    const maps=rows.map(g=>new Map(g.map(c=>[c.location.cell,c])));
    require(maps.every((m,i)=>m.size===rows[i].length),"同一血管物理量存在重复原生单元");
    // A reused label on a changed grid is not enough to claim a matched location.
    const cells=rows[0].filter(c=>maps.every(m=>m.get(c.location.cell)?.location.x_m===c.location.x_m))
        .sort((a,b)=>Number(a.location.cell)-Number(b.location.cell));
    require(cells.every((c,i)=>i===0||c.location.x_m>cells[i-1].location.x_m),"原生单元轴向坐标不严格递增");
    return {rows,cells,maps};
}
export function spatialComparisonTargets(cases,jobIds,baselineJobId){
    const {groups}=spatialGroups(cases,jobIds,baselineJobId);
    const keys=[...new Set(groups[0].filter(spatialValid).map(spatialKey))];
    return keys.map(key=>{
        const {cells}=spatialMatches(groups,key),[domain,object,quantity]=JSON.parse(key);
        return {key,domain,object,quantity,matched_cells:cells.length};
    }).filter(t=>t.matched_cells>=2);
}
export function buildSpatialComparison(cases,jobIds,baselineJobId,targetKey){
    const {ordered,groups,mode}=spatialGroups(cases,jobIds,baselineJobId);
    const target=spatialComparisonTargets(cases,jobIds,baselineJobId).find(t=>t.key===targetKey);
    require(target,"同一血管、物理量至少需要两个各作业共同的原生单元及坐标");
    const {rows,cells,maps}=spatialMatches(groups,targetKey);
    const matched=cells.flatMap(c=>maps.map(m=>m.get(c.location.cell)));
    const report=buildSynchronizedPanels(matched,ordered,baselineJobId);
    const probes=report.panels.sort((a,b)=>Number(a.location.cell)-Number(b.location.cell));
    const common=new Set(cells.map(c=>c.location.cell));
    return {format:"eon-native-spatial-probe-comparison",schema_version:1,mode,baseline_job_id:baselineJobId,job_ids:ordered,
        target:{domain:target.domain,object:target.object,quantity:target.quantity},unit:probes[0].unit,
        time_semantics:report.time_semantics,alignment:report.alignment,times_s:report.times_s,diagnostic_only:true,
        spatial_scope:"discrete archived native cells only; no spatial interpolation or whole-vessel error",
        unconverged_periodic:report.unconverged_periodic,
        coverage:ordered.map((id,i)=>({job_id:id,captured_cells:rows[i].length,matched_cells:cells.length,
            unmatched_cells:rows[i].filter(c=>!common.has(c.location.cell)).map(c=>({cell:c.location.cell,x_m:c.location.x_m}))})),
        probes};
}
export function spatialMetricSeries(report,metric){
    require(report?.format==="eon-native-spatial-probe-comparison"&&["bias_si","mae_si","rmse_si","max_abs_si"].includes(metric),"无效空间误差指标");
    const scale=probeQuantities[report.target.quantity][0];
    return report.job_ids.slice(1).map((id,i)=>({job_id:id,name:"#"+(i+2),rows:report.probes.map(p=>{
        const m=p.metrics.find(m=>m.job_id===id),value=m?.[metric]*scale;
        require(finite(value),"空间指标显示单位换算溢出");
        return {cell:p.location.cell,x_m:p.location.x_m,value,value_si:m[metric]};
    })}));
}

export function createResultArchive({plot,download,downloadHtml,downloadCsv,isLocked}){
    const $=id=>document.getElementById(id),panel=$("run-archive"),groups=$("run-group"),cells=$("run-cell"),quantity=$("run-quantity");
    const make=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    let current=null,data=null,cases=[],comparison=null,busy=false,attempted=false,ioBusy=false;
    let reports=new Map(),imported=new Set(),offlineSources=new Set(),manuallyOpened=false;
    let selected=new Set(),baselineId="",multiReport=null,multiCursors=[],spatialReport=null,manifestReport=null,diagnosticReport=null;
    const baseline=$("run-baseline"),multiSlider=$("run-multi-frame"),multiGrid=$("run-multi-plots");
    const sourceFor=c=>imported.has(observationKey(c))?"imported_archive_raw_files_not_reverified":offlineSources.has(observationKey(c))?"offline_verified_native_evidence":"captured_in_current_session";
    const sourceLabel=s=>({imported_archive_raw_files_not_reverified:"导入档案 · 未核原始文件",offline_verified_native_evidence:"离线原生证据 · 已核文件",captured_in_current_session:"本次会话捕获"})[s]??"未提供";
    const multiMsg=s=>{$("run-multi-status").textContent=s;};
    const spatialTarget=$("run-spatial-target"),spatialMetric=$("run-spatial-metric");
    const spatialMsg=s=>{$("run-spatial-status").textContent=s;};
    const manifestResponse=$("run-manifest-response"),manifestMsg=s=>{$("run-manifest-status").textContent=s;};
    const reviewJob=$("run-review-job"),reviewMsg=s=>{$("run-review-status").textContent=s;};
    const alignment=$("run-alignment"),alignedFields=$("run-align-fields");
    const msg=s=>{$("run-archive-status").textContent=s;};
    const locked=()=>busy||ioBusy||isLocked();
    const payload=()=>({entries:cases.map(snapshot=>({snapshot,report:reports.get(snapshot.job_id)}))});
    function clearReview(){
        diagnosticReport=null;$("run-review-facts").replaceChildren();$("run-review-checks").replaceChildren();$("run-review-export").disabled=true;
        reviewMsg("请选择原生作业及明确诊断阈值；留空表示未配置，不自动判定通过。");
    }
    function clearManifest(){
        manifestReport=null;$("run-manifest-summary").replaceChildren();$("run-manifest-changes").replaceChildren();$("run-manifest-metrics").replaceChildren();
        $("run-manifest-export").disabled=true;manifestMsg("选择工况后比较原生编译配置；不执行求解。");
    }
    function clearComparison(){clearManifest();comparison=null;$("run-compare-plot").replaceChildren();$("run-compare-metrics").replaceChildren();$("run-comparison-export").disabled=true;$("run-comparison-html").disabled=true;}
    function clearMulti(){
        clearManifest();multiReport=null;multiCursors=[];multiGrid.replaceChildren();
        $("run-multi-values").replaceChildren();$("run-multi-metrics").replaceChildren();$("run-multi-time").textContent="";
        multiSlider.value="0";multiSlider.max="0";multiSlider.disabled=true;$("run-multi-export").disabled=true;
        multiMsg("请选择工况后生成同步分屏；不执行求解。");
    }
    function clearSpatial(){
        clearManifest();spatialReport=null;$("run-spatial-plot").replaceChildren();$("run-spatial-rows").replaceChildren();$("run-spatial-export").disabled=true;
        spatialMsg("选择同一血管及物理量的共同原生单元；不执行求解。");
    }
    function invalidateSelection(){
        clearComparison();clearMulti();clearSpatial();clearReview();
        for(const id of ["run-align-start","run-align-end","run-align-gap"])$(id).value="";
        msg("比较选择已变化；请重新执行比较，原始工况档案不变。");
    }
    function selectedCases(){return selectObservationCases(cases,[...selected],baselineId);}
    function captureBlock(){
        if(!current||!data||!quantity.value)return "当前无可捕获的原生观测";
        const g=data.groups.get(groups.value),l=g?.locations.get(cells.value);
        if(!l?.channels.has(quantity.value))return "无效原生观测";
        const sameJob=cases.filter(c=>c.job_id===current.job_id);
        if(!sameJob.length&&reports.size>=MAX_CASES)return "最多保留四个原生作业";
        if(sameJob.length>=ARCHIVE_MAX_OBSERVATIONS_PER_JOB)return "每个原生作业最多四个观测";
        const k=observationKey({job_id:current.job_id,quantity:quantity.value,location:{source:g.source,domain:g.domain,object:g.name,cell:l.cell}});
        if(sameJob.some(c=>observationKey(c)===k))return "该原生通道已捕获";
        if(reports.has(current.job_id)&&!equal(reports.get(current.job_id),current))return "同一作业报告与已归档报告不一致";
        return "";
    }
    function render(){
        if(!selected.has(baselineId)){const first=cases.find(c=>selected.has(observationKey(c)));baselineId=first?observationKey(first):"";}
        baseline.replaceChildren();
        for(const c of cases)if(selected.has(observationKey(c)))baseline.append(new Option(c.name+" · "+c.job_id.slice(0,8),observationKey(c)));
        baseline.value=baselineId;baseline.disabled=locked()||selected.size<2;
        const root=$("run-cases");root.replaceChildren();
        for(const [i,c] of cases.entries()){
            const k=observationKey(c),tr=make("tr"),td=make("td"),button=make("button","移除");
            button.type="button";button.disabled=locked();button.onclick=()=>{if(locked())return;cases.splice(i,1);if(!cases.some(x=>x.job_id===c.job_id))reports.delete(c.job_id);imported.delete(k);offlineSources.delete(k);selected.delete(k);invalidateSelection();render();};td.append(button);
            const pick=make("input");pick.type="checkbox";pick.id="run-select-"+i;pick.checked=selected.has(k);pick.disabled=locked();pick.setAttribute("aria-label","纳入比较 "+c.name);
            pick.onchange=()=>{if(locked())return;if(pick.checked){
                for(const other of cases)if(other.job_id===c.job_id)selected.delete(observationKey(other));
                selected.add(k);
            }else selected.delete(k);invalidateSelection();render();$(pick.id)?.focus();};
            const selection=make("td");selection.append(pick);tr.append(selection);
            for(const v of [c.name,c.job_id.slice(0,8),c.mode==="periodic"?(c.converged?"周期收敛":"周期未收敛"):"瞬态",c.location.object+" [域 "+c.location.domain+"]"+(c.location.source==="1d"?" / cell "+c.location.cell:"")+" / "+c.quantity,c.rows.length])tr.append(make("td",String(v)));
            const source=make("td",imported.has(k)?"导入档案 · 未核原始文件":offlineSources.has(k)?"离线原生证据 · 已核文件":"本次会话捕获");
            const reportButton=make("button","报告 JSON");reportButton.type="button";reportButton.disabled=locked()||!reports.has(c.job_id);
            reportButton.onclick=()=>{if(!locked()&&reports.has(c.job_id))download(reports.get(c.job_id),"native-computation-report-"+c.job_id.slice(0,8)+".json");};
            td.append(reportButton);tr.append(source,td);root.append(tr);
        }
        panel.hidden=!manuallyOpened&&!attempted&&!current&&!cases.length;
        $("run-archive-import").disabled=locked();$("run-archive-export").disabled=locked()||!cases.length;
        $("run-archive-open").disabled=locked();
        const blocked=captureBlock();$("run-capture").disabled=locked()||!!blocked||!$("run-name").value.trim();$("run-capture").title=blocked;
        $("run-report-export").disabled=locked()||!current;$("run-report-html").disabled=locked()||!current;
        $("run-compare").disabled=locked()||selected.size<2;
        $("run-multi-build").disabled=locked()||selected.size<2;
        const priorTarget=spatialTarget.value;spatialTarget.replaceChildren();
        if(selected.size>=2){
            try{
                const chosen=selectedCases();
                for(const t of spatialComparisonTargets(cases,chosen.map(c=>c.job_id),chosen[0].job_id))
                    spatialTarget.append(new Option(t.object+" [域 "+t.domain+"] · "+probeQuantities[t.quantity][2]+" · "+t.matched_cells+" 单元",t.key));
            }catch(e){spatialMsg(e.message);}
        }
        if([...spatialTarget.options].some(o=>o.value===priorTarget))spatialTarget.value=priorTarget;
        spatialTarget.disabled=locked()||!spatialTarget.options.length;
        $("run-spatial-build").disabled=locked()||!spatialTarget.options.length;
        spatialMetric.disabled=locked()||!spatialReport;
        $("run-spatial-export").disabled=locked()||!spatialReport;
        for(const [prefix,report] of [["run-comparison",comparison],["run-multi",multiReport],["run-spatial",spatialReport]])
            for(const suffix of ["metrics-csv","samples-csv"])$(prefix+"-"+suffix).disabled=locked()||!report;
        $("run-multi-html").disabled=locked()||!multiReport;$("run-spatial-html").disabled=locked()||!spatialReport;
        const priorResponse=manifestResponse.value;
        manifestResponse.replaceChildren(new Option("仅原生配置差异","none"));
        for(const [key,label,r] of [["single","单通道比较",comparison],["multi","多通道同步比较",multiReport],["spatial","空间探针比较",spatialReport]])
            if(r)manifestResponse.append(new Option(label,key));
        if([...manifestResponse.options].some(o=>o.value===priorResponse))manifestResponse.value=priorResponse;
        manifestResponse.disabled=locked()||selected.size<2;
        $("run-manifest-build").disabled=locked()||selected.size<2;
        $("run-manifest-export").disabled=locked()||!manifestReport;
        const previousReview=reviewJob.value;
        reviewJob.replaceChildren(new Option("选择原生作业",""));
        if(current)reviewJob.append(new Option("当前原生结果 · "+current.job_id.slice(0,8),"current:"+current.job_id));
        for(const id of reports.keys())reviewJob.append(new Option("档案 · "+(cases.find(c=>c.job_id===id)?.name??id.slice(0,8))+" · "+id.slice(0,8),"archive:"+id));
        if([...reviewJob.options].some(o=>o.value===previousReview))reviewJob.value=previousReview;
        else if(previousReview)clearReview();
        reviewJob.disabled=locked()||reviewJob.options.length<2;
        for(const k of Object.keys(reviewLimits))$("run-review-"+k).disabled=locked()||!reviewJob.value;
        $("run-review-build").disabled=locked()||!reviewJob.value;$("run-review-export").disabled=locked()||!diagnosticReport;
        $("run-multi-export").disabled=locked()||!multiReport;multiSlider.disabled=locked()||!multiReport;
        $("run-comparison-export").disabled=locked()||!comparison;$("run-comparison-html").disabled=locked()||!comparison;
        alignment.disabled=locked()||selected.size<2;alignedFields.hidden=alignment.value!=="linear";for(const id of ["run-align-start","run-align-end","run-align-gap","run-align-overlap"])$(id).disabled=locked()||selected.size<2;
        $("run-name").disabled=locked()||!data;for(const select of [groups,cells,quantity])select.disabled=locked()||!data;
        $("run-archive-count").textContent=reports.size+"/"+MAX_CASES+" 个作业 · "+cases.length+"/"+MAX_OBSERVATIONS+" 个观测；已选 "+selected.size+" 项。基准："+(cases.find(c=>observationKey(c)===baselineId)?.name??"未选择")+"。";
    }
    function clearCurrent(){clearReview();attempted=false;current=null;data=null;for(const select of [groups,cells,quantity])select.replaceChildren();$("run-current").textContent="当前工程无可用原生报告；已捕获快照仍可比较。";render();}
    function configure(info,manifest,receipt,details,dataset){
        clearCurrent();attempted=true;panel.hidden=false;
        try{
            current=buildRunReport(info,manifest,receipt,details);
            data=dataset?.id===current.job_id&&dataset.mode===current.mode?dataset:null;
            $("run-current").textContent=(info.offline?"离线原生证据 · ":"")+current.job_id+" · "+(current.mode==="periodic"?(current.converged?"周期收敛":"周期未收敛，仅诊断"):"固定时长完成")+" · manifest "+current.provenance.manifest_sha256.slice(0,12);
            if(data)for(const g of data.groups.values())groups.append(new Option(g.name+" [域 "+g.domain+"]",g.id));
            chooseGroup();
            msg((info.offline?"可导出离线原生证据诊断报告；不作为在线研究基线。":"可导出本次原生计算报告。")+(data?" 每个作业可捕获最多四个不同原生通道，供后续工况比较。":" 探针数据不可用，无法捕获波形。"));
        }catch(e){current=null;data=null;msg("原生报告不可用："+e.message);}
        render();panel.hidden=false;
    }
    function chooseCell(){
        quantity.replaceChildren();const loc=data?.groups.get(groups.value)?.locations.get(cells.value);
        if(loc)for(const q of loc.channels.keys())quantity.append(new Option(probeQuantities[q][2]+" ("+probeQuantities[q][1]+")",q));
        render();
    }
    function chooseGroup(){
        cells.replaceChildren();const g=data?.groups.get(groups.value);
        if(g)for(const loc of [...g.locations.values()].sort((a,b)=>Number(a.cell)-Number(b.cell)))cells.append(new Option(loc.cell===""?"原生节点/支路":"cell "+loc.cell+" · x="+loc.x.toPrecision(6)+" m",loc.cell));
        chooseCell();
    }
    $("run-name").oninput=render;groups.onchange=chooseGroup;cells.onchange=chooseCell;quantity.onchange=render;
    $("run-report-export").onclick=()=>{if(!locked()&&current)download(current,"native-computation-report.json");};
    $("run-capture").onclick=()=>{
        if(locked()||!current||!data||!quantity.value)return;
        try{
            const c=captureRun(current,data,{group:groups.value,cell:cells.value},quantity.value,$("run-name").value);
            const block=captureBlock();require(!block,block);
            require(cases.length<MAX_OBSERVATIONS&&!cases.some(x=>x.name===c.name),"观测数超限或名称重复");
            require(size([...cases,c])<=MAX_BYTES,"工况快照超过8 MiB");
            validateArchivePayload({entries:[...payload().entries,{snapshot:c,report:current}]},{schemaVersion:2});
            const k=observationKey(c),alreadySelected=cases.some(x=>x.job_id===c.job_id&&selected.has(observationKey(x)));
            if(!reports.has(c.job_id))reports.set(c.job_id,clone(current));
            if(current.result_source==="offline_verified_native_evidence")offlineSources.add(k);
            cases.push(c);if(!alreadySelected)selected.add(k);
            $("run-name").value="";invalidateSelection();msg("已捕获原生观测快照；可继续捕获其他通道，无需再次求解。");render();
        }catch(e){msg(e.message);}
    };
    $("run-archive-open").onclick=()=>{if(locked())return;manuallyOpened=true;render();panel.open=true;panel.scrollIntoView({block:"start"});};
    $("run-archive-export").onclick=async()=>{
        if(locked()||!cases.length)return;ioBusy=true;render();
        try{const envelope=await makeResultArchive(payload());download(envelope,"eon-native-result-archive.json",false);msg("已生成完整性摘要；请保留原始 CSV 与 JSON 供独立核对。");}
        catch(e){msg("档案导出失败："+e.message);}finally{ioBusy=false;render();}
    };
    $("run-archive-import").onclick=()=>{if(!locked())$("run-archive-file").click();};
    $("run-archive-file").onchange=async()=>{
        const file=$("run-archive-file").files[0];$("run-archive-file").value="";
        if(!file||locked())return;
        if(cases.length&&!window.confirm("导入将替换已捕获工况，但不改变当前工程或计算结果。继续？"))return;
        ioBusy=true;render();
        try{
            require(file.size<=ARCHIVE_MAX_BYTES,"结果档案超过16 MiB");
            const parsed=await readResultArchive(JSON.parse(await file.text()));
            require(!busy&&!isLocked(),"工程正在运行，拒绝导入，请重新操作");
            const next=parsed.entries.map(e=>e.snapshot);require(size(next)<=MAX_BYTES,"档案观测快照超过8 MiB");
            const nextReports=new Map(parsed.entries.map(e=>[e.snapshot.job_id,e.report]));
            cases=next;reports=nextReports;imported=new Set(cases.map(observationKey));offlineSources.clear();selected=new Set(defaultObservationSelection(cases));baselineId="";manuallyOpened=true;invalidateSelection();
            msg("已导入档案并校验自身摘要；原始文件和计算真实性尚未独立核对。");
        }catch(e){msg("档案导入失败："+e.message);}finally{ioBusy=false;render();}
    };
    $("run-report-html").onclick=()=>{if(!locked()&&current)try{downloadHtml(computationHtml(current),"native-computation-report.html");}catch(e){msg(e.message);}};
    baseline.onchange=()=>{if(locked()||!selected.has(baseline.value))return;baselineId=baseline.value;invalidateSelection();render();};
    alignment.onchange=()=>{clearComparison();render();};
    for(const id of ["run-align-start","run-align-end","run-align-gap"])$(id).oninput=()=>{clearComparison();render();};
    $("run-align-overlap").onclick=()=>{if(locked())return;try{const w=commonTimeWindow(selectedCases());$("run-align-start").value=w.start;$("run-align-end").value=w.end;clearComparison();render();msg("已填写共同原生区间；请独立声明最大原生采样间隔。");}catch(e){msg(e.message);}};
    $("run-compare").onclick=()=>{
        if(locked())return;clearComparison();
        try{
            const linear=alignment.value==="linear";
            const chosen=selectedCases();
            comparison=linear?compareReconstructedRuns(chosen,{start:$("run-align-start").valueAsNumber,end:$("run-align-end").valueAsNumber,maxGap:$("run-align-gap").valueAsNumber}):compareRuns(chosen);
            plot(comparison.series,"t","value",(linear?"共同窗口线性重建":"同一原生时间网格")+" · "+comparison.quantity+" ("+comparison.unit+")");
            comparison.archive_sources=chosen.map(c=>({job_id:c.job_id,source:sourceFor(c)}));
            for(const m of comparison.metrics){
                const tr=make("tr");for(const v of [m.name,m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si])tr.append(make("td",typeof v==="number"?v.toPrecision(6):v));$("run-compare-metrics").append(tr);
            }
            msg((linear?"共同窗口分段线性重建 · "+comparison.samples+" 个联合分段端点；时间加权 SI 积分，仅为重建误差。":"完成 "+comparison.samples+" 个原生时刻的离散样本比较（SI，候选减基线）。")+(comparison.unconverged_periodic?" 存在未收敛末拍，仅诊断。":""));
        }catch(e){clearComparison();msg(e.message);}
        render();
    };
    function panelTitle(p){
        const l=p.location;
        return probeQuantities[p.quantity][2]+" ("+p.unit+") · "+l.object+" [域 "+l.domain+"]"+(l.source==="1d"?" / cell "+l.cell+" · x="+l.x_m+" m":"");
    }
    function frameMulti(){
        if(!multiReport)return;
        const frame=synchronizedPanelFrame(multiReport,Number(multiSlider.value)),times=multiReport.times_s;
        const x=65+615*(frame.t_s-times[0])/(times.at(-1)-times[0]);
        for(const line of multiCursors){line.setAttribute("x1",String(x));line.setAttribute("x2",String(x));}
        $("run-multi-time").textContent=(multiReport.mode==="periodic"?"原生末拍相位":"原生绝对时间")+" "+frame.t_s.toPrecision(8)+" s · 样本 "+(frame.sample_index+1)+"/"+times.length;
        const body=$("run-multi-values");body.replaceChildren();
        for(const o of frame.observations){
            const tr=make("tr"),p=probeQuantities[o.quantity][2],l=o.location;
            for(const v of [p+" / "+l.object+" [域 "+l.domain+"]"+(l.source==="1d"?" / cell "+l.cell:""),"#"+(multiReport.job_ids.indexOf(o.job_id)+1)+" "+o.name,o.value.toPrecision(7),o.unit,sourceLabel(o.source)])tr.append(make("td",v));
            body.append(tr);
        }
    }
    $("run-multi-build").onclick=()=>{
        if(locked())return;clearMulti();
        try{
            const chosen=selectedCases(),report=buildSynchronizedPanels(cases,chosen.map(c=>c.job_id),chosen[0].job_id);
            for(const [i,p] of report.panels.entries()){
                p.archive_sources=p.cases.map(c=>({job_id:c.job_id,source:sourceFor(c)}));
                const section=make("section"),heading=make("h3",panelTitle(p));
                const chart=document.createElementNS("http://www.w3.org/2000/svg","svg");chart.id="run-multi-plot-"+i;
                chart.setAttribute("viewBox","0 0 700 180");chart.setAttribute("role","img");chart.setAttribute("aria-label",panelTitle(p));
                section.append(heading,chart);multiGrid.append(section);
                // Use the existing native plot renderer and its exact shared x-axis.
                plot(p.series.map((s,j)=>({...s,name:"#"+(j+1)+(j===0?" 基准":"")})),"t","value",probeQuantities[p.quantity][2]+" ("+p.unit+")",chart.id);
                const cursor=document.createElementNS("http://www.w3.org/2000/svg","line");
                for(const [k,v] of Object.entries({y1:18,y2:148,stroke:"#172b4d","stroke-width":1.5,"stroke-dasharray":"4 3","pointer-events":"none","class":"run-multi-cursor"}))cursor.setAttribute(k,String(v));
                chart.append(cursor);multiCursors.push(cursor);
                for(const m of p.metrics){
                    const tr=make("tr");
                    for(const v of [panelTitle(p),"#"+(report.job_ids.indexOf(m.job_id)+1)+" "+m.name,...[m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si].map(x=>x.toPrecision(6))])tr.append(make("td",v));
                    $("run-multi-metrics").append(tr);
                }
            }
            multiReport=report;multiSlider.max=String(report.times_s.length-1);multiSlider.value="0";frameMulti();
            const excluded=report.coverage.reduce((n,c)=>n+c.excluded_channels,0);
            multiMsg(report.panels.length+" 个共同原生通道 · "+report.times_s.length+" 个完全一致采样时刻；未参与的非共同观测 "+excluded+" 个。"+(report.unconverged_periodic?" 包含未收敛末拍，仅诊断。":"")+" #1 为基准；各面板独立物理单位，误差分别按 SI 计算。");
        }catch(e){clearMulti();multiMsg(e.message);}
        render();
    };
    multiSlider.oninput=()=>{if(!locked())frameMulti();};
    $("run-multi-export").onclick=()=>{if(!locked()&&multiReport)download({...multiReport,selected_frame:synchronizedPanelFrame(multiReport,Number(multiSlider.value))},"native-synchronized-panel-comparison.json");};
    function plotSpatial(report){
        const labels={bias_si:"Bias",mae_si:"MAE",rmse_si:"RMSE",max_abs_si:"最大绝对差"};
        plot(spatialMetricSeries(report,spatialMetric.value),"x_m","value",labels[spatialMetric.value]+" ("+report.unit+") · 离散原生单元","run-spatial-plot","m",true);
    }
    spatialTarget.onchange=()=>{if(locked())return;clearSpatial();render();};
    spatialMetric.onchange=()=>{
        if(locked()||!spatialReport)return;
        try{plotSpatial(spatialReport);}catch(e){clearSpatial();spatialMsg(e.message);}
        render();
    };
    $("run-spatial-build").onclick=()=>{
        if(locked())return;clearSpatial();
        try{
            const chosen=selectedCases(),report=buildSpatialComparison(cases,chosen.map(c=>c.job_id),chosen[0].job_id,spatialTarget.value);
            for(const p of report.probes){
                p.archive_sources=p.cases.map(c=>({job_id:c.job_id,source:sourceFor(c)}));
                for(const m of p.metrics){
                    const tr=make("tr"),index=report.job_ids.indexOf(m.job_id);
                    for(const v of [p.location.cell,p.location.x_m.toPrecision(7),"#"+(index+1)+" "+m.name,...[m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si].map(v=>v.toPrecision(6)),sourceLabel(p.archive_sources[index].source)])tr.append(make("td",v));
                    $("run-spatial-rows").append(tr);
                }
            }
            spatialReport=report;plotSpatial(report);
            spatialMsg(report.probes.length+" 个匹配原生单元 · "+report.times_s.length+" 个完全一致原生时刻。"+
                report.coverage.map((c,i)=>"#"+(i+1)+" 匹配 "+c.matched_cells+"/"+c.captured_cells+"；未匹配 "+c.unmatched_cells.map(v=>"cell "+v.cell+" @ "+v.x_m+" m").join("、")).join(" | ")+
                "。仅离散观测，不代表全血管误差。"+(report.unconverged_periodic?" 包含未收敛末拍，仅诊断。":""));
        }catch(e){clearSpatial();spatialMsg(e.message);}
        render();
    };
    $("run-spatial-export").onclick=()=>{if(!locked()&&spatialReport)download({...spatialReport,displayed_metric:spatialMetric.value},"native-spatial-probe-comparison.json");};
    $("run-comparison-export").onclick=()=>{if(!locked()&&comparison)download(comparison,"native-run-comparison.json");};
    $("run-comparison-html").onclick=()=>{if(!locked()&&comparison)try{downloadHtml(comparisonHtml(comparison),"native-run-comparison.html");}catch(e){msg(e.message);}};
    manifestResponse.onchange=()=>{if(!locked()){clearManifest();render();}};
    $("run-manifest-build").onclick=()=>{
        if(locked())return;clearManifest();
        try{
            const chosen=selectedCases(),response={none:null,single:comparison,multi:multiReport,spatial:spatialReport}[manifestResponse.value];
            require(manifestResponse.value==="none"||response,"所选响应报告不可用");
            const report=buildManifestResponseComparison({reports,jobIds:chosen.map(c=>c.job_id),baselineJobId:chosen[0].job_id,
                sourceStates:Object.fromEntries(chosen.map(c=>[c.job_id,sourceFor(c)])),response});
            const fmt=v=>v===null?"—":typeof v==="number"?v.toPrecision(7):String(v);
            const raw=(v,present)=>{
                if(!present)return "未提供";
                const s=JSON.stringify(v);
                return s.length<=250?s:s.slice(0,250)+"…（完整值见 JSON）";
            };
            for(const [i,c] of report.candidates.entries()){
                const name="#"+(i+2)+" "+chosen.find(x=>x.job_id===c.candidate.job_id).name;
                const summary=make("tr");
                for(const v of [name,c.native_structure_matched?"原生身份匹配":"原生结构不同",c.changes.length,c.graph_digest_changed?"不同":"相同",c.manifest_digest_changed?"不同":"相同",c.runtime_equal?"相同":"不同",sourceLabel(c.candidate.archive_source)])summary.append(make("td",String(v)));
                $("run-manifest-summary").append(summary);
                for(const d of c.changes){
                    const tr=make("tr");
                    for(const v of [name,d.path,d.category,d.kind,raw(d.before,d.before_present),raw(d.after,d.after_present),fmt(d.delta_native),fmt(d.relative_percent)])tr.append(make("td",v));
                    $("run-manifest-changes").append(tr);
                }
                for(const m of c.response_metrics){
                    const tr=make("tr");
                    for(const v of [name,m.quantity+" / "+m.location.object+" [域 "+m.location.domain+"]"+(m.location.source==="1d"?" / cell "+m.location.cell:""),m.alignment,...[m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si].map(fmt),sourceLabel(m.baseline_source)+" / "+sourceLabel(m.candidate_source)])tr.append(make("td",v));
                    $("run-manifest-metrics").append(tr);
                }
            }
            manifestReport=report;manifestMsg(report.candidates.length+" 个候选 · 基准 "+chosen[0].name+" · 配置差异 "+report.candidates.reduce((n,c)=>n+c.changes.length,0)+" 项；"+(response?"已关联现有响应指标。":"未关联响应指标。")+" 仅描述性关联，不是参数敏感性或因果分析。");
        }catch(e){clearManifest();manifestMsg(e.message);}
        render();
    };
    $("run-manifest-export").onclick=()=>{if(!locked()&&manifestReport)download(manifestReport,"native-manifest-response-comparison.json");};
    reviewJob.onchange=()=>{if(!locked()){clearReview();render();}};
    for(const k of Object.keys(reviewLimits))$("run-review-"+k).oninput=()=>{if(!locked()){clearReview();render();}};
    $("run-review-build").onclick=()=>{
        if(locked()||!reviewJob.value)return;clearReview();
        try{
            const [kind,id]=reviewJob.value.split(":");
            const r=kind==="current"&&current?.job_id===id?current:kind==="archive"?reports.get(id):null;
            require(r,"所选原生报告不可用");
            const archived=cases.filter(c=>c.job_id===id).map(sourceFor);
            const source=kind==="current"?(r.result_source==="offline_verified_native_evidence"?"offline_verified_native_evidence":"captured_in_current_session"):
                archived.includes("imported_archive_raw_files_not_reverified")?"imported_archive_raw_files_not_reverified":
                    archived.includes("offline_verified_native_evidence")?"offline_verified_native_evidence":"captured_in_current_session";
            const limits=Object.fromEntries(Object.keys(reviewLimits).map(k=>[k,$("run-review-"+k).value]));
            const report=reviewRunDiagnostics(r,limits,source),fmt=v=>v===null?"—":typeof v==="number"?v.toPrecision(7):String(v);
            for(const [k,v] of Object.entries(report.facts)){
                const tr=make("tr");tr.append(make("td",k),make("td",fmt(v)));$("run-review-facts").append(tr);
            }
            const statusLabels={within_declared_limit:"在声明限值内",exceeds_declared_limit:"超过声明限值",not_configured:"未配置限值",unavailable:"证据不可用"};
            for(const d of report.checks){
                const tr=make("tr");
                for(const v of [reviewLimits[d.kind].label,d.object,fmt(d.value),fmt(d.limit),d.unit,statusLabels[d.status],d.source])tr.append(make("td",v));
                $("run-review-checks").append(tr);
            }
            diagnosticReport=report;
            const n=report.status_counts;reviewMsg(sourceLabel(report.archive_source)+" · "+report.note+" 限值内 "+n.within_declared_limit+"；超限 "+n.exceeds_declared_limit+"；未配置 "+n.not_configured+"；不可用 "+n.unavailable+"。");
        }catch(e){clearReview();reviewMsg(e.message);}
        render();
    };
    $("run-review-export").onclick=()=>{if(!locked()&&diagnosticReport)download(diagnosticReport,"native-diagnostic-review.json");};
    function currentMulti(){return multiReport?{...multiReport,selected_frame:synchronizedPanelFrame(multiReport,Number(multiSlider.value))}:null;}
    function currentSpatial(){return spatialReport?{...spatialReport,displayed_metric:spatialMetric.value}:null;}
    for(const [prefix,get,name,status] of [
        ["run-comparison",()=>comparison,"native-run-comparison",msg],
        ["run-multi",currentMulti,"native-synchronized-panel-comparison",multiMsg],
        ["run-spatial",currentSpatial,"native-spatial-probe-comparison",spatialMsg]
    ]){
        for(const [suffix,writer] of [["metrics",comparisonMetricsCsv],["samples",comparisonSamplesCsv]]){
            $(prefix+"-"+suffix+"-csv").onclick=()=>{
                if(locked())return;
                try{const report=get();if(report)downloadCsv(writer(report),name+"-"+suffix+".csv");}catch(e){status(e.message);}
            };
        }
        if(prefix!=="run-comparison")$(prefix+"-html").onclick=()=>{
            if(locked())return;
            try{const report=get();if(report)downloadHtml(researchComparisonHtml(report),name+".html");}catch(e){status(e.message);}
        };
    }
    return {configure,clearCurrent,setBusy(v){busy=v;render();}};
}
