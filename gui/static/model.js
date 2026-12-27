import {mechanical,slotName,slots} from './channels.js';
import {combined,pressureName as label,validateBindings,importBindings,exportBindings} from './periodic_boundaries.js';

// Graph edges use stable IDs. The solver addresses pressure nodes by label.
// Keep the original module order, optional fields and RC/RCL inlet labels.
const branches = new Set(['R', 'RL', 'RCR', 'Valve', 'Orifice', 'Leaflet', 'MynardValve', 'Bed',
  'CoronaryLayer', 'FlowSource', 'Stenosis']);
export const isStorage = type => combined.has(type) || ['Chamber','C','Junction','Pressure'].includes(type);
export const portCount = type => slots(type).length || 1;
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const text = s => typeof s === 'string' && s.trim() && !s.includes('\0');
const nameOK = s => text(s) && !/[,"\r\n]/.test(s);

// Required numerical fields and their initial values in the palette.
const rcl = {R:0.05, C:1.6, L:0.0017, Vinit:130};
const defaults = new Map(Object.entries({
  Chamber:{Ep:0.07, Ea:2.43, Vinit:120},
  C:{C:1, Vinit:80}, Junction:{}, Pressure:{P:5}, R:{R:1}, RL:{R:0.1, L:0.001},
  FlowSource:{},
  Stenosis:{length_m:.0121, diameter_m:.0045, diameter_reduction:.5,
    density_kg_m3:1060, viscosity_pa_s:.0035},
  RC:{R:0.075, C:20.5, Vinit:205}, RCL:rcl, RLC:rcl,
  UniformVessel:{length_m:.12, radius_m:.002, wall_m:.0002, young_pa:400000,
    density_kg_m3:1060, viscosity_pa_s:.004, Pinit:90},
  RCR:{Rp:0.08, Rd:0.8, C:1, Vinit:80},
  MynardHeart:{Kpc:0.5, Vpc0:641, Phi:40, Vextra:222},
  MynardValve:{Amax:4.9, Amin:0, length:1, Kvo:0.02, Kvc:0.02, rho:1.06},
  Bed:{R0:1, Ptm0:50, Pzf:0},
  CoronaryLayer:{depth:.5,alpha:8.2,C1:.004,C2:.012,V1:.834,V2:2.667,
    R1:26.4,Rm:22,R2:11,Ptm1:48,Ptm2:12},
  Valve:{R:0.006}, Orifice:{CQ:350},
  Leaflet:{CQ:350, Kp:5500, Kf:50, Kb:0, Kv:0, max_deg:75, ref_deg:75},
  Diaphragm:{mass:0.0004, area:0.00047, Ke:9000, Kf:0.0004, Ksta:2.5, Kstv:20}
}));

// Named pressure drives do not create additional flow ports. Expose only
// valves leaving this chamber for a pressure boundary or passive vessel.
export function ventricles({nodes}) {
  return nodes.filter(n=>n.data.type==='Chamber' &&
    ['liang_ventricle','cosine','two_hill'].includes(n.data.activation));
}

export function outlets({nodes,edges}, ventricle) {
  const source = nodes.find(n=>n.data.type==='Chamber' && n.data.name===ventricle);
  if (!source) return [];
  const targets = new Set(nodes.filter(n=>['Pressure','C'].includes(n.data.type) ||
    combined.has(n.data.type)).map(n=>n.id));
  return nodes.filter(n=>n.data.type==='Valve' && n.data.R>0 &&
    edges.some(e=>e.from===source.id && e.to===n.id) &&
    edges.some(e=>e.from===n.id && targets.has(e.to)));
}

export function makeModule(type, graph = {nodes:[]}) {
  if (!defaults.has(type)) throw new Error('未知模块类型 ' + type);
  const taken = new Set(graph.nodes.flatMap(({data}) => [data.name, label(data),
    typeof data.name === 'string' ? data.name.replace(/^Q_/, '') : '']));
  let i = 1;
  while (taken.has(type + i)) ++i;
  const data = {type, name:type + i, ...defaults.get(type)};
  if (combined.has(type)) data.from = data.name;
  if (type==='CoronaryLayer') {
    const heart = graph.nodes.find(n=>n.data.type==='MynardHeart');
    const chamber = ventricles(graph)[0];
    if (heart || !chamber) Object.assign(data,{heart:heart?.data.name ?? 'Heart', wall:'LV'});
    else data.ventricle = chamber.data.name;
  }
  if (type === 'Chamber') Object.assign(data, {V0:5, activation:'liang_ventricle'});
  return data;
}

// Coronary compression is a named mechanical dependency, not a flow edge.
export function updateNode(graph, node, next) {
  const old = node.data;
  const reference = {MynardHeart:'heart', Chamber:'ventricle', Valve:'outlet'}[old.type];
  if (reference && next.name!==old.name)
    for (const {data} of graph.nodes)
      if (data.type==='CoronaryLayer' && data[reference]===old.name) data[reference] = next.name;
  node.data = next;
}

// Test a prospective edge against the existing edges, without requiring
// the remaining graph to be complete or the integrator to be configured yet.
export function connectionError({nodes, edges}, from, to, port = 1) {
  const lookup = id => nodes.find(n => n.id === id)?.data;
  const a = lookup(from), b = lookup(to);
  if (!defaults.has(a?.type) || !defaults.has(b?.type)) return '找不到连线端点或模块类型无效';
  if (from === to) return '不能连接模块自身';
  if (!Number.isInteger(port) || port < 1 || port > portCount(b.type)) return '输入端口无效';
  if (mechanical(a.type)) return '心腔耦合模块没有血流出口';
  if (edges.some(e => e.from === from && e.to === to && e.port === port)) return '连线已存在';
  if (!isStorage(b.type) && edges.some(e => e.to === to && e.port === port)) return '该入口已有连线';
  if (mechanical(b.type)) {
    if (a.type !== 'Chamber') return '力学端口只能连接心腔';
    if (edges.some(e => e.from === from && mechanical(lookup(e.to)?.type)))
      return '同一心腔不能接多个力学端口';
    return '';
  }
  const tap = b.type==='CoronaryLayer';
  if (tap || a.type==='CoronaryLayer') {
    const end = tap ? a : b;
    if (!combined.has(end.type) && !['C','Pressure'].includes(end.type))
      return '冠脉层两端须接 C、RC、RCL 或定压边界';
  }
  // A coronary tap references the inlet storage of a combined RC/RCL.
  // Its ordinary outlet is still mandatory and remains unique.
  if (combined.has(a.type) && !isStorage(b.type) && !tap)
    return 'RC / RCL / RLC 已含出口支路，请直接连接压力节点。入口分叉时请拆成 C 和 R 或 RL';
  if (branches.has(a.type) || (combined.has(a.type) && !tap)) {
    if (!isStorage(b.type)) return '两条支路之间需要压力节点，如 C 或心腔';
    if (edges.some(e => e.from === from && lookup(e.to)?.type!=='CoronaryLayer')) return '该支路只有一个出口';
  } else if (isStorage(b.type)) return '两个压力节点之间需要支路，如 R 或瓣膜';
  if (edges.some(e => e.from === to && e.to === from) &&
      (branches.has(a.type) || branches.has(b.type))) return '支路两端不能是同一压力节点';
  if (a.type === 'Junction' || b.type === 'Junction') {
    const m = a.type === 'Junction' ? b : a;
    if (!['R','RC','RCR'].includes(m.type))
      return 'Junction 只能连接无惯性的阻力支路，请使用 R、RC 的出口或 RCR';
  }
  return '';
}

function checkSettings(s, errors) {
  const keys = ['hr','title','integrator','tol','steps_per_cycle','min_cycles','max_cycles','stable_cycles','cycle_norm','leaflet_contact','rk4_substeps'];
  for (const k of Object.keys(s)) if (!keys.includes(k)) errors.push('未知设置 ' + k);
  if ('title' in s && !text(s.title)) errors.push('标题应为非空文本');
  if (!Number.isFinite(s.hr) || !(s.hr > 0) || !Number.isFinite(60/s.hr)) errors.push('心率 hr 应为有效正数');
  for (const k of ['steps_per_cycle','min_cycles','max_cycles'])
    if (k in s && (!Number.isInteger(s[k]) || s[k] < 2 || s[k] > 2147483647))
      errors.push(k + ' 应为不小于 2 的 32 位正整数');
  if ('stable_cycles' in s && (!Number.isInteger(s.stable_cycles) || s.stable_cycles < 1 ||
      s.stable_cycles >= (s.max_cycles ?? 80)))
    errors.push('连续达标拍数 stable_cycles 应为小于 max_cycles 的正整数');
  if ((s.min_cycles ?? 2) > (s.max_cycles ?? 80)) errors.push('min_cycles 不能超过 max_cycles');
  if ('tol' in s && !(Number.isFinite(s.tol) && s.tol > 0 && s.tol < 1)) errors.push('tol 应在 0 和 1 之间');
  if ('integrator' in s && !['backward_euler','rk4'].includes(s.integrator)) errors.push('请选择 backward_euler 或 rk4');
  if ('rk4_substeps' in s && (s.integrator!=='rk4' || !Number.isInteger(s.rk4_substeps) ||
      s.rk4_substeps<1 || s.rk4_substeps>2147483647))
    errors.push('rk4_substeps 仅适用于 rk4，应为 32 位正整数');
  if ('cycle_norm' in s && !['peak','relative_l2'].includes(s.cycle_norm)) errors.push('未知周期误差定义 cycle_norm');
  if ('leaflet_contact' in s && (s.integrator !== 'rk4' || !['bounded','end_step'].includes(s.leaflet_contact)))
    errors.push('leaflet_contact 仅适用于 rk4，请选 bounded 或 end_step');
}

function checkModule(m, s, fail) {
  const t = m.type, rk4 = s.integrator === 'rk4';
  if (!defaults.has(t)) return fail('未知模块类型 ' + t);
  const required = Object.keys(defaults.get(t)), optional = [], fields = ['type','name'];
  if (combined.has(t)) {
    fields.push('from');
    if (!nameOK(m.from)) fail('请填写有效的入口压力节点名称 from');
  }
  if ('C' in defaults.get(t)) optional.push('V0','Pext');
  if (t === 'UniformVessel') optional.push('Pref','Pext','Qinit');
  if (t === 'Stenosis') {
    optional.push('R_series','Qinit');
    if (m.diameter_reduction>=1) fail('直径减少比例 diameter_reduction 应小于 1，例如 75% 填 0.75');
  }
  if (t === 'CoronaryLayer') {
    fields.push('resistance');
    if ('resistance' in m && !['volume','fixed'].includes(m.resistance)) fail('请选择阻力模型 resistance');
    if ('ventricle' in m) {
      fields.push('ventricle');
      if (!nameOK(m.ventricle)) fail('请选择心室 ventricle');
      if ('outlet' in m || 'R_source' in m) {
        fields.push('outlet');
        required.push('R_source');
        if (!nameOK(m.outlet)) fail('源内阻需要指定出口瓣 outlet');
      }
    } else {
      fields.push('heart','wall');
      if (!nameOK(m.heart)) fail('请选择心脏模型 heart');
      if (!['LV','RV','septum'].includes(m.wall)) fail('请选择左室、右室或室间隔');
    }
    if (m.depth>1) fail('深度 depth 应在 0 到 1 之间');
  }
  if (t === 'Bed') {
    optional.push('Pext');
    if (!(m.Ptm0 > m.Pzf)) fail('参考跨壁压 Ptm0 应大于零流量压 Pzf');
  }
  if (t === 'MynardValve') {
    optional.push('zeta0','Qinit');
    if (!(m.Amax > m.Amin)) fail('Amax 须大于 Amin');
    if (m.zeta0 > 1) fail('开度 zeta0 应在 0 到 1 之间');
    if (!m.zeta0 && !m.Amin && m.Qinit) fail('瓣口全闭时 Qinit 须为零');
  }
  if (['RC','RCL','RLC','R','RL','Valve'].includes(t)) optional.push('K');
  if (['RL','RCL','RLC','Valve'].includes(t)) optional.push('Qinit');
  if (t === 'Valve') {
    optional.push('L');
    if (!(m.R > 0 || m.L > 0)) fail('R 或 L 至少有一个应为正数');
    if (!m.L && m.Qinit) fail('L 为零时 Qinit 必须为零');
  }
  if (t === 'Chamber') {
    fields.push('activation');
    optional.push('V0');
    if (m.activation !== 'mynard') optional.push('Pext','S','Slope');
    const T = 60/s.hr;
    if (m.activation === 'mynard') {
      required.push('start','tau1','tau2','m1','m2','Ks','kappa','muAV');
      if (!rk4) fail('Mynard 心腔需要 rk4');
      if (m.start >= T) fail('start 应小于心动周期');
    } else if (m.activation === 'two_hill') {
      required.push('start','tau1','tau2','m1','m2');
      if (m.start >= T) fail('start 应小于心动周期');
    } else if (m.activation === 'cosine') {
      required.push('start','rise','fall');
      if (m.start >= T || m.rise + m.fall > T) fail('start 应小于心动周期，rise + fall 不得超过周期');
    } else if (['liang_atrium','liang_ventricle'].includes(m.activation)) {
      const tv = 0.714*(-0.33*T*T + 0.69*T + 0.029), ta = 0.6*tv;
      if (!(tv > 0 && tv < T && 2*ta < T && ta+0.05 < T)) fail('Liang 激活函数不适用于当前心率');
    } else fail('请选择心腔激活函数 activation');
  }
  if (t === 'C') {
    optional.push('beta');
    if (m.beta && (!rk4 || m.beta*(m.Vinit-(m.V0??0))>=m.C))
      fail('指数顺应性需要 RK4，且 beta × (Vinit − V0) < C');
  }
  if (t === 'Chamber' && m.activation==='cosine') {
    optional.push('Pactive');
    if (m.Pactive && (!rk4 || !(m.Ea>0))) fail('主动压源要求 RK4 且 Ea 大于零');
  }
  if (t === 'Junction') optional.push('Qsource');
  if (['Orifice','Leaflet','Diaphragm','MynardHeart','MynardValve','Bed','CoronaryLayer'].includes(t) && !rk4) fail(t + ' 需要 rk4');
  if (t === 'Leaflet') optional.push('min_deg');
  if (t === 'Leaflet' && !((m.min_deg ?? 0) < m.max_deg && m.max_deg <= m.ref_deg && m.ref_deg <= 90 && Math.cos(m.ref_deg*Math.PI/180) < 1))
    fail('瓣叶角度应满足 0 ≤ min_deg < max_deg ≤ ref_deg ≤ 90，参考角不能过小');
  for (const k of Object.keys(m))
    if (![...fields,...required,...optional].includes(k)) fail('未知参数 ' + k);
  for (const k of [...required,...optional]) {
    if (!(k in m) && optional.includes(k)) continue;
    const positive = ['C','Ep','rise','fall','Rp','Rd','CQ','Kp','max_deg','ref_deg','mass','area'].includes(k)
      || ['tau1','tau2','m1','m2','kappa','Phi','Vpc0','length','rho','Kvo','Kvc','R0','C1','C2','V1','V2','R1','Rm','R2'].includes(k)
      || (t==='UniformVessel' && !['Pref','Pinit','Pext','Qinit'].includes(k))
      || (t==='Stenosis' && required.includes(k)) || k==='R_source'
      || (k === 'R' && ['R','RC'].includes(t)) || (k === 'L' && t !== 'Valve');
    const signed = ['Qsource','P','Pref','Pinit','Pext','Pzf','Ptm0','Ptm1','Ptm2'].includes(k) || (k === 'Qinit' && t !== 'Valve');
    if (!Number.isFinite(m[k])) fail(k + ' 应为有限数值');
    else if (positive && !(m[k] > 0)) fail(k + ' 应大于零');
    else if (!signed && m[k] < 0) fail(k + ' 不能为负');
    else if (k === 'C' && !Number.isFinite(1/m[k])) fail('C 过小');
  }
}

export function issues(graph) {
  if (!object(graph?.settings) || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges))
    return ['缺少模型设置、模块或连线'];
  const {settings, nodes, edges} = graph;
  const errors = [], ids = new Map(), names = new Set(), pressure = new Set(), flow = new Set();
  checkSettings(settings, errors);
  if (!nodes.length) return [...errors,'请先添加模块'];
  for (const node of nodes) {
    if (!object(node?.data) || !Number.isSafeInteger(node.id) || node.id < 1 || ids.has(node.id))
      return [...errors,'模块数据缺失或模块编号无效、重复'];
    const {id, data:m} = node;
    ids.set(id,m);
    const fail = reason => errors.push((m.name || '#' + id) + ' · ' + reason);
    if (!nameOK(m.name)) fail('名称不能为空或含逗号、双引号、换行符');
    if (names.has(m.name)) fail('模块名称重复');
    names.add(m.name);
    checkModule(m, settings, fail);
    if (isStorage(m.type) || m.type === 'RCR') {
      if (pressure.has(label(m))) fail('压力节点名称重复 ' + label(m));
      pressure.add(label(m));
    }
    if (branches.has(m.type) || combined.has(m.type)) {
      const suffixes = m.type==='RCR' ? ['.in','.out'] :
        m.type==='CoronaryLayer' ? ['.in','.mid','.out'] : [''];
      for (const suffix of suffixes) {
        const key = m.name + suffix;
        const column = key.replace(/^Q_/, '');
        if (flow.has(column)) fail('流量列名重复 Q_' + column);
        flow.add(column);
      }
    }
  }
  try { validateBindings(graph); } catch (e) { errors.push(e.message); }
  if (!nodes.some(({data:m}) => m.type!=='Junction' && (isStorage(m.type) || m.type === 'RCR')))
    errors.push('至少需要一个定压边界、心腔或含顺应性的储血模块');
  const valid = [], adjacent = new Map(nodes.map(n => [n.id,[]]));
  for (const e of edges) {
    if (!object(e) || !Number.isInteger(e.port)) { errors.push('连线数据或输入端口无效'); continue; }
    const why = connectionError({nodes, edges:valid}, e.from, e.to, e.port);
    if (why) {
      errors.push((ids.get(e.from)?.name ?? '?') + ' → ' + (ids.get(e.to)?.name ?? '?') + ' · ' + why);
      continue;
    }
    valid.push(e);
    if (!mechanical(ids.get(e.to).type)) {
      adjacent.get(e.from).push(e.to);
      adjacent.get(e.to).push(e.from);
    }
  }
  for (const {id, data:m} of nodes) {
    for (const [i,slot] of slots(m.type).entries()) {
      const edge = valid.find(e=>e.to===id && e.port===i+1);
      const src = ids.get(edge?.from);
      if (!src) errors.push(m.name+' 缺少'+slotName(i+1,m.type)+'连接');
      else if (m.type==='MynardHeart') {
        if (src.activation!=='mynard') errors.push(src.name+' 请选择 Mynard 双 Hill 激活函数');
        if (slot.endsWith('v') && src.muAV) errors.push(src.name+' 心室的 muAV 必须为零');
      }
    }
    if (m.type==='Chamber' && m.activation==='mynard' &&
        !valid.some(e=>e.from===id && ids.get(e.to).type==='MynardHeart'))
      errors.push(m.name+' 需要连接到四腔耦合模块');
    if (m.type==='CoronaryLayer') {
      if ('ventricle' in m) {
        if (!ventricles(graph).some(n=>n.data.name===m.ventricle))
          errors.push(m.name+' 找不到独立时变弹性心室 '+m.ventricle);
        if ('outlet' in m) {
          const valve = outlets({nodes,edges:valid},m.ventricle).find(n=>n.data.name===m.outlet);
          if (!valve) errors.push(m.name+' 需要从所选心室通向储腔或定压边界的出口瓣 '+m.outlet);
          else if (m.R_source>valve.data.R) errors.push(m.name+' 的 R_source 不能大于出口瓣总阻力');
        }
      } else if (!nodes.some(n=>n.data.type==='MynardHeart' && n.data.name===m.heart))
        errors.push(m.name+' 找不到四腔耦合模块 '+m.heart);
    }
    if (branches.has(m.type) && !valid.some(e => e.to === id)) errors.push(m.name + ' 缺少入口连接');
    if ((branches.has(m.type) || combined.has(m.type)) && !valid.some(e => e.from === id && ids.get(e.to).type!=='CoronaryLayer'))
      errors.push(m.name + ' 缺少出口连接');
  }
  // A mechanical link cannot supply hydraulic connectivity.
  const hydraulic = nodes.filter(n => !mechanical(n.data.type));
  if (hydraulic.length) {
    const seen = new Set([hydraulic[0].id]);
    for (const id of seen) for (const next of adjacent.get(id)) seen.add(next);
    const isolated = hydraulic.filter(n => !seen.has(n.id));
    if (isolated.length) errors.push('存在未连通的血流网络，请检查 ' + isolated.map(n => n.data.name).join('、'));
  }
  return errors;
}

function assertValid(graph) {
  const messages = issues(graph);
  if (messages.length) throw new Error(messages.join('\n'));
}

export function toConfig(graph) {
  assertValid(graph);
  const {nodes, edges, settings} = graph;
  const labels = new Map(nodes.filter(n=>isStorage(n.data.type)).map(n => [n.id,label(n.data)]));
  const modules = nodes.map(({id, data}) => {
    const m = {...data};
    const source = port => labels.get(edges.find(e => e.to === id && e.port === port).from);
    slots(m.type).forEach((key,i)=>{ m[key] = source(i+1); });
    if (branches.has(m.type)) m.from = source(1);
    if (branches.has(m.type) || combined.has(m.type)) m.to = labels.get(edges.find(e => e.from === id && labels.has(e.to)).to);
    return m;
  });
  const cfg = {...settings, modules};
  if (graph.boundaries) cfg.boundaries=exportBindings(graph);
  return cfg;
}

export function fromConfig(config) {
  if (!object(config) || !Array.isArray(config.modules)) throw new Error('配置必须包含 modules 数组');
  const {modules,boundaries, ...settings} = config;
  const refs = new Map(), internal = new Set(), edges = [];
  const nodes = modules.map((m, i) => {
    if (!object(m) || !defaults.has(m.type)) throw new Error('不支持第 ' + (i+1) + ' 个模块的类型');
    const id = i+1, data = {...m};
    if (isStorage(m.type)) {
      const key = label(m);
      if (!nameOK(key) || refs.has(key)) throw new Error('压力节点名称无效或重复 ' + key);
      refs.set(key, id);
    }
    if (m.type === 'RCR') internal.add(m.name);
    if (branches.has(m.type)) delete data.from;
    if (branches.has(m.type) || combined.has(m.type)) delete data.to;
    for (const key of slots(m.type)) delete data[key];
    return {id, data, x:0, y:0};
  });
  modules.forEach((m,i) => {
    const id = i+1;
    const ref = key => {
      if (internal.has(m[key])) throw new Error(m.name + ' 引用了 RCR 内部节点，请先把 RCR 拆成 R、C、R');
      if (!refs.has(m[key])) throw new Error(m.name + ' 找不到 ' + key + ' 引用的压力节点 ' + m[key]);
      return refs.get(m[key]);
    };
    if (branches.has(m.type)) edges.push({from:ref('from'), to:id, port:1});
    if (branches.has(m.type) || combined.has(m.type)) edges.push({from:id, to:ref('to'), port:1});
    slots(m.type).forEach((key,j)=>edges.push({from:ref(key),to:id,port:j+1}));
  });
  const graph = {settings, nodes, edges};
  if (boundaries!==undefined) importBindings(graph,boundaries);
  assertValid(graph);
  return graph;
}
