"use strict";
const get=id=>document.getElementById(id);
const D=JSON.parse(get("data").textContent);
const conditions=["基线","优化解 1","优化解 2"];
const variants={
  source:"附件公式",DOP853:"压力方程 DOP853",eq10:"正文式 10",slope6:"式 6 斜率",
  eq6:"式 6 与初值",rounded:"部分单精度",seed:"舍入初值",crossings:"换向细分",
  sample80:"加密采样",following:"配后一谷",beat:"完整心拍",net:"净流量与时间均压"
};
const labels=["心率 HR","平均动脉压 MAP","每搏量 SV"];
const setting=()=>+get("setting").value;
const method=()=>get("method").value;
const fixed=(x,d=4)=>Number(x).toFixed(d);
const sci=x=>x.toExponential(2);
const sign=(x,d=4)=>(x>0?"+":"")+fixed(x,d);
const maxOf=(items,key)=>Math.max(...items.map(r=>r[key]));
const sumOf=(items,key)=>items.reduce((s,r)=>s+r[key],0);
const matching=(items,i,m)=>items.filter(r=>r.setting===i&&r.mode===m);
const text=(id,s)=>{get(id).textContent=s;};
const data=D.pulses.map(group=>group.map(b=>Object.fromEntries(D.beatKeys.map((k,i)=>[k,b[i]]))));
const span=b=>b.lv_max-b.lv_min;
const estimate=b=>(2*b.ao_min+b.ao_max)/3;
let pane="wave", channelRows=[], curveRows=[], currentData=[];
let selectedTime=220;
function table(id,names,rows){
  const t=get(id);
  t.replaceChildren();
  const h=t.createTHead().insertRow();
  names.forEach(value=>{
    const th=document.createElement("th");
    th.scope="col"; th.textContent=value; h.append(th);
  });
  const body=t.createTBody();
  for(const row of rows){
    const tr=body.insertRow();
    row.forEach((v,i)=>{
      const td=tr.insertCell(),flag=Array.isArray(v);
      td.textContent=flag?v[0]:v;
      td.dataset.label=names[i];
      if(flag)td.className=v[1];
    });
  }
}

function pair(id,entries){
  const wrap=get(id);
  wrap.replaceChildren();
  for(const [title,value] of entries){
    const box=document.createElement("div");
    const label=document.createElement("small"),number=document.createElement("strong");
    label.textContent=title;number.textContent=value;box.append(label,number);wrap.append(box);
  }
}
function csv(name,rows){
  const keys=Object.keys(rows[0]);
  const cell=x=>typeof x==="string"?'"'+x.replaceAll('"','""')+'"':String(x);
  const raw=[keys.join(","),...rows.map(row=>keys.map(k=>cell(row[k])).join(","))].join("\r\n")+"\r\n";
  const url=URL.createObjectURL(new Blob([raw],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");a.href=url;a.download="tlalka-"+name+".csv";
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1200);
}
function flag(id,label,bad){
  text(id,label);
  get(id).className="flag"+(bad?" alert":"");
}
function setupMethods(){
  const keep=method(),options=get("method");
  options.replaceChildren();
  for(const [k,v] of Object.entries(variants)){
    if(k==="seed"&&setting()!==0)continue;
    const item=document.createElement("option");
    item.value=k;item.textContent=v;options.append(item);
  }
  options.value=keep&&!(keep==="seed"&&setting()!==0)?keep:"source";
  const params=get("parameters");
  params.replaceChildren();
  const gains=D.gains[setting()].slice();
  if(pane==="wave"&&method()==="seed"){gains[2]=.07;gains[5]=-265;}
  ["Pₙ","τₛ","kₑₛ","Gᵣ","Gₜ","Gᵥ"].forEach((label,j)=>{
    const item=document.createElement("span"),b=document.createElement("b");
    b.textContent=gains[j];item.append(label+" ",b);params.append(item);
  });
}

function draw(id,bands,tMin,tMax,ticks,select,relative,plate=false){
  const el=get(id),scale=Math.min(3,window.devicePixelRatio||1);
  const w=el.clientWidth,h=el.clientHeight;
  if(w<1||h<1)return;
  el.width=Math.round(w*scale);el.height=Math.round(h*scale);
  const c=el.getContext("2d"),theme=getComputedStyle(document.documentElement);
  const color=token=>theme.getPropertyValue("--"+token).trim();
  c.scale(scale,scale);
  const small=w<470;
  const left=relative?(small?41:49):36,right=w-17;
  const X=t=>left+(t-tMin)*(right-left)/(tMax-tMin);
  el.dataset.left=left;el.dataset.right=right;
  const line=(x,y,a,b,key,width=1)=>{
    c.beginPath();c.moveTo(x,y);c.lineTo(a,b);c.strokeStyle=color(key);c.lineWidth=width;c.stroke();
  };
  const label=(msg,x,y,align="left",bold=false)=>{
    c.textAlign=align;c.fillStyle=color(bold?"ink":"muted");
    c.font=(bold?"600 13":"400 12")+"px -apple-system, BlinkMacSystemFont, 'PingFang SC', sans-serif";
    c.fillText(msg,x,y);
  };
  const slot=(h-21)/bands.length;
  bands.forEach((band,k)=>{
    const y0=slot*k+35,y1=(k+1)*slot-13;
    const values=[...band.a,...band.b,...(band.c||[])].map(u=>u[1]);
    if(relative)values.push(1);
    let lo=Math.min(...values),hi=Math.max(...values);
    const margin=Math.max(.002,(hi-lo)*.09);
    lo-=margin;hi+=margin;
    if(!relative)lo=Math.max(0,lo);
    const Y=v=>y1-(v-lo)/(hi-lo)*(y1-y0);
    if(!plate){
      c.fillStyle=color("tint");
      c.fillRect(X(280),y0,X(550)-X(280),y1-y0);
    }
    label(band.title,0,y0-17,"left",true);
    if(!small)label(band.legend,right,y0-17,"right");
    for(let i=0;i<3;i++){
      const v=lo+(hi-lo)*i/2;
      line(left,Y(v),right,Y(v),"grid");
      label(fixed(v,relative?2:0),left-6,Y(v)+4,"right");
    }
    if(relative){
      c.setLineDash([2,3]);line(left,Y(1),right,Y(1),"muted",.85);c.setLineDash([]);
    }
    line(X(select),y0,X(select),y1,"guide",1.2);
    const track=(arr,key,primary)=>{
      c.strokeStyle=color(key);c.fillStyle=color(key);
      if(arr.length>1&&(!plate||primary)){
        c.beginPath();c.lineWidth=primary?2.1:1.8;
        c.setLineDash(primary?[]:[5,4]);
        arr.forEach(([t,y],j)=>{if(!j)c.moveTo(X(t),Y(y));else c.lineTo(X(t),Y(y));});
        c.stroke();c.setLineDash([]);
      }
      for(const [t,y] of arr){
        const selected=t===select;
        if(!relative&&!selected)continue;
        const x=X(t),a=Y(y),r=selected?4.9:(primary?2.8:2.25);
        if(primary){
          c.beginPath();c.arc(x,a,r,0,2*Math.PI);
          c.fillStyle=color(key);c.fill();
        }else if(key==="guide"){
          c.save();c.translate(x,a);c.rotate(Math.PI/4);
          c.fillRect(-r,-r,r*2,r*2);c.restore();
        }else{
          c.fillStyle=color("surface");
          c.fillRect(x-r,a-r,2*r,2*r);
          c.lineWidth=1.6;c.strokeRect(x-r,a-r,2*r,2*r);
        }
      }
    };
    track(band.a,"signal",true);track(band.b,"contrast",false);
    if(band.c)track(band.c,"guide",false);
  });
  for(const t of ticks){
    if(small && (plate?t!==tMax&&ticks.indexOf(t)%2!==0:
                   relative?![220,370,520,700].includes(t):![0,280,520,700].includes(t)))continue;
    label(t===tMax&&small?t+" s":t,X(t),h-12,"center");
  }
}
function clickTime(event,lo,hi){
  const el=event.currentTarget;
  const pos=event.clientX-el.getBoundingClientRect().left;
  const frac=(pos-Number(el.dataset.left))/(Number(el.dataset.right)-Number(el.dataset.left));
  return lo+(hi-lo)*Math.max(0,Math.min(1,frac));
}

const description={
  source:"保留附件的峰谷索引配对与窗口定义。每秒 8000 步，按 4 万点序列采样。",
  DOP853:"独立积分 11 个压力、11 个受压容积与 9 个控制状态。使用相同的 4 万点取值规则。",
  eq10:"采用正文式 10，保持初始容积。接近 500 mL 奇点时按局部压力衰减率切分。",
  slope6:"直接对式 6 求导，保留附件使用的起始容积和 7 mmHg 初压。",
  eq6:"同时采用式 6 的导数和初始受压容积。这个分支改变了血液初始库存。",
  rounded:"先把脚本中显式标注的部分常数取为单精度，再用双精度积分。",
  seed:"将初始参数按目标函数的取整规则离散化。取 kₑₛ = 0.07，Gᵥ = −265。仅基线。",
  crossings:"附件方程在阀门换向附近额外二分，主步长和反馈历史采样率保持不变。",
  sample80:"积分步长不变，数字采样从 4 万点增至 8 万点，截取不晚于 700 秒的时刻。",
  following:"以左室容积峰与其后的第一个谷相配，仍按首个峰值的时刻开窗。",
  beat:"选取 220 秒后开始的完整心拍，以拍中时刻开窗。取拍内容积幅差和脉压近似。",
  net:"选取完整心拍，使用主动脉瓣净输运和压力时间平均。这会同时改变 SV 与 MAP 定义。"
};
function renderWave(){
  const i=setting(),m=method(),k=Number(get("window").value)-1;
  const ref=D.reference?D.reference[i]:null;
  const center=235+30*k;
  const title=m==="net"?["心率 HR","主动脉时间均压","主动脉瓣净输运"]:labels;
  text("windowLabel",`第 ${k+1} / 16 窗`);
  text("currentTitle",`第 ${k+1} 窗 · ${center} s`);
  text("refName",ref?"附件模拟":"附件极值");
  get("refLine").className=ref?"dash":"dot";
  const bands=curveRows.map((row,j)=>({
    title:title[j],legend:j===2?"相对首值 · 标称时间 (s)":"相对首值",
    a:row.map(r=>[235+30*r.window,r.relative]),
    b:ref?ref[j].map((y,n)=>[235+30*n,y]):[[235+30*D.groups[i].index[j],D.groups[i].amplitude[j]]]
  }));
  draw("response",bands,220,700,[220,280,370,460,520,610,700],center,true);
  const compared=ref&&k<15;
  if(compared){
    let over=0;
    table("windowData",["相对值","复算","附件","差值"],curveRows.map((row,j)=>{
      const v=row[k].relative,d=v-ref[j][k];
      if(Math.abs(d)>D.limit)over++;
      return [D.names[j],fixed(v),fixed(ref[j][k]),[sign(d),Math.abs(d)>D.limit?"warn":"good"]];
    }));
    flag("windowStatus",over?over+" 项超限":"3 项符合",over>0);
  }else{
    table("windowData",["相对值","复算","标记时刻 s","样本"],curveRows.map((row,j)=>{
      const q=row[k];return [D.names[j],fixed(q.relative),fixed(q.time_s,2),q.n];
    }));
    flag("windowStatus",k===15?"无参照":"仅附件极值",false);
  }
  const s=curveRows[2][k],a=curveRows[1][k];
  text("sampleTime",`HR 和 SV 的平均标记时刻为 ${fixed(s.time_s,2)} s，共 ${s.n} 个点。MAP 为 ${fixed(a.time_s,2)} s，共 ${a.n} 个点。横轴采用标称秒数。`);
}
function loadWave(){
  const i=setting(),m=method();
  curveRows=D.names.map(key=>matching(D.windows,i,m).filter(r=>r.channel===key).sort((a,b)=>a.window-b.window));
  channelRows=D.names.map(key=>matching(D.stats,i,m).find(r=>r.channel===key));
  const all=D.stats.filter(x=>x.mode===m);
  pair("passes",[["当前组 · 通过窗数",sumOf(channelRows,"passed")+" / 45"],
                 ["该方法合计",sumOf(all,"passed")+" / "+all.length*15]]);
  const worst=channelRows.reduce((x,y)=>x.max_error>y.max_error?x:y);
  const fail=worst.max_error>D.limit;
  text("note",`${description[m]} 最大绝对差 ${fixed(worst.max_error,5)} 出现在 ${worst.channel} 第 ${worst.worst+1} 窗。限值为 0.01。`);
  get("note").className="callout"+(fail?" alert":"");
  table("scores",["极值","复算","表 5","差值"],channelRows.map((s,j)=>[
    s.channel,fixed(s.amplitude),fixed(D.printed[i][j]),[sign(s.table_error),s.engineering?"good":"warn"]
  ]));
  text("precision",`前 15 窗与附件按序比较。极值取全部 16 窗。当前组 ${sumOf(channelRows,"engineering")} / 3 项极值满足工程限，${sumOf(channelRows,"printed")} / 3 项在表格末位半单位以内。`);
  renderWave();
}

function renderBeat(){
  const k=Number(get("pulse").value)-1;
  const b=currentData[k],hr=60/b.period_s;
  selectedTime=b.t_s;
  const series=fn=>currentData.map(r=>[r.t_s,fn(r)]);
  draw("circulation",[
    {title:"每搏量 (mL)",legend:"左室幅差与净输运",a:series(span),b:series(r=>r.av_ml)},
    {title:"平均动脉压 (mmHg)",legend:"拍起点时间 (s)",a:series(estimate),b:series(r=>r.ao_mean)}
  ],0,700,[0,140,280,400,520,620,700],selectedTime,false);
  text("pulseLabel",`第 ${k+1} / ${currentData.length} 拍`);
  text("beatTitle",`拍起点 ${fixed(selectedTime,3)} s`);
  text("hr",`${fixed(hr,2)} 次/分`);
  pair("volumes",[["左室幅差 · mL",fixed(span(b),3)],["瓣口净输运 · mL",fixed(b.av_ml,3)]]);
  table("details",["本拍指标","数值"],[
    ["幅差 × 心率 (L/min)",fixed(span(b)*hr/1000,3)],
    ["净输运 × 心率 (L/min)",fixed(b.av_ml*hr/1000,3)],
    ["脉压近似 (mmHg)",fixed(estimate(b),3)],
    ["时间均压 (mmHg)",fixed(b.ao_mean,3)],
    ["全拍主动脉瓣反向量 (mL)",fixed(b.av_back_ml,3)],
    ["全拍二尖瓣反向量 (mL)",fixed(b.mv_back_ml,3)]
  ]);
  const diff=span(b)-b.av_ml,mitral=-b.mv_drain_ml,aorta=b.av_drain_ml-b.av_ml;
  const correction=b.wrap*(b.lv1_ml-b.lv0_ml);
  text("explain",`幅差减净输运为 ${fixed(diff,4)} mL。排空段二尖瓣净回流 ${sign(mitral)} mL，其余时段主动脉瓣净回流 ${sign(aorta)} mL。${b.wrap?"拍界修正 "+sign(correction)+" mL。":"本拍无需拍界修正。"}`);
  text("closure",`按导出精度回算，本拍差额残差 ${sci(Math.abs(diff-mitral-aorta-correction))} mL。全拍反向量还包含其他时段，不能直接相加代替上面的两项。`);
}
function chooseBeat(t,after=false){
  const a=currentData;
  let k=a.findIndex(b=>b.t_s>=t);
  if(k<0)k=a.length-1;
  if(!after && k>0 && Math.abs(a[k-1].t_s-t)<Math.abs(a[k].t_s-t))k--;
  get("pulse").max=a.length;
  get("pulse").value=k+1;
  renderBeat();
}
function loadBeat(){
  currentData=data[setting()];
  chooseBeat(selectedTime,selectedTime===220);
}
function verification(){
  const entries=Object.entries(variants).map(([key,name])=>{
    const group=D.stats.filter(s=>s.mode===key);
    return [name,sumOf(group,"passed")+" / "+group.length*15,
            sumOf(group,"engineering")+" / "+group.length,fixed(maxOf(group,"max_error"),5)];
  });
  table("matrix",["计算方式","窗均值","极值","最大窗差"],entries);
  const rates=[2000,4000,8000,16000];
  table("valves",["步长 ms","常规","换向细分"],rates.map(hz=>{
    const values=["source","crossings"].map(key=>{
      const group=D.short.filter(r=>r.mode===key&&r.hz===hz);
      const v=maxOf(group,"flow");
      return [fixed(v,5),v>.2?"warn":"good"];
    });
    return [String(1000/hz),...values];
  }));
  const errors=D.short.filter(r=>r.q_over);
  text("flowLimit",`限值 0.2 mL/s。${errors.map(r=>conditions[r.setting]+" "+r.q_time_s+" s").join(" 和 ")} 的主动脉瓣流量超限。启用换向细分后，两处均在限值以内。`);
  text("independent",`DOP853 与 Radau 的最大流量差为 ${fixed(maxOf(D.short.filter(r=>r.mode==="Radau"),"flow"),6)} mL/s。`);
  const main=D.long.filter(r=>r.mode==="source"&&r.hz===8000);
  text("stepCheck",`${D.trials.length} 组时程的总量最大漂移为 ${sci(maxOf(D.trials,"max_drift_ml"))} mL。同方程与相同参数下，相对每秒 8000 步基准，最大窗均值差 ${sci(maxOf(D.trials,"max_window"))}。`);
  text("longCheck",`附件公式每秒 8000 步与 700 秒独立压力积分相比，最大拍起点差 ${fixed(1e6*maxOf(main,"start_s"),2)} 微秒，最大窗均值差 ${sci(maxOf(main,"window"))}。`);
  const changes=D.long.filter(r=>r.clock_crossings);
  text("phaseCheck",`全部 ${D.long.length} 组比较中，有 ${changes.length} 组出现同一采样时刻对应不同拍号。按绝对时刻比较心率，最大差 ${fixed(maxOf(D.long,"hr"),6)} 次/分。只看同拍，最大差 ${sci(maxOf(D.long,"same_beat_hr"))} 次/分。`);
}
function objectives(){
  table("objective",["参数","优化 / 表值","表 5 回代","附件幅值项"],
    D.groups.map((group,i)=>[conditions[i],fixed(D.intervals[i].value,8),fixed(group.printed_loss,8),
        fixed(group.csv_magnitude_loss,8)]));
  const [a,b,c]=D.intervals;
  text("lossBounds",`固定目标，计入表格舍入后，基线的损失上界为 ${fixed(a.fixed[1],6)}。解 1 和解 2 的下界为 ${fixed(b.fixed[0],8)} 与 ${fixed(c.fixed[0],8)}。三组都无法仅凭这套读数还原所列损失。`);
  table("timing",["参数","附件中心","复算 HR","复算 SV"],D.groups.map((g,i)=>{
    const scores=matching(D.stats,i,"source");
    return [conditions[i],g.center_s[0],...["HR","SV"].map(j=>fixed(scores.find(r=>r.channel===j).time_s,2))];
  }));
  text("originCheck",`附件基线两个时间文件均为 325 秒，表 5 列出相对时间 180 秒。将 325 秒与 505 秒配对，基线损失约 ${fixed(D.groups[0].center_loss,6)}。按表格数字直接回代约 ${fixed(D.groups[0].printed_loss,6)}。`);
  text("roundCheck",`若允许目标与模拟表值同时在印刷末位内变动，两组优化值落入各自的可行区间。若采用附件给出的模拟幅值，仅允许目标舍入，两项下界仍为 ${fixed(b.csv_amplitude[0],8)} 和 ${fixed(c.csv_amplitude[0],8)}。不能由此判定原始优化的内部输入。`);
}
function openPane(which){
  pane=which;
  for(const node of document.querySelectorAll("nav button")){
    const match=node.dataset.page===which;
    node.setAttribute("aria-pressed",String(match));
    get(node.dataset.page).hidden=!match;
  }
  get("settings").hidden=!(which==="wave"||which==="beat");
  get("methodGroup").hidden=which!=="wave";
  setupMethods();
  if(which==="wave")loadWave();
  if(which==="beat")loadBeat();
  if(which==="plate")renderPlate();
  if(which==="pv")renderLoop();
}
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>openPane(b.dataset.page);
get("setting").onchange=()=>openPane(pane);
get("method").onchange=()=>openPane("wave");
get("window").oninput=renderWave;
get("pulse").oninput=renderBeat;
get("response").onclick=e=>{
  get("window").value=Math.round((clickTime(e,220,700)-235)/30)+1;renderWave();
};
get("circulation").onclick=e=>chooseBeat(clickTime(e,0,700));
get("worst").onclick=()=>{
  const w=channelRows.reduce((x,y)=>x.max_error>y.max_error?x:y);
  get("window").value=w.worst+1;renderWave();
};
get("jump").onclick=()=>{
  selectedTime=curveRows[2][Number(get("window").value)-1].time_s;
  openPane("beat");
};
for(const [name,t] of [["rest",220],["hold",500],["recover",620]])get(name).onclick=()=>chooseBeat(t,true);
get("waveCsv").onclick=()=>csv("windows-"+setting()+"-"+method(),curveRows.flat());
get("beatCsv").onclick=()=>csv("beats-"+setting(),currentData.map((row,k)=>({beat:k,...row})));
get("screenCsv").onclick=()=>csv("scores",D.stats);
const redraw=()=>{
  if(pane==="wave")renderWave();
  if(pane==="beat")renderBeat();
  if(pane==="plate")renderPlate();
  if(pane==="pv")renderLoop();
};
window.addEventListener("resize",redraw);
matchMedia("(prefers-color-scheme:dark)").addEventListener("change",redraw);
verification();objectives();openPane("wave");
