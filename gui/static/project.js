import {makeModule, portCount} from './model.js';
import {mechanical} from './channels.js';
import {W,H} from './canvas.js';
import {visualNodes,validateFeedbackDraft} from './feedback.js';
import {validateBindings} from './periodic_boundaries.js';

export const empty = () => ({
  settings:{title:'未命名模型',hr:75,steps_per_cycle:800,max_cycles:80,tol:1e-5},
  nodes:[],edges:[]
});
export const clone = obj => JSON.parse(JSON.stringify(obj));
// Older editors ignore a graph-level extension. Require a version-aware
// reader for waveform projects so the drive cannot silently disappear.
export const serialize = graph => graph.boundaries?.length ?
  JSON.stringify({version:2,graph}) : JSON.stringify({version:1,graph},null,2);
export const byId = (graph,id) => graph.nodes.find(n => n.id === id);
const map = x => x !== null && typeof x === 'object' && !Array.isArray(x);
function flat(x) {
  return map(x) && Object.entries(x).every(([k,v]) =>
    /^[A-Za-z][A-Za-z_0-9]*$/.test(k) && (typeof v === 'string' || Number.isFinite(v)));
}

// Drafts can be physically incomplete. Never deserialize Drawflow HTML or
// arbitrary port classes from disk. Validate structure before replacing work.
export function restore(text) {
  const {version,graph:g} = JSON.parse(text);
  const fail = () => {throw new Error('工程文件损坏、版本不兼容或超过 256 个模块');};
  if (![1,2].includes(version) || !map(g) || !flat(g.settings) || !Array.isArray(g.nodes)
      || g.nodes.length > 256 || !Array.isArray(g.edges) || g.edges.length > 1024) fail();
  if ((version===2) !== !!g.boundaries?.length) fail();
  const ids = new Set(), edges = new Set();
  for (const n of g.nodes) {
    if (!map(n) || !Number.isInteger(n.id) || n.id < 1 || n.id > 1e8 || ids.has(n.id)
        || ![n.x,n.y].every(x => Number.isFinite(x) && Math.abs(x)<1e7)
        || !flat(n.data) || typeof n.data.name !== 'string') fail();
    if ('displayName' in n && (typeof n.displayName !== 'string' || n.displayName.length>80)) fail();
    makeModule(n.data.type);
    ids.add(n.id);
  }
  for (const e of g.edges) {
    if (!map(e) || !ids.has(e.from) || !ids.has(e.to) || e.from === e.to ||
        mechanical(byId(g,e.from).data.type) || !Number.isInteger(e.port)
        || e.port < 1 || e.port > portCount(byId(g,e.to).data.type)) fail();
    const key = [e.from,e.to,e.port].join();
    if (edges.has(key)) fail();
    edges.add(key);
  }
  validateFeedbackDraft(g);
  validateBindings(g,true);
  return g;
}

function unique(graph,name) {
  const used = new Set(graph.nodes.flatMap(n => [n.data.name,n.data.from]));
  let i = 2, result = name;
  while (used.has(result)) result = name+'_'+i++;
  return result;
}
function insert(graph,data,x,y) {
  const id = 1 + Math.max(0,...visualNodes(graph).map(n => n.id));
  graph.nodes.push({id,data,x,y});
  return id;
}

// Parameter seed for the two ventricular pathways is examples/mixed.yaml.
// The user supplies systemic and pulmonary returns.
const heart = [
  ['LA',.25,.25,16],['MV',.006],['LV',.056,2.87,125],['AV',.01],
  ['RA',.13,.13,25],['TV',.006],['RV',.05,.48,130],['PValve',.01]
];
export function addModule(g,type,point,original) {
  if (g.nodes.length + (type==='Heart'?8:1)>256) throw new Error('本地编辑器最多支持 256 个模块');
  let {x,y} = point;
  if (type === 'Heart') {
    const ids = [];
    x -= 327;
    y -= 74;
    while (g.nodes.some(n => n.x>x-W && n.x<x+654+W && n.y>y-H && n.y<y+148+H)) y += 112;
    heart.forEach(([label,a,b,v],i) => {
      const name = unique(g,label);
      const data = i%2 ? {name,type:'Valve',R:a} : {
        name,type:'Chamber',Ep:a,Ea:b,Vinit:v,activation:i%4?'liang_ventricle':'liang_atrium'
      };
      ids.push(insert(g,data,x+i%4*218,y+Math.floor(i/4)*148));
      if (i%4) g.edges.push({from:ids[i-1],to:ids[i],port:1});
    });
    return ids[2];
  }
  const data = original ? {...original,name:unique(g,original.name)} : makeModule(type,g);
  if (original?.from) data.from = unique(g,original.from);
  while (visualNodes(g).some(n => Math.abs(n.x-x)<W+10 && Math.abs(n.y-y)<H+10)) y += H+24;
  return insert(g,data,x,y);
}
