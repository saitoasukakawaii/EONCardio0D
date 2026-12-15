import {beginRun} from "./run_logs.js";
import {attachPlot} from "./research_plot.js";
const $=id=>document.getElementById(id);
let profile=null,available=false,running=false,result=null,view=null;
const msg=t=>$("message").textContent=t;
async function api(path,data){
  const res=await fetch("/api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const body=await res.json();if(!res.ok)throw new Error(body.error||"本机服务请求失败");return body;
}
function num(id){
  const el=$(id);if(!el.value.trim()||!el.checkValidity()||!Number.isFinite(Number(el.value)))throw new Error("无效数值："+id);
  return Number(el.value);
}
function mode(){
  const backend=$("backend").value,cv=backend==="cvsim21_events",adaptiveBound=backend==="bound_feedback_trapezoid";
  const adaptiveHybrid=backend==="hybrid_feedback_bdf",hybridFeedback=backend==="hybrid_feedback_be"||adaptiveHybrid;
  const bound=backend==="bound_feedback_be"||adaptiveBound||hybridFeedback;
  $("hybrid-feedback-note").hidden=!hybridFeedback;
  $("cv").hidden=!cv;$("hybrid").hidden=cv;$("bound").hidden=!bound;
  $("relative-row").hidden=bound&&!adaptiveBound&&!adaptiveHybrid;$("adaptive-row").hidden=bound;
  $("bound-adaptive").hidden=!adaptiveBound&&!adaptiveHybrid;
  $("hybrid-adaptive-note").hidden=!adaptiveHybrid;
  $("bound-absolute-label").textContent=adaptiveHybrid?"绝对容差倍率":"绝对容差 (各通道原单位)";
  for(const el of document.querySelectorAll(".controls input,.controls select,.controls textarea,.controls button"))el.disabled=running;
  $("backend").querySelector('[value="cvsim21_events"]').disabled=!profile;
  $("run").disabled=running||!available||(cv&&!profile);
}
function invalidate(){
  if(running||!result)return;
  result=null;view=null;$("output").hidden=true;$("empty").hidden=false;
  msg("配置已修改，请重新运行。");
}
document.querySelector(".controls").addEventListener("input",invalidate);
document.querySelector(".controls").addEventListener("change",invalidate);
$("backend").onchange=mode;
function request(){
  const backend=$("backend").value,duration_s=num("duration"),sample_hz=num("sample");
  if(!Number.isInteger(sample_hz)||Math.abs(duration_s*sample_hz-Math.round(duration_s*sample_hz))>1e-9)throw new Error("时长须为整数个输出间隔");
  if(backend==="hybrid_bdf"){
    const model=JSON.parse($("network").value);
    return {schema_version:1,backend,duration_s,sample_hz,controls:{adaptive:$("adaptive").checked,relative:num("relative")},model};
  }
  if(backend==="bound_feedback_be"||backend==="bound_feedback_trapezoid"||backend==="hybrid_feedback_be"||backend==="hybrid_feedback_bdf"){
    const network=JSON.parse($("network").value),control_dt=num("bound-dt"),max_dt=num("bound-max-dt");
    if(max_dt>control_dt)throw new Error("积分步长上限不得超过控制间隔");
    const controls={control_dt,max_dt};
    if(backend==="bound_feedback_trapezoid"||backend==="hybrid_feedback_bdf"){
      controls.min_dt=num("bound-min-dt");controls.relative=num("relative");
      controls[backend==="hybrid_feedback_bdf"?"absolute_factor":"absolute"]=num("bound-absolute");
      if(controls.min_dt>max_dt)throw new Error("积分步长下限不得超过上限");
    }
    const bindings=readBindings();
    if((backend==="hybrid_feedback_be"||backend==="hybrid_feedback_bdf")&&bindings.some(b=>b.kind==="heart_rate"&&(b.lower<1||b.upper>1000)))
      throw new Error("Hybrid 心率上下限须在 1 至 1000 bpm 内");
    return {schema_version:1,backend,duration_s,sample_hz,controls,model:{network,bindings}};
  }
  if(!profile)throw new Error("CVSim-21 模板不可用");
  const model=JSON.parse(JSON.stringify(profile.model));
  model.feedback=$("feedback").checked;
  model.tilt={enabled:$("tilt").checked,start_s:num("start"),ramp_s:num("ramp"),hold_s:num("hold"),angle_deg:num("angle")};
  return {schema_version:1,backend,duration_s,sample_hz,controls:{relative:num("relative"),control_hz:num("control")},model};
}
const kinds=[
  ["heart_rate","心率 (bpm)"],["resistance_scale","阻力倍率 (1)"],
  ["elastance_scale","收缩力倍率 (1)"],["unstressed_volume","非应力容积 (mL)"]
];
const bindingFields=[
  ["name","绑定名"],["sensor","压力传感节点"],["target","执行器目标"],
  ["setpoint","目标压力 (mmHg)"],["filter_tau","传感器时间常数 (s)"],
  ["gain","增益"],["tau","执行器时间常数 (s)"],["delay","延迟 (s)"],
  ["lower","执行器下限"],["upper","执行器上限"]
];
function addBinding(initial={}){
  if($("bindings").children.length>=256)throw new Error("最多 256 个反馈绑定");
  const card=document.createElement("fieldset");card.className="binding";
  const legend=document.createElement("legend");legend.textContent="传感器 → 执行器";card.append(legend);
  const fields=document.createElement("div");fields.className="twocol";card.append(fields);
  const typeLabel=document.createElement("label");typeLabel.textContent="执行器类型";
  const select=document.createElement("select");select.dataset.field="kind";
  for(const [value,label] of kinds){const op=document.createElement("option");op.value=value;op.textContent=label;select.append(op);}
  select.value=initial.kind||"resistance_scale";typeLabel.append(select);fields.append(typeLabel);
  const defaults={name:"",sensor:"",target:"",setpoint:100,filter_tau:.5,gain:.01,tau:1,delay:.2,lower:.5,upper:2};
  const elements={};
  for(const [key,label] of bindingFields){
    const l=document.createElement("label");l.textContent=label;
    const el=document.createElement("input");el.dataset.field=key;
    el.type=["name","sensor","target"].includes(key)?"text":"number";
    if(el.type==="number")el.step="any";
    el.required=true;el.value=initial[key]??defaults[key];elements[key]=el;
    l.append(el);fields.append(l);
  }
  const sync=()=>{const hr=select.value==="heart_rate";if(hr)elements.target.value="heart_rate";
    else if(elements.target.value==="heart_rate")elements.target.value="";
    elements.target.readOnly=hr;};
  select.onchange=()=>{sync();invalidate();};sync();
  const remove=document.createElement("button");remove.type="button";remove.textContent="删除绑定";
  remove.onclick=()=>{card.remove();invalidate();};card.append(remove);$("bindings").append(card);invalidate();
}
function readBindings(){
  const seen=new Set(),targets=new Set(),out=[];
  for(const card of $("bindings").children){
    const b={};
    for(const el of card.querySelectorAll("[data-field]")){
      if(!el.value.trim()||!el.checkValidity())throw new Error("请填写所有反馈参数");
      const x=el.type==="number"?Number(el.value):el.value.trim();
      if(el.type==="number"&&!Number.isFinite(x))throw new Error("反馈参数须为有限数值");
      b[el.dataset.field]=x;
    }
    if(!/^[A-Za-z0-9_]+$/.test(b.name)||seen.has(b.name))throw new Error("反馈绑定名须为唯一英文标识符");
    seen.add(b.name);
    const key=JSON.stringify([b.kind,b.target]);if(targets.has(key))throw new Error("重复执行器目标");targets.add(key);
    if(b.filter_tau<=0||b.tau<=0||b.delay<0||b.lower>b.upper||b.lower<0||(b.kind!=="unstressed_volume"&&b.lower===0))
      throw new Error("反馈时间常数或执行器边界无效");
    out.push(b);
  }
  return out;
}
$("add-binding").onclick=()=>{try{addBinding();}catch(e){msg(e.message);}};
$("load-bound-example").onclick=()=>{
  $("network").value=JSON.stringify({hr:60,modules:[
    {type:"Pressure",name:"S",P:80},{type:"C",name:"A",C:2,Vinit:10,V0:5},
    {type:"R",name:"feed",from:"S",to:"A",R:3}]},null,2);
  $("bound-dt").value=.125;$("bound-max-dt").value=.01;
  $("duration").value=2;$("sample").value=8;
  $("bindings").replaceChildren();
  addBinding({name:"r",sensor:"S",target:"feed",kind:"resistance_scale",setpoint:100,filter_tau:.1,gain:.05,tau:.5,delay:.25,lower:.5,upper:3});
  addBinding({name:"v",sensor:"S",target:"A",kind:"unstressed_volume",setpoint:100,filter_tau:.1,gain:-.1,tau:.5,delay:.25,lower:0,upper:10});
  invalidate();
};
function download(obj,name){
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)+"\n"],{type:"application/json"}));
  a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("export").onclick=()=>{try{download(request(),"eon-transient.json");}catch(e){msg(e.message);}};
$("load-example").onclick=async()=>{try{$("network").value=JSON.stringify((await api("examples/mixed")).config,null,2);invalidate();}catch(e){msg(e.message);}};
function metric(label,value){
  const d=document.createElement("div");d.className="metric";
  const a=document.createElement("small"),b=document.createElement("strong");a.textContent=label;b.textContent=value;d.append(a,b);return d;
}
function format(x){return Number(x).toPrecision(5);}
function svg(tag,attr,text){
  const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attr))n.setAttribute(k,String(v));
  if(text!==undefined)n.textContent=text;return n;
}
function plot(){
  if(!result)return;
  const el=$("plot"),t=result.series.time_s,k=$("signal").value,y=result.series[k];
  let lo=Number($("lo").value),hi=Number($("hi").value);view=null;el.replaceChildren();$("readout").textContent="";
  if(!Number.isFinite(lo)||!Number.isFinite(hi)||lo<0||hi<=lo||hi>t[t.length-1]+1e-10){$("readout").textContent="请选择有效时间范围";return;}
  const ids=t.map((x,i)=>x>=lo&&x<=hi?i:-1).filter(i=>i>=0);
  if(ids.length<2){$("readout").textContent="此范围内预览采样点不足，可下载完整 CSV";return;}
  let min=Infinity,max=-Infinity;for(const i of ids){min=Math.min(min,y[i]);max=Math.max(max,y[i]);}
  const pad=Math.max((max-min)*.06,Math.abs(min)*1e-9,1e-9);min-=pad;max+=pad;
  const X=x=>64+(x-lo)/(hi-lo)*716,Y=v=>262-(v-min)/(max-min)*238;
  for(let i=0;i<=4;i++){
    const v=min+(max-min)*i/4;el.append(svg("line",{x1:64,x2:780,y1:Y(v),y2:Y(v),class:"grid"}),svg("text",{x:59,y:Y(v)+4,"text-anchor":"end"},format(v)));
    const x=lo+(hi-lo)*i/4;el.append(svg("text",{x:X(x),y:282,"text-anchor":"middle"},format(x)));
  }
  const unit=result.summary.channels.find(c=>c.name===k)?.unit||"";
  el.append(svg("text",{x:64,y:14},k+" ("+unit+")"),svg("text",{x:792,y:297,"text-anchor":"end"},"时间 (s)"));
  el.append(svg("polyline",{points:ids.map(i=>X(t[i])+","+Y(y[i])).join(" "),class:"trace"}));
  const cursor=svg("line",{y1:24,y2:262,visibility:"hidden",class:"cursor"});el.append(cursor);
  attachPlot(el,{title:"瞬态波形 · "+k,xlabel:"时间 (s)",ylabel:unit,series:[{name:k,p:ids.map(i=>[t[i],y[i]])}]});
  view={ids,t,y,X,lo,hi,k,unit,cursor};$("readout").textContent=k+" · "+format(min+pad)+" – "+format(max-pad)+" "+unit;
}
$("plot").onpointermove=e=>{
  if(!view)return;const r=$("plot").getBoundingClientRect(),px=(e.clientX-r.left)/r.width*800;
  if(px<64||px>780){view.cursor.setAttribute("visibility","hidden");return;}
  const target=view.lo+(px-64)/716*(view.hi-view.lo);
  let best=view.ids[0];for(const i of view.ids)if(Math.abs(view.t[i]-target)<Math.abs(view.t[best]-target))best=i;
  const x=view.X(view.t[best]);view.cursor.setAttribute("x1",x);view.cursor.setAttribute("x2",x);view.cursor.setAttribute("visibility","visible");
  $("readout").textContent=format(view.t[best])+" s · "+view.k+" = "+format(view.y[best])+" "+view.unit;
};
$("plot").onpointerleave=()=>{if(view)view.cursor.setAttribute("visibility","hidden");};
for(const id of ["signal","lo","hi"])$(id).onchange=plot;
function show(data){
  result=data;const s=data.summary;$("empty").hidden=true;$("output").hidden=false;
  $("metrics").replaceChildren(metric("状态","瞬态完成"),metric("计算时长",s.duration_s+" s"),metric("接受步数",s.accepted_steps),
    metric("事件数",s.event_count),metric("最大守恒误差 (mL)",Number(s.max_balance_error_ml).toExponential(2)));
  $("signal").replaceChildren();
  for(const c of s.channels.filter(c=>c.name!=="time_s")){const op=document.createElement("option");op.value=c.name;op.textContent=c.name+" ["+c.unit+"]";$("signal").append(op);}
  if(data.series.P_AO)$("signal").value="P_AO";
  $("lo").value=0;$("hi").value=s.duration_s;
  $("wave").href=data.csv;$("wave").download="waveform.csv";$("events").href=data.event_csv;$("events").download="events.csv";
  $("event-count").textContent="共 "+s.event_count+" 条，显示前 "+data.event_preview.length+" 条";
  $("event-rows").replaceChildren();
  for(const event of data.event_preview){const tr=document.createElement("tr");for(const v of [format(event.time_s),event.subject,event.kind]){const td=document.createElement("td");td.textContent=v;tr.append(td);}$("event-rows").append(tr);}
  plot();
}
$("summary").onclick=()=>{if(result)download(result.summary,"summary.json");};
$("run").onclick=async()=>{
  if(running)return;
  const trace=beginRun("瞬态","检查配置");
  try{
    const c=request();trace.info(c.backend+" · "+c.duration_s+" s");running=true;mode();msg("C++ 瞬态求解中…");
    // Clear any old result before submitting. Failure cannot display a stale
    // run as the newly requested one.
    result=null;view=null;$("output").hidden=true;$("empty").hidden=false;
    const data=await api("transient/run",{case:c});
    show(data);trace.finish("完成 · 最大平衡误差 "+data.summary.max_balance_error_ml+" mL");msg("计算完成，未使用周期收敛判据。");
  }catch(e){trace.error(e);msg(e.message);}finally{running=false;mode();}
};
async function start(){
  try{const draft=sessionStorage.getItem("eon-transient-draft-v1");sessionStorage.removeItem("eon-transient-draft-v1");
    const warning=sessionStorage.getItem("eon-transient-draft-warning");sessionStorage.removeItem("eon-transient-draft-warning");
    if(warning)msg(warning);
    if(draft)$("network").value=JSON.stringify(JSON.parse(draft),null,2);
    const bindings=sessionStorage.getItem("eon-transient-feedback-v1");
    sessionStorage.removeItem("eon-transient-feedback-v1");
    if(draft&&bindings){
      const list=JSON.parse(bindings);
      if(!Array.isArray(list)||list.length>256)throw new Error("反馈草稿无效");
      $("bindings").replaceChildren();for(const b of list)addBinding(b);
      $("backend").value="bound_feedback_be";
      msg("已导入画布及命名反馈绑定；确认时间步与控制间隔后运行。");
    }
  }catch(e){msg("无法读取画布快照："+e.message);}
  try{
    const s=await api("transient");available=s.available;
    $("availability").textContent=available?"瞬态求解器就绪":"未找到 eon-transient";
    if(s.profile)profile=(await api("transient/profile")).case;
    else $("backend").querySelector('[value="cvsim21_events"]').disabled=true;
    if(!available)msg("请编译 experimental/transient-api 或用 --transient 指定可执行程序。");
  }catch(e){msg(e.message);}mode();
}
start();
