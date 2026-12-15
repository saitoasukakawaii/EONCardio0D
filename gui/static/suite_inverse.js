import {logEvent,logJob} from "./run_logs.js";
// Only approved registry IDs can reach the loopback inverse controller.
// Polling reads status; it never replays a mutation after a lost response.
const $=id=>document.getElementById(id);
const select=$("inverse-task-select"),message=$("inverse-native-message"),summary=$("inverse-native-summary"),result=$("inverse-native-result");
const actions=["status","prepare","run","retry","recover-audit","verify","view"];
let server=null,pending=false,refreshing=false,timer=null,uncertain=false;
const selected=()=>server?.tasks.find(t=>t.id===select.value);
function request(method="GET",body=null){
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
    return fetch("/api/suite/inverse",{method,cache:"no-store",signal:controller.signal,
        ...(body?{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})})
        .then(async r=>{const data=await r.json();if(!r.ok)throw Error(data.error??"本机服务请求失败");return data;})
        .finally(()=>clearTimeout(timeout));
}
function textRow(parent,values){const row=document.createElement("tr");for(const v of values){const td=document.createElement("td");td.textContent=String(v??"未提供");row.append(td);}parent.append(row);}
function render(){
    const old=select.value;
    select.replaceChildren(new Option("选择已登记任务",""));
    for(const t of server?.tasks??[])select.append(new Option(t.label,t.id));
    if([...select.options].some(o=>o.value===old))select.value=old;
    const task=selected(),last=task?.last,native=last?.ok?last.native:null,status=native?.status;
    const active=server?.active,blocked=pending||refreshing||!!active||uncertain||!server?.available||!task;
    if(task&&last)logJob("登记反演",{id:task.id,state:last.ok?"completed":"failed",stage:last.action,error:last.error});
    select.disabled=pending||refreshing||!!active;
    summary.replaceChildren();result.replaceChildren();
    $("inverse-native-download").disabled=true;
    if(task)for(const [k,v] of [["已批准计划 SHA-256",task.plan_sha256],["累计回调保留上限",task.max_total_model_callbacks],
        ["原生状态",status??"尚未核实"],["原生尝试数",native?.attempt],["已保留回调",native?.execution_budget?.reserved_model_callbacks],
        ["剩余保留容量",native?.execution_budget?.remaining_model_callbacks],["原生驻点",native?.stationary],["结束原因",native?.termination_reason]])textRow(summary,[k,v]);
    const view=last?.ok&&last.view;
    if(view){
        const heading=document.createElement("p");heading.textContent="上游独立收据审计视图 · "+view.view_sha256+" · "+view.scope;result.append(heading);
        const table=document.createElement("table");
        textRow(table,["参数","初值","反演值","局部标准差","边界","单位"]);
        for(const p of view.parameters??[])textRow(table,[p.name,p.initial,p.recovered,p.local_sd,p.bound,p.unit]);
        result.append(table);
        const metrics=document.createElement("table");
        textRow(metrics,["观测组","初始目标","最终目标"]);
        for(const [role,o] of Object.entries(view.objectives??{}))textRow(metrics,[role,o.initial_objective,o.final_objective]);
        result.append(metrics);$("inverse-native-download").disabled=blocked;
    }
    const enabled={status:true,prepare:status==="not_prepared",run:status==="prepared"&&native?.execution_budget?.can_reserve_attempt===true,
        retry:["execution_failed","interrupted"].includes(status)&&native?.execution_budget?.can_reserve_attempt===true,
        "recover-audit":status==="audit_failed"&&native?.audit_recovery_available===true,
        verify:status==="audited",view:status==="audited"};
    for(const a of actions)$("inverse-native-"+a).disabled=blocked||!enabled[a];
    $("inverse-native-refresh").disabled=pending||refreshing;
    message.textContent=uncertain?"上次 HTTP 响应未确认；只允许重新读取服务状态，不自动重发。":
        active?"正在执行已登记操作："+active.task_id+" / "+active.action:
        !server?.available?(server?.configuration_error??"未启用可信 EONOpt 本机任务注册表。"):
        !task?"请选择任务，然后核实原生状态。":last&&!last.ok?"原生操作未确认成功："+last.error+"；请重新核实原任务。":
        last?.ok?"原生操作已返回："+last.action+"。审计完成不等于收敛或临床验证。":"请选择“核实状态”，不自动计算。";
}
async function refresh(){
    if(pending||refreshing)return;
    refreshing=true;render();
    try{server=await request();uncertain=false;}
    catch(e){logEvent("登记反演",e,"error");uncertain=true;}
    finally{refreshing=false;render();}
    if(timer)clearTimeout(timer);timer=null;
    if(server?.active||uncertain)timer=setTimeout(refresh,2000);
}
async function perform(action){
    const task=selected();
    if(!task||$("inverse-native-"+action).disabled)return;
    if(["prepare","run","retry","recover-audit"].includes(action)&&!window.confirm("执行登记任务 "+task.label+" 的 "+action+"？\n批准计划："+task.plan_sha256+"\n累计回调保留上限："+task.max_total_model_callbacks+"\n只作用于原登记任务；不自动重试或取消。"))return;
    logEvent("登记反演",action,"info",task.id);
    pending=true;render();
    try{await request("POST",{task_id:task.id,action,plan_sha256:task.plan_sha256});}
    catch(e){logEvent("登记反演",e,"error");uncertain=true;}
    finally{pending=false;await refresh();}
}
for(const a of actions)$("inverse-native-"+a).onclick=()=>perform(a);
select.onchange=render;$("inverse-native-refresh").onclick=refresh;
$("inverse-native-download").onclick=()=>{
    const view=selected()?.last?.view;if(!view||$("inverse-native-download").disabled)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(view,null,2)],{type:"application/json"})),a=document.createElement("a");
    a.href=url;a.download="eonopt-audited-inverse-view.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
refresh();
