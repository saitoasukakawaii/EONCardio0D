import {checkEvidenceReport,verifyEvidence,sha256Bytes} from "./native_evidence_verifier.js";
import {readNativeEvidenceZip,MAX_EVIDENCE_ZIP_BYTES} from "./native_evidence_zip.js";
const $=id=>document.getElementById(id);
let report=null,inventory=null,result=null,busy=false,bundle=null;
const msg=s=>{$("evidence-status").textContent=s;};
const selected=()=>bundle?bundle.files:[...$("evidence-files").files];
function controls(){
    $("evidence-zip").disabled=busy;$("evidence-report").disabled=busy;
    $("evidence-files").disabled=busy||!inventory||!!bundle;
    $("evidence-verify").disabled=busy||!inventory||!selected().length;
    $("evidence-export").disabled=busy||!result;
}
function reset(){result=null;msg("");render();controls();}
function render(){
    const tbody=$("evidence-table"),files=selected();tbody.replaceChildren();
    const names=new Set(files.map(f=>f.name));
    for(const [name,item] of Object.entries(inventory??{}).sort(([a],[b])=>a.localeCompare(b))){
        const tr=document.createElement("tr");tr.dataset.file=name;
        for(const v of [name,item.bytes,names.has(name)?"已选择 · 待复核":"待选择"]){const td=document.createElement("td");td.textContent=String(v);tr.append(td);}
        tbody.append(tr);
    }
    $("evidence-selection").textContent=files.length+" 个已选择文件 / "+Object.keys(inventory??{}).length+" 个登记文件";
}
function identity(d,i){
    $("evidence-identity").textContent=d.job_id+" · "+(d.mode==="periodic"?(d.converged?"周期收敛":"周期未收敛 · 仅诊断"):"固定时长完成")+" · "+Object.keys(i).length+" 个原始文件";
}
$("evidence-report").onchange=async()=>{
    const f=$("evidence-report").files[0];report=null;inventory=null;bundle=null;$("evidence-zip").value="";$("evidence-source").textContent="逐文件复核模式。";$("evidence-files").value="";reset();busy=true;controls();
    try{
        if(!f){$("evidence-identity").textContent="尚未选择报告。";return;}
        if(f.size>16*1024*1024)throw Error("报告超过16 MiB");
        const d=JSON.parse(await f.text()),i=checkEvidenceReport(d);report=d;inventory=i;identity(d,i);
    }catch(e){$("evidence-identity").textContent="报告不可用："+e.message;}
    finally{busy=false;render();controls();}
};
$("evidence-zip").onchange=async()=>{
    const f=$("evidence-zip").files[0];report=null;inventory=null;bundle=null;$("evidence-report").value="";$("evidence-files").value="";$("evidence-identity").textContent="尚未选择报告。";reset();busy=true;controls();
    try{
        if(!f){$("evidence-source").textContent="尚未选择 ZIP。";return;}
        if(f.size>MAX_EVIDENCE_ZIP_BYTES)throw Error("证据 ZIP 超过容量限制");
        $("evidence-source").textContent="检查 ZIP 结构…";
        const raw=await f.arrayBuffer(),parsed=readNativeEvidenceZip(raw);
        bundle={raw,files:parsed.files};report=parsed.report;inventory=parsed.inventory;identity(report,inventory);
        $("evidence-source").textContent="已识别原生 ZIP · "+bundle.files.length+" 个原始文件；请点击核对全部原始文件。";
    }catch(e){$("evidence-source").textContent="ZIP 不可用："+e.message;msg("未签发完整性收据。");}
    finally{busy=false;render();controls();}
};
$("evidence-files").onchange=reset;
$("evidence-verify").onclick=async()=>{
    if(busy||!report)return;reset();busy=true;controls();msg("正在核对原始字节…");
    try{
        const rows=new Map([...$("evidence-table").querySelectorAll("tr")].map(tr=>[tr.dataset.file,tr]));
        const verified=await verifyEvidence(report,selected(),{onFile:name=>{rows.get(name).lastChild.textContent="字节摘要一致";}});
        result={...verified,input_kind:bundle?"native_zip":"selected_files",...(bundle?{zip_sha256:await sha256Bytes(bundle.raw)}:{})};
        msg("全部 "+result.matched_files+" 个文件及完成元数据一致；仅为文件完整性复核。");
    }catch(e){result=null;msg("复核失败："+e.message+"；未签发完整性收据。");}
    finally{busy=false;controls();}
};
$("evidence-export").onclick=()=>{
    if(!result||busy)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"})),a=document.createElement("a");
    a.href=url;a.download="native-file-verification.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
controls();
