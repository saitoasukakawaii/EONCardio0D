import {validateFileInventory,validateArchivePayload,makeResultArchive,readResultArchive,ARCHIVE_MAX_BYTES} from "./portable_result_archive.js";
import {commonTimeWindow,compareReconstructedRuns} from "./aligned_comparison.js";
import {computationHtml,comparisonHtml} from "./printable_report.js";
// Explicit, bounded run snapshots and auditable discrete same-grid comparisons.
import {compareProbes,probeQuantities} from "./probe_workbench.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const clone=x=>JSON.parse(JSON.stringify(x));
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const MAX_POINTS=20000,MAX_CASES=4,MAX_BYTES=8*1024*1024;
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
        scope:info.offline?"offline original file consistency checked; numerical diagnostics only; not a live job, signature, clinical or literature validation claim":"numerical diagnostics only; no clinical or literature validation claim",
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

export function createResultArchive({plot,download,downloadHtml,isLocked}){
    const $=id=>document.getElementById(id),panel=$("run-archive"),groups=$("run-group"),cells=$("run-cell"),quantity=$("run-quantity");
    const make=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    let current=null,data=null,cases=[],comparison=null,busy=false,attempted=false,ioBusy=false;
    let reports=new Map(),imported=new Set(),offlineSources=new Set(),manuallyOpened=false;
    let selected=new Set(),baselineId="";
    const baseline=$("run-baseline");
    const alignment=$("run-alignment"),alignedFields=$("run-align-fields");
    const msg=s=>{$("run-archive-status").textContent=s;};
    const locked=()=>busy||ioBusy||isLocked();
    const payload=()=>({entries:cases.map(snapshot=>({snapshot,report:reports.get(snapshot.job_id)}))});
    function clearComparison(){comparison=null;$("run-compare-plot").replaceChildren();$("run-compare-metrics").replaceChildren();$("run-comparison-export").disabled=true;$("run-comparison-html").disabled=true;}
    function invalidateSelection(){
        clearComparison();
        for(const id of ["run-align-start","run-align-end","run-align-gap"])$(id).value="";
        msg("比较选择已变化；请重新执行比较，原始工况档案不变。");
    }
    function selectedCases(){return selectComparisonCases(cases,[...selected],baselineId);}
    function render(){
        if(!selected.has(baselineId))baselineId=cases.find(c=>selected.has(c.job_id))?.job_id??"";
        baseline.replaceChildren();
        for(const c of cases)if(selected.has(c.job_id))baseline.append(new Option(c.name+" · "+c.job_id.slice(0,8),c.job_id));
        baseline.value=baselineId;baseline.disabled=locked()||selected.size<2;
        const root=$("run-cases");root.replaceChildren();
        for(const [i,c] of cases.entries()){
            const tr=make("tr"),td=make("td"),button=make("button","移除");
            button.type="button";button.disabled=locked();button.onclick=()=>{if(locked())return;cases.splice(i,1);reports.delete(c.job_id);imported.delete(c.job_id);offlineSources.delete(c.job_id);selected.delete(c.job_id);invalidateSelection();render();};td.append(button);
            const pick=make("input");pick.type="checkbox";pick.id="run-select-"+c.job_id;pick.checked=selected.has(c.job_id);pick.disabled=locked();pick.setAttribute("aria-label","纳入比较 "+c.name);
            pick.onchange=()=>{if(locked())return;if(pick.checked)selected.add(c.job_id);else selected.delete(c.job_id);invalidateSelection();render();$(pick.id)?.focus();};
            const selection=make("td");selection.append(pick);tr.append(selection);
            for(const v of [c.name,c.job_id.slice(0,8),c.mode==="periodic"?(c.converged?"周期收敛":"周期未收敛"):"瞬态",c.location.object+" / "+c.quantity,c.rows.length])tr.append(make("td",String(v)));
            const source=make("td",imported.has(c.job_id)?"导入档案 · 未核原始文件":offlineSources.has(c.job_id)?"离线原生证据 · 已核文件":"本次会话捕获");
            const reportButton=make("button","报告 JSON");reportButton.type="button";reportButton.disabled=locked()||!reports.has(c.job_id);
            reportButton.onclick=()=>{if(!locked()&&reports.has(c.job_id))download(reports.get(c.job_id),"native-computation-report-"+c.job_id.slice(0,8)+".json");};
            td.append(reportButton);tr.append(source,td);root.append(tr);
        }
        panel.hidden=!manuallyOpened&&!attempted&&!current&&!cases.length;
        $("run-archive-import").disabled=locked();$("run-archive-export").disabled=locked()||!cases.length;
        $("run-archive-open").disabled=locked();
        $("run-capture").disabled=locked()||!current||!quantity.options.length||!$("run-name").value.trim()||cases.length>=MAX_CASES||cases.some(c=>c.job_id===current.job_id);
        $("run-report-export").disabled=locked()||!current;$("run-report-html").disabled=locked()||!current;
        $("run-compare").disabled=locked()||selected.size<2;
        $("run-comparison-export").disabled=locked()||!comparison;$("run-comparison-html").disabled=locked()||!comparison;
        alignment.disabled=locked()||selected.size<2;alignedFields.hidden=alignment.value!=="linear";for(const id of ["run-align-start","run-align-end","run-align-gap","run-align-overlap"])$(id).disabled=locked()||selected.size<2;
        $("run-name").disabled=locked()||!data;for(const select of [groups,cells,quantity])select.disabled=locked()||!data;
        $("run-archive-count").textContent=cases.length+"/"+MAX_CASES+" 个显式快照；已选 "+selected.size+" 项。基准："+(cases.find(c=>c.job_id===baselineId)?.name??"未选择")+"。";
    }
    function clearCurrent(){attempted=false;current=null;data=null;for(const select of [groups,cells,quantity])select.replaceChildren();$("run-current").textContent="当前工程无可用原生报告；已捕获快照仍可比较。";render();}
    function configure(info,manifest,receipt,details,dataset){
        clearCurrent();attempted=true;panel.hidden=false;
        try{
            current=buildRunReport(info,manifest,receipt,details);
            data=dataset?.id===current.job_id&&dataset.mode===current.mode?dataset:null;
            $("run-current").textContent=(info.offline?"离线原生证据 · ":"")+current.job_id+" · "+(current.mode==="periodic"?(current.converged?"周期收敛":"周期未收敛，仅诊断"):"固定时长完成")+" · manifest "+current.provenance.manifest_sha256.slice(0,12);
            if(data)for(const g of data.groups.values())groups.append(new Option(g.name+" [域 "+g.domain+"]",g.id));
            chooseGroup();
            msg((info.offline?"可导出离线原生证据诊断报告；不作为在线研究基线。":"可导出本次原生计算报告。")+(data?" 捕获一个观测通道用于后续不同工况比较。":" 探针数据不可用，无法捕获波形。"));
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
            require(cases.length<MAX_CASES&&!cases.some(x=>x.job_id===c.job_id||x.name===c.name),"工况已捕获或名称重复");
            require(size([...cases,c])<=MAX_BYTES,"工况快照超过8 MiB");
            validateArchivePayload({entries:[...payload().entries,{snapshot:c,report:current}]});
            reports.set(c.job_id,clone(current));if(current.result_source==="offline_verified_native_evidence")offlineSources.add(c.job_id);cases.push(c);selected.add(c.job_id);$("run-name").value="";invalidateSelection();msg("已捕获原生观测快照；可修改工程并完成下一工况。");render();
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
            cases=next;reports=nextReports;imported=new Set(cases.map(c=>c.job_id));offlineSources.clear();selected=new Set(cases.map(c=>c.job_id));baselineId="";manuallyOpened=true;invalidateSelection();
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
            comparison.archive_sources=chosen.map(c=>({job_id:c.job_id,source:imported.has(c.job_id)?"imported_archive_raw_files_not_reverified":offlineSources.has(c.job_id)?"offline_verified_native_evidence":"captured_in_current_session"}));
            for(const m of comparison.metrics){
                const tr=make("tr");for(const v of [m.name,m.bias_si,m.mae_si,m.rmse_si,m.max_abs_si])tr.append(make("td",typeof v==="number"?v.toPrecision(6):v));$("run-compare-metrics").append(tr);
            }
            msg((linear?"共同窗口分段线性重建 · "+comparison.samples+" 个联合分段端点；时间加权 SI 积分，仅为重建误差。":"完成 "+comparison.samples+" 个原生时刻的离散样本比较（SI，候选减基线）。")+(comparison.unconverged_periodic?" 存在未收敛末拍，仅诊断。":""));
        }catch(e){clearComparison();msg(e.message);}
        render();
    };
    $("run-comparison-export").onclick=()=>{if(!locked()&&comparison)download(comparison,"native-run-comparison.json");};
    $("run-comparison-html").onclick=()=>{if(!locked()&&comparison)try{downloadHtml(comparisonHtml(comparison),"native-run-comparison.html");}catch(e){msg(e.message);}};
    return {configure,clearCurrent,setBusy(v){busy=v;render();}};
}
