import {logEvent} from "./run_logs.js";
import {BACKENDS,OPTION_KEYS,LIMIT,parseStrictJSON,validateModel,modelOf,validateJob,exportJob,switchBackend,exampleJob,parseJob} from "./phase_inverse_job.js";

const $=id=>document.getElementById(id), PAGE_SIZE=25;
const kinds=["resistance","compliance","reference_volume"], observables=["volume","pressure","flow","transport"];
const labels={native_adjoint:"原生伴随投影梯度",eonopt_pattern:"EONOpt 有界模式搜索",eonopt_trust:"EONOpt 显式 Jacobian 信赖域",eonopt_matrix_free_trust:"EONOpt Matrix-free 信赖域"};
let job=exampleJob(),page=0,modelDirty=false,dirty=false,generation=0,loading=false;
function status(text,state="pending"){if(state!=="pending")logEvent("反演配置",text,state==="error"?"error":"info");$("status").textContent=text;$("status").dataset.state=state;}
function backend(){return job.backend??"native_adjoint";}
function nodeNames(){return job.nodes;}
function branchNames(){return job.branches.map(b=>b.name);}
function phaseNames(){return job.phases.map(p=>p.name);}
function counts(){
    const training=job.observations.filter(o=>o.role==="training").length;
    $("counts").textContent="变量 "+job.variables.length+" / 64 · 训练 "+training+" · 留出 "+(job.observations.length-training)+" · 总观测 "+job.observations.length+" / "+(backend()==="eonopt_matrix_free_trust"?4096:256);
}
function changed(){dirty=true;counts();status("任务已修改；请重新检查。");}
function failure(error){status(error.message,"error");}
function option(value,label=value){const o=document.createElement("option");o.value=value;o.textContent=label;return o;}
function select(values,current,change,aria){
    const s=document.createElement("select");s.setAttribute("aria-label",aria);
    if(!values.includes(current))s.append(option(current??"", "无效或待选择："+(current??"")));
    for(const value of values)s.append(option(value));
    s.value=current??"";s.addEventListener("change",()=>change(s.value));return s;
}
function input(value,change,aria,numeric=false){
    const i=document.createElement("input");i.type=numeric?"number":"text";if(numeric)i.step="any";
    i.setAttribute("aria-label",aria);i.value=Number.isNaN(value)?"":value??"";
    i.addEventListener("input",()=>change(numeric?(i.value.trim()===""?NaN:Number(i.value)):i.value));return i;
}
function appendCell(row,element){const td=document.createElement("td");td.append(element);row.append(td);}
function removeButton(fn,aria){const b=document.createElement("button");b.type="button";b.textContent="删除";b.setAttribute("aria-label",aria);b.onclick=fn;return b;}
function drawVariables(){
    const root=$("variables");root.replaceChildren();
    job.variables.forEach((v,index)=>{
        const row=document.createElement("tr"),tag="变量 "+(index+1)+" ";
        const set=(key,value,redraw=false)=>{v[key]=value;changed();if(redraw)drawVariables();};
        appendCell(row,select(kinds,v.kind,x=>set("kind",x,true),tag+"类型"));
        appendCell(row,select(v.kind==="resistance"?branchNames():nodeNames(),v.name,x=>set("name",x),tag+"目标"));
        appendCell(row,select(v.kind==="resistance"?["*"]:["*",...phaseNames()],v.phase,x=>set("phase",x),tag+"相位"));
        for(const key of ["scale","lower","upper","initial","prior","penalty"])appendCell(row,input(v[key],x=>set(key,x),tag+key,true));
        appendCell(row,removeButton(()=>{job.variables.splice(index,1);changed();drawVariables();},tag+"删除"));root.append(row);
    });
    $("add-variable").disabled=job.variables.length>=64;
}
function drawObservations(){
    const root=$("observations");root.replaceChildren();
    const pages=Math.max(1,Math.ceil(job.observations.length/PAGE_SIZE));page=Math.max(0,Math.min(page,pages-1));
    const start=page*PAGE_SIZE;
    job.observations.slice(start,start+PAGE_SIZE).forEach((o,local)=>{
        const index=start+local,row=document.createElement("tr"),tag="观测 "+(index+1)+" ";
        const set=(key,value,redraw=false)=>{o[key]=value;changed();if(redraw)drawObservations();};
        appendCell(row,input(o.id,x=>set("id",x),tag+"ID"));
        appendCell(row,select(phaseNames(),o.phase,x=>set("phase",x),tag+"相位"));
        appendCell(row,input(o.step,x=>set("step",x),tag+"步",true));
        appendCell(row,select(observables,o.kind,x=>set("kind",x,true),tag+"类型"));
        appendCell(row,select(["volume","pressure"].includes(o.kind)?nodeNames():branchNames(),o.name,x=>set("name",x),tag+"目标"));
        appendCell(row,input(o.target,x=>set("target",x),tag+"观测值",true));
        appendCell(row,input(o.weight,x=>set("weight",x),tag+"权重",true));
        appendCell(row,select(["training","holdout"],o.role,x=>set("role",x),tag+"角色"));
        appendCell(row,removeButton(()=>{job.observations.splice(index,1);changed();drawObservations();},tag+"删除"));root.append(row);
    });
    $("page").textContent=(page+1)+" / "+pages+" 页（每页 "+PAGE_SIZE+" 条）";
    $("prev").disabled=page===0;$("next").disabled=page>=pages-1;
    $("add-observation").disabled=job.observations.length>=(backend()==="eonopt_matrix_free_trust"?4096:256);
}
function drawOptions(){
    const root=$("options");root.replaceChildren();
    for(const key of OPTION_KEYS[backend()]){
        const label=document.createElement("label");label.textContent=key;
        const i=document.createElement("input");i.type="number";i.step="any";i.placeholder="后端默认";i.value=job.options?.[key]??"";
        i.setAttribute("aria-label",key);i.addEventListener("input",()=>{job.options??={};if(i.value.trim()===""&&!i.validity.badInput)delete job.options[key];else job.options[key]=i.validity.badInput?NaN:Number(i.value);changed();});
        label.append(i);root.append(label);
    }
}
function drawBackend(){
    $("backend").value=backend();
    const limits=backend()==="eonopt_trust"?"总观测 ≤ 256；训练观测 ≤ 16":backend()==="eonopt_matrix_free_trust"?"总观测 ≤ 4096（包含留出）；仍受 1 MiB 和原生工作预算限制":"总观测 ≤ 256";
    $("backend-description").textContent=labels[backend()]+" · "+limits+" · 本页不检测或宣称原生程序已配置。";
    drawOptions();drawObservations();counts();
}
function load(newJob){
    $("noise-sd").value="";$("prior-sd").value="";previewPenalty();
    job=newJob;page=0;modelDirty=false;dirty=false;
    $("model").value=JSON.stringify(modelOf(job),null,2);$("model-status").textContent="已应用当前模型。";
    drawVariables();drawBackend();check();
}
function check(){
    try{if(modelDirty)throw Error("模型文本有未应用修改；请先应用模型。");const info=validateJob(job);status("结构检查通过："+info.training+" 条训练，"+info.holdout+" 条留出，"+info.bytes+" 字节（未运行原生求解器）。","ready");return true;}
    catch(e){failure(e);return false;}
}
for(const b of BACKENDS)$("backend").append(option(b,labels[b]));
$("backend").onchange=()=>{
    const target=$("backend").value,drop=Object.keys(job.options??{}).filter(k=>!OPTION_KEYS[target].includes(k));
    try{if(drop.length&&!window.confirm("新后端不支持这些选项："+drop.join(", ")+"。明确移除并切换？")){$("backend").value=backend();return;}
        job=switchBackend(job,target,drop.length>0);changed();drawBackend();check();}
    catch(e){$("backend").value=backend();failure(e);}
};
$("model").addEventListener("input",()=>{modelDirty=true;dirty=true;$("model-status").textContent="尚未应用；导出被阻止。";status("模型文本已修改，请先应用。");});
$("apply-model").onclick=()=>{try{const m=parseStrictJSON($("model").value);validateModel(m);job={...job,...m};modelDirty=false;$("model-status").textContent="已应用模型；既有变量和观测引用未自动改写。";changed();drawVariables();drawObservations();check();}catch(e){failure(e);}};
$("add-variable").onclick=()=>{if(job.variables.length>=64)return;
    const candidate=nodeNames().find(n=>!job.variables.some(v=>v.kind==="compliance"&&v.name===n))??nodeNames()[0];
    job.variables.push({kind:"compliance",name:candidate,phase:"*",scale:1,lower:-.7,upper:.7,initial:0,prior:0,penalty:0});changed();drawVariables();
};
$("add-observation").onclick=()=>{if(job.observations.length>=(backend()==="eonopt_matrix_free_trust"?4096:256))return;
    const ids=new Set(job.observations.map(o=>o.id));let index=1;while(ids.has("observation_"+index))index++;
    job.observations.push({id:"observation_"+index,phase:phaseNames()[0],step:0,kind:"pressure",name:nodeNames()[0],target:0,weight:0,role:"holdout"});
    // New rows are inert holdouts until explicitly configured.
    page=Math.floor((job.observations.length-1)/PAGE_SIZE);changed();drawObservations();
};
$("prev").onclick=()=>{page--;drawObservations();};$("next").onclick=()=>{page++;drawObservations();};
$("check").onclick=check;
$("export").onclick=()=>{
    if(loading){status("文件读取尚未完成。","error");return;}
    if(!check())return;
    try{const raw=exportJob(job),url=URL.createObjectURL(new Blob([raw],{type:"application/json"}));
        const link=document.createElement("a");link.href=url;link.download="phase-inverse-job.json";document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);dirty=false;
        status("已生成原生 JSON；请由实际 CLI 执行，尚未运行求解。","ready");}catch(e){failure(e);}
};
$("example").onclick=()=>{if(dirty&&!window.confirm("用合成示例替换尚未导出的编辑？"))return;generation++;loading=false;$("job-file").disabled=false;load(exampleJob());};
$("job-file").onchange=async()=>{
    const f=$("job-file").files[0];if(!f)return;
    if(dirty&&!window.confirm("用所选任务替换当前尚未导出的编辑？")){$("job-file").value="";return;}
    const token=++generation;loading=true;$("job-file").disabled=true;
    try{if(f.size>LIMIT)throw Error("任务超过 1 MiB");
        const parsed=parseJob(await f.text());if(token!==generation)return;
        // Avoid overwriting a user edit made while the file was being read.
        if(dirty&&!window.confirm("确认应用已读取的任务？"))return;
        load(parsed);
    }catch(e){if(token===generation)failure(Error("导入失败；当前任务未替换："+e.message));}
    finally{if(token===generation){loading=false;$("job-file").disabled=false;$("job-file").value="";}}
};
load(job);

function previewPenalty(){
    const sigma=$("noise-sd").valueAsNumber,tau=$("prior-sd").valueAsNumber;
    const value=(sigma/tau)**2,valid=sigma>0&&tau>0&&value>0&&Number.isFinite(value);
    $("apply-ridge").disabled=!valid;
    $("ridge-preview").textContent=valid?"拟写入的惩罚系数 "+value:"请输入两个可计算的正数。";
    $("spread-command").textContent="eon-phase-inverse --uncertainty phase-inverse-job.json "+(sigma>0?sigma:"SIGMA")+" > report.json";
    $("bootstrap-command").textContent="eon-phase-inverse --bootstrap phase-inverse-job.json "+(sigma>0?sigma:"SIGMA")+" 500 61012 > bootstrap.json";
    $("resume-command").textContent="eon-phase-inverse --bootstrap phase-inverse-job.json "+(sigma>0?sigma:"SIGMA")+" 500 61012 4 bootstrap-state > bootstrap.json";
    return valid?value:null;
}
$("noise-sd").oninput=$("prior-sd").oninput=previewPenalty;
$("apply-ridge").onclick=()=>{
    const penalty=previewPenalty();
    if(penalty===null||loading||!job.variables.length)return;
    if(!window.confirm("将 "+job.variables.length+" 个变量的惩罚系数统一改为 "+penalty+"？"))return;
    for(const v of job.variables)v.penalty=penalty;
    drawVariables();changed();check();
};
