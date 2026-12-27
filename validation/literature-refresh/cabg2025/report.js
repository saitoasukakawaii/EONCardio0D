"use strict";

const $ = id => document.getElementById(id);
const files = JSON.parse($("evidence").textContent);
const cache = new Map();
const levels = [0, 50, 75, 90];
const colors = ["var(--teal)", "var(--blue)", "var(--red)", "var(--purple)"];
const fixed = (x, digits = 3) => x == null ? "—" : x.toFixed(digits).replace(/^-/, "−");
const signed = (x, digits) => (x > 0 ? "+" : "") + fixed(x, digits);
const percent = (x, digits = 2) => fixed(100*x, digits) + "%";
const gap = (x, digits = 2) => signed(100*x, digits) + "%";
const verdict = (v, signedValue = false) =>
    Math.abs(v) > .1 ? `<span class="excess">${signedValue ? gap(v) : percent(v)} ↑</span>`
                     : signedValue ? gap(v) : percent(v);
const text = (id, value) => { $(id).textContent = value; };
const html = (id, value) => { $(id).innerHTML = value; };
const options = {
    loop: [
        ["显示", {flow:"冠脉入口流量", diff:"流量差", bed:"分层微循环", pressure:"主动脉压力"}],
        ["阻力", {primary:"随容积变化", fixed:"固定阻力"}]
    ],
    phases: [
        ["来源", {proximal:"图 10 近端", distal:"图 10 远端", zero:"图 13 下排"}],
        ["分界", {actual:"图示", earlier:"提前 10 ms", later:"推后 10 ms", periodic:"补齐周期"}]
    ],
    clamp: [
        ["驱动", {multi:"图 13 左上压力", zero:"图 13 左下压力", self:"自身压力回放"}],
        ["显示", {shape:"各除以均值", raw:"原始幅度", native:"对照原闭环", pressure:"压力输入"}]
    ],
    sensitivity: [
        ["假设", {shorter:"长度减半", longer:"长度增加一半", half:"顺应性占 5%", double:"顺应性占 20%",
                  example:"参考压 48 和 12", zero:"零参考跨壁压", pump:"直接使用泵压", ratio:"按均流比求长度"}],
        ["指标", {rms:"波形差", mean:"均流相对差", ratio:"内层与外层流量比"}]
    ],
    base: [
        ["显示", {change:"相对基线变化", pressure:"主动脉压力", volume:"两室每搏量"}],
        ["表格", {summary:"阶跃响应", terminal:"表 III 终点", grid:"离散与守恒"}]
    ]
};
const selection = Object.fromEntries(Object.entries(options).map(([key, row]) =>
    [key, row.map(([,choices]) => Object.keys(choices)[0])]));
let view = "loop", level = 90, plot, cursor = 86, beat = 42;

function rows(path) {
    if (!cache.has(path)) {
        const [header, ...lines] = files[path+".csv"].trim().split("\n");
        const keys = header.split(",");
        cache.set(path, lines.map(line => {
            const fields = line.split(",");
            return Object.fromEntries(keys.map((key, i) => {
                const value = fields[i];
                return [key, value === "" ? null : Number.isFinite(+value) && !["figure_10","table_III"].includes(key)
                    ? Number(value) : value];
            }));
        }));
    }
    return cache.get(path);
}

const get = (path, filter) => rows(path).find(r => r.reduction === level && filter(r));
const signal = (path, field = "value", scale = 1) => rows(path).map(row =>
    [1000*(row.time_s ?? row.phase_s), row[field]/scale]);
const line = (label, data, index, dash = false) => ({label, data, color:colors[index], dash});
const asModel = (scenario = "primary") => get("loop/summary", r => r.scenario === scenario);
const mainFile = () => `loop/wave/primary_${level}`;
const figure = (group = "zero") => `figure/${group}_${level}`;
const caseFile = () => `compact/level_${level}.json`;
const observed = panel => get("metrics/observed", r => r.panel === panel);

function sample(data, x) {
    if (x < data[0][0] || x > data.at(-1)[0]) return null;
    let l = 0, r = data.length-1;
    while (r-l > 1) {
        const i = (r+l)>>1;
        if (data[i][0] < x) l = i;
        else r = i;
    }
    const [a, u] = data[l], [b, v] = data[r];
    return u+(v-u)*(x-a)/(b-a);
}

function difference(model, paper) {
    const knots = new Set([...model, ...paper].map(p => p[0]).filter(t => t <= paper.at(-1)[0]));
    return [...knots].sort((a,b) => a-b).map(x => [x, sample(model,x)-sample(paper,x)]);
}

function summary(context, pairs, finding, alert = false) {
    text("context", context);
    html("facts", pairs.map(([key, value]) => `<div><dt>${key}</dt><dd>${value}</dd></div>`).join(""));
    text("finding", finding);
    $("finding").classList.toggle("alert", alert);
}

function breakdown(title, pairs, stacked = false) {
    html("breakdown", `<h3>${title}</h3>` +
        (stacked ? `<div aria-hidden="true" class="meter">${pairs.map(([,x], i) =>
            `<i style="width:${x*100}%;background:${colors[i]}"></i>`).join("")}</div>` : "") +
        pairs.map(([label, value], i) => `<div class="key"><span>${stacked ?
            `<i style="background:${colors[i]}"></i>` : ""}${label}</span><span>${stacked?percent(value):value}</span></div>`).join(""));
}

function table(title, headings, entries, note) {
    text("tableTitle", title);
    html("results", `<thead><tr>${headings.map(h => `<th scope="col">${h}</th>`).join("")}</tr></thead>
        <tbody>${entries.map(([selected, name, ...values]) =>
           `<tr class="${selected?"current":""}"><th scope="row">${name}</th>${values.map(v => `<td>${v}</td>`).join("")}</tr>`
        ).join("")}</tbody>`);
    text("tableNote", note);
}

function download(options) {
    $("download").replaceChildren();
    for (const [label, file] of options) {
        if (!files[file]) throw new Error("Missing export " + file);
        const b = document.createElement("button");
        b.textContent = label;
        b.onclick = () => {
            const a = document.createElement("a");
            const type = file.endsWith(".csv") ? "text/csv" : file.endsWith(".json") ? "application/json" : "text/plain";
            a.href = URL.createObjectURL(new Blob([files[file]], {type:type+";charset=utf-8"}));
            a.download = file.replaceAll("/", "-");
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 1500);
        };
        $("download").appendChild(b);
    }
}

function configure(title, unit, lines, note, cfg = {}) {
    text("title", title);
    text("unit", unit);
    text("caption", note);
    html("legend", lines.map(s =>
        `<span><i style="border-color:${s.color};border-style:${s.dash?"dashed":"solid"} none none"></i>${s.label}</span>`).join(""));
    plot = {lines, title, unit, start:0, end:890, digits:4, type:"time", ...cfg};
    const pos = $("position");
    pos.min = plot.start;
    pos.max = plot.type === "levels" ? 3 : plot.end;
    pos.step = 1;
    pos.value = plot.type === "levels" ? levels.indexOf(level) : plot.type === "beat" ? beat : cursor;
    pos.setAttribute("aria-label", plot.type === "levels" ? "选择直径减少档位" :
        plot.type === "beat" ? "选择心搏" : "采样时刻，毫秒");
}

function niceStep(span, target) {
    const d = span/target, p = 10**Math.floor(Math.log10(d));
    return p*[1, 2, 2.5, 5, 10].find(x => x*p >= d*(1-1.e-10));
}

function draw() {
    if (!plot) return;
    $("pan").hidden = $("scroll").scrollWidth <= $("scroll").clientWidth+1;
    const svg = $("chart"), w = svg.clientWidth, h = svg.clientHeight;
    if (w < 50 || h < 100) return;
    const {lines, start, end, split, type, rules = []} = plot;
    const values = lines.flatMap(s => s.data.map(p => p[1])).concat(rules);
    if (plot.zero) values.push(0);
    const min = Math.min(...values), max = Math.max(...values);
    const dy = niceStep(max-min || 1, 5);
    const low = Math.floor(min/dy)*dy, high = Math.ceil(max/dy)*dy;
    const decimals = Math.max(0, -Math.floor(Math.log10(dy))) +
        (Number.isInteger(dy*10**Math.max(0, -Math.floor(Math.log10(dy)))) ? 0 : 1);
    const left = 16+7.2*Math.max(fixed(low,decimals).length,fixed(high,decimals).length);
    const right = w-17, top = 29, bottom = h-34;
    const X = x => left+(x-start)/(end-start)*(right-left);
    const Y = y => bottom-(y-low)/(high-low || 1)*(bottom-top);
    const number = n => Number(n.toFixed(2));
    const stroke = (x1,y1,x2,y2,cls) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${cls}"/>`;
    const label = (x,y,t,anchor="middle") => `<text x="${x}" y="${y}" text-anchor="${anchor}">${t}</text>`;
    let content = "";
    if (split) {
        content += `<rect x="${left}" y="${top}" width="${X(split)-left}" height="${bottom-top}" fill="var(--soft)"/>`;
        content += label((left+X(split))/2,17,"收缩期")+label((X(split)+right)/2,17,"舒张期");
    }
    for (let i = 0; i <= Math.round((high-low)/dy); i++) {
        const y = Math.abs(low+i*dy) < dy/1.e6 ? 0 : low+i*dy;
        content += stroke(left,Y(y),right,Y(y),y === 0 ? "zero" : "tick") +
            label(left-7,Y(y)+4,fixed(y,decimals),"end");
    }
    const ticks = type === "beat" ? [2,12,22,32,42] : type === "levels" ? levels :
        w > 490 ? [0,100,200,300,400,500,600,700,800,890] : [0,200,400,600,890];
    for (const x of ticks) {
        content += stroke(X(x),bottom,X(x),bottom+5,"zero")+label(X(x),bottom+21,x);
    }
    for (const y of rules) content += stroke(left,Y(y),right,Y(y),"split");
    if (split) content += stroke(X(split),top,X(split),bottom,"split");
    for (const s of lines) {
        const pts = s.data.map(([x,y]) => number(X(x))+","+number(Y(y))).join(" ");
        content += `<polyline fill="none" stroke="${s.color}" stroke-width="2.25" stroke-linejoin="round"
            stroke-linecap="round" ${s.dash?'stroke-dasharray="6 5"':""} points="${pts}"/>`;
        if (type === "levels") for (const [x,y] of s.data)
            content += `<circle cx="${X(x)}" cy="${Y(y)}" r="3.8" fill="${s.color}"/>`;
    }
    svg.innerHTML = content+'<g id="marker"></g>';
    Object.assign(plot, {X, Y, top, bottom, left, right});
    probe();
}

function probe() {
    const {lines, type, X, Y, top, bottom, digits} = plot;
    const x = type === "levels" ? level : type === "beat" ? beat : cursor;
    const label = type === "levels" ? `缩径 ${x}%` : type === "beat" ? `第 ${x} 拍` : `${x} ms`;
    text("point", label);
    $("position").setAttribute("aria-valuetext", label);
    let g = `<line class="cursor" x1="${X(x)}" x2="${X(x)}" y1="${top}" y2="${bottom}"/>`;
    const parts = lines.map(s => {
        const y = sample(s.data, x);
        if (y !== null)
            g += `<circle cx="${X(x)}" cy="${Y(y)}" r="4.2" fill="${s.color}" stroke="var(--paper)" stroke-width="1.6"/>`;
        return `<span>${s.label} <strong style="color:${s.color}">${fixed(y,digits)}</strong></span>`;
    });
    html("marker", g);
    html("readout", parts.join(""));
}

function loopView(mode, scenario) {
    const primary = scenario === "primary", model = asModel(scenario);
    const info = get("loop/residuals", r => r.scenario === scenario);
    const src = `loop/wave/${scenario}_${level}`;
    const ref = mode === "pressure" ? "figure/pressure_zero" : figure();
    const measured = signal(ref), simulation = signal(src, mode === "pressure" ? "P_AO" : "Q_Zpa");
    const split = 1000*info.split_s;
    const modelName = primary ? "主试验" : "固定阻力";
    const titles = {flow:"入口流量", diff:"入口流量差", bed:"层内微循环流量", pressure:"主动脉压力"};
    let curves, note;
    if (mode === "bed") {
        curves = ["Epi", "Middle", "Endo"].map((key,i) =>
            line(["外层","中层","内层"][i],signal(src,`Q_${key}.mid`),i,i === 1));
        note = "选取三层中段支路。表中内外比由整拍各层入口的净输运量计算，瞬时三层流量之和还受储腔充放影响。";
    } else if (mode === "pressure") {
        curves = [line(modelName,simulation,0)];
        if (level === 0) curves.push(line("图 13 左下", measured, 1, true));
        note = level === 0 ? `仅将左下压力条件对应于无狭窄组。压力 RMS 差为 ${fixed(model.p_rms)} mmHg。` :
            "左下只有一条压力曲线，未分列各档的原始主动脉压。这里仅展示重建压力。";
    } else if (mode === "diff") {
        curves = [line("模型减去图示",difference(simulation,measured),0)];
        note = `仅显示共同时间域。完整网格上的最大绝对差出现在 ${fixed(info.peak_time_s*1000,3)} ms，当时的有符号差为 ${signed(info.peak_gap_ml_s,5)} mL/s。`;
    } else {
        curves = [line(modelName,simulation,0), line("图 13 下排",measured,1,true)];
        note = `图示在 ${fixed(1000*info.support_s,2)} ms 结束。分界为 ${fixed(split,2)} ms。模型每 1 ms 显示一点，波形误差使用完整的 ${model.n.toLocaleString("en-US")} 步。`;
    }
    configure(`${titles[mode]} · 缩径 ${level}%`, (mode === "pressure"?"mmHg":"mL/s")+"　/　ms",
        curves, note, {split,zero:mode === "diff" || mode === "bed",digits:mode === "pressure"?2:4});
    const failed = !model.mean_match || !model.shape_match;
    const fact = primary ? [
        "无狭窄下两项分层约束用于标定。另按图示流量计算的均流差和波形差均在 10% 以内。",
        "本档沿用无狭窄时标定的微循环阻力。均流略高于图示值，差异主要来自波动幅度。",
        "收缩期低估和舒张期高估部分抵消。均流接近时仍需检查波形。",
        "两个时段均低估了输运量。均流差在 10% 以内，波形差超出 10% 参考线。"
    ][levels.indexOf(level)] : (failed ? "均流差和波形差都超出 10%。固定阻力的 90% 算例在第 4 拍失去正容积，未绘制。"
        : "这一组固定阻力另按无狭窄基线标定。90% 算例在第 4 拍失去正容积，未绘制。");
    summary(`入口流量对照 · ${modelName}`, [
        ["图示均流 mL/s",fixed(model.fig13_ml_s,5)],["模型均流 mL/s",fixed(model.arterial_ml_s,5)],
        ["均流相对差",gap(model.mean_error)],["RMS 差 / 极差",percent(model.q_normalized_rms)]],fact, failed);
    if (mode === "bed") {
        breakdown("各层整拍入口均流 · mL/s", [
            ["外层",fixed(model.epi_ml_s,5)],["中层",fixed(model.middle_ml_s,5)],
            ["内层",fixed(model.endo_ml_s,5)],["内层 / 外层",fixed(model.endo_epi)]]);
    } else {
        breakdown("入口流量均方差的构成", [["均值差",info.bias_fraction],["标准差之差",info.sd_fraction],
            ["标准化波形差",info.shape_fraction]],true);
    }
    const entries = rows("loop/summary").filter(r => r.scenario === scenario).map(r =>
        [r.reduction === level,r.reduction+"%",fixed(r.fig13_ml_s,5),fixed(r.arterial_ml_s,5),
            verdict(r.mean_error,true),verdict(r.q_normalized_rms),fixed(r.endo_epi),r.cycles]);
    if (!primary) entries.push([false,"90%","0.19837","停止","—","—","—","第 4 拍"]);
    table(`整拍入口流量 · ${modelName}`,["缩径","图示 mL/s","模型 mL/s","均流差","RMS 差 / 极差","内外比","拍数"],entries,
        `↑ 标出绝对值超过 10% 的项。当前档收缩期与舒张期累计量差分别为 ${signed(info.systole_ml,5)} 和 ${signed(info.diastole_ml,5)} mL。` +
        (primary ? "90% 组在第 120 拍仍未收敛，沿用原误差限继续计算。" :
            "90% 时内层静脉有效容积约在 2.95135 s 降至零。"));
    const exports = [["模型波形 CSV",src+".csv"],["分相差异 CSV","loop/residuals.csv"],["汇总 CSV","loop/summary.csv"]];
    if (mode !== "pressure" || level === 0) exports.unshift(["图示 CSV",ref+".csv"]);
    if (primary) exports.unshift(["运行配置 JSON",caseFile()]);
    else exports.push(["停止事件 CSV","loop/event.csv"]);
    download(exports);
}

const metrics = [
    ["mean_ml_s","均流 mL/s"],["pulsatility_index","PI"],["diastolic_systolic_ratio","D/S"],
    ["diastolic_filling_pct","DF %"],["diastolic_resistance_index","DRI"]
];

function phaseView(panel, mode) {
    const base = observed(panel);
    const alternatives = rows("metrics/sensitivity").filter(r => r.reduction === level && r.panel === panel);
    const m = mode === "actual" ? base : alternatives.find(r => r.assumption === mode);
    const labels = rows("metrics/fig10").filter(r => r.panel === panel && r.reduction === level);
    const src = figure(panel), points = signal(src);
    const pressure = `figure/pressure_${panel === "zero" ? "zero" : "multi"}`;
    if (mode === "periodic") points.push([890,points[0][1]]);
    const title = options.phases[0][1][panel];
    configure(`${title} · 缩径 ${level}%`, "mL/s　/　ms", [line("按图示取点",points,1)],
        `相位分界 ${fixed(m.split_s*1000,2)} ms，压力与流量共用 ${fixed(m.duration_s*1000,2)} ms。` +
        (mode === "periodic" ? "末端线性接回相位零，分界保持图示值。" :
           "折线不作平滑。分界变化只影响分相积分，均流和 PI 使用原始有符号流量。"),
        {split:1000*m.split_s, zero:true});
    summary("当前取点与相位定义", [
        ["均流 mL/s",fixed(m.mean_ml_s,5)],["D/S",fixed(m.diastolic_systolic_ratio,4)],
        ["DF",fixed(m.diastolic_filling_pct,2)+"%"],["DRI",fixed(m.diastolic_resistance_index,4)]],
        panel === "zero" ? "图 13 下排没有逐档指标标注。DRI 使用共用的左下压力。此页只从插图积分。"
            : "图 10 来自多尺度模型。24 个直接流量指标有 22 个在印刷末位半单位内。8 个 DRI 依赖共用的图 13 左上压力。");
    breakdown("移动分界对 D/S 的影响", [
        ["提前 10 ms",fixed(alternatives.find(a=>a.assumption==="earlier").diastolic_systolic_ratio,4)],
        ["图示",fixed(base.diastolic_systolic_ratio,4)],
        ["推后 10 ms",fixed(alternatives.find(a=>a.assumption==="later").diastolic_systolic_ratio,4)],
        ["图示反流量",fixed(base.reverse_ml,5)+" mL"]]);
    table("同一条曲线的计算与标注",["指标","论文标注","按图分相","当前选择","末位半单位内"],
        metrics.map(([k,label]) => {
            const ref = labels.find(r=>r.metric===k);
            return [false,label,ref?.figure_10 ?? "—",fixed(base[k],5),fixed(m[k],5),
                ref ? ref.printed ? "是" : '<span class="excess">否</span>' : "—"];
        }),"末位判定始终使用图示分界与原始支持区间。D/S 为舒张期与收缩期的绝对流量积分比，DF 为舒张期占总绝对积分的百分比。DRI 为舒张期与收缩期的平均压力和平均绝对流量之商的比值。");
    download([["图示流量 CSV",src+".csv"],["共用压力 CSV",pressure+".csv"],
        ["相位指标 CSV","metrics/observed.csv"],["分界试验 CSV","metrics/sensitivity.csv"],
        ["图 10 核对 CSV","metrics/fig10.csv"]]);
}

function fixedFailure() {
    const event = rows("loop/event")[1], bracket = rows("loop/bracket")[1];
    const target = signal(figure());
    configure("固定阻力 · 缩径 90%", "mL/s　/　ms", [line("图 13 下排",target,1)],
        "本试验未取得可比较的模型周期，保留图示流量作为参照。图中横轴为图示心搏的相位，右侧事件时间自仿真开始计。",
        {split:observed("zero").split_s*1000});
    summary("内层静脉有效容积降至零",[
        ["事件时间 s",fixed(event.time_s,6)],["所在心搏","第 4 拍"],
        ["拍内时间 ms",fixed(event.phase_s*1000,3)],["容积斜率 mL/s",signed(event.slope_ml_s,4)]],
        "两个积分网格均拒绝继续。未裁剪容积，未生成固定阻力的 90% 周期波形。",true);
    breakdown("最细网格 · 71,200 步",[
        ["最后有效时刻",fixed(bracket.before_s,7)+" s"],["拒绝步终点",fixed(bracket.rejected_end_s,7)+" s"]]);
    const runs = rows("loop/event");
    table("独立事件定位",["算法","时间 s","容积斜率 mL/s","入口流量 mL/s","内层静脉 mmHg","穿透静脉 mmHg"],
        runs.map(r=>[false,r.method,fixed(r.time_s,11),signed(r.slope_ml_s,6),fixed(r.q_ml_s,6),
          fixed(r.pressure_mmhg,4),fixed(r.venous_mmhg,4)]),
        "两种独立积分均在首次达到零有效容积时停止。此处的事件时间只适用于当前假设、初值和固定阻力。");
    download([["图示 CSV",figure()+".csv"],["停止事件 CSV","loop/event.csv"],["拒绝区间 CSV","loop/bracket.csv"]]);
}

function clampView(drive, mode) {
    const r = get("clamp/summary",a=>a.drive===drive);
    const src = `clamp/wave/${drive}_${level}`, paper = `upper/upper_${level}`;
    const shape = mode === "shape", pressure = mode === "pressure", native = mode === "native" || pressure;
    const field = pressure ? "P_AO" : "Q_Zpa";
    const lines = [line("换压后",signal(src,field,shape?r.mean_ml_s:1),0)];
    if (native) lines.push(line("原闭环",signal(mainFile(),field),1,true));
    else lines.push(line("图 13 右上",signal(paper,"value",shape?r.target_ml_s:1),1,true));
    const note = native ? "原闭环与换压试验均按 1 ms 取点。压力库替换整个主动脉储腔，左室和体循环仍参与计算。"
        : `对照图 13 上排的 LITA 远端流量。共同时间窗 ${fixed(1000*r.support_s,2)} ms。` +
          (shape ? "两条曲线各除以窗口内的平均值。" : "保留原始幅度，不平移时间。");
    const split = get("clamp/upper_vs_distal",()=>true).split_s*1000;
    configure(`${pressure?"主动脉压力":"换压后的入口流量"} · 缩径 ${level}%`,
        (shape?"相对均流":pressure?"mmHg":"mL/s")+"　/　ms",lines,note,{split,digits:pressure?2:4});
    summary("换压后与图 13 右上的流量差",[
        ["图示均流 mL/s",fixed(r.target_ml_s,5)],["换压均流 mL/s",fixed(r.mean_ml_s,5)],
        ["RMS 差 mL/s",fixed(r.rms_ml_s,5)],["归一后形状差",percent(r.shape_nrms)]],
        drive === "self" ? `自身压力回放对原闭环的流量 RMS 差占极差 ${percent(r.native_nrms,5)}，满足 1% 自检线。` :
            "与上排的测量位置和灌注范围可能不同。作者压力替换接口未知，换压结果只适用于此实现。", drive !== "self");
    breakdown("压力库与原闭环",[
        ["回算拍数",r.cycles],["全程净交换",signed(r.boundary_ml,4)+" mL"],
        ["流量 RMS 差 / 原极差",percent(r.native_nrms,5)]]);
    const entries = rows("clamp/summary").filter(a=>a.reduction===level).map(a=>[
        a.drive===drive,options.clamp[0][1][a.drive],fixed(a.target_ml_s,5),fixed(a.mean_ml_s,5),
        verdict(a.mean_error,true),verdict(a.absolute_nrms),verdict(a.shape_nrms),fixed(a.ds)]);
    table(`三种压力驱动对图 13 上排 · 缩径 ${level}%`,
        ["压力来源","图示 mL/s","模型 mL/s","均流差","原尺度 RMS / 极差","归一后形状差","D/S"],entries,
        "↑ 表示差的绝对值超过 10%。形状差在分别除以均值后按目标极差缩放。75% 级目标波动较小。上排与图 10 远端高度重合，不重复累计验证证据。");
    const buttons = [["换压波形 CSV",src+".csv"],["上排流量 CSV",paper+".csv"],["换压汇总 CSV","clamp/summary.csv"],
        ["远端与上排 CSV","clamp/upper_vs_distal.csv"]];
    if (level===75 && drive==="multi") buttons.unshift(["换压配置 JSON","clamp/multi_75.json"]);
    download(buttons);
}

function sensitivityView(choice,mode) {
    const all = rows("sensitivity/summary"), selected = all.filter(r=>r.scenario===choice);
    const reference = rows("loop/summary").filter(r=>r.scenario==="primary");
    const name = options.sensitivity[0][1][choice];
    const r = selected.find(a=>a.reduction===level), baseline = asModel();
    const curve = data => data.map(row=>[row.reduction,mode==="rms"?100*row.q_normalized_rms:
        mode==="mean"?100*row.mean_error:row.endo_epi]);
    const rules = mode==="ratio"?[]:mode==="mean"?[-10,10]:[10];
    configure(options.sensitivity[1][1][mode]+"随缩径的变化",
        mode==="ratio"?"内外比　/　缩径 %":"%　/　缩径 %",
        [line("主试验",curve(reference),0),line(name,curve(selected),1,true)],
        "每条线只有四个计算点，连线用于跟踪同一假设。"+(mode==="ratio"?"无狭窄时按 1.24 标定。":"横向虚线为项目比较线。"),
        {type:"levels",end:90,rules,zero:true,digits:mode==="ratio"?3:2});
    const notes = {
        shorter:"长度改为 6.05 mm。保持基线阻力和其他几何尺度。",
        longer:"长度改为 18.15 mm。保持基线阻力和其他几何尺度。",
        half:"穿透支路顺应性改为三层总量的 5%，重新标定无狭窄组。",
        double:"穿透支路顺应性改为三层总量的 20%，重新标定无狭窄组。",
        example:"动脉侧和静脉侧参考跨壁压分别为 48 和 12 mmHg。90% 时首次达到拍数上限。",
        zero:"两侧参考跨壁压均取零。查看目标后试验的设定不能替代主结果。",
        pump:"直接使用未扣除出口源内阻压降的泵压驱动组织。90% 时首次达到拍数上限。",
        ratio:"按 50% 与 0% 的均流比解得有效长度 7.3376 mm。75%、90% 两档已被看过。"
    };
    summary(`事后分析 · 缩径 ${level}%`,[
        ["模型均流 mL/s",fixed(r.arterial_ml_s,5)],["收敛拍数",r.cycles],
        ["均流相对差",gap(r.mean_error)],["RMS 差 / 极差",percent(r.q_normalized_rms)]],notes[choice]);
    breakdown("同档主试验",[
        ["均流相对差",gap(baseline.mean_error)],["RMS 差 / 极差",percent(baseline.q_normalized_rms)],
        ["内层 / 外层",fixed(baseline.endo_epi)]]);
    const entries = [baseline,...all.filter(row=>row.reduction===level)].map(a=>[
        a.scenario===choice,options.sensitivity[0][1][a.scenario]??"主试验",fixed(a.arterial_ml_s,5),
        verdict(a.mean_error,true),verdict(a.q_normalized_rms),fixed(a.endo_epi),a.cycles]);
    table(`主试验与八组补充假设 · 缩径 ${level}%`,["方案","模型 mL/s","均流差","RMS 差 / 极差","内外比","拍数"],
        entries,"↑ 表示绝对值超过 10%。补充组在较粗网格运行，短长度的高缩径组加密一倍。拍数上限由 320 扩至 960 时沿用相同阈值。");
    download([["全组 CSV","sensitivity/summary.csv"],["反推长度 CSV","sensitivity/length.csv"],
        ["初次未收敛 CSV","sensitivity/limits.csv"],["标定过程 CSV","sensitivity/iterations.csv"]]);
}

function baseView(mode, tab) {
    const data = rows("base/peripheral_step"), last = data.at(-1);
    const sets = {
        change:[["平均主动脉压","p_mean_pct"],["脉压","pulse_pct"],["右室每搏量","rv_ml_pct"]],
        pressure:[["平均","p_mean"],["最高","p_max"],["最低","p_min"]],
        volume:[["左室","lv_ml"],["右室","rv_ml"]]
    };
    const curves = sets[mode].map(([label,key],i)=>line(label,data.map(d=>[d.beat,d[key]]),i,i===1));
    configure(`外周阻力加倍 · ${options.base[0][1][mode]}`,
        ({change:"%",pressure:"mmHg",volume:"mL"})[mode]+"　/　心搏",curves,
        "周期 0.8 s。第 2 拍为基线，1.6 s 时外周阻力 R3 从 1 调到 2。图中第 42 拍为加倍后第 40 拍。",
        {type:"beat",start:2,end:42,digits:3});
    summary("Avanzolini 1988 · 两拍终点",[
        ["工程差限内","29 / 30"],["末位区间内","9 / 30"],
        ["DX2 原表","−5.4654"],["DX2 模型","−5.4535"]],
        "若印刷参数和初值精确，终点显示区间要求的最小储量比初始值高约 0.00624 mL。尚不能确定 DX2 偏差来源。",true);
    breakdown("加倍 40 拍后的相对变化",[
        ["平均主动脉压",signed(last.p_mean_pct,2)+"%"],["脉压",signed(last.pulse_pct,2)+"%"],
        ["右室每搏量",signed(last.rv_ml_pct,2)+"%"]]);
    if (tab === "terminal") {
        table("表 III · 1.6 s 时的状态与派生量",["量","印刷值","模型值","绝对差","末位内","工程差限内"],
            rows("base/table3").map(r=>[false,r.field,r.table_III,fixed(r.rk4,6),fixed(r.absolute,6),
                r.printed?"是":"否",r.engineering?"是":'<span class="excess">否</span>']),
            "工程差限为 0.001 × max(1, |印刷值|)。12 个导数由表 I 和模型终态计算。");
    } else if (tab === "grid") {
        table("网格加密与独立 DOP853 比较",["步长 ms","步数","最大缩放终点差","对应量","储量漂移 mL","能量差 J"],
            rows("base/convergence").map(r=>[false,fixed(1000*r.dt_s,2),r.n,r.max_endpoint_scaled.toExponential(3),
                r.limiting,r.drift_ml.toExponential(3),r.energy_error_j.toExponential(3)]),
            "最大缩放终点差覆盖 12 个状态，每项按 max(1, |独立解|) 缩放。");
    } else {
        table("阶跃响应与文字近似值",["指标","论文约值","加倍 10 拍","加倍 40 拍","相差百分点","±3 个百分点内"],
            [["平均主动脉压","p_mean_pct",36],["脉压","pulse_pct",-25],["右室每搏量","rv_ml_pct",-25]].map(
                ([label,key,target])=>[false,label,signed(target,0)+"%",signed(data[10][key],2)+"%",
                    signed(last[key],2)+"%",signed(last[key]-target,2),
                    Math.abs(last[key]-target)<=3?"是":'<span class="excess">否</span>']),
            "论文给出约数，项目另选 ±3 个百分点作量级参考。长期响应按加倍后第 40 拍判断。");
    }
    download([["运行配置 YAML","avanzolini1988.yaml"],["阶跃数据 CSV","base/peripheral_step.csv"],
        ["表 III CSV","base/table3.csv"],["舍入试验 CSV","base/rounding.csv"],["网格加密 CSV","base/convergence.csv"]]);
}

function render() {
    const [a,b] = selection[view];
    const stopped = view === "loop" && level === 90 && b === "fixed";
    $("levelControl").hidden = view === "base";
    $("optionA").hidden = stopped;
    for (const button of $("views").children)
        button.setAttribute("aria-pressed",button.dataset.view===view);
    for (const button of $("levels").children)
        button.setAttribute("aria-pressed",Number(button.dataset.level)===level);
    if (stopped) fixedFailure();
    else ({loop:loopView,phases:phaseView,clamp:clampView,sensitivity:sensitivityView,base:baseView})[view](a,b);
    draw();
}

function switchView(name) {
    view = name;
    $("scroll").scrollLeft = 0;
    options[name].forEach(([label,values],i) => {
        const control = $(i?"mode":"choice");
        control.previousElementSibling.textContent = label;
        control.replaceChildren(...Object.entries(values).map(([value,label])=>new Option(label,value)));
        control.value = selection[view][i];
        control.onchange = () => {
            selection[view][i] = control.value;
            render();
        };
    });
    render();
}

for (const button of $("levels").children) button.onclick = () => {
    level = Number(button.dataset.level);
    render();
};
for (const button of $("views").children) button.onclick = () => switchView(button.dataset.view);
$("position").oninput = e => {
    const v = Number(e.target.value);
    if (plot.type === "levels") {
        level = levels[v];
        render();
    } else {
        if (plot.type === "beat") beat = v;
        else cursor = v;
        probe();
    }
};
function locate(event) {
    const {start, end, left, right, type} = plot;
    const u = (event.clientX-$("chart").getBoundingClientRect().left-left)/(right-left);
    const x = start+Math.min(1,Math.max(0,u))*(end-start);
    if (type === "levels") {
        if (event.type !== "pointerdown") return;
        level = levels.reduce((best,l) => Math.abs(l-x)<Math.abs(best-x)?l:best);
        render();
        return;
    }
    if (type==="beat") beat = Math.round(x);
    else cursor = Math.round(x);
    $("position").value = Math.round(x);
    probe();
}
$("chart").addEventListener("pointermove", locate);
$("chart").addEventListener("pointerdown", locate);
switchView(view);
new ResizeObserver(draw).observe($("chart"));
window.addEventListener("beforeprint", draw);
