import {attachPlot} from "./research_plot.js";
import {parseJob,LIMIT} from "./phase_inverse_job.js";
import {inspectResult,parseReport,REPORT_LIMIT} from "./phase_inverse_result.js";
const $=id=>document.getElementById(id);
const fmt=v=>typeof v==="number"?v.toPrecision(6):String(v);
let result=null,page=0,generation=0;
function clear(){
    generation++;result=null;$("results").hidden=true;$("status").textContent="等待核对当前文件。";
    for(const id of ["variables","groups","rows","plot","group"])$(id).replaceChildren();
}
for(const id of ["job","report"])$(id).onchange=clear;
function row(root,values){
    const tr=document.createElement("tr");
    for(const value of values){const td=document.createElement("td");td.textContent=fmt(value);tr.append(td);}
    root.append(tr);
}
function svg(tag,attrs){
    const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value));
    return node;
}
function chosen(){
    const g=result.groups[Number($("group").value)];
    return result.rows.filter(r=>r.role===g.role&&r.kind===g.kind&&r.name===g.name);
}
function renderPlot(){
    const root=$("plot"),data=chosen();
    root.replaceChildren();
    const tmax=Math.max(...data.map(r=>r.time_s)),tmin=Math.min(...data.map(r=>r.time_s));
    const values=data.flatMap(r=>[r.target,r.predicted]);
    const lo=Math.min(...values),hi=Math.max(...values),scale=Math.max(1,Math.abs(lo),Math.abs(hi));
    const x=t=>60+630*(tmax===tmin?.5:(t-tmin)/(tmax-tmin));
    const y=v=>190-160*(hi===lo?.5:(v/scale-lo/scale)/(hi/scale-lo/scale));
    root.append(svg("path",{d:"M60 25V190H690",fill:"none",stroke:"currentColor"}));
    for(const [label,x0,y0] of [[fmt(hi),2,28],[fmt(lo),2,192],[fmt(tmin),60,212],[fmt(tmax),630,212]]){
        const t=svg("text",{x:x0,y:y0,fill:"currentColor","font-size":11});t.textContent=label;root.append(t);
    }
    for(const r of data){
        for(const [v,color] of [[r.target,"#3269b6"],[r.predicted,"#c25b22"]]){
            const c=svg("circle",{cx:x(r.time_s),cy:y(v),r:3,fill:color,opacity:.75});
            const t=svg("title",{});t.textContent=r.id+" / "+r.phase+" / "+fmt(v);c.append(t);root.append(c);
        }
    }
    attachPlot(root,{title:data[0].name+" · "+data[0].role,xlabel:"时间 (s)",ylabel:data[0].kind+" ("+data[0].unit+")",
        series:["target","predicted"].map((k,i)=>({name:i?"预测":"观测",discrete:true,p:data.map(r=>[r.time_s,r[k]])}))});
}
function renderRows(){
    const data=chosen(),pages=Math.ceil(data.length/25);page=Math.max(0,Math.min(page,pages-1));
    $("rows").replaceChildren();
    for(const r of data.slice(page*25,(page+1)*25))row($("rows"),[r.id,r.phase,r.step,r.time_s,r.target,r.predicted,r.residual,r.weight]);
    $("page").textContent=(page+1)+" / "+pages;
    $("prev").disabled=page===0;$("next").disabled=page>=pages-1;
}
function renderCorrelation(root,matrix){
    const labels=result.coordinates.map((v,i)=>(i+1)+" · "+v.kind+" / "+v.name+" · "+v.phase);
    const pane=document.createElement("div"),table=document.createElement("table");
    pane.className="scroll bootstrap-heat";pane.append(table);root.append(pane);
    const caption=table.createCaption();
    caption.textContent="Bootstrap 参数相关性 · Pearson r";
    const head=table.createTHead().insertRow();
    function heading(row,label,scope,title){
        const th=document.createElement("th");
        th.textContent=label;th.scope=scope;th.title=title;row.append(th);
    }
    heading(head,"坐标 z","col","参数编号对应上方区间");
    labels.forEach((label,j)=>heading(head,String(j+1),"col",label));
    const body=table.createTBody();
    matrix.forEach((values,i)=>{
        const tr=body.insertRow();
        heading(tr,(i+1)+" · "+result.coordinates[i].name,"row",labels[i]);
        values.forEach((r,j)=>{
            const cell=tr.insertCell();
            cell.textContent=r===null?"—":r.toFixed(2);
            cell.title=labels[i]+" × "+labels[j]+" · "+(r===null?"零方差":r.toPrecision(6));
            if(r!==null){
                const base=r<0?[177,68,14]:[12,90,139];
                cell.style.backgroundColor="rgb("+base.map(c=>Math.round(255-(255-c)*Math.abs(r))).join(",")+")";
                cell.style.color=Math.abs(r)>.70?"white":"#142436";
            }
        });
    });
    const note=document.createElement("p");
    note.textContent="蓝色为正相关，橙色为负相关，颜色越深表示绝对值越大。横轴编号对应上方变量。零方差显示为 —。边界和先验可能影响相关性。";
    root.append(note);
}
function renderBootstrap(){
    const b=result.bootstrap,root=$("bootstrap");
    root.replaceChildren();root.hidden=!b;
    if(!b)return;
    function add(tag,text){
        const el=document.createElement(tag);el.textContent=text;root.append(el);return el;
    }
    add("h2","参数化 Bootstrap · 坐标 z");
    add("p","完成 "+b.completed+" / "+b.requested+" 次 · 随机种子 "+b.seed+" · 加权噪声 σ = "+fmt(b.sigma));
    if(!b.intervals){
        add("p",b.status==="baseline_unavailable"?"基准拟合未满足重采样条件，未生成区间。":
            "第 "+(b.completed+1)+" 次拟合未通过，已停止计算并隐藏区间。");
        return;
    }
    add("p","浅灰为参数允许范围，蓝线为 95% 百分位区间，圆点为中位数，橙色竖线为原始拟合值。触界或正则化可能影响覆盖率。");
    b.intervals.forEach((v,i)=>{
        const c=result.coordinates[i];
        add("strong",(i+1)+" · "+c.kind+" / "+c.name+" · "+c.phase);
        const track=add("div","");track.className="bootstrap-track";track.setAttribute("aria-hidden","true");
        const pct=x=>100*(x-c.lower)/(c.upper-c.lower);
        for(const [name,value] of [["band",v.lower],["median",v.median],["estimate",c.z]]){
            const mark=document.createElement("span");mark.className=name;
            mark.style.left=pct(value)+"%";
            if(name==="band")mark.style.width=(pct(v.upper)-pct(v.lower))+"%";
            track.append(mark);
        }
        add("p","拟合 "+fmt(c.z)+" · 中位数 "+fmt(v.median)+" · 区间 ["+fmt(v.lower)+", "+fmt(v.upper)+"] · 触界 "+v.bound_hits+" 次");
    });
    if(b.correlation.length>1)renderCorrelation(root,b.correlation);
}
function render(){
    renderBootstrap();
    $("summary").textContent=JSON.stringify(Object.fromEntries(["backend","status","converged","stationary","evaluations","projected_gradient_inf","data_loss","regularization_loss"].map(k=>[k,result[k]])),null,2);
    const u=result.spread;
    const labels={not_converged:"拟合未收敛",active_bound:"存在触界变量",rank_deficient:"加入先验后仍秩亏",
        local_gaussian:"局部高斯近似，未计入边界截断和正则化偏差"};
    $("spread-summary").textContent=u?labels[u.status]+(u.data?"。加权噪声 σ = "+fmt(u.sigma)+
        "，数据秩 "+u.data.rank+"，加入先验后的秩 "+u.augmented.rank+"。":"。"):"未请求局部标准差。";
    const rank=u?.data??result.rank;
    $("rank").textContent=rank===null?"未提供数据秩；不可推断可辨识性。":JSON.stringify(rank,null,2);
    for(const [i,v] of result.coordinates.entries())row($("variables"),[v.kind+"/"+v.name,v.phase,v.z,v.gradient,v.projected,v.at_bound?"已触界":"内部",u?.sd?.[i]??"—"]);
    result.groups.forEach((g,i)=>{
        row($("groups"),[g.role,g.kind+"/"+g.name,g.unit,g.count,g.bias,g.mae,g.rmse,g.max_abs]);
        const o=document.createElement("option");o.value=String(i);o.textContent=g.role+" / "+g.kind+" / "+g.name+" ("+g.unit+")";$("group").append(o);
    });
    page=0;renderPlot();renderRows();$("results").hidden=false;
}
$("group").onchange=()=>{page=0;renderPlot();renderRows();};
$("prev").onclick=()=>{page--;renderRows();};
$("next").onclick=()=>{page++;renderRows();};
$("inspect").onclick=async()=>{
    clear();const token=generation;
    try{
        const a=$("job").files[0],b=$("report").files[0];
        if(!a||!b||a.size>LIMIT||b.size>REPORT_LIMIT)throw Error("需要合法大小的任务和报告文件");
        const [jobText,reportText]=await Promise.all([a.text(),b.text()]);
        if(token!==generation)return;
        result=inspectResult(parseJob(jobText),parseReport(reportText));
        render();$("status").textContent="任务/报告代数核对通过；未验证文件来源或重新执行求解。";
    }catch(error){if(token===generation){clear();$("status").textContent="核对失败："+error.message;}}
};
$("export").onclick=()=>{
    if(!result)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify({schema_version:1,scope:"algebraic_consistency_only",diagnostics:result},null,2)+"\n"],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="phase-inverse-diagnostics.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
