import {modelReference} from "./model_reference.js";
import {slots,slotName} from './channels.js';
import {badge, nameOf, esc, icon} from './icons.js';
import {ventricles, outlets} from './model.js';

// Optional values use the same defaults as Config, Node and Branch in cardio.hpp.
const solverDefaults = {
  title:'', integrator:'backward_euler', steps_per_cycle:800, rk4_substeps:1, min_cycles:2,
  max_cycles:80, stable_cycles:1, tol:1e-5, cycle_norm:'peak', leaflet_contact:'end_step'
};
const resistance = 'mmHg·s/mL';
const fields = {
  name:['模块名称'], from:['入口名称'], title:['模型标题'],
  hr:['心率','bpm'], steps_per_cycle:['每拍步数','步'], min_cycles:['最少心搏','拍'],
  rk4_substeps:['每步细分','次'],
  max_cycles:['最多心搏','拍'], stable_cycles:['连续达标','拍'], tol:['收敛容差'],
  R:['阻力',resistance], Rp:['近端阻力',resistance], Rd:['远端阻力',resistance],
  K:['二次损失','mmHg·s²/mL²'], C:['顺应性','mL/mmHg'], L:['惯性','mmHg·s²/mL'],
  V0:['零压容积','mL'], Vinit:['初始容积','mL'], P:['规定压力','mmHg'], Pext:['外压','mmHg'], Qinit:['初始流量','mL/s'], Qsource:['外部供流','mL/s'],
  Pactive:['主动压幅值','mmHg'], beta:['顺应性衰减系数','1/mmHg'],
  length_m:['长度','m'], radius_m:['半径','m'], wall_m:['壁厚','m'], young_pa:['弹性模量','Pa'],
  diameter_m:['上游直径','m'], diameter_reduction:['直径减少比例'],
  R_series:['串联阻力',resistance], R_source:['源内阻',resistance],
  viscosity_pa_s:['血液黏度','Pa·s'], density_kg_m3:['血液密度','kg/m³'],
  Pref:['参考跨壁压','mmHg'], Pinit:['初始内压','mmHg'],
  Ep:['基础弹性','mmHg/mL'], Ea:['主动幅值','mmHg/mL'], S:['黏性阻力',resistance],
  Slope:['黏性斜率','s/mL'], start:['起始时刻','s'], rise:['上升时间','s'], fall:['回落时间','s'],
  tau1:['收缩时标','s'], tau2:['舒张时标','s'], m1:['上升指数'], m2:['下降指数'],
  Ks:['源阻系数','s/mL'], kappa:['间隔系数'], muAV:['房室平面','g·cm⁻⁷·s⁻¹'],
  Kpc:['压力系数','mmHg'], Vpc0:['参考容积','mL'], Phi:['容积尺度','mL'], Vextra:['附加容积','mL'],
  Amax:['最大面积','cm²'], Amin:['最小面积','cm²'], length:['有效长度','cm'], rho:['血液密度','g/cm³'],
  Kvo:['开放系数','CGS'], Kvc:['关闭系数','CGS'], zeta0:['初始开度'],
  R0:['参考阻力',resistance], Ptm0:['参考跨壁压','mmHg'], Pzf:['零流量压','mmHg'],
  depth:['相对深度'], alpha:['挤压系数','mL'],
  C1:['动脉顺应性','mL/mmHg'], C2:['静脉顺应性','mL/mmHg'],
  V1:['动脉容积','mL'], V2:['静脉容积','mL'],
  R1:['入口阻力',resistance], Rm:['中间阻力',resistance], R2:['出口阻力',resistance],
  Ptm1:['动脉跨壁压','mmHg'], Ptm2:['静脉跨壁压','mmHg'],
  CQ:['流量系数','mL/(s·√mmHg)'], Kp:['压差系数','1/(mmHg·s²)'],
  Kf:['阻尼系数','1/s'], Kb:['流动系数','1/(mL·s)'], Kv:['涡流系数','1/(mL·s)'],
  min_deg:['最小开角','°'], max_deg:['最大开角','°'], ref_deg:['参考开角','°'],
  mass:['质量','kg'], area:['面积','m²'], Ke:['刚度','N/m'],
  Ksta:['心房耦合','N·mL/mmHg'], Kstv:['心室耦合','N·mL/mmHg']
};
const choices = {
  compression:['外压来源',{heart:'四腔耦合',ventricle:'独立心室'}],
  resistance:['阻力模型',{volume:'随容积变化',fixed:'固定阻力'}],
  wall:['灌注区域', {LV:'左室游离壁', RV:'右室游离壁', septum:'室间隔'}],
  activation:['激活函数', {liang_atrium:'Liang 心房', liang_ventricle:'Liang 心室', cosine:'余弦脉冲', two_hill:'独立双 Hill', mynard:'Mynard 双 Hill'}],
  integrator:['积分器', {backward_euler:'后向欧拉', rk4:'四阶 Runge–Kutta'}],
  cycle_norm:['周期误差', {peak:'最大归一化误差', relative_l2:'相对 L₂ 误差'}],
  leaflet_contact:['瓣叶限位', {end_step:'整步结束时', bounded:'含中间阶段'}]
};
const short = v => String(Number(v.toPrecision(4)));
const note = text => `<div class="in-note">${esc(text)}</div>`;

// Figure preview shows free-wall elastance only. The septum, AV plane,
// source resistance and pericardium enter the pressure solve at run time.
function hillPulse(m, T) {
  const {tau1,tau2,m1,m2} = m;
  if (![tau1,tau2,m1,m2].every(v=>Number.isFinite(v)&&v>0)) return null;
  const up = x=>1/(1+Math.pow(tau1/x,m1));
  const down = x=>1/(1+Math.pow(x/tau2,m2));
  const weight = x=>up(x)*down(x);
  let lo=0, hi=T;
  for (let i=0; i<54; ++i) {
    const mid=(lo+hi)/2;
    if (m1*(1-up(mid)) > m2*(1-down(mid))) lo=mid;
    else hi=mid;
  }
  const peak = weight(hi);
  return peak>0 ? {time:hi, pulse:x=>weight(x)/peak} : null;
}

// One complete period of Network::elastance in src/network.cpp (seconds).
function preview(m, hr) {
  const T = 60/hr, {activation, Ep, Ea, start, rise, fall} = m;
  const tv = .714*(-.33*T*T + .69*T + .029), ta = .6*tv;
  const tau = (30.2*Math.exp(-hr/81.2) + 31.4)*.001;
  const cosine = activation === 'cosine';
  if (!(T > 0 && Number.isFinite(T) && Ep > 0 && Ea >= 0 && Number.isFinite(Ep+Ea)))
    return note('请检查心率与弹性参数');
  if (cosine && !(start >= 0 && start < T && rise > 0 && fall > 0 && rise + fall <= T))
    return note('起始时刻须在周期内，上升和回落时间之和不能超过周期');
  const useHill = ['two_hill','mynard'].includes(activation);
  const hill = useHill ? hillPulse(m,T) : null;
  if (useHill && (!hill || !(start>=0 && start<T)))
    return note('请检查起始时刻、时标与指数');
  if (!hill && !cosine && !(tv > 0 && tv < T && 2*ta < T && ta+.05 < T))
    return note('当前心率不适用 Liang 激活函数');

  function pulse(x) {
    if (hill) return hill.pulse(x < start ? x+T-start : x-start);
    if (cosine) {
      const a = x < start ? x + (T-start) : x-start;
      if (a < rise) return .5*(1-Math.cos(Math.PI*a/rise));
      return a < rise+fall ? .5*(1+Math.cos(Math.PI*(a-rise)/fall)) : 0;
    }
    if (activation === 'liang_atrium') {
      let a = x - (T-ta-.05);
      if (a < 0) a += T;
      return a < 2*ta ? .5*(1-Math.cos(Math.PI*a/ta)) : 0;
    }
    if (x > tv) return Math.exp(-(x-tv)/tau);
    const angle = Math.PI*x/tv;
    return .5*(1-Math.cos(angle)) + Math.exp(-(T-tv)/tau)*Math.cos(angle/2);
  }

  const times = Array.from({length:201}, (_, i) => i/200*T);
  // Include the breakpoints even if a narrow pulse falls between pixels.
  if (hill) times.push(start, (start+hill.time)%T);
  else if (cosine) times.push(start, (start+rise)%T, (start+rise+fall)%T);
  else times.push(activation === 'liang_atrium' ? T-.05 : tv);
  const values = times.sort((a,b) => a-b).map(t => Ep + Ea*pulse(t%T));
  const top = Math.max(...values);
  const points = values.map((e,i) => (41+191*(times[i]/T)).toFixed(2)+','+(65-55*(e/top)).toFixed(2)).join(' ');
  return `<div class="in-preview">
    <div class="in-legend"><strong>${activation==='mynard'?'自由壁弹性':'时变弹性'} E(t)</strong><span>mmHg/mL</span></div>
    <svg viewBox="0 0 238 84" role="img" aria-label="一个心动周期内的心腔弹性">
      <path d="M41 10H232 M41 37.5H232 M41 65H232" stroke="#e4eaf1" stroke-dasharray="3 3"/>
      <polygon points="41,65 ${points} 232,65" fill="#e34b67" fill-opacity=".08"/>
      <polyline points="${points}" fill="none" stroke="#e34b67" stroke-width="2" stroke-linejoin="round"/>
      <text x="34" y="13" text-anchor="end">${short(top)}</text><text x="34" y="68" text-anchor="end">0</text>
      <text x="41" y="81">0</text><text x="232" y="81" text-anchor="end">${short(T)} s</text>
    </svg></div>`;
}

export function renderInspector(el, graph, id, onChange) {
  const settings = id === null;
  let data = settings ? graph.settings : graph.nodes.find(n => n.id === id)?.data;
  if (!data) { el.replaceChildren(); return; }
  const t = data.type, hr = graph.settings.hr;
  const defaults = settings ? solverDefaults : {V0:0, Pext:0, S:0, Slope:0, K:0, Qinit:0, Qsource:0, Pactive:0, beta:0};
  if (t === 'Valve') defaults.L = 0;
  if (t === 'Leaflet') defaults.min_deg = 0;
  if (t === 'MynardValve') defaults.zeta0 = 0;
  if (t === 'UniformVessel') defaults.Pref = 0;
  if (t === 'Stenosis') defaults.R_series = 0;
  if (t === 'CoronaryLayer') Object.assign(defaults,{
    compression:'ventricle' in data ? 'ventricle' : 'heart', resistance:'volume', outlet:''
  });
  const current = key => data[key] ?? defaults[key];
  const parts = [];
  function section(title, keys, suffix = '') {
    const heading = title ? `<h3 class="in-heading">${title}</h3>` : '';
    parts.push(`<div class="in-section">${heading}${keys.map(field).join('')}${suffix}</div>`);
  }
  function field(key) {
    const raw = current(key);
    if (['heart','ventricle','outlet'].includes(key)) {
      const candidates = key==='outlet' ? outlets(graph,data.ventricle) :
        key==='ventricle' ? ventricles(graph) : graph.nodes.filter(n=>n.data.type==='MynardHeart');
      const names = candidates.map(n=>n.data.name);
      const label = {heart:'关联心脏',ventricle:'驱动心室',outlet:'出口瓣'}[key];
      const options = [...new Set([raw,...names])].filter(Boolean).map(name=>
        `<option value="${esc(name)}" ${name===raw?'selected':''}>${esc(name)}${names.includes(name)?'':'（未连接）'}</option>`).join('');
      const none = key==='outlet' ? '<option value="">不扣源内阻</option>' : '';
      return `<label class="in-row"><span>${icon('pulse',13)} ${label}</span>
        <select class="in-select" name="${key}">${none}${options}</select></label>`;
    }
    if (choices[key]) {
      const [label, list] = choices[key];
      const options = Object.entries(list).map(([k,name]) =>
        `<option value="${k}" ${k === raw ? 'selected' : ''}>${name}</option>`).join('');
      return `<label class="in-row" title="${key}"><span>${label}</span>
        <select class="in-select" name="${key}">${options}</select></label>`;
    }
    const [label, unit] = key === 'Kf' && t === 'Diaphragm' ? ['阻尼系数','N·s/m'] : fields[key];
    const text = ['name','from','title'].includes(key);
    const symbol = !settings && !text ? `<small>${key.replaceAll('_','_<wbr>')}</small>` : '';
    const hint = key in defaults ? ' · 可选，清空后恢复默认值 '+defaults[key] : '';
    const type = text ? 'type="text"' : ['stable_cycles','rk4_substeps'].includes(key) ?
      'type="number" min="1" step="1"' : 'type="number" step="any"';
    return `<label class="in-row" title="${key}${esc(hint)}">
      <span>${label}${symbol}</span>
      <span class="in-control">
        <input class="in-input" ${type} name="${key}" value="${esc(raw ?? '')}" autocomplete="off"
          ${key === 'title' ? 'placeholder="未命名"' : ''}>
        ${unit ? `<span class="in-unit">${unit}</span>` : ''}
      </span></label>`;
  }

  function derived() {
    const T = 60/data.hr, dt = T/current('steps_per_cycle');
    const n = current('integrator')==='rk4' ? current('rk4_substeps') : 1;
    const cut = n>1 ? `<span>子步 <b>${short(dt*1000/n)} ms</b></span>` : '';
    return Number.isFinite(dt) && dt > 0 ?
      `<div class="in-derived"><span>周期 <b>${short(T)} s</b></span><span>输出间隔 <b>${short(dt*1000)} ms</b></span>${cut}</div>` : '';
  }
  function throat() {
    const ratio=1-data.diameter_reduction;
    if (!(ratio>0 && ratio<1 && data.diameter_m>0)) return note('请填写正直径和大于 0、小于 1 的缩径比例。');
    return `<div class="in-derived"><span>喉部直径 <b>${short(1000*data.diameter_m*ratio)} mm</b></span>
      <span>剩余截面积 <b>${short(100*ratio*ratio)}%</b></span></div>`;
  }
  if (settings) {
    section('时间离散', ['title','hr','steps_per_cycle'],
      '<div class="in-timing">'+derived()+'</div>');
    const methods = ['integrator'];
    if (current('integrator') === 'rk4') methods.push('rk4_substeps','leaflet_contact');
    section('数值方法', methods, current('integrator')==='rk4' ?
      note('细分增加每个输出间隔内的 RK4 积分次数。周期判据和压容环沿用输出网格，支路输运量按内部阶段累计。') : '');
    section('周期收敛', ['min_cycles','max_cycles','stable_cycles','cycle_norm','tol'],
      note('从第 2 拍开始比较。误差低于容差时累计，未达标时清零。连续达标且达到最少心搏数后停止。'));
  } else {
    const combined = ['RC','RCL','RLC','UniformVessel'].includes(t);
    const header = `<div class="in-heading-row">${badge(t)}
        <strong>${esc(graph.nodes.find(n=>n.id===id)?.displayName||nameOf(data))}</strong><span class="in-kind">${esc(t)}</span></div>`;
    parts.push(header);
    section('', combined ? ['name','from'] : ['name']);
    if (t === 'Chamber') {
      const keys = ['activation','Ep','Ea'];
      if (data.activation === 'cosine') keys.push('start','rise','fall','Pactive');
      if (['two_hill','mynard'].includes(data.activation)) keys.push('start','tau1','tau2','m1','m2');
      section('心腔弹性', keys, '<div class="in-pulse">'+preview(data,hr)+'</div>');
      if (data.activation === 'mynard') {
        section('容积与源阻', ['Vinit','V0','Ks']);
        section('间隔与房室平面', ['kappa','muAV'],
          note('图中仅显示自由壁弹性。心室的 muAV 应为零。请连接到四腔耦合模块的对应端口。'));
      } else {
        section('容积与外压', ['Vinit','V0','Pext']);
        section('黏性参数', ['S','Slope'], note('黏性压差 = (S + Slope × P) × dV/dt。RK4 每个子步联立求压。两项为零时关闭黏性。'));
      }
    } else if (t === 'MynardHeart') {
      const rows = slots(t).map((slot,i) => {
        const edge = graph.edges.find(e=>e.to===id && e.port===i+1);
        const name = graph.nodes.find(n=>n.id===edge?.from)?.data.name ?? '未连接';
        return `<div class="in-derived in-pair"><span>${slotName(i+1,t)} · ${slot.toUpperCase()}</span><b>${esc(name)}</b></div>`;
      });
      section('四腔力学连接', [], rows.join('') +
        note('四腔共用心包压力。左右心房和左右心室分别通过间隔相互作用，房室平面运动影响同侧心房。每个菱形端口只接一次。'));
      section('心包约束', ['Kpc','Vpc0','Phi','Vextra'],
        note('附加容积为心肌与心包液的体积总和。开度、心包压等波形可在仿真结果中选择。'));
    } else if (t === 'MynardValve') {
      section('有效瓣口', ['Amax','Amin','length','rho']);
      section('开启与关闭', ['Kvo','Kvc','zeta0','Qinit'],
        note('系数使用 CGS 单位。初始开度为 0 至 1，初始有效面积为零时流量应为零。'));
    } else if (t === 'CoronaryLayer') {
      const single='ventricle' in data;
      const source=single ? ['ventricle','outlet',...(data.outlet?['R_source']:[])] : ['heart','wall'];
      section('心肌外压', ['compression',...source,'depth','alpha'], single ?
        note('以心室压力和时变弹性驱动。指定出口瓣后，源内阻须大于零，且不超过该瓣的总阻力。') :
        note('按名称关联四腔耦合模块，无需额外力学连线。相对深度取 0 至 1。'));
      section('血流阻力', ['resistance','R1','Rm','R2']);
      section('动脉侧', ['C1','V1','Ptm1']);
      section('静脉侧', ['C2','V2','Ptm2']);
    } else if (t === 'Bed') {
      section('微循环', ['R0','Ptm0','Pzf','Pext'],
        note('参考跨壁压须大于零流量压。微血管床由入口、出口压力共同驱动。'));
    } else if (t === 'Stenosis') {
      section('局部狭窄', ['diameter_m','diameter_reduction','length_m'],
        '<div class="in-throat">'+throat()+'</div>'+
        note('75% 缩径填 0.75。长度取狭窄段有效长度。几何假设会影响流量，改变缩径后请用更细的步长复核。'));
      section('流体与初值', ['density_kg_m3','viscosity_pa_s','R_series','Qinit'],
        note('串联阻力另计，例如近端特性阻抗。强狭窄下可在数值方法中增大每步细分。'));
    } else if (t === 'UniformVessel') {
      section('几何与管壁', ['length_m','radius_m','wall_m','young_pa','Pref'],
        note('几何长度用米表示。请填写参考跨壁压下的半径。'));
      section('流体与初值', ['density_kg_m3','viscosity_pa_s','Pinit','Pext','Qinit']);
    } else if (t === 'Pressure') {
      section('边界条件', ['P'], note('压力边界可供血或排血，不储血。容积平衡计算将扣除边界净流入量。'));
    } else if (t === 'Junction') {
      section('流量边界', ['Qsource'], note('正值为流入，负值为流出。取零时为普通分叉。节点不储血，各端压力相等。'));
    } else if (t === 'FlowSource') {
      parts.push(note('在下方设置一拍流量。两端可接储腔、心腔或定压边界。运行后选择这条支路的流量，可核对正向量、反向量和净量。'));
    } else if (t === 'Diaphragm') {
      const endpoint = port => {
        const edge = graph.edges.find(e=>e.to===id && e.port===port);
        return esc(graph.nodes.find(n=>n.id===edge?.from)?.data.name ?? '未连接');
      };
      section('房室力学耦合', [], `<div class="in-derived in-pair">
        <span>心房 <b>${endpoint(1)}</b></span>⇄<span>心室 <b>${endpoint(2)}</b></span>
        </div>` + note('将心腔的菱形端口拖到“房”和“室”方口。双向虚线不输送血液。需使用 RK4。'));
      section('膈膜力学', ['mass','area','Ke','Kf']);
      section('耦合系数', ['Ksta','Kstv']);
    } else if (t === 'Leaflet' || t === 'Orifice') {
      section('孔口流动', ['CQ']);
      if (t === 'Leaflet') {
        section('瓣叶动力学', ['Kp','Kf','Kb','Kv']);
        section('开角限制', ['min_deg','max_deg','ref_deg'],
          note('最小开角默认为 0°，也是初始开角。设置非零下限可模拟瓣膜关闭不全。'));
      }
      parts.push(note('此瓣膜需使用 RK4 积分器。'));
    } else {
      const keys = t === 'RCR' ? ['Rp','C','Rd'] : [];
      if (t !== 'C' && t !== 'RCR') keys.push('R');
      if (combined || t === 'C') keys.push('C');
      if (t === 'C') keys.push('beta');
      const inertia = ['RL','RCL','RLC','Valve'].includes(t);
      if (inertia) keys.push('L');
      if (t !== 'C' && t !== 'RCR') keys.push('K');
      section(t === 'Valve' ? '瓣膜参数' : '血管参数', keys);
      const state = keys.includes('C') ? ['Vinit','V0','Pext'] : [];
      if (inertia) state.push('Qinit');
      if (state.length) section('初值与边界', state);
      if (t === 'Valve') parts.push(note('L 为零时，初始流量须为零。RK4 对惯性瓣膜限制反向流量，须用细步长核对关闭时刻。'));
    }
  }
  const panel = document.createElement('div');
  panel.className = 'in-panel';
  if (['UniformVessel','Stenosis','CoronaryLayer'].includes(t)) panel.classList.add('in-vessel');
  panel.innerHTML = parts.join('');
  if(!settings) panel.querySelector('.in-heading-row').after(modelReference(t));
  el.replaceChildren(panel);
  panel.addEventListener('change', event => {
    const input = event.target;
    const key = input.name, raw = input.value.trim(), next = {...data};
    if (!raw && key in defaults && !input.validity.badInput) delete next[key];
    else if (!raw || (input.type === 'number' && !Number.isFinite(input.valueAsNumber))) {
      input.value = current(key) ?? '';
      return;
    } else next[key] = input.type === 'number' ? input.valueAsNumber : raw;
    if (key === 'activation' && raw !== data.activation) {
      delete next.Pactive;
      if (['two_hill','mynard'].includes(data.activation))
        for (const k of ['start','tau1','tau2','m1','m2','Ks','kappa','muAV']) delete next[k];
      if (raw === 'two_hill') {
        delete next.rise;
        delete next.fall;
        const period = 60/hr;
        Object.assign(next, {start:0, tau1:.269*period, tau2:.452*period, m1:1.32, m2:27.4});
      } else if (raw === 'mynard') {
        for (const k of ['Pext','S','Slope','rise','fall']) delete next[k];
        const edge = graph.edges.find(e=>e.from===id &&
          graph.nodes.some(n=>n.id===e.to && n.data.type==='MynardHeart'));
        const slot = edge ? slots('MynardHeart')[edge.port-1] : data.name.toLowerCase();
        const atrium = ['la','ra'].includes(slot) || (!edge && data.activation==='liang_atrium' && !['lv','rv'].includes(slot));
        const right = slot==='ra' || slot==='rv';
        // Keep user-entered volumes and elastances. Use the corrected 2016 muAV values.
        Object.assign(next, atrium ?
          {start:Math.min(.65,.8125*60/hr),tau1:.042,tau2:.138,m1:1.99,m2:11.2,
           Ks:right ? .0005:.00025,kappa:2,muAV:right ? .05:.033} :
          {start:0,tau1:.215,tau2:.362,m1:1.32,m2:21.9,Ks:right ? .001:.0005,kappa:6,muAV:0});
      } else if (raw === 'cosine') {
        const period = 60/hr;
        next.start = 0;
        next.rise = Number((period*.3).toPrecision(8));
        next.fall = Number((period*.15).toPrecision(8));
      } else {
        delete next.start;
        delete next.rise;
        delete next.fall;
      }
    }
    if (key === 'integrator' && raw !== 'rk4') {
      delete next.leaflet_contact;
      delete next.rk4_substeps;
    }
    if (key === 'compression') {
      for (const k of ['compression','heart','wall','ventricle','outlet','R_source']) delete next[k];
      if (raw==='ventricle') next.ventricle=ventricles(graph)[0]?.data.name ?? 'LV';
      else Object.assign(next,{heart:graph.nodes.find(n=>n.data.type==='MynardHeart')?.data.name ?? 'Heart',wall:'LV'});
    } else if (key==='ventricle' && raw!==data.ventricle) {
      delete next.outlet;
      delete next.R_source;
    } else if (key==='outlet' && !raw) delete next.R_source;
    // Commit before the next change event. A delayed redraw can otherwise
    // overwrite an edit made by rapid Enter/Tab navigation on Windows.
    data = next;
    input.value = current(key) ?? '';
    if (settings) panel.querySelector('.in-timing').innerHTML = derived();
    else {
      panel.querySelector('.in-heading-row strong').textContent = graph.nodes.find(n=>n.id===id)?.displayName||nameOf(data);
      if (t === 'Chamber') panel.querySelector('.in-pulse').innerHTML = preview(data,hr);
      if (t === 'Stenosis') panel.querySelector('.in-throat').innerHTML = throat();
    }
    onChange(next, ['activation','integrator','compression','ventricle','outlet'].includes(key) ? key : null);
  });
}
