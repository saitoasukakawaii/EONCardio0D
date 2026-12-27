"use strict";
const $ = id => document.getElementById(id);
const D = JSON.parse($("data").textContent);
const tabs = ["正文与补图", "压容路径功", "压力与采样", "流量波形"];
const cohort = ["HFpEF", "A", "B", "D", "H"];
const options = ["co", "counter", "LV"];
const names = {HFpEF:"HFpEF", co:"同相", counter:"反相", LV:"左室引流"};
const label = name => names[name] || name+" 组";
const num = (v,n=3) => v.toFixed(n).replace(/^-0(\.0+)?$/, s=>s.slice(1)).replace(/^-/, "−");
const signed = (v,n=3) => (v>0 ? "+" : "")+num(v,n);
const pct = v => num(100*v,2)+"%";
const color = k => getComputedStyle(document.documentElement).getPropertyValue("--"+k).trim();
const find = (table, field, value) => D[table].find(row=>row[field]===value);
const get = (panel, name) => D.curves[panel+"_"+name];
const maxabs = v => Math.max(...v.map(Math.abs));
const theme = matchMedia("(prefers-color-scheme:dark)");
const state = {tab:0};
let plot, dump, geometry;
function text(id, value) { $(id).textContent=value; }
function cell(tag, contents) {
  const el=document.createElement(tag);
  el.textContent=contents;
  return el;
}
function detail(status, caution, title, rows, note) {
  $("status").classList.toggle("caution",caution);
  text("status",status);
  text("finding",title);
  text("note",note);
  const body=document.createElement("tbody");
  for (const [field,value] of rows) {
    const tr=document.createElement("tr");
    tr.append(cell("th",field),cell("td",value));
    body.append(tr);
  }
  $("stats").replaceChildren(body);
}
function summary(title,columns,rows,explain) {
  text("subtitle",title);
  text("explain",explain);
  const header=document.createElement("thead"), head=document.createElement("tr");
  columns.forEach(c=>head.append(cell("th",c)));
  header.append(head);
  const body=document.createElement("tbody");
  for (const [active,...values] of rows) {
    const tr=document.createElement("tr");
    tr.classList.toggle("active", active);
    values.forEach((v,i)=>{
      const td=cell("td",v);
      td.dataset.label=columns[i];
      td.classList.toggle("warn", /超限|未通过|仅开放|未达标/.test(v));
      tr.append(td);
    });
    body.append(tr);
  }
  $("summary").replaceChildren(header,body);
}
function groups(what, pairs, other, choices) {
  const fill = (name,items)=>$(name).replaceChildren(...items.map(([key,title])=>new Option(title,key)));
  text("label",what);
  fill("group",pairs);
  text("altLabel",other || "");
  $("choice").disabled=false;
  fill("choice",choices || []);
  $("alternative").hidden=!choices;
}
function tab(i) {
  state.tab=i;
  document.querySelectorAll("nav button").forEach((b,j)=>b.setAttribute("aria-pressed",j===i));
  $("filter").hidden=i!==2;
  if (i===0) groups("描迹",[["S2E","HFpEF · 左室"],["S2D","HFpEF · 左房"],
                           ["S3A","同相组 · 左室"],["S3B","同相组 · 左房"]],
                      "容积参考",[["test","试验平移"],["zero","原坐标"]]);
  if (i===1) groups("补图与分组",[...cohort.map(k=>["S2_"+k,"S2 · "+label(k)]),
                                    ...options.map(k=>["S3_"+k,"S3 · "+label(k)])],
                      "心腔",[["v","左室"],["a","左房"]]);
  if (i===2) groups("图 S2",cohort.map(k=>[k,label(k)]),"查看",
                      [["pressure","左室压力"],["difference","平滑后残差"],["mean","左房压力均值"]]);
  if (i===3) groups("图 S2A",D.waves.map(row=>[row.case,label(row.case)]),"检验",
                      [["model","连续半正弦"],["fit","离散移位"],["seam","首尾接合"]]);
  render(true);
}
function series(name,x,y,tone="teal",style="line") {return {name,x,y,tone,style};}
function scene({title,source,units,range,layers,cols,filename,at=0}, restart) {
  plot={range,layers,units};
  dump={cols,filename};
  text("heading",title);
  text("source",source);
  const count=layers[0].x.length;
  text("count",count.toLocaleString("zh-CN")+" 个原始点");
  text("axis","横轴 "+units[0]+"　纵轴 "+units[1]);
  $("legend").replaceChildren(...layers.map(({name,tone,style})=>{
    const el=document.createElement("span"), sample=document.createElement("i");
    sample.className="swatch "+style;
    sample.style.borderColor=color(tone);
    el.append(sample,name);
    return el;
  }));
  $("cursor").max=count;
  if(restart) $("cursor").value=at+1;
  draw();
}
function overlay(restart) {
  const key=$("group").value, rows=D.registration.filter(r=>r.source===key);
  const test=rows.length===2;
  $("choice").disabled=!test;
  $("alternative").hidden=!test;
  const row=rows[test && $("choice").value==="test" ? 1 : 0];
  const axes=find("frames","panel",row.panel);
  const [v,p]=get(key,row.case), shift=row.shift_ml;
  const X=v.map(x=>x+shift), px=D.ink[key];
  const vx=px.map(q=>(q[0]-axes.left)/axes.px_ml);
  const py=px.map(q=>(axes.bottom-q[1])/axes.px_mmhg);
  const vent=row.panel==="5A";
  const layers=[series(shift?"平移后":"补图路径",X,p,"teal"),
                series("正文色点",vx,py,"blue","dot")];
  if(shift) layers.push(series("原坐标",v,p,"muted","dash"));
  const word=vent ? "左室" : "左房";
  const heading=test ? "HFpEF "+word+"容积对齐" : "同相组"+word+"对照";
  const detailText=test ?
    "两条曲线沿容积轴平移后，压力和容积差保持不变。图形证据无法确定差异的来源。" :
    "正文用同色实线和虚线表示不同工况。完整保留两条线的色点后，反向覆盖不足，不能把所有色点都归到同相组。";
  detail(row.within?"双向均达到 95%":"双向覆盖未通过",!row.within,
        shift?word+"容积试移 "+signed(shift,0)+" mL":"保留补图原坐标",
        [["曲线 → 色点",pct(row.curve_to_ink)],["色点 → 曲线",pct(row.ink_to_curve)],
         ["曲线距离第 95 百分位",num(row.p95_to_ink,2)+" px"],
         ["色点距离第 95 百分位",num(row.p95_to_curve,2)+" px"],
         ["容积跨度变化",num(row.dv_span_ml,2)+" mL"]],detailText);
  scene({title:heading,source:"图 "+row.panel+" 与 "+key,units:["容积 (mL)","压力 (mmHg)"],
         range:vent?[50,160,0,160]:[0,110,0,30],layers,
         cols:{volume_ml:v,pressure_mmhg:p,display_volume_ml:X},
         filename:"overlay_"+key+"_"+shift},restart);
  summary("图 5 与补充图的双向覆盖",
    ["补图","分组","平移 (mL)","曲线 → 色点","色点 → 曲线","判定"],
    D.registration.map(r=>[r===row,r.source,label(r.case),signed(r.shift_ml,0),
                            pct(r.curve_to_ink),pct(r.ink_to_curve),r.within?"达到":"未通过"]),
    "按正文 JPEG 原分辨率测量 4 像素内的覆盖率。调整组在 3、4、5 像素和三档颜色阈值的九种组合下均达到双向 95%。此试验只沿横轴平移，不更改存档坐标。");
}

function work(restart) {
  const [group,key]=$("group").value.split("_");
  const vent=$("choice").value==="v";
  const panel=group==="S2"?(vent?"S2E":"S2D"):(vent?"S3A":"S3B");
  const r=D.paths.find(p=>p.case===key && p.panel===panel);
  const [v,p]=get(panel,key);
  const cumulative=[0];
  for(let j=1;j<v.length;j++) cumulative.push(cumulative[j-1]-
       .5*(p[j-1]+p[j])*(v[j]-v[j-1])*133.322e-6);
  const good=r.loop_j!==null;
  const note=r.status==="last_segment" ?
    "同一条线被绘制了四次，仅计一次。末段跨过 23.353 mmHg，移除末段后的开放路径功为 "+num(r.path_without_last_j,6)+" J。" :
    good?"保留图元顺序，直线连接终点和起点。方向翻转时功的符号随之翻转，图中方向不一定等于原始时间方向。" :
    "端点的容积缺口超过 1 mL。保持开放，只列出假设闭合时的线段贡献。图框内保留了这条曲线的全部纵坐标。";
  detail(good?"端点检查通过":"仅开放路径",!good,
        good?"有向闭合面积 "+num(r.loop_j,6)+" J":"路径功 "+num(r.path_j,6)+" J",
        [["末点减起点 ΔV",signed(r.dv_ml,4)+" mL"],["末点减起点 ΔP",signed(r.dp_mmhg,4)+" mmHg"],
         ["容积跨度",num(r.span_ml)+" mL"],["原路径功",num(r.path_j,6)+" J"],
         ["闭合线段贡献",signed(r.chord_j,7)+" J"]],note);
  const layers=[series("描迹",v,p)];
  if(good) layers.push(series("闭合线段",[v.at(-1),v[0]],[p.at(-1),p[0]],"red","dash"));
  if(r.status==="last_segment") layers.push(series("存疑末段",v.slice(-2),p.slice(-2),"red","dash"));
  const x0=Math.max(0,Math.floor((Math.min(...v)-6)/10)*10);
  const x1=Math.ceil((Math.max(...v)+6)/10)*10;
  const y1=Math.ceil((Math.max(...p)+(vent?10:2))/(vent?20:5))*(vent?20:5);
  scene({title:label(key)+(vent?"左室":"左房")+"压容路径",source:"图 "+panel,
    units:["容积 (mL)","压力 (mmHg)"],range:[x0,x1,Math.min(0,Math.floor(Math.min(...p))),y1],
    layers,cols:{pressure_mmhg:p,volume_ml:v,cumulative_path_j:cumulative},filename:"pv_"+panel+"_"+key,
    at:v.length-1},restart);
  summary("同一面板中的压容路径",
    ["组别","跨度 (mL)","缺口 (mL)","路径功 (J)","闭合面积 (J)"],
    D.paths.filter(q=>q.panel===panel).map(q=>[q===r,label(q.case),num(q.span_ml),signed(q.dv_ml,4),
      num(q.path_j,6),q.loop_j===null?"仅开放":num(q.loop_j,6)]),
    "按图元方向计算 −∫P dV，以 133.322×10⁻⁶ J 换算 1 mmHg·mL。16 条路径中有 14 条报告闭合面积。原始点序号从 1 开始，保留重合点。");
}
function average(data,w) {
  const sums=[0];
  for(const v of data) sums.push(sums.at(-1)+v);
  return data.map((x,i)=>{
    const r=Math.min((w-1)/2,i,data.length-1-i);
    return (sums[i+r+1]-sums[i-r])/(2*r+1);
  });
}
function pressure(restart) {
  const name=$("group").value, mode=$("choice").value;
  const [t,y]=get("S2B",name);
  const rows=D.averages, a=find("averages","case",name);
  $("filter").hidden=mode==="mean";
  if(mode==="mean") {
    const [,p]=get("S2D",name);
    const levels=[a.vertex_mmhg,a.estimated_time_mmhg,a.printed_lap_mmhg];
    const layers=[series("借用 S2B 时标",t,p),
      ...levels.map((v,i)=>series(["顶点均值","时间均值","表 S2"][i],[0,1],[v,v],
        ["blue","red","ink"][i],["dash","dash","dotline"][i]))];
    detail("探索性时标配对",true,"两种均值相差 "+num(Math.abs(levels[0]-levels[1]))+" mmHg",
      [["顶点均值",num(levels[0],4)+" mmHg"],["时间均值",num(levels[1],4)+" mmHg"],
       ["表 S2",num(levels[2],2)+" mmHg"],["顶点总数",a.points],["零时长段",a.equal_intervals]],
      "S2D 只有压容路径。这里假设各点与 S2B 一一对应。时间均值按区间长度计算，时间相同的相邻点不累积面积。");
    scene({title:"左房压力与采样密度",source:"图 S2D · "+label(name),units:["假设时间 (s)","压力 (mmHg)"],
      range:[0,1,Math.min(0,Math.floor(Math.min(...p))),Math.ceil(Math.max(...p)/5)*5],layers,
      cols:{assumed_time_s:t,atrial_mmhg:p},filename:"conditional_"+name},restart);
    summary("按不同方式平均左房压力",
      ["组别","表 S2","顶点均值","估计时间均值","时间均值减原表"],
      rows.map(v=>[a===v,label(v.case),num(v.printed_lap_mmhg,2),num(v.vertex_mmhg),
                    num(v.estimated_time_mmhg),signed(v.estimated_delta_mmhg)]),
      "单位均为 mmHg。顶点平均接近印刷值只提示一种可能的处理方式，原始时序和统计定义无法从图中确认。");
    return;
  }
  const [,plotted]=get("S2E",name);
  const w=Number($("width").value);
  text("widthOut",w+" 点");
  const approx=average(y,w), difference=plotted.map((b,i)=>approx[i]-b);
  const peak=maxabs(difference);
  const rms=Math.sqrt(difference.reduce((s,x)=>s+x*x,0)/y.length);
  const q=find("filters","case",name);
  detail(w===29?"图形拟合最优窗口":"自选对称窗口",w!==29,
    "最大差 "+num(peak,peak<.001?7:4)+" mmHg",
    [["直接逐点最大差",num(q.raw_max_mmhg)+" mmHg"],["平滑窗口",w+" 点"],
     ["当前均方根差",num(rms,7)+" mmHg"],["最优窗口均方根差",num(q.rms_mmhg,7)+" mmHg"],
     ["首尾处理","对称缩短"]],
    "按序对齐 S2B 和 S2E 的纵坐标。29 点是 179 个候选中五组共同的最优解。公开图形无法证实原作者使用了这个算法。");
  const residual=mode==="difference";
  const bound=peak*1.1;
  const layers=residual?[series("平滑结果减 S2E",t,difference,"red")]:
    [series("S2B 原线",t,y,"teal"),series("S2E 纵坐标",t,plotted,"blue"),
      series("平滑试算",t,approx,"red","dash")];
  scene({title:residual?"按顶点配对的压力差":"左室压力与平滑试算",source:"图 S2B、E · "+label(name),
    units:["S2B 时间 (s)",residual?"差值 (mmHg)":"压力 (mmHg)"],
    range:residual?[0,1,-bound,bound]:[0,1,0,180],layers,
    cols:{time_s:t,pressure_B_mmhg:y,paired_E_mmhg:plotted,filtered_mmhg:approx,residual_mmhg:difference},
    filename:"pressure_"+name+"_"+w,at:difference.findIndex(d=>Math.abs(d)===peak)},restart);
  summary("预先保存的逐点比较",["分组","原始最大差","最优宽度","最优最大差","次优均方根差"],
    D.filters.map(f=>[f===q,label(f.case),num(f.raw_max_mmhg),f.width+" 点",num(f.max_mmhg,7),num(f.next_rms_mmhg,5)]),
    "差值单位为 mmHg。表格显示完整搜索结果，滑动窗口只改变上图。顶点的时间间隔不均匀，相同点数并不代表相同时间长度。");
}

function flow(restart) {
  const key=$("group").value, mode=$("choice").value;
  const r=find("waves","case",key);
  const [t,q]=get("S2A",key);
  const ideal=t.map(u=>{
    const d=(u+.3)%1-.5;
    return Math.abs(d)<r.duration_s/2 ? r.peak_l_min*Math.cos(Math.PI*d/r.duration_s) : 0;
  });
  const length=Math.round(100*r.duration_s);
  const matched=t.map((u,i)=>{
    const j=(i-r.shift+100)%100;
    return j<length-1 ? r.peak_l_min*Math.sin(Math.PI*j/(length-1)) : 0;
  });
  const seam=q.map((v,i)=>i===0 || i===99 ? r.join_l_min : v);
  let trial=ideal, name="连续半正弦";
  if(mode==="model") {
    const ok=r.shape_within && r.integral_within;
    detail(ok?"两项均达到":"候选公式超限",!ok,"周期积分差 "+signed(r.delta_ml)+" mL",
      [["标称峰值",r.peak_l_min+" L/min"],["图上峰值",num(r.observed_peak)+" L/min"],
       ["均方根差",num(r.rms_l_min,4)+" L/min"],["图形积分",num(r.observed_ml)+" mL"],
       ["解析积分",num(r.nominal_ml)+" mL"]],
      "先验候选取周期 1 s，峰时 0.2 s。均方根差限为 0.15 L/min，积分差限为 1 mL。原文仅说明波形近似正弦。");
  } else if(mode==="fit") {
    trial=matched; name="离散移位拟合";
    detail("事后图形拟合",true,length+" 个半正弦样本，左移 "+Math.abs(r.shift)+" 点",
      [["逐点最大差",num(r.shifted_max_l_min,8)+" L/min"],
       ["均方根差",num(r.shifted_rms_l_min,8)+" L/min"],
       ["次优均方根差",num(r.second_rms_l_min,4)+" L/min"]],
      "半正弦样本包含两个端点，补零至 100 点后搜索 100 个整数循环移位。拟合与图形几乎重合，不能反推原始驱动设置。");
  } else {
    trial=seam; name="保积分接合";
    detail("接合方式敏感性",true,"首尾差 "+signed(r.seam_l_min,4)+" L/min",
      [["接合流量",num(r.join_l_min,4)+" L/min"],["图形积分",num(r.observed_ml,4)+" mL"],
       ["替换端点后",num(r.joined_ml,4)+" mL"],["改为 100 等间隔",num(r.retimed_ml,4)+" mL"]],
      "按首末区间长度加权，替换两个端点可保持积分。把同一组点改为 100 个等间隔、补回起点则会改变周期积分。");
  }
  const err=trial.map((value,i)=>Math.abs(value-q[i]));
  scene({title:label(key)+"流量波形",source:"图 S2A · "+(r.duration_s*100)+"% 周期",
    units:["时间 (s)","流量 (L/min)"],range:[0,1,0,r.peak_l_min*1.1],
    layers:[series("原图",t,q),series(name,t,trial,"red","dash")],
    cols:{time_s:t,figure_l_min:q,theory_l_min:ideal,fitted_l_min:matched,joined_l_min:seam},
    filename:"wave_"+key,at:err.indexOf(Math.max(...err))},restart);
  summary("连续半正弦候选的原始检验",["分组","图形积分 (mL)","差值 (mL)","均方根差 (L/min)","两项判定"],
    D.waves.map(w=>[r===w,label(w.case),num(w.observed_ml),signed(w.delta_ml),num(w.rms_l_min),
                    w.shape_within && w.integral_within?"达到":"超限"]),
    "原图在 1 秒内画出 100 个点，以 99 段梯形积分。H 组图例覆盖了 13 个点，使用嵌入矢量记录恢复。A、B、D、H 是初筛组，不能直接作为正文最终组。");
}
function render(restart=false) {
  [overlay,work,pressure,flow][state.tab](restart);
}
function ticks(lo,hi,n) {
  const target=(hi-lo)/n;
  const scale=10**Math.floor(Math.log10(target));
  const step=[1,2,2.5,5,10].find(v=>v>=target/scale)*scale;
  const arr=[];
  for(let i=Math.ceil(lo/step-1e-9);i<=Math.floor(hi/step+1e-9);i++) arr.push(i*step);
  return arr;
}
function draw() {
  if(!plot) return;
  const c=$("chart"), ctx=c.getContext("2d");
  const ratio=Math.min(3,window.devicePixelRatio||1);
  const W=c.clientWidth,H=c.clientHeight, narrow=W<400;
  c.width=Math.round(W*ratio); c.height=Math.round(H*ratio);
  ctx.scale(ratio,ratio);
  const [left,right,bottom,top]=plot.range;
  const margin=top<.001 ? 67 : 43;
  const x=v=>margin+(W-margin-14)*(v-left)/(right-left);
  const y=v=>H-30-(H-44)*(v-bottom)/(top-bottom);
  geometry={x,y};
  ctx.font="12px system-ui";
  ctx.textBaseline="middle";
  ctx.strokeStyle=color("axis"); ctx.lineWidth=.8; ctx.fillStyle=color("muted");
  ctx.beginPath();
  ctx.textAlign="center";
  for(const v of ticks(left,right,narrow?4:7)) {
    ctx.moveTo(x(v),14);ctx.lineTo(x(v),H-30);
    ctx.fillText(Number(v.toPrecision(6)).toString(),x(v),H-12);
  }
  ctx.textAlign="right";
  for(const v of ticks(bottom,top,6)) {
    ctx.moveTo(margin,y(v));ctx.lineTo(W-14,y(v));
    ctx.fillText(v!==0 && Math.abs(v)<.001?v.toExponential(1):Number(v.toPrecision(6)).toString(),margin-7,y(v));
  }
  ctx.stroke();
  ctx.save();
  ctx.beginPath();ctx.rect(margin-2,12,W-margin-10,H-39);ctx.clip();
  const pixels=plot.layers.filter(l=>l.style==="dot");
  for(const l of pixels) {
    ctx.fillStyle=color(l.tone);ctx.globalAlpha=.42;
    for(let i=0;i<l.x.length;i++) ctx.fillRect(x(l.x[i])-1.35,y(l.y[i])-1.35,2.7,2.7);
    ctx.globalAlpha=1;
  }
  for(const l of plot.layers.filter(l=>l.style!=="dot")) {
    ctx.strokeStyle=color(l.tone);ctx.lineWidth=l.style==="line"?2.3:1.9;
    ctx.setLineDash(l.style==="dash"?[7,4]:l.style==="dotline"?[2,4]:[]);
    ctx.lineJoin="round";ctx.beginPath();
    for(let i=0;i<l.x.length;i++) ctx.lineTo(x(l.x[i]),y(l.y[i]));
    ctx.stroke();
  }
  ctx.restore();
  const series=plot.layers[0], i=Number($("cursor").value)-1;
  ctx.setLineDash([]);ctx.beginPath();
  ctx.arc(x(series.x[i]),y(series.y[i]),4.5,0,2*Math.PI);
  ctx.lineWidth=2;ctx.strokeStyle=color("ink");ctx.fillStyle=color("paper");
  ctx.fill();ctx.stroke();
  text("index",i+1);
  function format(v) {return Math.abs(v)>0 && Math.abs(v)<.0001?v.toExponential(4):num(v,5);}
  let items=[plot.units[0]+" "+format(series.x[i])];
  if(state.tab<2) items.push(plot.units[1]+" "+format(series.y[i]));
  else for(const l of plot.layers) if(l.x.length===series.x.length && l.style!=="dot")
    items.push(l.name+" "+format(l.y[i]));
  if(state.tab===0 && dump.cols.volume_ml[i]!==series.x[i])
    items.push("原容积 "+format(dump.cols.volume_ml[i])+" mL");
  if(state.tab===1) items.push("至此路径功 "+format(dump.cols.cumulative_path_j[i])+" J");
  text("readout",items.join("　"));
}

$("chart").addEventListener("pointermove",event=>{
  if(event.pointerType==="touch") return;
  locate(event);
});
$("chart").addEventListener("click",locate);
function locate(event) {
  const rect=$("chart").getBoundingClientRect();
  const px=event.clientX-rect.left, py=event.clientY-rect.top;
  const points=plot.layers[0];
  let best=Infinity, index=0;
  for(let i=0;i<points.x.length;i++) {
    const distance=(geometry.x(points.x[i])-px)**2+(geometry.y(points.y[i])-py)**2;
    if(distance<best) {best=distance;index=i;}
  }
  if(Number($("cursor").value)!==index+1) {
    $("cursor").value=index+1;
    draw();
  }
}
$("cursor").addEventListener("input",draw);
$("width").addEventListener("input",()=>render(false));
for(const id of ["group","choice"]) $(id).addEventListener("change",()=>render(true));
$("export").addEventListener("click",()=>{
  const cols=Object.values(dump.cols), rows=[Object.keys(dump.cols).join(",")];
  for(let i=0;i<cols[0].length;i++) rows.push(cols.map(v=>v[i]).join(","));
  const a=document.createElement("a");
  const url=URL.createObjectURL(new Blob([rows.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
  a.href=url; a.download="Ozturk2022_"+dump.filename+".csv"; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
});
tabs.forEach((title,i)=>{
  const button=cell("button",title);
  button.addEventListener("click",()=>tab(i));
  document.querySelector("nav").append(button);
});
theme.addEventListener("change",()=>render());
new ResizeObserver(draw).observe($("chart"));
tab(0);
