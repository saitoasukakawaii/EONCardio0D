import {attachPlot} from "./research_plot.js";
// Native summaries are computed on the original grid. Only the SVG preview
// and cursor use the (potentially downsampled) common phase series.
const groups = [
  ['P_', '压力', 'mmHg'], ['V_', '容积', 'mL'], ['Q_', '流量', 'mL/s'],
  ['Mean_Q_', '步均流量', 'mL/s'], ['Theta_rad_', '瓣叶角', 'rad'],
  ['Omega_rad_s_', '角速度', 'rad/s'], ['KG_m_s_', '膈速度', 'm/s'],
  ['KG_m_', '膈位移', 'm'], ['Zeta_', '瓣膜开度', ''], ['Ppc_', '心包压', 'mmHg']
];
const meta = key => groups.find(([prefix]) => key.startsWith(prefix)) || ['', '其他', ''];
const unit = key => meta(key)[2];
const previous = new WeakMap();

function html(tag, cls, text) {
  const el = document.createElement(tag);
  el.className = 'res-' + cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

function svg(tag, attrs, text) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  if (text !== undefined) el.textContent = text;
  return el;
}

function fmt(v, digits = 4) {
  const magnitude = Math.abs(v);
  if (magnitude && (magnitude < .001 || magnitude >= 1e5)) return v.toExponential(2);
  return String(Number(v.toPrecision(digits)));
}

function chamberDetails(c, summary, period) {
  const b = c.two_port;
  const dialog = html('dialog', 'chamber');
  const title = html('h2', 'balance-title', c.node + ' · 容积与输运');
  title.id = 'chamber-balance-title';
  dialog.setAttribute('aria-labelledby', title.id);
  const close = html('button', 'balance-close', '关闭');
  close.type = 'button';
  close.onclick = () => dialog.close();
  const head = html('div', 'balance-head');
  head.append(title, close);
  const label = (value, units = ' mL') => fmt(value, 6) + units;
  const signed = value => (value > 0 ? '+' : '') + label(value);
  const ms = value => label(1000 * value, ' ms');
  const high = c.volume_max_time_s, low = c.volume_min_time_s;
  const wraps = high > low;
  const interval = ms(high) + ' → ' + (wraps ? ms(period) + '，0 → ' : '') + ms(low);
  const text = html('p', 'balance-note', '第 ' + summary.cycles + ' 拍 · ' +
    (summary.converged ? '达到周期判据' : '未收敛，保留首尾差') + ' · 每拍 ' +
    Math.round(period / summary.dt_s) + (summary.rk4_substeps ?
      ' 个输出间隔，每个间隔 ' + summary.rk4_substeps + ' 个 RK4 子步' : ' 步'));
  const legend = html('div', 'balance-legend');
  legend.append(html('strong','balance-key','最大容积至最小容积'), html('span','balance-time',interval));
  const track = html('div','balance-track');
  track.setAttribute('aria-hidden','true');
  for (const [a,z] of (wraps ? [[0,low],[high,period]] : [[high,low]])) {
    const segment = html('i','balance-segment');
    segment.style.left = 100*a/period + '%';
    segment.style.width = 100*(z-a)/period + '%';
    track.append(segment);
  }
  const list = html('dl','balance-list');
  function row(key,value,kind='') {
    const line = html('div','balance-row');
    if (kind) line.classList.add('res-balance-'+kind);
    line.append(html('dt','balance-item',key),html('dd','balance-value',value));
    list.append(line);
  }
  row('容积跨度', label(c.volume_span_ml));
  row('全拍出口净量 · ' + b.outlet, label(b.outlet_net_ml));
  row('跨度 − 出口净量', label(b.span_minus_net_ml),'total');
  row('高亮时段 · ' + b.inlet + ' 入口项', signed(b.inlet_term_ml),'in');
  row('其余时段 · ' + b.outlet + ' 出口项', signed(b.outlet_term_ml),'out');
  row('跨拍修正', signed(b.seam_ml));
  row('核算余差', label(b.residual_ml),'residual');
  const help = html('p','balance-note',
    '两项均取对应时段有符号输运量的相反数。正值表示该时段净逆流。跨拍时加上拍末减拍初的容积差。');
  const stats = html('p', 'balance-note',
    '最大容积 ' + label(c.volume_max_ml) + '，最小容积 ' + label(c.volume_min_ml) +
    '。路径功 ' + label(c.path_work_j,' J') +
    (Number.isFinite(c.closure_correction_j) ? '，直线闭合修正 ' + label(c.closure_correction_j,' J') : '') + '。');
  const download = html('a','balance-save','下载心腔数据 JSON');
  const file = new Blob([JSON.stringify({cycles:summary.cycles, converged:summary.converged,
    period_s:period, dt_s:summary.dt_s, basis:summary.pressure_volume.basis,
    closure:summary.pressure_volume.closure, chamber:c}, null, 2)], {type:'application/json'});
  download.href = URL.createObjectURL(file);
  download.download = 'EONCardio0D-chamber.json';
  dialog.onclose = () => { URL.revokeObjectURL(download.href); dialog.remove(); };
  dialog.append(head,text,legend,track,list,help,stats,download);
  document.body.append(dialog);
  dialog.showModal();
}

function summaryRow(s, hr, chamber = null, transfer = null) {
  const bar = html('div', 'metrics');
  function add(label, value, units, cls = '') {
    const cell = html('div', 'metric');
    const number = html('strong', 'number', value);
    if (cls) number.classList.add('res-' + cls);
    number.append(html('small', 'unit', units));
    cell.append(html('span', 'caption', label), number);
    bar.append(cell);
    return cell;
  }
  const status = add('第 ' + s.cycles + ' 拍', s.converged ? '已收敛' : '未收敛', '',
                     s.converged ? 'ok' : 'warn');
  status.title = (s.converged ? '达到周期判据' : '已达到心搏上限，显示最后一拍') +
    ' · 周期误差 ' + fmt(s.beat_error) + (s.beat_error_channel ? ' · ' + s.beat_error_channel : '');
  if (transfer) {
    bar.classList.add('res-pv-metrics');
    if (!transfer.prescribed) {
      add('支路均流',fmt(transfer.net_ml*hr/60,6),'mL/s').title=transfer.branch+' · 末拍积分除以周期';
      add('净输运',fmt(transfer.net_ml,6),'mL');
      add('正向输运',fmt(transfer.forward_ml,6),'mL');
      add('反向输运',fmt(transfer.reverse_ml,6),'mL');
      const loss=s.energy?.branches.find(e=>e.branch===transfer.branch)?.hydraulic_loss_j;
      if (Number.isFinite(loss))
        add('支路耗散',fmt(1000*loss,5),'mJ').title='整条支路在末拍的水力损失，含串联阻力。';
      return bar;
    }
    for (const [k,label] of [['forward_ml','正向输运'],['reverse_ml','反向输运'],['net_ml','净输运']]) {
      add(label,fmt(transfer[k],6),'mL').title=transfer.branch+' · 末拍积分。输入波形对应 '+
        fmt(transfer.prescribed[k],7)+' mL。';
    }
    add('净量误差',fmt(transfer.net_error_ml),'mL').title=
      '末拍实际净输运量减去规定波形的线性分段积分。';
    add('boundary_net_ml' in s ? '最大平衡误差' : '最大容积漂移',fmt(s.volume_max_drift_ml),'mL');
    return bar;
  }
  if (chamber) {
    const c = chamber;
    bar.classList.add('res-pv-metrics');
    const closed = s.converged && Number.isFinite(c.loop_work_j);
    const work = add(closed ? '压容环功' : '路径功（未闭合）',
      fmt(closed ? c.loop_work_j : c.path_work_j), 'J', closed ? '' : 'warn');
    work.title = c.node + ' · 原始步长下按腔内压计算 −∫P dV，路径功 ' + fmt(c.path_work_j, 7) + ' J。' +
      (closed ? '首尾直线闭合修正 ' + fmt(c.closure_correction_j) + ' J。' : '未达到周期判据，保留开放轨迹。');
    add('容积跨度', fmt(c.volume_span_ml), 'mL').title =
      '原始采样最大容积减最小容积，包含拍初。反流时可能与瓣口净输运量不同。';
    if (c.two_port) {
      const b = c.two_port;
      add('出口净量',fmt(b.outlet_net_ml),'mL').title = b.outlet + ' · 全拍有符号积分';
      add('跨度 − 净量',fmt(b.span_minus_net_ml),'mL');
      const open = html('button','balance-open','查看分解');
      open.type = 'button';
      open.setAttribute('aria-haspopup','dialog');
      open.onclick = () => chamberDetails(c,s,60/hr);
      bar.append(open);
      return bar;
    }
    add('最大容积', fmt(c.volume_max_ml), 'mL');
    add('最小容积', fmt(c.volume_min_ml), 'mL');
    add('末拍容积变化', fmt(c.volume_change_ml), 'mL').title =
      '拍末减拍初，压力差 ' + fmt(c.pressure_change_mmhg) + ' mmHg';
    return bar;
  }
  const wk=s.diagnostics?.rcr_periodicity;
  if (wk) {
    const endpoint=add('入口末压绝对误差',fmt(wk.inlet_endpoint_abs_error_mmhg),'mmHg');
    endpoint.title='周期入口末压 '+fmt(wk.periodic_inlet_endpoint_mmhg)+' mmHg。';
    if (Number.isFinite(wk.endpoint_transient_mmhg) && Number.isFinite(wk.endpoint_numerical_error_mmhg))
      endpoint.title+='初值残留 '+fmt(wk.endpoint_transient_mmhg)+' mmHg，数值偏差 '+fmt(wk.endpoint_numerical_error_mmhg)+' mmHg。';
    add('时间常数 / 周期',fmt(wk.tau_over_period),'').title='τ = Rd × C = '+fmt(wk.tau_s)+' s';
  }
  if (Number.isFinite(s.CO_L_min)) add('心输出量', s.CO_L_min.toFixed(2), 'L/min');
  if (Number.isFinite(s.AV_ml_per_beat)) add('净搏出量', s.AV_ml_per_beat.toFixed(2), 'mL');
  if (Number.isFinite(s.P_AO_mean_mmHg)) add('平均主动脉压', s.P_AO_mean_mmHg.toFixed(1), 'mmHg');
  if (bar.childElementCount < 3 && Number.isFinite(hr)) add('心率', fmt(hr), 'bpm');
  if (bar.childElementCount < 4) add('时间步长', fmt(s.dt_s * 1000), 'ms');
  if ('boundary_net_ml' in s) add('累计净流入', fmt(s.boundary_net_ml), 'mL');
  add('boundary_net_ml' in s ? '最大平衡误差' : '最大容积漂移', fmt(s.volume_max_drift_ml), 'mL');
  return bar;
}

function extent(arrays) {
  let lo = Infinity, hi = -Infinity;
  for (const series of arrays) for (const v of series) {
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  const delta = hi - lo;
  if (delta < 1e-10 * Math.max(Math.abs(lo), 1) || !delta) {
    const d = Math.max(Math.abs(lo) * .05, 1e-6);
    return [lo - d, hi + d];
  }
  return [lo - delta * .045, hi + delta * .045];
}

function ticks([lo, hi], count) {
  const rough = (hi - lo) / count;
  const power = Math.pow(10, Math.floor(Math.log10(rough)));
  const step = [1, 2, 2.5, 5, 10].find(k => k * power >= rough) * power;
  const start = Math.ceil(lo / step - 1e-10);
  const n = Math.floor(hi / step + 1e-10) - start + 1;
  return Array.from({length: n}, (_, j) => (start+j)*step);
}

function graphView(container, series, xKey, lines, closure = null, paper = []) {
  const width = Math.floor(container.clientWidth), height = Math.floor(container.clientHeight);
  container.replaceChildren();
  if (width < 160 || height < 70) return;
  const time = series.phase_s, x = series[xKey], ys = lines.map(k => series[k]);
  const pv = xKey !== 'phase_s';
  const xRange = pv ? extent([x]) : [closure === null ? 0 : time[0], time[time.length-1]];
  const marks = paper.filter(([t]) => xRange[0] <= t && t <= xRange[1]);
  const yRange = extent([...ys,marks.map(m => m[1])]);
  const yTicks = ticks(yRange, Math.max(3, Math.min(8, Math.floor((height-36)/23))));
  const left = Math.max(47, ...yTicks.map(v => fmt(v).length*7 + 14));
  const top = 14, bottom = height - 23, right = width - (pv ? 43 : 30);
  const X = value => left + (right-left)*(value-xRange[0])/(xRange[1]-xRange[0]);
  const Y = value => bottom - (bottom-top)*(value-yRange[0])/(yRange[1]-yRange[0]);
  const label = lines.join('、') + ' · ' + (pv ? '压力容积环' : closure === null ? '末拍波形' : '主动脉瓣关闭局部');
  const chart = svg('svg', {width, height, role:'img', 'aria-label': label});
  container.append(chart);
  container.setAttribute('aria-label', label + '。按左右方向键查看采样点');
  for (const v of yTicks) {
    chart.append(svg('line', {x1:left, x2:right, y1:Y(v), y2:Y(v), class:'res-grid'}),
                 svg('text', {x:left-9, y:Y(v)+3, 'text-anchor':'end'}, fmt(v)));
  }
  for (const v of ticks(xRange, Math.max(3, Math.min(12, Math.floor((right-left)/60))))) {
    chart.append(svg('text', {x:X(v), y:height-6, 'text-anchor':'middle'}, fmt(v)));
  }
  chart.append(svg('text', {x:width-3, y:height-6, 'text-anchor':'end'}, pv ? 'mL' : 's'),
               svg('text', {x:left-9, y:10, 'text-anchor':'end'}, unit(lines[0])));
  if (closure !== null) {
    const cx = X(closure);
    chart.append(svg('line',{x1:cx, x2:cx, y1:top, y2:bottom, class:'res-seat'}),
                 svg('text',{x:cx, y:10, 'text-anchor':'middle'}, fmt(closure*1000,6)+' ms'));
  }
  ys.forEach((values, j) => {
    const d = values.map((v,i) => (i ? 'L' : 'M') + X(x[i]).toFixed(2) + ' ' + Y(v).toFixed(2)).join(' ');
    chart.append(svg('path', {d, class:'res-trace res-color'+j, fill:'none'}));
  });
  for (const [t,p] of marks) {
    const dot = svg('circle',{cx:X(t),cy:Y(p),r:3.3,class:'res-paper'});
    dot.append(svg('title',{},'图 2a 估读 · '+fmt(t*1000,4)+' ms · '+fmt(p,4)+' mmHg'));
    chart.append(dot);
  }
  const traces = ys.map((values,j)=>({name:lines[j],p:Array.from(values,(v,i)=>[x[i],v])}));
  if(marks.length) traces.push({name:"图 2a 估读",p:marks.map(([t,p])=>[t,p]),discrete:true});
  if(closure!==null) traces.push({name:"关闭时刻 "+fmt(closure*1000,6)+" ms",p:yRange.map(v=>[closure,v])});
  attachPlot(chart,{title:label,xlabel:pv?"容积 (mL)":"时间 (s)",ylabel:unit(lines[0]),series:traces},container.previousElementSibling);
  const marker = svg('g', {visibility:'hidden'});
  const guide = svg('line', {y1:top,y2:bottom,class:'res-guide'});
  const points = lines.map((_,j) => svg('circle', {r:4,class:'res-point res-color'+j}));
  marker.append(guide, ...points);
  chart.append(marker);
  const tip = html('div', 'tip');
  tip.hidden = true;
  const phase = html('div', 'time');
  const values = (pv ? [xKey, ...lines] : lines).map(() => html('div', 'value'));
  tip.append(phase, ...values);
  container.append(tip);
  let cursor = -1;
  function show(i) {
    cursor = i;
    const px = X(x[i]);
    guide.setAttribute('x1', px);
    guide.setAttribute('x2', px);
    points.forEach((dot,j) => {
      dot.setAttribute('cx', px);
      dot.setAttribute('cy', Y(ys[j][i]));
    });
    phase.textContent = fmt(time[i]*1000,6) + ' ms';
    (pv ? [xKey, ...lines] : lines).forEach((key,j) => {
      values[j].textContent = key + '   ' + fmt(series[key][i],6) + ' ' + unit(key);
    });
    marker.setAttribute('visibility', 'visible');
    tip.hidden = false;
    const w = tip.offsetWidth;
    tip.style.left = Math.max(0, px+w+16 > width ? px-w-12 : px+12) + 'px';
  }
  function hide() {
    marker.setAttribute('visibility','hidden');
    tip.hidden = true;
  }
  container.onpointermove = e => {
    const r = chart.getBoundingClientRect();
    const px = e.clientX-r.left, py = e.clientY-r.top;
    if (px < left-6 || px > right+6) return hide();
    let best = 0, min = Infinity;
    for (let i=0; i<x.length; i++) {
      // In the PV plane both coordinates are required to select the right limb.
      const d = (X(x[i])-px)**2 + (pv ? (Y(ys[0][i])-py)**2 : 0);
      if (d < min) { min = d; best = i; }
    }
    show(best);
  };
  container.onpointerleave = container.onblur = hide;
  container.onkeydown = e => {
    if (e.key === 'Escape') return hide();
    if (!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    show(Math.max(0,Math.min(x.length-1, cursor + (e.key==='ArrowLeft' ? -1 : 1))));
  };
}

/** Mount a complete run. A later call replaces the previous view and observer. */
export function renderResults(el, result, graph, applyInitial) {
  previous.get(el)?.disconnect();
  const {summary, series, csv} = result;
  const noVolume = new Set(graph.nodes.filter(n => ['Junction','Pressure'].includes(n.data.type))
    .map(n => 'V_' + n.data.name));
  const keys = Object.keys(series).filter(k => k !== 'phase_s' && !noVolume.has(k));
  const pressure = keys.filter(k => k.startsWith('P_') && keys.includes('V_'+k.slice(2)));
  const panel = html('section','panel');
  const tools = html('div','tools');
  const plot = html('div','plot');
  plot.tabIndex = 0;
  const metrics=summaryRow(summary, graph.settings.hr);
  const transfers=new Map();
  const stenosis=graph.nodes.find(n=>n.data.type==='Stenosis')?.data.name;
  const arterial=stenosis && (stenosis.startsWith('Q_') ? stenosis : 'Q_'+stenosis);
  const coronary=graph.nodes.some(n=>n.data.type==='CoronaryLayer');
  for (const record of summary.diagnostics?.branch_transport ?? []) if (record.prescribed || stenosis || coronary) {
    const key=record.branch.startsWith('Q_') ? record.branch : 'Q_'+record.branch;
    transfers.set(key,record);
    transfers.set('Mean_'+key,record);
  }
  const wk=summary.diagnostics?.rcr_periodicity;
  if (wk && applyInitial && wk.periodic_volume_at_zero_ml>=0) {
    const storage=graph.nodes.find(n=>n.data.type==='RCR' && n.data.name===wk.storage);
    const volume=wk.periodic_volume_at_zero_ml;
    if (storage && Number.isFinite(volume)) {
      const applied=storage.data.Vinit===volume;
      const action=html('button','initialize',applied?'已用周期初值':'采用周期初值并重算');
      action.type='button';
      action.disabled=applied;
      action.title=wk.storage+' 的 Vinit 设为 '+fmt(volume,8)+' mL，使用线性 RCR 连续方程的周期解，可撤销';
      action.onclick=()=>applyInitial(storage,volume);
      // Keep the action near the error even when the metrics scroll.
      metrics.insertBefore(action,metrics.children[2]);
    }
  }
  panel.append(metrics, tools, plot);
  el.replaceChildren(panel);
  const modes = html('div','modes');
  const wave = html('button','mode','波形');
  const loop = html('button','mode','P–V 环');
  wave.type = loop.type = 'button';
  loop.disabled = !pressure.length;
  modes.append(wave, loop);
  tools.append(modes);
  function picker(cls, title) {
    const box = html('label','picker');
    box.append(html('i','dot res-color'+cls));
    const field = html('select','select');
    field.setAttribute('aria-label', title);
    box.append(field);
    tools.append(box);
    return field;
  }
  const primary = picker(0,'主变量'), second = picker(1,'同单位对照变量');
  const chamber = picker(0,'压力容积环节点');
  const link = html('a','download','下载 CSV');
  link.title = '下载完整分辨率末拍数据';
  link.download = 'EONCardio0D.csv';
  const icon = svg('svg', {width:14,height:14,viewBox:'0 0 16 16',fill:'none',stroke:'currentColor','stroke-width':1.6,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'});
  icon.append(svg('path',{d:'M8 1.5v8m-3-3 3 3 3-3M2 10.5v3h12v-3'}));
  link.prepend(icon);
  if (typeof csv === 'string' && csv.startsWith('/api/results/') && !csv.includes('..')) {
    link.href = csv;
    tools.append(link);
  }
  for (const [, group] of groups) {
    const groupKeys = keys.filter(k => meta(k)[1]===group);
    if (!groupKeys.length) continue;
    const optgroup = document.createElement('optgroup');
    optgroup.label = group;
    for (const key of groupKeys) optgroup.append(new Option(key, key));
    primary.append(optgroup);
  }
  for (const key of pressure) chamber.append(new Option(key.slice(2),key));
  // Open right-heart examples start with a constant RA boundary. Show
  // ventricular and arterial waveforms first, retaining RA in the picker.
  const ventricle = ['P_LV','P_RV'].find(k=>pressure.includes(k));
  if (ventricle) chamber.value = primary.value = ventricle;
  else if (transfers.size) primary.value = transfers.keys().next().value;
  if (arterial && keys.includes(arterial)) primary.value = arterial;
  function refreshCompare() {
    const old = second.value;
    second.replaceChildren(new Option('无对照',''));
    const compatible = keys.filter(k => k !== primary.value && unit(k)===unit(primary.value));
    for (const key of compatible) second.append(new Option(key, key));
    if (compatible.includes(old)) second.value = old;
    second.disabled = !compatible.length;
  }
  refreshCompare();
  if (primary.value==='P_LV' && keys.includes('P_AO')) second.value = 'P_AO';
  else if (primary.value==='P_LV' && keys.includes('P_AR_SYS')) second.value = 'P_AR_SYS';
  else if (primary.value==='P_LV' && keys.includes('P_SA')) second.value = 'P_SA';
  if (primary.value==='P_RV' && keys.includes('P_PA')) second.value = 'P_PA';
  const detail = result.closure;
  const zoom = html('button','mode','关瓣放大');
  zoom.type = 'button';
  zoom.title = '主动脉瓣完全关闭前 30 ms 至后 100 ms，保留每个计算点';
  const localKeys = ['P_AO','P_SA'];
  const legend = html('div','local');
  for (const [j,text] of ['主动脉窦 P_AO','体动脉 P_SA'].entries()) {
    const item = html('span','local-key',text);
    item.prepend(html('i','dot res-color'+j));
    legend.append(item);
  }
  if (detail) {
    if (detail.paper?.length) {
      const ref = html('span','local-key','图 2a 估读');
      ref.prepend(html('i','paper-dot'));
      legend.append(ref);
    }
    modes.append(zoom);
    tools.insertBefore(legend,primary.parentElement);
  }
  let pv = false, local = false;
  let activeMetrics = metrics, activeRecord = null;
  function draw() {
    wave.setAttribute('aria-pressed', String(!pv && !local));
    zoom.setAttribute('aria-pressed',String(local));
    legend.hidden = !local;
    loop.setAttribute('aria-pressed', String(pv));
    primary.parentElement.hidden = second.parentElement.hidden = pv || local;
    chamber.parentElement.hidden = !pv;
    second.parentElement.classList.toggle('res-empty',!second.value);
    const selected = pv ? summary.pressure_volume?.chambers?.find(c => c.node === chamber.value.slice(2)) : null;
    const transfer = !pv && !local ? transfers.get(primary.value) : null;
    const record = selected || transfer || null;
    if (activeRecord !== record) {
      const row = record ? summaryRow(summary, graph.settings.hr, selected, transfer) : metrics;
      if (row !== activeMetrics) activeMetrics.replaceWith(row);
      activeMetrics = row;
      activeRecord = record;
    }
    if (local) return graphView(plot,detail.series,'phase_s',localKeys,detail.time,detail.paper);
    if (selected) {
      // Show the actual starting point. Do not invent a time interval to
      // close the curve or derive work from a decimated preview.
      const p = chamber.value, v = 'V_' + selected.node;
      const path = {phase_s:[0, ...series.phase_s], [p]:[selected.start_pressure_mmhg, ...series[p]],
                    [v]:[selected.start_volume_ml, ...series[v]]};
      return graphView(plot,path,v,[p]);
    }
    const keys = pv ? [chamber.value] : [primary.value,second.value].filter(Boolean);
    graphView(plot,series,pv ? 'V_'+chamber.value.slice(2) : 'phase_s',keys);
  }
  wave.onclick = () => { local = false; pv = false; draw(); };
  loop.onclick = () => { local = false; pv = true; draw(); };
  zoom.onclick = () => { local = true; pv = false; draw(); };
  primary.onchange = () => { refreshCompare(); draw(); };
  chamber.onchange = second.onchange = draw;
  const observer = new ResizeObserver(draw);
  observer.observe(plot);
  previous.set(el, observer);
  draw();
  return () => observer.disconnect();
}
