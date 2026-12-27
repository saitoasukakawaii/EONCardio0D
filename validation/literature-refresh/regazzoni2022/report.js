"use strict";
(() => {
const $ = id => document.getElementById(id);
const {times:t,raw:d,rows:r,panels,frame,cases} = JSON.parse($("dataset").textContent);
const fields = Object.values(panels).flat();
const names={LA:"左房",LV:"左室",RA:"右房",RV:"右室",SA:"体动脉",SV:"体静脉",PA:"肺动脉",PV:"肺静脉",
    MV:"二尖瓣",AV:"主动脉瓣",TV:"三尖瓣",PValve:"肺动脉瓣",M:"总机械能",dM:"机械能变化率",
    active:"总主动功率",dissipated:"总耗散功率",atria:"双房",all:"总功",total:"总功",eq22:"平均压近似",approx:"峰谷压近似"};
const kinds={E:"弹性储能",K:"动能",loss:"耗散幅值",act:"主动功率"};
const modelNames={table_forward:"表 3 · 正向开阀",table_literal:"表 3 · 按印刷次序",window:"图示初态 · 0.833 s",inferred:"反推参数 · 周期稳定"};
const dailyOrder=["total","LV","RV","atria","eq22","approx"];
const sum = (...data) => t.map((_,i)=>data.reduce((a,b)=>a+b[i],0));
const delta = y => y.map(v=>v-y[0]);
const cumulative = y => {
    const values = [0];
    for(let i=1;i<t.length;i++) values.push(values[i-1]+.5*(t[i]-t[i-1])*(y[i]+y[i-1]));
    return values;
};
const net=sum(d.active,d.dissipated);
const direct={
    integral:["储能变化与净功积分","J","储能变化","净功积分",delta(d.M),cumulative(net)],
    rate:["总功率收支","W","机械能变化率","主动功率与耗散之和",d.dM,net],
    active:["主动功率分项","W","总主动功率","四腔之和",d.active,sum(...panels.active.map(k=>d[k]))],
    loss:["耗散功率分项","W","总耗散幅值","四瓣与四血管之和",d.dissipated.map(v=>-v),sum(...panels.loss.map(k=>d[k]))],
    energy:["储能分项","J","总机械能","十二个分项之和",d.M,sum(...panels.stored.slice(0,-1).map(k=>d[k]))],
    integralDM:["变化率积分","J","储能变化","变化率积分",delta(d.M),cumulative(d.dM)]
};
let tab="figure",series=null,rows=[],filename="";
const f=(x,n=3)=>Math.abs(x)<.5*10**(-n)&&x!==0?x.toExponential(2):x.toFixed(n);
const pct=x=>f(100*x,3)+"%";
function fieldName(key){
    if(names[key]) return names[key];
    const [type,id]=key.split("_");
    return names[id]+" · "+kinds[type];
}
function opts(id,items,selected){
    const el=$(id);
    el.replaceChildren(...Object.entries(items).map(([k,v])=>new Option(v,k)));
    el.value=selected;
}
function stats(heading,items,flag){
    $("subhead").textContent=heading;
    $("stats").innerHTML=items.map(([k,x,u])=>`<div><dt>${k}</dt><dd>${x} <small>${u??""}</small></dd></div>`).join("");
    $("flag").textContent=flag;
}
function table(id,heading,head,body){
    $(id).innerHTML=`<h3>${heading}</h3><div class="scroll"><table><thead><tr>${head.map(v=>`<th scope="col">${v}</th>`).join("")}</tr></thead>
    <tbody>${body.map(row=>`<tr>${row.map(v=>`<td class="${v==="超限"?"out":v==="达标"?"ok":""}">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function note(id,text){$(id).textContent=text;}
function dataSeries(title,unit,left,right,a,b,normalized=false){
    const diff=b.map((y,i)=>y-a[i]);
    const phase=tab==="model"&&$("source").value!=="window";
    const x=t.map((s,i)=>phase?s/frame*100:i);
    const xUnit=phase?"%":"ms";
    const rms=Math.sqrt(diff.reduce((z,v)=>z+v*v,0)/diff.length);
    const max=Math.max(...diff.map(Math.abs));
    const range=Math.max(...a)-Math.min(...a);
    series={title,unit,left,right,a,b,diff,x,xUnit,rms,max,range,phase,normalized};
    note("title",title);
    note("refLabel",left);
    note("testLabel",right);
    draw();
    rows=[["time_fig_s","phase_fig","model_time_s","reference","comparison","comparison_minus_reference","unit"]];
    for(let i=0;i<t.length;i++){
        const mt=tab==="figure"?"":phase?t[i]/frame*cases[$("source").value].details.duration:i/1000;
        rows.push([t[i],t[i]/frame,mt,a[i],b[i],diff[i],unit]);
    }
}
function figure(){
    const key=$("field").value;
    dataSeries(...direct[key]);
    filename="figure-"+key;
    const {unit,rms,max}=series;
    const criterion=key==="energy"?"探索项":unit==="W"?"均方根 ≤ 0.05 W":"最大值 ≤ 0.02 J";
    stats("图内核对",[
        ["均方根差",f(rms,6),unit],["最大绝对差",f(max,6),unit],
        ["判据",criterion],["观测区间",f(t[833],5),"s"],
        ["图框宽度",f(frame,5),"s"],["表 3 周期","0.80000","s"]
    ],"两版图框比表中周期长约 33.3 ms。图示的单拍首末机械能相差 "+f(d.M[833]-d.M[0],5)+" J。");
    note("caption","差值为虚线减实线。按图中采样时刻直接配对。功率积分使用相邻点的梯形面积，不补齐画框尾部。");
    note("tableTitle","同一组观测，三种日功折算");
    table("table","",["分项","正文","按观测时长","按图框宽度","按表 3 周期","观测与正文差"],
       r.observed.map(z=>[names[z.case],f(z.printed_kJ_day,1),f(z.observed_kJ_day),f(z.frame_kJ_day),f(z.table_kJ_day),f(z.error_kJ_day)]));
    note("explain","单位均为 kJ/日。观测区间平均功率乘 86.4 得到第一组复算值。其他两组保留同一积分，只替换分母。四项观测均落入正文末位舍入范围。");
    note("methodLabel","查看四条血管的流量与阻力假设");
    table("method","以表中惯性为条件，动能相对耗散功率的斜率可估计阻力",["血管","表 3 阻力","流量绝对值积分 (mL)","图示 L/(2R) (s)","条件阻力"],
       r.vessels.map(z=>[names[z.vessel],f(z.R_table,4),f(z.table_abs_ml,2),f(z.observed_s,7),f(z.R_if_table_L,5)]));
    $("method").insertAdjacentHTML("beforeend","<p>阻力单位为 mmHg·s/mL。在流量始终正向且周期闭合的假设下，四个积分应相等。图形只给出耗散，不能由平方项单独判断方向。阻力估计取决于文献惯性，未据此改动表 3。</p>");
}

function model(){
    const key=$("source").value, k=$("field").value;
    const fixed=key==="window", normalized=$("mode").value==="shape";
    const {details:c,curves:y}=cases[key];
    const stored=panels.stored.includes(k), unit=stored?"J":"W";
    const ar=stored?delta(d[k]):d[k], br=stored?delta(y[k]):y[k];
    const refPower=r.observed[0].observed_kJ_day/86.4;
    const refScale=normalized?(stored?refPower*(fixed?t[833]:frame):refPower):1;
    const simScale=normalized?(stored?c.work:c.work/c.duration):1;
    dataSeries(fieldName(k)+(stored?" · 相对拍初":""), normalized?"无量纲":unit,"图 4","EON",
        ar.map(v=>v/refScale),br.map(v=>v/simScale),normalized);
    const {range,rms}=series;
    filename=key+"-"+k+"-"+$("mode").value;
    const line=r.history.find(x=>x.case===key&&x.mode==="calibrated"&&x.steps===8192);
    const tail=r.prediction.find(z=>z.field===k);
    const baseline=r.history.find(x=>x.case===key&&x.mode==="baseline"&&x.steps===8192);
    const flags={
        table_literal:"沿方程正向统计，净主动脉瓣流量为负。两条支路合计，按压差选择的低阻方向反转。",
        table_forward:"仅用总日功定容积尺度。其余五项都超出工程差限。左室时序缺项按右室取值。",
        inferred:"其余五项有四项达标。右室日功仍高于正文。参数取自同一幅图，不能作为外部验证。",
        window:"前 551 点参加数值拟合。末段 283 点继续由同一初态推进。时序假设参照过整幅图。"
    };
    stats(fixed?"从图示初态出发":"周期稳定后",[
        ["全段均方根差 / 图示极差",pct(rms/range)],
        fixed?["后段误差 / 图示极差 · 原单位",pct(tail.relative_later)]:["净主动脉瓣流量",f(line.net_AV_ml,2),"mL/拍"],
        ["模型时长",f(c.duration,5),"s"],
        ["阶段积分折算日功",f(c.work*86.4/c.duration,3),"kJ/日"],
        ["实际储能变化",f(c.change,5),"J"],
        ["原始能量差",c.error.toExponential(2),"J"]
    ],flags[key]);
    note("caption",(fixed?"沿 1 ms 采样点作图。浅色区域为 0.55 s 后的延续段。":"横轴为各自周期的百分比。模型与图 4 按拍内相位对齐，未平移峰值。")+
      (normalized?"功率除以各自平均主动功率，储能变化除以各自单拍主动功。":"按原单位显示。")+" 差值为 EON 减图 4。");
    note("tableTitle",fixed?"按 1 ms 输出点积分的日功":"统一标定总日功后的分项");
    const forecasts=r.forward.find(a=>a.method==="RK4_100us");
    const lines=r.daily.filter(a=>a.case===(fixed?"inferred":key));
    const body=dailyOrder.map(id=>{
        const a=lines.find(u=>u.measure===id);
        const value=fixed?forecasts[id+"_kJ_day"]:a.predicted_kJ_day;
        const error=value-a.printed_kJ_day;
        const grade=!fixed&&id==="total"?"已标定":Math.abs(error)<=a.threshold_kJ_day?"达标":"超限";
        return [names[id],f(a.printed_kJ_day,1),f(value,3),f(error,3),f(a.threshold_kJ_day,3),grade];
    });
    table("table","",["项目","正文","复算","偏差","工程限值","判定"],body);
    note("explain",fixed?"单位为 kJ/日。按 1 ms 采样点积分与按 0.1 ms RK4 内部阶段积分有所不同。这里的日功是假定这一观察时段反复出现的换算值。":
       "单位为 kJ/日。起始受压容积合计 3000 mL 时总日功为 "+f(baseline.total_kJ_day,2)+"，标定后受压容积合计为 "+f(line.stressed_ml,2)+" mL。评分不计入已标定的总量。");
    note("methodLabel","查看时序、阻力及能量核算");
    table("method","四腔激活时序（s）",["腔室","收缩起点","收缩时长","松弛时长"],
        Object.entries(c.timing).map(([id,a])=>[names[id],...a.map(v=>f(v,6))]));
    const resist=Object.entries(c.resistance).map(([id,value])=>names[id]+" "+f(value,6)).join("，");
    $("method").insertAdjacentHTML("beforeend",`<p>阻力（mmHg·s/mL）为${resist}。心率 ${f(c.hr,1)} 次/分。${fixed?"本组使用原始时间窗，未求周期稳态。":"经过 "+c.cycles+" 拍，连续两拍误差低于 10⁻⁸。"}</p>
        <p>本段有 ${c.n} 个 RK4 功率样本。主动功 ${f(c.work,7)} J，耗散 ${f(c.loss,7)} J。阶段最大收支差 ${c.stage.toExponential(2)} W。</p>
        <p>标定保持参考容积不变，成比例缩放各腔的受压容积、血管容积和惯性流量。双房功为两房主动功的代数和。两种近似公式使用同一左室搏出量。右端点读取动脉压，静态支路和并联泄漏合并统计。</p>`);
}

function wall(){
    const name=$("source").value, choice=$("field").value, sign=$("mode").value;
    const base=name==="ks_full"?10000:20000;
    const row=r.interfaces.find(z=>z.case===name&&z.sign===sign&&z.limit===(choice==="extended"?120:11)
        &&z.steps===base*(choice==="extended"?1:Number(choice)));
    const unit="mJ",sides=[["Left","左侧"],["Right","右侧"]];
    const width=Math.max(...sides.flatMap(([side])=>["fluid","pressure"].map(k=>Math.abs(row[side+"_"+k+"_J"]))));
    note("title","两侧压力功是否抵消？");
    note("wallNote","各条共用零线与量程，左右分别表示负功和正功。");
    const bars=(label,x,css)=>`<div class="term"><span>${label}</span><b>${f(x*1000,4)} mJ</b></div>
        <div class="scale ${css}"><b style="left:${50+Math.min(0,x/width)*48}%;width:${Math.abs(x/width)*48}%"></b></div>`;
    $("wall").innerHTML=sides.map(([id,label])=>{
        const a=row[id+"_fluid_J"], b=row[id+"_pressure_J"];
        return `<div class="pair"><h3>${label}隔膜</h3>${bars("流体扫掠",a,"")}${bars("压差力做功",b,"force")}
            <div class="term"><span>合计</span><b>${f((a+b)*1000,5)} mJ</b></div></div>`;
    }).join("");
    const peak=r.peaks.filter(z=>z.case===name&&z.steps===row.steps&&z.limit===row.limit&&z.sign===sign);
    stats(row.periodic?"达到周期判据":"固定 11 拍 · 未稳定",[
        ["每拍步数",row.steps],["实际拍数",row.cycles],["总界面功",f(row.interface_J*1000,4),unit],
        ["原始能量差",f(row.raw_J*1000,5),unit],["扣除界面功后的差",f(row.accounted_J*1000,6),unit],
        ["历史峰值限内",row.peaks+" / 6"]
    ],"反向试验仅改变隔膜的压差力方向。即使界面功抵消，原文目标仍有未达到的项目。默认求解器保持原方程。");
    note("caption","压差力做功从质量、加速度、组织力、阻尼和弹簧反算。流体扫掠功来自心房与心室容积变化。能量差包含流体和隔膜，瓣叶仅统计水力损耗。");
    note("tableTitle","与原项目峰值判据对照");
    const titles={P_LV_max:"左室峰压 (mmHg)",Q_AV_max:"主动脉瓣 (mL/s)",Q_MV_max:"二尖瓣 (mL/s)",Q_PValve_max:"肺动脉瓣 (mL/s)",Q_TV_max:"三尖瓣 (mL/s)",KG_left_min_mm:"左侧最小位移 (mm)"};
    table("table","",["观测","目标","复算","偏差","5% 判据"],peak.map(z=>[titles[z.field],f(z.target,1),f(z.computed),f(z.error_pct,2)+"%",z.within_original_limit?"达标":"超限"]));
    note("explain","沿用 validation/val/criteria.yaml 的峰值与位移阈值。这里是独立的诊断对照，不改变原验收等级。");
    note("methodLabel","比较全部步长和两种压差力方向");
    table("method","该组输入的八次试验",["方向","步数/拍","拍数","界面功 (mJ)","余差 (mJ)","峰值达标数"],
       r.interfaces.filter(z=>z.case===name).map(z=>[z.sign==="production"?"默认":"反向",z.steps,z.cycles,f(1000*z.interface_J,5),f(1000*z.accounted_J,7),z.peaks]));
    filename=name+"-"+sign+"-"+choice;
    rows=[Object.keys(row),Object.values(row),[],Object.keys(peak[0]),...peak.map(z=>Object.values(z))];
}

function chart(id,lines,height,withTime){
    const svg=$(id);
    const w=Math.max(238,Math.floor(svg.getBoundingClientRect().width));
    const l=w<460?64:84, top=24, h=height-top-(withTime?30:12), span=w-l-15;
    const max=Math.max(...lines.map(a=>Math.max(...a)),0),min=Math.min(...lines.map(a=>Math.min(...a)),0);
    const range=(max-min)||1;
    const lo=min-.06*range, hi=max+.06*range;
    const x=i=>l+span*i/833, y=v=>top+h*(hi-v)/(hi-lo);
    const xLabel=series.phase?"拍内相位 (%)":"时间 (ms)";
    const label=withTime?"差值":series.title;
    svg.setAttribute("viewBox",`0 0 ${w} ${height}`);
    svg.setAttribute("aria-label",label+" / "+series.unit+" / "+xLabel);
    let art=`<text x="${l}" y="14">${withTime?"差值 · ":""}${series.unit}</text>`;
    if(tab==="model"&&!series.phase){
        art+=`<rect fill="var(--cold)" x="${x(550)}" y="${top}" width="${x(833)-x(550)}" height="${h}"/>`;
    }
    if(withTime) art+=`<text x="${w-10}" y="14" text-anchor="end">${xLabel}</text>`;
    const spacing=range/(withTime?2.4:4.8);
    const mag=10**Math.floor(Math.log10(spacing));
    const step=[1,2,2.5,5,10].find(v=>v*mag>=spacing)*mag||mag*10;
    for(let k=Math.ceil(lo/step);k<=Math.floor(hi/step);k++){
        const yp=y(k*step);
        const raw=Number((k*step).toPrecision(5));
        const text=raw&&Math.abs(raw)<.001?raw.toExponential(1):raw;
        art+=`<line class="${k?"grid":"zero"}" x1="${l}" x2="${w-15}" y1="${yp}" y2="${yp}"/><text x="${l-7}" y="${yp+4}" text-anchor="end">${text}</text>`;
    }
    const ticks=series.phase?(w<460?[0,50,100]:[0,20,40,60,80,100]):(w<460?[0,400,800]:[0,200,400,600,800]);
    for(const n of ticks){
        const xp=series.phase?x(n*8.33):x(n);
        art+=`<line class="grid" x1="${xp}" x2="${xp}" y1="${top}" y2="${top+h}"/>`;
        if(withTime) art+=`<text x="${xp}" y="${height-7}" text-anchor="middle">${n}</text>`;
    }
    lines.forEach((a,j)=>{
        const color=withTime?"var(--warn)":j?"var(--other)":"var(--ref)";
        const path=a.map((v,i)=>[x(i).toFixed(3),y(v).toFixed(3)].join(",")).join(" ");
        art+=`<polyline class="line" points="${path}" stroke="${color}" ${j?'stroke-dasharray="6 4"':""}/>`;
    });
    svg.innerHTML=art+'<g class="cursor"></g>';
    svg.mark=i=>{
        const points=lines.map((a,j)=>`<circle cx="${x(i)}" cy="${y(a[i])}" r="${j?2.7:4.5}" fill="${withTime?"var(--warn)":j?"var(--other)":"var(--ref)"}"/>`).join("");
        svg.querySelector(".cursor").innerHTML=`<line class="guide" x1="${x(i)}" x2="${x(i)}" y1="${top}" y2="${top+h}"/>${points}`;
    };
    svg.onpointerdown=svg.onpointermove=event=>{
        if(event.pointerType==="touch"&&event.type==="pointermove"&&!event.buttons)return;
        const rect=svg.getBoundingClientRect();
        $("sample").value=Math.round(833*((event.clientX-rect.left)*w/rect.width-l)/span);
        inspect();
    };
}
function inspect(){
    const i=$("sample").valueAsNumber;
    const {a,b,diff,unit,x,xUnit,phase}=series;
    const u=unit==="无量纲"?"":" "+unit;
    note("position",x[i].toFixed(phase?2:0)+" "+xUnit);
    note("first","实线 "+f(a[i],5)+u);
    note("second","虚线 "+f(b[i],5)+u);
    note("diff","差 "+f(diff[i],6)+u);
    $("sample").setAttribute("aria-valuetext",[$("position"),$("first"),$("second"),$("diff")].map(v=>v.textContent).join("，"));
    $("mainChart").mark(i);
    $("residual").mark(i);
}
function draw(){
    if(!series||tab==="ks") return;
    chart("mainChart",[series.a,series.b],248,false);
    chart("residual",[series.diff],143,true);
    inspect();
}
function refresh(){
    if(tab==="figure") figure();
    else if(tab==="model") model();
    else wall();
}
function select(view){
    tab=view;
    $("plots").hidden=tab==="ks";
    $("wallPanel").hidden=tab!=="ks";
    $("sourceWrap").hidden=$("modeWrap").hidden=tab==="figure";
    document.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.tab===tab)));
    const labels=tab==="ks"?["隔膜输入","时间窗与步长","压差力方向"]:["试验条件","比较量","比较方式"];
    ["source","field","mode"].forEach((k,j)=>$(k+"Wrap").firstChild.nodeValue=labels[j]);
    if(tab==="figure"){
        opts("field",Object.fromEntries(Object.entries(direct).map(([k,v])=>[k,v[0]])),"integral");
    }else if(tab==="model"){
        opts("source",modelNames,"table_forward");
        opts("field",Object.fromEntries(fields.map(k=>[k,fieldName(k)])),"active");
        opts("mode",{raw:"实际单位",shape:"归一化波形"},"raw");
    }else{
        opts("source",{ks_full:"KS 完整算例",diagnostic:"校准输入"},"ks_full");
        opts("field",{"1":"11 拍 · 原步长","2":"11 拍 · 半步长","4":"11 拍 · ¼ 步长",extended:"延长至稳定 · 原步长"},"1");
        opts("mode",{production:"默认方程",opposite:"反向试验"},"production");
    }
    $("methodLabel").parentElement.open=false;
    refresh();
}
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>select(b.dataset.tab));
document.querySelectorAll("select").forEach(el=>el.onchange=refresh);
$("sample").oninput=inspect;
$("download").onclick=()=>{
    const csv=rows.map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(",")).join("\r\n")+"\r\n";
    const url=URL.createObjectURL(new Blob(["\ufeff",csv],{type:"text/csv;charset=utf-8"}));
    const a=document.createElement("a");
    a.href=url;
    a.download="EON-energy-"+filename+".csv";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
};
window.addEventListener("resize",draw);
select("figure");
})();
