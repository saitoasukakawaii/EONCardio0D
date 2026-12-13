// Control bindings are a distinct graph layer: never hydraulic modules/edges.
// Stable node IDs survive physical renames, while the transient API uses names.
export const feedbackNodes=g=>g.feedback??[];
export const visualNodes=g=>[...g.nodes,...feedbackNodes(g)];
export const visualById=(g,id)=>visualNodes(g).find(n=>n.id===id);
export const kinds=[
  ["heart_rate","心率 (bpm)"],["resistance_scale","阻力倍率 (1)"],
  ["elastance_scale","收缩力倍率 (1)"],["unstressed_volume","非应力容积 (mL)"]
];
const validKinds=new Set(kinds.map(([k])=>k));
const combined=new Set(["RC","RCL","RLC"]);
const sensorTypes=new Set(["C","Chamber","Pressure","Junction",...combined]);
const targetKinds=m=>{
  if(!m)return [];
  const list=[];
  if(["R","RL","Valve",...combined].includes(m.type))list.push("resistance_scale");
  if(m.type==="Chamber"&&m.activation==="cosine")list.push("elastance_scale");
  if(m.type==="C"||combined.has(m.type))list.push("unstressed_volume");
  return list;
};
const label=m=>combined.has(m.type)?m.from:m.name;
const branch=m=>m.name.replace(/^Q_/,"");
const phys=(g,id)=>g.nodes.find(n=>n.id===id)?.data;
const ctl=(g,id)=>feedbackNodes(g).find(n=>n.id===id);
const scalarFields=["setpoint","filter_tau","gain","tau","delay","lower","upper"];
const fieldNames=["name","kind",...scalarFields];
export const isController=n=>n?.data?.type==="Feedback";
export function addFeedback(g,point,original){
  if(feedbackNodes(g).length>=256)throw new Error("最多 256 个反馈模块");
  const id=1+Math.max(0,...visualNodes(g).map(n=>n.id));
  const names=new Set(feedbackNodes(g).map(n=>n.data.name));
  let i=1;while(names.has("feedback_"+i))++i;
  const data={type:"Feedback",kind:"resistance_scale",setpoint:100,filter_tau:.5,gain:.01,
    tau:1,delay:.2,lower:.5,upper:2,...original,name:"feedback_"+i};
  let {x,y}=point;
  while(visualNodes(g).some(n=>Math.abs(n.x-x)<166&&Math.abs(n.y-y)<86))y+=100;
  (g.feedback??=[]).push({id,x,y,data,sensorId:null,targetId:null});
  return id;
}
export function removeFeedbackRefs(g,id){
  if(!g.feedback)return;
  g.feedback=g.feedback.filter(n=>n.id!==id);
  for(const n of g.feedback){
    if(n.sensorId===id)n.sensorId=null;
    if(n.targetId===id)n.targetId=null;
  }
}
export function validateFeedbackDraft(g){
  if(!Object.hasOwn(g,"feedback"))return;
  const fail=()=>{throw new Error("反馈工程结构损坏或版本不兼容");};
  if(!Array.isArray(g.feedback)||g.feedback.length>256)fail();
  const ids=new Set(g.nodes.map(n=>n.id)),physical=new Set(ids);
  for(const n of g.feedback){
    if(!n||typeof n!=="object"||Array.isArray(n)||Object.keys(n).some(k=>!["id","x","y","data","sensorId","targetId"].includes(k))
      ||!Number.isSafeInteger(n.id)||n.id<1||n.id>1e8||ids.has(n.id)
      ||![n.x,n.y].every(x=>Number.isFinite(x)&&Math.abs(x)<1e7)
      ||![n.sensorId,n.targetId].every(x=>x===null||physical.has(x)))fail();
    const d=n.data;
    if(!d||typeof d!=="object"||Array.isArray(d)||Object.keys(d).some(k=>k!=="type"&&!fieldNames.includes(k))
      ||d.type!=="Feedback"||typeof d.name!=="string"||!validKinds.has(d.kind)
      ||!scalarFields.every(k=>Number.isFinite(d[k]))||(d.kind==="heart_rate"&&n.targetId!==null))fail();
    ids.add(n.id);
  }
}
export function portsFor(n){
  if(isController(n))return n.data.kind==="heart_rate"?["measure"]:["measure","command"];
  const out=[];
  if(sensorTypes.has(n.data.type))out.push("pressure");
  if(targetKinds(n.data).length)out.push("effector");
  return out;
}
export function connectControl(g,a,b){
  // Accept either gesture orientation, but not cross-channel wiring.
  if(a.role==="measure"||a.role==="effector")[a,b]=[b,a];
  if(a.role==="pressure"&&b.role==="measure"){
    const p=phys(g,a.id),n=ctl(g,b.id);
    if(!n||!p||!sensorTypes.has(p.type))throw new Error("压力传感器只能读取压力节点");
    n.sensorId=a.id;return;
  }
  if(a.role==="command"&&b.role==="effector"){
    const n=ctl(g,a.id),m=phys(g,b.id);
    if(!n||!targetKinds(m).includes(n.data.kind))throw new Error("该模块与执行器类型不兼容");
    if(feedbackNodes(g).some(x=>x.id!==n.id&&x.data.kind===n.data.kind&&x.targetId===b.id))
      throw new Error("同一执行器目标不能重复绑定");
    n.targetId=b.id;return;
  }
  throw new Error("控制连线须为 P→测量 或 控制→执行");
}
export function setFeedbackData(g,id,next){
  const n=ctl(g,id);if(!n)throw new Error("找不到反馈模块");
  if(next.kind!==n.data.kind)n.targetId=null;
  n.data=next;
}
export function feedbackIssues(g){
  const problems=[],names=new Set(),targets=new Set();
  for(const n of feedbackNodes(g)){
    const d=n.data,p=phys(g,n.sensorId),m=phys(g,n.targetId),err=x=>problems.push((d.name||"#"+n.id)+" · "+x);
    if(!/^[A-Za-z0-9_]+$/.test(d.name)||names.has(d.name))err("反馈名称须为唯一英文标识符");
    names.add(d.name);
    if(!p||!sensorTypes.has(p.type))err("缺少有效压力测量连接");
    if(!validKinds.has(d.kind))err("执行器类型无效");
    if(d.kind!=="heart_rate"&&!targetKinds(m).includes(d.kind))err("缺少兼容的执行器连接");
    const key=d.kind==="heart_rate"?"heart_rate":JSON.stringify([d.kind,n.targetId]);
    if(targets.has(key))err("执行器目标重复");targets.add(key);
    if(!scalarFields.every(k=>Number.isFinite(d[k]))||d.filter_tau<=0||d.tau<=0||d.delay<0
      ||d.lower>d.upper||d.lower<0||(d.kind!=="unstressed_volume"&&d.lower===0))err("反馈时间常数或边界无效");
    const nominal=d.kind==="heart_rate"?g.settings.hr:d.kind==="unstressed_volume"?m?.V0??0:1;
    if(Number.isFinite(nominal)&&(nominal<d.lower||nominal>d.upper))err("执行器边界必须包含基准值");
  }
  return problems;
}
export function bindingsFor(g){
  const problems=feedbackIssues(g);if(problems.length)throw new Error(problems.join("\n"));
  return feedbackNodes(g).map(n=>{
    const {type,...d}=n.data;
    const p=phys(g,n.sensorId),m=phys(g,n.targetId);
    return {...d,sensor:label(p),target:d.kind==="heart_rate"?"heart_rate":
      d.kind==="resistance_scale"?branch(m):label(m)};
  });
}
export function placeFeedbackBelow(g){
  if(!feedbackNodes(g).length)return;
  const left=Math.min(0,...g.nodes.map(n=>n.x)),y=Math.max(0,...g.nodes.map(n=>n.y))+148;
  feedbackNodes(g).forEach((n,i)=>{n.x=left+218*(i%4);n.y=y+148*Math.floor(i/4);});
}
export function inspectFeedback(el,g,n,commit,disconnect){
  const head=document.createElement("div");head.className="hint";
  const p=phys(g,n.sensorId),m=phys(g,n.targetId);
  head.textContent="测量： "+(p?label(p):"未连接")+" → "+n.data.name+" → "+
    (n.data.kind==="heart_rate"?"全局心率":m?m.name:"未连接");
  el.replaceChildren(head);
  const panel=document.createElement("div");panel.className="feedback-fields";el.append(panel);
  const fields=[["name","绑定名"],["kind","执行器"],["setpoint","目标压力 (mmHg)"],
    ["filter_tau","传感时间常数 (s)"],["gain","增益"],["tau","执行器时间常数 (s)"],
    ["delay","延迟 (s)"],["lower","下限"],["upper","上限"]];
  for(const [key,title] of fields){
    const l=document.createElement("label");l.textContent=title;
    const input=document.createElement(key==="kind"?"select":"input");input.name=key;
    if(key==="kind")for(const [value,caption] of kinds){const op=document.createElement("option");op.value=value;op.textContent=caption;input.append(op);}
    else {input.type=key==="name"?"text":"number";if(input.type==="number")input.step="any";}
    input.value=n.data[key];input.onchange=()=>{
      const value=input.type==="number"?Number(input.value):input.value;
      if(input.type==="number"&&(!input.value.trim()||!Number.isFinite(value))){input.value=n.data[key];return;}
      commit({...n.data,[key]:value});
    };l.append(input);panel.append(l);
  }
  for(const [key,title] of [["sensorId","断开压力测量"],["targetId","断开执行器"]]){
    const b=document.createElement("button");b.type="button";b.textContent=title;b.disabled=n[key]===null;
    b.onclick=()=>disconnect(key);panel.append(b);
  }
  const help=document.createElement("p");help.className="hint";help.textContent="拖动紫色控制端口，或依次点击两个端口。反馈只在瞬态后端生效，不参与血流连通性。";el.append(help);
}
