import {checkEvidenceReport,verifyEvidence} from "./native_evidence_verifier.js";
const $=id=>document.getElementById(id);
let report=null,inventory=null,result=null,busy=false;
const msg=s=>{$("evidence-status").textContent=s;};
function controls(){
    $("evidence-report").disabled=busy;$("evidence-files").disabled=busy||!inventory;
    $("evidence-verify").disabled=busy||!inventory||!$("evidence-files").files.length;
    $("evidence-export").disabled=busy||!result;
}
function reset(){result=null;msg("");render();controls();}
function render(){
    const tbody=$("evidence-table"),selected=[...$("evidence-files").files];tbody.replaceChildren();
    const names=new Set(selected.map(f=>f.name));
    for(const [name,item] of Object.entries(inventory??{}).sort(([a],[b])=>a.localeCompare(b))){
        const tr=document.createElement("tr");tr.dataset.file=name;
        for(const v of [name,item.bytes,names.has(name)?"已选择 · 待复核":"待选择"]){const td=document.createElement("td");td.textContent=String(v);tr.append(td);}
        tbody.append(tr);
    }
    $("evidence-selection").textContent=selected.length+" 个已选择文件 / "+Object.keys(inventory??{}).length+" 个登记文件";
}
$("evidence-report").onchange=async()=>{
    const f=$("evidence-report").files[0];report=null;inventory=null;$("evidence-files").value="";reset();busy=true;controls();
    try{
        if(!f){$("evidence-identity").textContent="尚未选择报告。";return;}
        if(f.size>16*1024*1024)throw Error("报告超过16 MiB");
        const d=JSON.parse(await f.text()),i=checkEvidenceReport(d);report=d;inventory=i;
        $("evidence-identity").textContent=d.job_id+" · "+(d.mode==="periodic"?(d.converged?"周期收敛":"周期未收敛 · 仅诊断"):"固定时长完成")+" · "+Object.keys(i).length+" 个原始文件";
    }catch(e){$("evidence-identity").textContent="报告不可用："+e.message;}
    finally{busy=false;render();controls();}
};
$("evidence-files").onchange=reset;
$("evidence-verify").onclick=async()=>{
    if(busy||!report)return;reset();busy=true;controls();msg("正在核对原始字节…");
    try{
        const rows=new Map([...$("evidence-table").querySelectorAll("tr")].map(tr=>[tr.dataset.file,tr]));
        result=await verifyEvidence(report,[...$("evidence-files").files],{onFile:name=>{rows.get(name).lastChild.textContent="字节摘要一致";}});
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
