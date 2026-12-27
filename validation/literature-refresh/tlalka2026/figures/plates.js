// Offline plate comparisons. Never infer a hidden marker from adjacent points.
const plates=D.plates;
if(!plates.waves.archive)get("sequence").querySelector('[value="archive"]').remove();
function plateSelection(){
  const [figure,alt]=get("figure").value.split("-");
  const n=Number(figure),setting=n===3?0:alt?1:2;
  const mode=get("sequence").value;
  const score=plates.scores.comparison.find(r=>r.figure===n&&r.setting===setting&&r.mode===mode);
  return {n,setting,mode,score,first:n===7?1:0};
}
function plateSeries(){
  const {n,setting,mode}=plateSelection();
  const dots=plates.dots.filter(r=>r.figure===n);
  return D.names.map((key,j)=>{
    const levels=plates.waves[mode][setting][j];
    return dots.filter(r=>r.ink==="purple"&&r.channel===key).map(r=>{
      const k=r.window,value=n===7?levels[k]/levels[k-1]:levels[k];
      const exp=dots.find(z=>z.ink==="pink"&&z.channel===key&&z.window===k);
      return {figure:n,setting,mode,channel:key,window:k,time_s:r.time_s,
        value,plotted:r.reading,experimental:exp?.reading??null,
        delta:r.reading===null?null:value-r.reading,two_pixels:r.two_pixels};
    });
  });
}
function renderPlate(){
  const {n,mode,score,first}=plateSelection();
  const slider=get("plateIndex");
  slider.min=first;
  if(Number(slider.value)<first)slider.value=first;
  const k=Number(slider.value);
  const groups=plateSeries();
  const rows=groups.map(channel=>channel[k-first]);
  const start=groups[0][0].time_s,end=groups[0].at(-1).time_s;
  const title=get("sequence").selectedOptions[0].textContent.split(" · ")[0];
  text("compareLabel",title);
  get("pinkKey").hidden=n!==7;
  const bands=groups.map((group,j)=>{
    const visible=field=>group.filter(r=>r[field]!==null).map(r=>[r.time_s,r[field]]);
    return {title:labels[j],legend:n===7?"本窗 / 前窗":"相对首值",
      a:visible("value"),b:visible("plotted"),c:visible("experimental")};
  });
  const ticks=groups[0].filter((_,i)=>i%3===0).map(r=>r.time_s);
  if(end-ticks.at(-1)<60)ticks.pop();
  ticks.push(end);
  draw("plateChart",bands,start,end,ticks,rows[0].time_s,true,true);
  text("plateTime",`原图 ${rows[0].time_s} s`);
  text("readingTitle",n===7?`第 ${k+1} 窗 / 第 ${k} 窗`:`第 ${k+1} 窗`);
  const over=rows.filter(r=>r.delta!==null&&Math.abs(r.delta)>D.limit).length;
  const count=rows.filter(r=>r.delta!==null).length;
  flag("plateStatus",over?over+" 项超限":count?count+" 项符合":"无可见点",over>0);
  const number=v=>v===null?"—":fixed(v);
  table("readings",["指标",title,"图中模拟","差值",...(n===7?["图中实验"]:[])],rows.map(r=>[
    r.channel,fixed(r.value),number(r.plotted),r.delta===null?"—":
      [sign(r.delta),Math.abs(r.delta)>D.limit?"warn":"good"],
    ...(n===7?[number(r.experimental)]:[])
  ]));
  text("readingError","差值为比较序列减图中模拟。原图纵向 2 像素分别对应 "+
    rows.map(r=>r.channel+" "+fixed(r.two_pixels,5)).join("、")+"。");
  text("plateCaption",n===7?"横轴为当前窗的相对秒数。图中实验只显示可独立定位的 27 个点，未参与模拟点评分。":
    n===3?"图 3 采用标称中心秒数。曲线只读折线附近的可见线心。":"图 6 采用从 0 秒起每隔 30 秒的标称位置。图例挡住了 9 个模拟标记。");
  pair("plateTotals",[["绝对差 ≤ 0.01",score.passed+" / "+score.n],
    ["纵向偏差 ≤ 5 像素",score.pixels5+" / "+score.n]]);
  const worst=groups.flat().find(r=>r.channel===score.worst_channel&&r.window===score.worst_window);
  const remain=score.above_band;
  text("plateFinding",`最大偏差 ${fixed(score.maximum,5)}，在 ${worst.channel} 的 ${worst.time_s} s 处。允许纵向 ±2 像素后，仍有 ${remain} 个模拟点超出 0.01。`);
  get("plateFinding").className="callout"+(score.n>score.passed?" alert":"");
  text("plateMissing","横线表示图例遮挡或颜色重叠，缺失值不参与评分。"+
    (n===7?"图中 300 s 和 330 s 的两个 SV 比值共用一个窗，连乘会抵消该窗的影响。":""));
}
get("figure").onchange=renderPlate;
get("sequence").onchange=renderPlate;
get("plateIndex").oninput=renderPlate;
get("plateChart").onclick=e=>{
  const {n,first}=plateSelection(),origin=n===3?235:0;
  get("plateIndex").value=Math.round((clickTime(e,origin+30*first,origin+420)-origin)/30);
  renderPlate();
};
get("plateWorst").onclick=()=>{
  get("plateIndex").value=plateSelection().score.worst_window;
  renderPlate();
};
get("plateJump").onclick=()=>{
  const {setting,mode}=plateSelection();
  get("setting").value=setting;
  get("method").value=mode==="archive"?"source":mode;
  get("window").value=Number(get("plateIndex").value)+1;
  openPane("wave");
};
get("plateCsv").onclick=()=>{
  const rows=plateSeries().flat().map(row=>Object.fromEntries(
    Object.entries(row).map(([k,v])=>[k,v??""])));
  csv("figure-"+get("figure").value+"-"+get("sequence").value,rows);
};

// Original-color spans are inclusive runs of horizontal pixels. Convert
// their pixel edges through the same fixed axes used in the distance test.
let loopClickPoints=[];
function drawLoop(points,selected,ink,other,zoom){
  const el=get("pvChart"),scale=Math.min(3,window.devicePixelRatio||1);
  const w=el.clientWidth,h=el.clientHeight;
  if(w<1||h<1)return;
  el.width=Math.round(w*scale);el.height=Math.round(h*scale);
  const c=el.getContext("2d"),theme=getComputedStyle(document.documentElement);
  const color=k=>theme.getPropertyValue("--"+k).trim();
  c.scale(scale,scale);
  const left=34,top=21,right=w-15,bottom=h-37,pmax=zoom?18:110;
  const X=v=>left+(v-30)*(right-left)/110;
  const Y=p=>bottom-p/pmax*(bottom-top);
  c.font="12px -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif";
  c.lineWidth=1;
  c.strokeStyle=color("grid");
  c.fillStyle=color("muted");
  c.textAlign="left";c.fillText("压力 (mmHg)",left,12);
  c.textAlign="right";
  for(let p=0;p<=pmax;p+=zoom?3:20){
    const y=Y(p);
    c.fillText(p,left-7,y+4);
    c.beginPath();c.moveTo(left,y);c.lineTo(right,y);c.stroke();
  }
  c.textAlign="center";
  for(let v=40;v<=140;v+=20){
    const x=X(v);
    c.fillText(v,x,bottom+16);
    c.beginPath();c.moveTo(x,top);c.lineTo(x,bottom);c.stroke();
  }
  c.fillText("左室受压容积 (mL)",(left+right)/2,h-2);
  c.save();c.beginPath();c.rect(left,top,right-left,bottom-top);c.clip();
  const {p:[yp,cp],v:[xv,cv]}=plates.axes;
  for(const key of ["purple","green"]){
    const visible=key===ink||other;
    get(key+"Key").hidden=!visible;
    if(!visible)continue;
    c.fillStyle=key==="purple"?"#9656ca":"#419a47";
    c.globalAlpha=ink===key ? .85 : .55;
    c.beginPath();
    for(const [r,a,b] of plates.spans[key]){
      const x=X((a-.5-cv)/xv),y=Y((r-.5-cp)/yp);
      const dx=X((b+.5-cv)/xv)-x,dy=Y((r+.5-cp)/yp)-y;
      c.rect(x,y,Math.max(.8,dx),Math.max(.8,dy));
    }
    c.fill();
  }
  c.globalAlpha=1;
  loopClickPoints=[];
  c.beginPath();c.lineWidth=2;c.strokeStyle=color("guide");
  points.forEach(([, , ,v,p],j)=>{
    const x=X(v),y=Y(p);
    if(!j)c.moveTo(x,y);else c.lineTo(x,y);
    if(p<=pmax)loopClickPoints.push([x,y,j]);
  });
  const dashed=get("pvDash").checked;
  get("modelKey").style.borderTopStyle=dashed?"dashed":"solid";
  c.setLineDash(dashed?[8,6]:[]);
  c.stroke();
  c.setLineDash([]);
  const [, , ,v,p]=points[selected];
  if(p<=pmax){
    c.beginPath();c.arc(X(v),Y(p),5.2,0,Math.PI*2);
    c.fillStyle=color("surface");c.fill();c.lineWidth=2.8;c.stroke();
  }
  c.restore();
  if(p>pmax){
    c.fillStyle=color("contrast");
    c.fillText("当前点高于 18 mmHg",(left+right)/2,top+13);
  }
}
function loopTrace(){
  return plates.traces[get("pvAnchor").value];
}
function renderLoop(){
  const at=Number(get("pvAnchor").value),ink=get("pvInk").value;
  const points=loopTrace(),slider=get("pvIndex");
  slider.max=points.length-1;
  const j=Number(slider.value);
  const [beat,t,phase,v,p,av,mv]=points[j];
  const rows=plates.scores.loops.filter(r=>r.anchor===at);
  const base=rows.find(r=>r.hz===8000);
  const ref=plates.scores.pressure.find(r=>r.anchor===at);
  const score=plates.scores.contours.find(r=>r.anchor===at&&r.ink===ink);
  drawLoop(points,j,ink,get("otherInk").checked,get("pvZoom").checked);
  text("pvTime",`拍内 ${fixed(phase*100,1)}%`);
  text("pvBeat",`第 ${beat+1} 拍 · ${fixed(base.period,4)} s`);
  text("pvCursor",fixed(t,4)+" s");
  pair("pvReading",[["左室容积 · mL",fixed(v,2)],["左室压 · mmHg",fixed(p,2)],
    ["主动脉瓣 · mL/s",sign(av,2)],["二尖瓣 · mL/s",sign(mv,2)]]);
  flag("pvFlag",score.match?"达到 90%":"低于 90%",!score.match);
  const pct=r=>fixed(100*r.fraction,2)+"%";
  pair("pvCoverage",[["原图 → 轨迹",pct(score.ink_to_path)],["轨迹 → 原图",pct(score.path_to_ink)]]);
  let finding=`等弧长抽取 10,000 点，有 ${score.missing} 点未找到对应颜色。`;
  if(at===220&&ink==="purple")finding+="这些点都邻近绿色像素。两线可能重叠，缺口仍计入结果。";
  else if(at===500&&ink==="green")finding+="这一结果与平台后段假设相容，不能确定原图时刻。";
  else finding+="这里将心拍与另一时段候选曲线交叉核对。";
  text("pvFinding",finding);
  get("pvFinding").className="callout"+(score.match?"":" alert");
  table("pvWork",["步长 ms","路径功 J","与独立值之差 J"],[
    ...rows.map(r=>[fixed(1000/r.hz,4),fixed(r.work_j,7),sci(r.gauss_delta_j)]),
    ["DOP853",fixed(ref.work16_j,7),"—"]
  ]);
  text("pvComment",`完整拍以 −∫P dV 计算，端点容积差 ${sci(base.dv)} mL。独立值由压力积分与阀流量得到。`);
}
get("pvAnchor").onchange=()=>{
  get("pvInk").value=get("pvAnchor").value==="220"?"purple":"green";
  get("pvIndex").value=0;
  get("pvZoom").checked=false;renderLoop();
};
for(const id of ["pvInk","otherInk","pvZoom","pvDash"])get(id).onchange=renderLoop;
get("pvIndex").oninput=renderLoop;
get("pvChart").onclick=e=>{
  const rect=e.currentTarget.getBoundingClientRect();
  const x=e.clientX-rect.left,y=e.clientY-rect.top;
  let best=Infinity;
  for(const [u,v,k] of loopClickPoints){
    const d=(u-x)**2+(v-y)**2;
    if(d<best){best=d;get("pvIndex").value=k;}
  }
  renderLoop();
};
for(const [id,sign] of [["pvHigh",1],["pvLow",-1]])get(id).onclick=()=>{
  const points=loopTrace();
  get("pvIndex").value=points.reduce((i,r,k)=>sign*(r[3]-points[i][3])>0?k:i,0);
  get("pvZoom").checked=false;
  renderLoop();
};
get("pvJump").onclick=()=>{
  selectedTime=loopTrace()[0][1];
  get("setting").value=0;
  openPane("beat");
};
get("pvCsv").onclick=()=>{
  const fields=["beat","t_s","phase","lv_ml","lv_mmhg","av_ml_s","mv_ml_s","av_ml","mv_ml"];
  csv("loop-preview-"+get("pvAnchor").value,loopTrace().map(r=>Object.fromEntries(fields.map((k,i)=>[k,r[i]]))));
};
