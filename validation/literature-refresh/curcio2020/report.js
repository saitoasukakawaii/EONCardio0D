"use strict";
const D = JSON.parse(document.getElementById("evidence").textContent);
const el = id => document.getElementById(id);
const channels = {pa:"平均动脉压",hr:"心率",co:"心输出量"};
const units = {pa:"mmHg",pv:"mmHg",hr:"次/分",co:"L/min"};
const settings = {nominal:"表 3 · 原参数",no_refill:"仅关闭回填",rounded:"表内舍入初值",log10:"式 51 · 常用对数"};
const grids = {100:"0.01 分钟",200:"0.005 分钟",400:"0.0025 分钟",controlled:"自动细分"};
const groups = {1:"第 1 组",2:"第 2 组",3:"第 3 组",4:"第 4 组"};
const parameters = {
 vv_min:"最小静脉无应力容积",vv_max:"最大静脉无应力容积",r_max:"最大外周阻力",
 pa_set:"压力设定值",hr_max:"心率上限",cv:"静脉顺应性",r_min:"最小外周阻力",
 va_zero:"动脉无应力容积",ca:"动脉顺应性",hr_min:"心率下限",cut:"反馈截止频率",
 sat:"压力饱和尺度",refill:"回填系数",work_max:"收缩功系数上限",work_min:"收缩功系数下限",rv:"瓣膜阻力"
};
const short = {vv_min:"VVunMin",vv_max:"VVunMax",r_max:"RTPRmax",hr_max:"HRmax",pa_set:"PAset",cv:"CV",
 r_min:"RTPRmin",va_zero:"VAun",ca:"CA",hr_min:"HRmin",cut:"νcut",sat:"Ssat",refill:"kVcap",
 work_max:"CPRSWmax",work_min:"CPRSWmin",rv:"Rvalve"};
const rules = {signed:"带符号平均 · 式 24",absolute:"逐组绝对值再平均",magnitude:"平均后取绝对值",sum:"逐组绝对值求和",ordered:"带符号平均 · 剔除反向个例"};
const types = {raw:"原横坐标",solid:"图中实线",edge:"近端归入起点",integer:"最近整分钟"};
const state = {tab:"curves",subject:"4",channel:"hr",mode:"nominal",minute:500,stepMode:"nominal",
 grid:"controlled",window:"start",metric:"pa",method:"raw",cost:"J",parameter:"vv_min",rule:"signed",sample:"raw"};
const fmt = (v,n=2) => v==null?"—":Number(v).toFixed(n);
const error = x => x===0?"0":Math.abs(x)<.001?x.toExponential(2):fmt(x,5);
const pct = r => fmt(100*r.hit/r.n,1)+"%";
const classFor = ok => ok?"good":"warn";
const sum = a => a.reduce((x,y)=>x+y,0);
const peak = values => values.reduce((i,x,j)=>Math.abs(x)>Math.abs(values[i])?j:i,0);
const key = (style,text) => `<span class="key"><i class="${style}"></i>${text}</span>`;
const table = (columns,rows) => `<table class="${columns.length>=5?"dense":""}"><thead><tr>${columns.map(t=>`<th>${t}</th>`).join("")}</tr></thead>
<tbody>${rows.map(r=>`<tr class="${r.selected?"selected":""}">${r.map((v,i)=>`<td data-name="${columns[i]}">${v}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
function mark(row,active) { row.selected=active; return row; }
function summary(...parts) {
 el("summary").innerHTML=parts.map(([k,v,n,css=""])=>`<section class="box"><small>${k}</small><b class="${css}">${v}</b><small>${n}</small></section>`).join("");
}
function controls(fields) {
 el("pickers").innerHTML=fields.map(([id,title,choices,wide])=>
  `<label class="${wide?"wide":""}">${title}<select id="${id}">`+
  Object.entries(choices).map(([k,v])=>`<option value="${k}" ${state[id]===k?"selected":""}>${v}</option>`).join("")+"</select></label>").join("")+
  '<button id="save">导出本页 CSV ↓</button>';
 for(const [id] of fields) el(id).onchange=e=>{state[id]=e.target.value; render(); el(id).focus({preventScroll:true});};
 el("save").onclick=()=>{
  const blob=new Blob([downloadRows.map(row=>row.map(v=>v??"").join(",")).join("\n")+"\n"],{type:"text/csv;charset=utf-8"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download=`curcio-${state.tab}-${file}.csv`; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
 };
}
let downloadRows=[],file="",redraw=()=>{};
function canvas(id,label,compact=false) {
 return `<div class="graph"><canvas class="${compact?"short":""}" id="${id}" role="img" aria-label="${label}"></canvas></div>`;
}
function draw(id,times,layers,opt={}) {
 const c=el(id), ctx=c.getContext("2d"), w=c.clientWidth,h=c.clientHeight,dpr=window.devicePixelRatio||1;
 c.width=Math.round(w*dpr); c.height=Math.round(h*dpr); ctx.scale(dpr,dpr);
 const style=getComputedStyle(document.documentElement),color=name=>style.getPropertyValue("--"+name).trim();
 const left=opt.left||48, right=w-17, top=13, bottom=h-32;
 const x0=times[0],x1=times.at(-1),all=layers.flatMap(a=>a.y).filter(Number.isFinite);
 if(opt.points) all.push(...opt.points.map(a=>a[1]));
 if(opt.range) all.push(...opt.range);
 const lo=Math.min(...all),hi=Math.max(...all),pad=(hi-lo||1)*.085;
 const ymin=lo-pad,ymax=hi+pad;
 const X=v=>left+(right-left)*(v-x0)/(x1-x0),Y=v=>top+(bottom-top)*(ymax-v)/(ymax-ymin);
 function line(x,y,u,v,name,width=1,dash=[]) {
  ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.strokeStyle=color(name);ctx.lineWidth=width;ctx.setLineDash(dash);ctx.stroke();
 }
 if(opt.shade) {
  const [a,b]=opt.shade;
  ctx.fillStyle=color("highlight");ctx.fillRect(X(a),top,X(b)-X(a),bottom-top);
 }
 if(opt.band) {
  ctx.fillStyle=color("green");ctx.fillRect(left,Y(opt.band[1]),right-left,Y(opt.band[0])-Y(opt.band[1]));
 }
 ctx.font="12px system-ui";ctx.textAlign="right";ctx.textBaseline="middle";ctx.fillStyle=color("muted");
 for(let n=0;n<=4;n++) {
  const v=lo+(hi-lo)*n/4;
  line(left,Y(v),right,Y(v),"grid");
  ctx.fillText(opt.format?opt.format(v):fmt(v,hi-lo>=10?0:2),left-7,Y(v));
 }
 line(left,bottom,right,bottom,"grid");
 ctx.textBaseline="top";const ticks=w<475?4:5;
 for(let n=0;n<=ticks;n++) {
  const t=opt.tick?Math.round(x0+(x1-x0)*n/ticks):x0+(x1-x0)*n/ticks;
  ctx.textAlign=n===0?"left":n===ticks?"right":"center";
  ctx.fillText(opt.tick?opt.tick(t):String(+fmt(t,2)),X(t),bottom+7);
 }
 for(const a of layers) {
  ctx.strokeStyle=color(a.color);ctx.lineWidth=a.width||2;ctx.setLineDash(a.dash||[]);ctx.beginPath();
  let live=false;
  a.y.forEach((v,i)=>{
   if(!Number.isFinite(v)) {live=false;return;}
   if(live)ctx.lineTo(X(times[i]),Y(v));else ctx.moveTo(X(times[i]),Y(v));
   live=true;
  });
  ctx.stroke();
 }
 ctx.setLineDash([]);
 if(opt.points) for(const [t,v,chosen] of opt.points) {
  ctx.fillStyle=color(chosen?"blue":"card");ctx.strokeStyle=color("blue");ctx.lineWidth=1.6;
  ctx.beginPath();ctx.arc(X(t),Y(v),chosen?4:3,0,Math.PI*2);ctx.fill();ctx.stroke();
 }
 if(opt.at!=null) {
  const x=X(times[opt.at]);
  line(x,top,x,bottom,"muted",1,[3,3]);
  for(const a of layers) {
   const v=a.y[opt.at];if(!Number.isFinite(v)||a.skip)continue;
   ctx.fillStyle=color(a.color);ctx.beginPath();ctx.arc(x,Y(v),3.2,0,Math.PI*2);ctx.fill();
  }
 }
 c.onpointerdown=opt.select?e=>{
  const x=e.clientX-c.getBoundingClientRect().left;
  opt.select(Math.max(0,Math.min(times.length-1,Math.round((x-left)/(right-left)*(times.length-1)))));
 }:null;
}
const subjectPicker=["subject","参数组",groups];
const channelPicker=["channel","观测量",channels];
function slider(last,position,caption) {
 return `<label><span class="between"><span>${caption}</span><b id="readAt"></b></span><input type="range" min="0" max="${last}" value="${position}" id="cursor"></label><div class="reading" id="reading" aria-live="polite"></div>`;
}

function showCurves(s,g,p) {
 controls([subjectPicker,channelPicker,["mode","模型条件",settings,true]]);
 const k=state.channel,m=state.mode,unit=units[k],style=m==="no_refill"?"dashed":"solid";
 const tol=D.tol[k], paths=D.paths[k].filter(r=>r.subject===s);
 const times=paths.map(r=>r.minute), ref=paths.map(r=>r[style]), model=g.curves[m][k];
 const diff=model.map((v,i)=>ref[i]==null?null:v-ref[i]);
 const readings=D.markers.filter(r=>r.subject===s&&r.channel===k).map(r=>[r.minute,r.observed]);
 const index=D.curves.filter(r=>r.mode===m), rows=index.filter(r=>r.channel===k&&r.subject===s);
 const all=rows.find(r=>r.phase==="all"), ok=index.filter(r=>r.phase==="all"&&r.consistent).length;
 const bound=D.bounds[s-1], upper=k==="hr"&&style==="solid", digits=k==="co"?3:2;
 summary(["同条件下符合图形标准",ok+" / 12","每通道至少 90% 的可比时刻在限内"],
  ["当前通道",pct(all),`${all.hit} / ${all.n} 个整分钟符合`,classFor(all.consistent)],
  ["最大绝对差",fmt(all.max_abs,digits)+" "+unit,`发生在第 ${all.peak_min} 分钟`]);
 el("primary").innerHTML=`<div class="between"><h2>${channels[k]} · ${unit}</h2><small>时间单位为分钟</small></div>
  <div class="legend">${key("","复算")+key(style==="solid"?"solid":"printed",style==="solid"?"原文实线":"原文虚线")+key("mark","观测圆心")+
   (upper?key("limit","心率上下界"):"")+key("bar","外流期间")}</div>
  ${canvas("trace","复算、论文模型曲线与观测")}
  <h3>复算减图上曲线 <small> · 绿色带为 ±${tol} ${unit}</small></h3>
  ${canvas("difference","同时间差值与误差限",true)}
  ${slider(500,state.minute,"点击曲线或移动滑块")}
  <div class="row"><button id="toPeak">定位最大差</button><button id="toStop">外流结束</button><button id="toEnd">末时刻</button></div>`;
 const phaseName={before:"外流前",during:"外流中",after:"外流后"};
 const explanation=m==="no_refill"?
  "虚线在原文中标为 Zenker。此处只把表内回填系数改为零，其它初值与参数保持一致。无法确认两者的所有初始化条件相同。":
  m==="rounded"?"使用表格内印出的初始状态和静脉压参考值。独立舍入后的动静脉初值之和可略偏离表内总量。":
  m==="log10"?"将式 51 的 log(10) 改读为 1，其余同主计算。主计算读为自然对数。":
  "压力、心率和心输出量分别使用 1 mmHg、1 次/分和 0.05 L/min 的读图限值。观测圆心独立计入拟合误差。";
 const extra=upper?`<div class="${bound.outside_pt?"tip":"note"}">${bound.outside_pt?
  `论文实线有 ${bound.outside_pt} 个整分钟在横纵各放宽 1 个 PDF 点后仍超出反馈边界。连同参数舍入一起放宽，仍有 ${bound.outside_pt_and_round} 个。`:
  "将读图范围向横纵各放宽 1 个 PDF 点后，实线与反馈范围相容。"} 500 分钟时上限为 ${fmt(bound.upper_500)} 次/分，图中为 ${fmt(bound.figure_500)} 次/分。</div>
  <small>由式 50–52 令反馈输入始终取 1 或 0，得心率上下界。时间常数为 ${fmt(1/(2*Math.PI*p.cut),2)} 分钟。</small>`:"";
 el("aside").innerHTML=`<h2>分段核对</h2>${table(["时段","限内 / 可比","均方根差","平均差"], rows.filter(r=>r.phase!=="all").map(r=>
  [phaseName[r.phase],r.hit+" / "+r.n,fmt(r.rmse,3),fmt(r.bias,3)]))}
  <div class="note">${explanation}</div>${extra}
  <h3>读图误差范围</h3>
  <p>横纵各放宽 1 个 PDF 点后，${all.certain} 个时刻在整个范围内均符合，${all.possible} 个时刻至少有部分范围符合。</p>
  <small>只检查图线覆盖的整分钟。遇到垂直线段造成的多值时刻则跳过，CSV 中保留空值。</small>
  <h3>第 ${s} 组的容量变化</h3>
  <p>外流区间为 ${p.start} 至 ${p.stop} 分钟，总量 ${fmt(p.loss*1000,0)} mL。全程有符号回填合计 ${fmt(D.states.find(r=>r.subject===s&&r.mode===m).refill_ml,3)} mL。</p>`;
 el("bottom").innerHTML=`<h2>四组对照 · ${settings[m]}</h2><small>点选比例可切换到对应通道。分母仅含可比整分钟。</small>
  ${table(["组别",...Object.values(channels)],Object.keys(groups).map(id=>[groups[id],...Object.keys(channels).map(c=>{
   const a=index.find(r=>r.channel===c&&r.subject===+id&&r.phase==="all");
   return `<button class="cell ${a.consistent?"":"miss"} ${+id===s&&c===k?"active":""}" data-group="${id}" data-key="${c}" aria-label="${groups[id]}${channels[c]} ${pct(a)}">${pct(a)}</button>`;
  })]))}`;
 document.querySelectorAll(".cell").forEach(b=>b.onclick=()=>{state.subject=b.dataset.group;state.channel=b.dataset.key;reveal();});
 function select(i){state.minute=i;el("cursor").value=i;redraw();}
 el("cursor").oninput=e=>select(+e.target.value);
 el("toPeak").onclick=()=>select(all.peak_min);el("toStop").onclick=()=>select(p.stop);el("toEnd").onclick=()=>select(500);
 redraw=()=>{
  const i=state.minute;
  const series=[{y:model,color:"accent",width:3.5},{y:ref,color:"ink",width:1.4,dash:style==="solid"?[]:[5,5]}];
  if(upper)for(const y of [g.lower,g.upper])series.push({y,color:"orange",width:1.4,dash:[3,4],skip:true});
  draw("trace",times,series,{shade:[p.start,p.stop],at:i,select,points:readings});
  draw("difference",times,[{y:diff,color:"accent"},{y:times.map(()=>0),color:"muted",width:1,skip:true}],{at:i,select,band:[-tol,tol],range:[-tol,tol]});
  el("readAt").textContent=i+" 分钟";
  el("reading").innerHTML=`复算 <b>${fmt(model[i],digits)}</b>　图上 ${fmt(ref[i],digits)}　差 ${fmt(diff[i],digits)} ${unit}${upper?"　上限 "+fmt(g.upper[i]):""}`;
 };
 file=`s${s}-${k}-${m}`;
 downloadRows=[["minute","model_"+k,style,"difference","paper_low","paper_high","tolerance",...(upper?["hr_lower","hr_upper"]:[])],
  ...paths.map((r,i)=>[i,model[i],ref[i],diff[i],r[style+"_low"],r[style+"_high"],tol,...(upper?[g.lower[i],g.upper[i]]:[])])];
}

function showStartup(s,g,p) {
 const options={start:"初始 30 秒",entry:"外流开始附近",exit:"外流结束附近"};
 const modes={nominal:"表 3 · 原参数",no_refill:"关闭回填",baseline:"无外流基线"};
 const metrics={...channels,pv:"中心静脉压"};
 controls([subjectPicker,["stepMode","工况",modes],["metric","误差通道",metrics],["grid","积分步长",grids],["window","时间窗",options]]);
 const m=state.stepMode,k=state.metric,n=state.grid,win=state.window,unit=units[k],tol=D.limits[k];
 const records=g.probes[m],ref=records.reference;
 const center={start:0,entry:p.start,exit:p.stop}[win];
 const idx=ref.minute.map((t,i)=>[t,i]).filter(([t])=>Math.abs(t-center)<=.5000001).map(v=>v[1]);
 const time=idx.map(i=>+fmt(60*(ref.minute[i]-center),2));
 const all=Object.keys(grids).map(id=>{
  const err=idx.map(i=>records[id][k][i]-ref[k][i]);
  return {id,err,peak:peak(err),bad:err.filter(x=>Math.abs(x)>tol).length};
 });
 const current=all.find(r=>r.id===n),coarse=all[0],stats=D.steps.find(r=>r.subject===s&&r.mode===m);
 const ratio=Math.abs(current.err[current.peak])/tol;
 const full=D.transients.filter(r=>r.subject===s&&r.mode===m&&r.part==="probes");
 summary(["窗内最大绝对差",error(Math.abs(current.err[current.peak])),unit+" · 容许差 "+tol,classFor(!current.bad)],
  ["窗内超限时刻",current.bad+" / "+idx.length,`峰值是允许差的 ${error(ratio)} 倍`,classFor(!current.bad)],
  ["自动细分 · 全程",stats.rejected+" 次","最大递归深度 "+stats.level+" 层"]);
 el("primary").innerHTML=`<h2>${metrics[k]}误差 · ${unit}</h2>
  <div class="legend">${key("",grids[n])+key("printed","原始步长 0.01 分钟")}</div>
  ${canvas("trace","当前及原始步长减独立积分的差值")}
  <small>时间以秒计，零点为第 ${center} 分钟。绿色为容许误差带。每隔 0.6 秒在共同时间点对照一次。</small>
  ${slider(time.length-1,current.peak,"相对时间")}
  <div class="row"><button id="toPeak">当前最大差</button><button id="toFirst">原步长最大差</button></div>
  <h3>同一时间窗的四种算法</h3>
  ${table(["步长","峰值","相对秒数","超限数"],all.map(a=>mark([`<button class="link" data-grid="${a.id}">${grids[a.id]}</button>`,
  error(Math.abs(a.err[a.peak])),fmt(time[a.peak],1),a.bad],a.id===n)))}`;
 el("aside").innerHTML=`<h2>数值误差的来源</h2><p>表中初值令血管流量平衡。初始收缩末和舒张末容积的变化率分别为 ${fmt(g.des,3)} 和 ${fmt(g.ded,3)} mL/min。</p>
 <div class="${s===4?"tip":"note"}">${s===4?"原步长在第 0.6、1.2、1.8 秒出现动脉压超限，第 1.8 秒还有心输出量超限。整分钟取样会漏掉这些差异。":"这组的原步长在新增时间点内满足四项限值。可切换到第 4 组查看起始误差。"}</div>
 <p>参考解直接使用压力、升和分钟，按每段流量分别运行 DOP853。复算使用容积、毫升和秒，步长在事件处对齐。</p>
 <p>自动细分比较一次整步和两次半步，接受两次半步的值。误差过大时，左右区间都重新计算。</p>
 <small>自动细分全程的累计收支误差峰值为 <span style="white-space:nowrap">${error(stats.max_error_ml)} mL</span>。局部比较无法保证全程误差。</small>`;
 el("bottom").innerHTML=`<h2>三个窗口合计 · 253 个时刻</h2><small>各列为绝对差峰值。压力单位为 mmHg，心率为次/分，心输出量为 L/min。</small>
 ${table(["步长","动脉压","静脉压","心率","心输出量"],full.map(r=>mark([grids[r.grid],...["pa","pv","hr","co"].map(c=>
   `<span class="${classFor(!r[c+"_out"])}">${error(r[c])}</span>`)],String(r.grid)===n)))}`;
 document.querySelectorAll("[data-grid]").forEach(b=>b.onclick=()=>{state.grid=b.dataset.grid;reveal();});
 const select=i=>{el("cursor").value=i;redraw();};
 el("cursor").oninput=()=>redraw();el("toPeak").onclick=()=>select(current.peak);el("toFirst").onclick=()=>select(coarse.peak);
 redraw=()=>{
  const j=+el("cursor").value,i=idx[j];
  draw("trace",time,[{y:current.err,color:"accent",width:3},{y:coarse.err,color:"ink",dash:[5,5],width:1.4}],
   {band:[-tol,tol],range:[-tol,tol],at:j,select,left:65,format:v=>v.toExponential(1)});
  el("readAt").textContent=fmt(time[j],1)+" 秒";
  el("reading").innerHTML=`复算 <b>${fmt(records[n][k][i],8)}</b>　参考 ${fmt(ref[k][i],8)}　差 ${error(current.err[j])} ${unit}`;
 };
 file=`s${s}-${m}-${win}-${k}`;
 downloadRows=[["minute","seconds_from_event","reference_"+k,...Object.keys(grids),"tolerance"],
  ...idx.map((i,j)=>[ref.minute[i],time[j],ref[k][i],...Object.keys(grids).map(id=>records[id][k][i]),tol])];
}

function showCosts(s,g,p) {
 controls([subjectPicker,channelPicker,["method","取点方式",types,true],["cost","汇总范围",{J:"包含基线",J_nobase:"去掉基线"}]]);
 const k=state.channel,method=state.method,j=state.cost;
 const rows=D.costs.filter(r=>r.subject===s&&r.cost===j);
 const main=rows.find(r=>r.method===method);
 const byObs=D.markers.filter(r=>r.subject===s&&r.channel===k).map(r=>{
  const a=g.markers.find(q=>q.channel===k&&q.index===r.index&&q.method===method);
  const used=!!a&&(j==="J"||!a.base);
  return {r,a,used};
 });
 const selected=byObs.filter(x=>x.used);
 const largest=selected.reduce((a,b)=>a.a.loss>b.a.loss?a:b);
 const total=main[k],count=selected.length;
 summary(["三通道总误差",fmt(main.value,5),"表 3 为 "+fmt(main.paper,4),classFor(main.printed)],
  ["进入汇总的圆心",main.n+" 个",channels[k]+"占 "+count+" 个"],
  ["当前通道贡献",fmt(100*total/main.value,1)+"%",fmt(total,5)+" / "+fmt(main.value,5)]);
 const times=byObs.map(v=>v.r.index);
 el("primary").innerHTML=`<h2>${channels[k]} · 每个观测点的误差贡献</h2>
 <small>横轴为图中圆心的先后编号，时间间隔并不相等。纵轴为相对残差平方，未计入本次汇总的点留空。</small>
 ${canvas("trace","各观测点的相对残差平方")}
 ${slider(byObs.length-1,largest.r.index-1,"光标位置")}
 <div class="row"><button id="toPeak">定位最大贡献</button><button id="toFirst">首个圆心</button></div>
 <h3>同一组数据的三通道分解</h3>
 ${table(["指标","计入点数","误差和","占比"],Object.keys(channels).map(c=>mark([channels[c],
  g.markers.filter(r=>r.channel===c&&r.method===method&&(j==="J"||!r.base)).length,
  fmt(main[c],5),fmt(100*main[c]/main.value,1)+"%"],c===k)))}`;
 el("aside").innerHTML=`<h2>式 23 的损失</h2><p>对每个圆心计算（复算值 ÷ 观测值 − 1）的平方，再按通道和组别求和。选择图中实线时，用矢量路径读数代替复算值。</p>
 <div class="note">第 ${s} 组的基线截止于 ${p.start} 分钟，分界上的观测点计入后续时段。每幅图的第一个圆心都略早于 0 分钟，原横坐标分析排除这些点。</div>
 <p>读图范围内的总误差可落在 ${fmt(main.low,4)} 至 ${fmt(main.high,4)} 之间。此范围按各点横纵各 1 个 PDF 点计算，保持分组和基线归属不变。</p>
 <div class="tip">${s===3?"第 3 组三个接近 25 分钟的圆心在取整后改变了基线归属。":s===4?"第 4 组心率有 37 个圆心，其余两个通道各 36 个。后段时刻相差约 10 分钟。":"各通道按自己的圆心时刻取值，不把相同编号强行对齐。"} 读图范围不代表统计置信区间。</div>
 <small>原始采样值和时间戳没有单独公布，不能据此分辨精确的取点约定。</small>`;
 el("bottom").innerHTML=`<h2>不同取点方式 · ${j==="J"?"包含基线":"去掉基线"}</h2>
 ${table(["取点","点数","重算","表 3","差值"],rows.map(a=>mark([`<button class="link" data-method="${a.method}">${types[a.method]}</button>`,a.n,fmt(a.value,4),fmt(a.paper,4),fmt(a.value-a.paper,4)],a.method===method)))}
 <small>原坐标与实线均排除覆盖范围外的时间。近端归入起点只调整图框左侧的首点，最近整分钟另对全部圆心取整。</small>`;
 document.querySelectorAll("[data-method]").forEach(b=>b.onclick=()=>{state.method=b.dataset.method;reveal();});
 const select=i=>{el("cursor").value=i;redraw();};
 el("cursor").oninput=()=>redraw();el("toPeak").onclick=()=>select(largest.r.index-1);el("toFirst").onclick=()=>select(0);
 redraw=()=>{
  const j=+el("cursor").value,{r,a,used}=byObs[j];
  draw("trace",times,[{y:byObs.map(v=>v.used?v.a.loss:null),color:"accent",width:1.5}],
   {points:selected.map(v=>[v.r.index,v.a.loss,v.r.index===j+1]),range:[0],at:j,select,
    tick:v=>String(Math.round(v)),format:v=>fmt(v,3)});
  el("readAt").textContent=`第 ${r.index} 个 · 图上 ${fmt(r.minute,3)} 分钟`;
  el("reading").innerHTML=`观测 ${fmt(r.observed,3)} ${units[k]}　${a?`比较值 ${fmt(a.value,4)}（${fmt(a.t,3)} 分钟）`:"超出覆盖范围"}　<b>${used?"贡献 "+fmt(a.loss,6):a?"基线已排除":"未计入"}</b>`;
 };
 file=`s${s}-${k}-${method}-${j}`;
 downloadRows=[["index","source_min","observed","used","sample_min","estimate","contribution","low","high"],
  ...byObs.map(({r,a,used})=>[r.index,r.minute,r.observed,+used,a?.t,a?.value,used?a.loss:null,used?a.low:null,used?a.high:null])];
}

function showSensitivity() {
 controls([["parameter","增加 10% 的参数",parameters,true],["rule","跨组汇总",rules,true],["sample","取点",{raw:types.raw,integer:types.integer}]]);
 const k=state.parameter,rule=state.rule,method=state.sample;
 const rows=D.sensitivity.filter(r=>r.method===method&&r.rule===rule);
 const row=rows.find(r=>r.parameter===k),ref=D.table4.find(r=>r.parameter===k);
 const detail=D.response.filter(r=>r.method===method&&r.parameter===k);
 const rankCorr=1-6*sum(rows.map(a=>(a.rank-a.paper_rank)**2))/(16*255);
 const signed=rule==="signed"||rule==="ordered";
 const max=Math.max(...rows.map(a=>Math.abs(a.total)),...D.table4.map(a=>a.total));
 summary(["复算总灵敏度",fmt(row.total,5),"表 4 为 "+fmt(ref.total,3)],
  ["复算 / 论文名次",row.rank+" / "+ref.rank,short[k]+" · "+row.n+" 组参与汇总"],
  ["16 项的秩相关",fmt(rankCorr,3),sum(rows.map(a=>a.printed))+" 项总值在印刷精度内"]);
 el("primary").innerHTML=`<h2>${parameters[k]} · ${short[k]}</h2>
  <small>各组均按表 3 的原值分别扰动一次，重新计算初始状态。下表保留各组的带符号差商。</small>
  ${table(["组别","原值","扰动后","动脉压","心率","心输出量"],detail.map(r=>{
   const a=D.params[r.subject-1][k];
   return mark([groups[r.subject]+(r.reversed_ends?"*":""),+a.toPrecision(6),+(a*1.1).toPrecision(6),
    ...Object.keys(channels).map(c=>`<span class="${r[c]<0?"warn":""}">${fmt(r[c],5)}</span>`)],r.reversed_ends);
  }))}
  <div class="${k==="vv_min"?"tip":"note"}">${k==="vv_min"?
    `* 第 2 组从 1.90 L 增到 2.09 L，超过上端值 2.00 L，反馈方向反转。当前汇总${rule==="ordered"?"剔除":"保留"}这一组。`:
    k==="hr_min"||k==="refill"?"参数初值为 0 时，增加 10% 仍为 0，对应差商也为 0。":"每次只改一个自由参数，模型的派生量随之变化。"}</div>
  <h3>分量与总值</h3>
  ${table(["指标","复算","表 4","差值"],[...Object.keys(channels),"total"].map(c=>
   [channels[c]||"总值",fmt(row[c],5),fmt(ref[c],3),fmt(row[c]-ref[c],5)]))}`;
 el("aside").innerHTML=`<h2>如何读这些数</h2>
 <p>每组、每通道先求相对残差平方的平均值。参数增大 10% 后的误差减去原误差，再除以 0.1。负值表示这一组的该项拟合误差下降。</p>
 <div class="note">${signed?"所选规则保留差商的正负号，按式 24 汇总。":"所选规则保留变化幅度。取绝对值和跨组平均的次序会影响结果。"} 跨组汇总后再将三个通道相加。</div>
 <p>论文没有完整说明跨组汇总方法。<a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC3886803/" target="_blank" rel="noopener">Beard 等的修订稿</a>取绝对值，Curcio 的式 24 保留正负号。</p>
 <small>复算排名按总值从大到小排列，秩相关采用 Spearman 系数。相关性高也可能伴随数值偏差。</small>`;
 el("bottom").innerHTML=`<h2>16 个自由参数 · ${rules[rule]}</h2><small>选择任一参数查看分量。条长表示总值的绝对值，橙色为负值。</small>
 ${table(["参数","复算名次","表 4 名次","复算总值","表 4 总值"],rows.map(a=>{
   const r=D.table4.find(b=>b.parameter===a.parameter);
   return mark([`<button class="link" data-field="${a.parameter}" title="${parameters[a.parameter]}">${short[a.parameter]}</button>`,
    a.rank,r.rank,`<div class="meter"><span class="${a.total<0?"negative":""}" style="width:${65*Math.abs(a.total)/max}%"></span>${fmt(a.total,5)}</div>`,
    fmt(r.total,3)],a.parameter===k);
 }))}`;
 document.querySelectorAll("[data-field]").forEach(b=>b.onclick=()=>{state.parameter=b.dataset.field;reveal();});
 file=`${method}-${rule}`;
 downloadRows=[["parameter","rank","paper_rank","groups","pa","hr","co","total","paper_total"],
   ...rows.map(a=>[a.parameter,a.rank,a.paper_rank,a.n,a.pa,a.hr,a.co,a.total,D.table4.find(b=>b.parameter===a.parameter).total])];
 redraw=()=>{};
}
function reveal() {
 render();
 document.querySelector("nav [aria-pressed=true]").focus({preventScroll:true});
 document.querySelector("nav").scrollIntoView({block:"start"});
}
function render() {
 for(const b of document.querySelectorAll("nav button")) b.setAttribute("aria-pressed",String(b.dataset.tab===state.tab));
 const s=+state.subject;
 ({curves:showCurves,startup:showStartup,cost:showCosts,sensitivity:showSensitivity})[state.tab](s,D.groups[s-1],D.params[s-1]);
 redraw();
}
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>{state.tab=b.dataset.tab;render();});
window.addEventListener("resize",()=>redraw());
matchMedia("(prefers-color-scheme:dark)").addEventListener("change",()=>redraw());
render();
