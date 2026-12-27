// Keep the binding on the stable canvas ID. Only the solver document uses
// node labels (the inlet of a combined vessel) or FlowSource branch names.
export const combined = new Set(['RC','RCL','RLC','UniformVessel']);
export const pressureName = m => combined.has(m.type) ? m.from : m.name;
export function boundaryKinds(type) {
  if (type === 'Pressure') return ['pressure'];
  if (type === 'Junction') return ['flow'];
  if (type === 'FlowSource') return ['transfer'];
  return type==='C' || type==='RCR' || combined.has(type) ? ['injection','reference'] : [];
}

const requireValue = (valid, reason) => { if (!valid) throw new Error(reason); };
export function checkSamples(points, period) {
  requireValue(Array.isArray(points) && points.length>=2 && points.length<=20001, '需要 2 至 20001 个采样点');
  let last=-1;
  for (const [k,point] of points.entries()) {
    requireValue(Array.isArray(point) && point.length===2 && point.every(Number.isFinite),
      '第 '+(k+1)+' 行需要时间和值两个有限数');
    requireValue(k===0 ? point[0]===0 : point[0]>last, '时间必须从 0 开始并严格递增');
    last=point[0];
  }
  if (period!==undefined)
    requireValue(Number.isFinite(period) && period>0 && Math.abs(last-period)<=1e-8*period &&
                 points.at(-2)[0]<period, '终点应为一个心动周期 '+Number(period.toPrecision(10))+' s');
  const first=points[0][1];
  requireValue(Math.abs(points.at(-1)[1]-first)<=1e-8*Math.max(1,Math.abs(first)), '首尾采样值应相同');
}

export function parseSamples(text, period) {
  const number=/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i;
  const points = text.trim().split(/\r?\n/).map((line,k) => {
    const fields=line.trim().split(/\s*[,，]\s*|\s+/);
    requireValue(fields.length===2 && fields.every(s=>number.test(s)), '请检查第 '+(k+1)+' 行的时间和值');
    return fields.map(Number);
  });
  checkSamples(points,period);
  return points;
}

const fieldsOK = (wave,key) => wave && typeof wave==='object' && !Array.isArray(wave) &&
  Object.keys(wave).length===3 && [key,'kind','samples'].every(k=>Object.hasOwn(wave,k));
const copy = points => points.map(pair=>[...pair]);

export function validateBindings(graph, draft=false) {
  const {nodes,boundaries=[]}=graph;
  requireValue(Array.isArray(boundaries) && boundaries.length<=nodes.length*2,'周期边界列表无效');
  const index=new Map(nodes.map(n=>[n.id,n.data]));
  const seen=new Set();
  for (const wave of boundaries) {
    requireValue(fieldsOK(wave,'id'), '周期边界字段无效');
    const m=index.get(wave.id);
    requireValue(m && boundaryKinds(m.type).includes(wave.kind), '周期边界与模块不匹配');
    const key=wave.id+'/'+wave.kind;
    requireValue(!seen.has(key), m.name+' 的周期边界重复');
    seen.add(key);
    try {checkSamples(wave.samples,draft ? undefined : 60/graph.settings.hr);}
    catch(e) {throw new Error(m.name+' · '+e.message);}
  }
  if (!draft) for (const [id,m] of index)
    if (m.type==='FlowSource')
      requireValue(seen.has(id+'/transfer'),m.name+' · 请在周期边界中添加支路流量波形');
}

export function importBindings(graph, entries) {
  requireValue(Array.isArray(entries),'周期边界需要数组');
  // A vessel's inlet and an independent branch can have the same label.
  const index=new Map();
  for (const {id,data} of graph.nodes) for (const kind of boundaryKinds(data.type))
    index.set(kind+'/'+pressureName(data),id);
  graph.boundaries=entries.map(wave=>{
    requireValue(fieldsOK(wave,'name') && typeof wave.name==='string' && typeof wave.kind==='string' &&
      index.has(wave.kind+'/'+wave.name), '找不到周期边界目标或字段无效');
    checkSamples(wave.samples,60/graph.settings.hr);
    return {id:index.get(wave.kind+'/'+wave.name),kind:wave.kind,samples:copy(wave.samples)};
  });
  validateBindings(graph);
}

export function exportBindings(graph) {
  const labels=new Map(graph.nodes.map(n=>[n.id,pressureName(n.data)]));
  return graph.boundaries.map(w=>({name:labels.get(w.id),kind:w.kind,samples:copy(w.samples)}));
}

export function editBinding(graph, id, kind, samples) {
  const next=[...(graph.boundaries||[])];
  const i=next.findIndex(w=>w.id===id && w.kind===kind);
  if (samples) next.splice(i<0 ? next.length : i, i<0 ? 0 : 1, {id,kind,samples:copy(samples)});
  else if (i>=0) next.splice(i,1);
  validateBindings({...graph,boundaries:next},true);
  if (next.length) graph.boundaries=next;
  else delete graph.boundaries;
}
