// Symbols are local SVGs. User labels must be escaped before insertion.
export function esc(value) {
  return String(value).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);
}

const heart = 'M20.6 5.8a5.45 5.45 0 0 0-7.8 0L12 6.7l-.8-.9a5.45 5.45 0 0 0-7.8 7.6L12 21l8.6-7.6a5.45 5.45 0 0 0 0-7.6Z';
const symbols = {
  Heart:heart+' M3 12h5l2-3 3 6 2-3h6', Chamber:heart+' M12 7c-1 4 4 6 0 13',
  MynardHeart:heart+' M12 7v13M4 11l8 1 8-1',
  MynardValve:'M3 4v16M21 4v16M3 4l7 9v6M21 4l-7 9v6M7 3l5 4 5-4',
  CoronaryLayer:heart+' M5 6l5 5 5-1 3 3 M10 11l1 6 M14 10l2-4',
  Stenosis:'M2 5h4c3 0 3 4 6 4s3-4 6-4h4M2 19h4c3 0 3-4 6-4s3 4 6 4h4M2 12h20',
  Bed:'M2 12h4l3-7h6l3 7h4M6 12l3 7h6l3-7M6 12h12M10 5l4 14M14 5l-4 14',
  Diaphragm:'M5 4v16M19 4v16M2 12q10-10 20 0M2 14q10-10 20 0',
  Valve:'M2 12h4m12 0h4M6 5l12 7-12 7ZM18 5v14',
  Orifice:'M2 5h8v5m0 4v5H2M22 5h-8v5m0 4v5h8M4 12h16m-3-2 3 2-3 2',
  Leaflet:'M3 3v18M21 3v18M3 6c6 0 8 4 8 12M21 6c-6 0-8 4-8 12',
  C:'M2 12h7m0-7v14M15 5v14m0-7h7', R:'M1 12h3l2-5 4 10 4-10 4 10 2-5h3',
  RL:'M1 12h2l2-5 4 10 2-5h1c0-7 5-7 5 0 0-7 5-7 5 0h1',
  RC:'M1 8h4l2-4 3 8 3-8 3 8 2-4h5M4 8v7m-3 0h6m-6 4h6m-3 0v3',
  RCL:'M1 8h3l2-4 3 8 3-8 2 4c0-6 4-6 4 0 0-6 4-6 4 0h1M4 8v7m-3 0h6m-6 4h6m-3 0v3',
  RCR:'M1 8h2l2-4 3 8 2-4h4l2-4 3 8 2-4h2M12 8v7m-4 0h8m-8 4h8m-4 0v3',
  Pressure:'M2 12h3m14 0h3M5 12a7 7 0 1 0 14 0 7 7 0 1 0-14 0M9 12h6',
  FlowSource:'M1 12h3m16 0h3M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0M8 12h8m-3-3 3 3-3 3',
  Junction:'M2 12h7m6 0h7M12 9V2m0 13v7M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  Feedback:'M3 7h18v10H3ZM6 12h3l2-3 2 6 2-3h3',
  pulse:'M1 12h5l4-9 4 18 4-9h5', plus:'M5 12h14M12 5v14', minus:'M5 12h14',
  open:'M3 18V5h6l3 3h8v3M3 19l3-8h16l-3 8Z', save:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  right:'m9 6 6 6-6 6', down:'m6 9 6 6 6-6', up:'m6 15 6-6 6 6',
  undo:'M4 10h10a6 6 0 0 1 0 12M9 5l-5 5 5 5', redo:'M20 10H10a6 6 0 0 0 0 12m5-17 5 5-5 5',
  fit:'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6M8 8h8v8H8Z',
  expand:'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6', close:'m6 6 12 12M18 6 6 18',
  layout:'M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z',
  nodes:'m12 3 10 5-10 5L2 8ZM2 12l10 5 10-5M2 16l10 5 10-5',
  play:'M6 3l15 9-15 9z', search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  copy:'M8 8h12v13H8zM4 16V3h12', trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  check:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM7 12l3.5 3.5L17 9',
  warn:'M12 3 1.5 21h21ZM12 10v4m0 3v.2',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9 9a3 3 0 1 1 4 2.8q-1 .4-1 2M12 17v.1',
  grip:'M9 6v.2M9 12v.2M9 18v.2M15 6v.2M15 12v.2M15 18v.2'
};
symbols.RLC = symbols.RCL;
symbols.UniformVessel = 'M5 5h14m-14 14h14M5 5a3 7 0 1 0 0 14a3 7 0 1 0 0-14M19 5a3 7 0 0 1 0 14M11 12h7m-3-3 3 3-3 3';

export function icon(name, size=17) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24"
    stroke="currentColor" stroke-width="${name==='grip'?3:1.8}" fill="${name==='play'?'currentColor':'none'}"
    stroke-linecap="round" stroke-linejoin="round"><path d="${symbols[name]}"/></svg>`;
}

export const groups = [
  ['心脏', 'Heart', 'Chamber', 'Diaphragm','MynardHeart'],
  ['瓣膜', 'Valve', 'Orifice', 'Leaflet','MynardValve'],
  ['血管', 'R','C','RL','RC','RCL','RCR','UniformVessel','Stenosis','Bed','CoronaryLayer'],
  ['连接', 'Junction', 'Pressure', 'FlowSource'],
  ['生理反馈','Feedback']
];
export const labels = {
  Feedback:'生理反馈控制器', MynardHeart:'四腔耦合', MynardValve:'变面积瓣', Bed:'微血管床', CoronaryLayer:'冠脉层',
  Heart:'四腔心', Chamber:'时变弹性心腔', Diaphragm:'房室耦合',
  Valve:'单向瓣', Orifice:'孔口瓣', Leaflet:'动态瓣叶',
  C:'顺应性', R:'阻力', RL:'阻力惯性', RC:'二元血管', RCL:'三元血管',
  RLC:'三元血管', RCR:'外周阻抗', UniformVessel:'等径血管', Junction:'分叉节点', Pressure:'压力边界',
  Stenosis:'局部狭窄', FlowSource:'规定流量源'
};
const wallNames = new Map([['Epi','心外膜下层'],['Middle','心肌中层'],['Endo','心内膜下层']]);
const names = new Map(Object.entries({
  LA:'左心房',LV:'左心室',RA:'右心房',RV:'右心室',MV:'二尖瓣',AV:'主动脉瓣',
  TV:'三尖瓣',PValve:'肺动脉瓣',AO:'主动脉',SA:'体动脉',SV:'体静脉',PA:'肺动脉',
  PAT:'肺动脉床',PC:'肺毛细血管',PV:'肺静脉',Left:'左房室耦合',Right:'右房室耦合'
}));
export function nameOf(m) {
  if (m.type==='CoronaryLayer') return wallNames.get(m.name) ?? labels.CoronaryLayer;
  if (m.type==='Stenosis') return labels.Stenosis;
  if (m.type==='FlowSource') return labels.FlowSource;
  if (m.type==='Bed' && m.name==='systemic') return '体循环床';
  if (m.type==='Bed' && m.name==='pulmonary') return '肺循环床';
  if (m.type==='Pressure') {
    if (m.name==='RA') return '右房定压';
    if (m.name==='LA') return '左房定压';
    return labels.Pressure;
  }
  return names.get(m.from || m.name) ?? labels[m.type];
}
export const color = type => ['rose','violet','blue','teal','feedback'][groups.findIndex(g => g.includes(type))] ?? 'blue';
export const badge = type => `<span class="badge ${color(type)}">${icon(type,22)}</span>`;
const cardTypes = new Map([['Chamber','E(t)'],['Pressure','P'],['FlowSource','Q(t)'],['Diaphragm','膈膜'],
  ['MynardHeart','Mynard'],['MynardValve','A(t)'],['CoronaryLayer','冠脉层']]);
export function card(m,displayName) {
  return `<div class="tile" title="${esc(m.name)} · ${esc(m.type)}">${badge(m.type)}
    <span><strong>${esc(displayName||nameOf(m))}</strong><small>${esc(m.name)} · ${esc(cardTypes.get(m.type) ?? m.type)}</small></span></div>`;
}
