// Node.js 22.7+   node gui/test_model.mjs
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fromConfig, toConfig, issues, connectionError, makeModule, isStorage, portCount, updateNode} from './static/model.js';
import {checkSamples,parseSamples,editBinding} from './static/periodic_boundaries.js';
import {serialize,restore} from './static/project.js';
import {classifyDocument} from './static/home_router.js';

const example = name => JSON.parse(readFileSync(new URL('../examples/'+name+'.json', import.meta.url), 'utf8'));
for (const name of ['mixed','mixed_r','ks_simple','ks_full','sharma','liang_biv','liang_fontan']) {
  const graph = fromConfig(example(name));
  assert.deepEqual(issues(graph), [], name);
  graph.edges.reverse();
  graph.nodes.forEach(n => { n.x += 10; n.y -= 20; });
  assert.deepEqual(toConfig(graph), example(name), name);
}

const openCircuit = {hr:60, modules:[
  {type:'Pressure', name:'source', P:10},
  {type:'R', name:'in', from:'source', to:'PA', R:0.2},
  {type:'RC', name:'out', from:'PA', to:'sink', Vinit:6, C:1, R:0.3},
  {type:'Pressure', name:'sink', P:-1}
]};
assert.deepEqual(toConfig(fromConfig(openCircuit)), openCircuit);
{
  const fixture=level=>JSON.parse(readFileSync(new URL(
    '../validation/literature-refresh/cabg2025/compact/level_'+level+'.json',import.meta.url),'utf8'));
  for (const level of [0,50,75,90]) {
    const cfg=fixture(level);
    const model=fromConfig(cfg);
    model.edges.reverse();
    assert.deepEqual(toConfig(restore(serialize(model))),cfg);
    assert.equal(makeModule('CoronaryLayer',model).ventricle,'LV');
  }
  const model=fromConfig(fixture(75));
  for (const name of ['LV','AV']) {
    const n=model.nodes.find(n=>n.data.name===name);
    updateNode(model,n,{...n.data,name:name+'_2'});
  }
  const cfg=toConfig(model);
  for (const m of cfg.modules.filter(m=>m.type==='CoronaryLayer')) {
    assert.equal(m.ventricle,'LV_2');
    assert.equal(m.outlet,'AV_2');
    m.resistance='fixed';
  }
  assert.deepEqual(toConfig(fromConfig(cfg)),cfg);
  for (const rk4_substeps of [0,-1,.3,false,undefined,2147483648])
    assert.throws(()=>fromConfig({...cfg,rk4_substeps}),/rk4_substeps/);
  assert.throws(()=>fromConfig({...openCircuit,rk4_substeps:1}),/rk4_substeps/);
  for (const edit of [{ventricle:'RV'},{R_source:.09},{R_source:0},{outlet:'MV'},
                       {ventricle:'AO'},{wall:'LV'},{heart:'LV_2'},{resistance:'static'}]) {
    const bad=structuredClone(cfg);
    Object.assign(bad.modules.at(-1),edit);
    assert.throws(()=>fromConfig(bad),/Endo/);
  }
  delete cfg.modules.at(-1).outlet;
  assert.throws(()=>fromConfig(cfg),/outlet/);
  delete cfg.modules.at(-1).R_source;
  assert.deepEqual(toConfig(fromConfig(cfg)),cfg);
  for (const edit of [{diameter_reduction:75},{diameter_reduction:0},{diameter_m:-1},
                       {length_m:0},{density_kg_m3:0},{R_series:-.1},{K:1}]) {
    const bad=structuredClone(cfg);
    Object.assign(bad.modules.find(m=>m.type==='Stenosis'),edit);
    assert.throws(()=>fromConfig(bad),/Zpa/);
  }
  const standalone=structuredClone(openCircuit);
  standalone.modules[1]={...makeModule('Stenosis'),from:'source',to:'PA',Qinit:-1};
  assert.deepEqual(toConfig(fromConfig(standalone)),standalone);
}
{
  const cfg=structuredClone(openCircuit);
  const samples=[[0,-2],[.25,6],[1,-2]];
  // Inlet label PA is also a source name. Keep their namespaces distinct.
  cfg.modules.push({type:'FlowSource',name:'PA',from:'source',to:'PA'});
  cfg.boundaries=[{name:'PA',kind:'transfer',samples},{name:'PA',kind:'reference',samples}];
  const task=fromConfig(cfg);
  assert.deepEqual(toConfig(restore(serialize(task))),cfg);
  const branch=task.nodes.at(-1);
  updateNode(task,branch,{...branch.data,name:'Q_drive'});
  assert.deepEqual(toConfig(task).boundaries.map(w=>w.name),['Q_drive','PA']);
  editBinding(task,branch.id,'transfer',null);
  assert.match(issues(task).join(' '),/支路流量/);
  const draft=restore(serialize(task));
  editBinding(draft,branch.id,'transfer',samples);
  assert.deepEqual(issues(draft),[]);
  assert.throws(()=>fromConfig({...cfg,boundaries:[]}),/支路流量/);
  cfg.modules.at(-1).R=1;
  assert.throws(()=>fromConfig(cfg),/未知参数/);
}
{
  const vessel = {...makeModule('UniformVessel'), from:'PA', to:'sink', Pref:80, Pext:5, Qinit:-2};
  const cfg = structuredClone(openCircuit);
  cfg.modules[2]=vessel;
  const samples=parseSamples('0, -2\n.4  1e1\n.5，2\n1\t-2',1);
  assert.deepEqual(samples,[[0,-2],[.4,10],[.5,2],[1,-2]]);
  cfg.boundaries=[{name:'PA',kind:'reference',samples},{name:'source',kind:'pressure',samples}];
  const task=fromConfig(cfg);
  assert.deepEqual(toConfig(task),cfg);
  const saved=serialize(task);
  assert.equal(JSON.parse(saved).version,2);
  assert.equal(classifyDocument(JSON.parse(saved)).target,'zero');
  assert.deepEqual(restore(saved),task);
  const node=task.nodes[2];
  updateNode(task,node,{...node.data,from:'elastic'});
  editBinding(task,node.id,'injection',samples);
  const after=toConfig(task);
  assert.equal(after.modules[1].to,'elastic');
  assert.deepEqual(after.boundaries.map(w=>w.name),['elastic','source','elastic']);
  after.boundaries[0].samples[1][1]=79;
  assert.equal(task.boundaries[0].samples[1][1],10);
  assert.equal(cfg.boundaries[0].name,'PA');
  assert.throws(()=>editBinding(task,node.id,'flow',samples));
  task.settings.hr=75;
  assert.throws(()=>toConfig(task),/周期/);
  assert.deepEqual(restore(serialize(task)),task); // editable after HR changes
  for (const w of [...task.boundaries]) editBinding(task,w.id,w.kind,null);
  assert.equal(JSON.parse(serialize(task)).version,1);
  assert.ok(!Object.hasOwn(toConfig(task),'boundaries'));
  for (const input of ['0,1\n1,2', '0,1\n1,1\n1,1', '0,,1\n1,1','0,0x10\n1,16','0,1\n1,Infinity'])
    assert.throws(()=>parseSamples(input,1));
  assert.throws(()=>checkSamples([[0,2],[1,2]],.9));
  assert.throws(()=>fromConfig({...cfg,boundaries:[...cfg.boundaries,cfg.boundaries[0]]}));
  assert.throws(()=>restore(saved.replace('"id":3,"kind"','"id":92,"kind"')));
  assert.throws(()=>restore(saved.replace('"version":2','"version":1')));
}
for (const options of [{stable_cycles:1,max_cycles:2}, {stable_cycles:79},
                       {stable_cycles:5,min_cycles:4,max_cycles:6}]) {
  const model = {...openCircuit, ...options};
  assert.deepEqual(toConfig(fromConfig(model)), model);
}
for (const stable_cycles of [0, -1, true, null, '1', 1.5, 80, 81])
  assert.throws(() => fromConfig({...openCircuit, stable_cycles}), /stable_cycles/);
assert.throws(() => fromConfig({...openCircuit, stable_cycles:3, max_cycles:3}), /stable_cycles/);

// Renames must update every endpoint without changing the input object.
const mixed = example('mixed'), graph = fromConfig(mixed);
const moduleOf = name => graph.nodes.find(n => n.data.name === name).data;
moduleOf('aorta').from = 'AorticRoot';
moduleOf('LV').name = 'LeftVentricle';
const exported = toConfig(graph);
const av = exported.modules.find(m => m.name === 'AV');
assert.equal(av.from, 'LeftVentricle');
assert.equal(av.to, 'AorticRoot');
assert.equal(exported.modules.find(m => m.name === 'MV').to, 'LeftVentricle');
av.R = 20;
assert.equal(moduleOf('AV').R, 0.01);
assert.deepEqual(mixed, example('mixed'));

function create(...types) {
  const g = {settings:{hr:75}, nodes:[], edges:[]};
  for (const type of types) g.nodes.push({id:g.nodes.length+1, data:makeModule(type,g), x:0, y:0});
  return g;
}
function connect(g, from, to, port = 1) {
  assert.equal(connectionError(g,from,to,port), '');
  g.edges.push({from,to,port});
}
function reject(g, pattern) {
  assert.match(issues(g).join('\n'), pattern);
  assert.throws(() => toConfig(g), pattern);
}

assert.equal(isStorage('RCR'), false);
assert.equal(isStorage('RLC'), true);
assert.equal(portCount('MynardHeart'), 4);
const m = create('Chamber','Chamber','Chamber','Chamber','MynardHeart',
                 'MynardValve','Bed','MynardValve','Bed');
m.settings.integrator='rk4';
for (let i=1; i<=4; ++i) {
  Object.assign(m.nodes[i-1].data, {activation:'mynard',start:0,tau1:.215,tau2:.362,
    m1:1.32,m2:21.9,Ks:.0005,kappa:6,muAV:0});
  connect(m,i,5,i);
}
reject(m,/未连通/);
assert.ok(connectionError(m,5,1));
assert.ok(connectionError(m,1,5,5));
for (let i=1; i<=4; ++i) {
  connect(m,i,5+i);
  connect(m,5+i,i%4+1);
}
const mc = toConfig(m);
assert.deepEqual(toConfig(fromConfig(mc)),mc);
const renamed = fromConfig(mc);
renamed.nodes[3].data.name = 'NewRV';
assert.equal(toConfig(renamed).modules[4].rv,'NewRV');
assert.throws(()=>fromConfig({...mc,modules:mc.modules.map((v,i)=>i===4?{...v,rv:v.lv}:v)}));
// Tap an RC inlet without overwriting its original hydraulic outlet.
const coronary = fromConfig({...mc,modules:[...mc.modules,
  {type:'RC',name:'SAout',from:'SA',to:'SV',Vinit:120,C:1,R:1},
  {type:'C',name:'SV',Vinit:50,C:10},
  {type:'R',name:'return',from:'SV',to:mc.modules[0].name,R:0.01},
  {...makeModule('CoronaryLayer',m),from:'SA',to:'SV'}
]});
coronary.edges.reverse();
updateNode(coronary,coronary.nodes[4],{...coronary.nodes[4].data,name:'Pump'});
const linked=toConfig(coronary);
assert.equal(linked.modules.at(-1).heart,'Pump');
assert.equal(linked.modules.at(-1).from,'SA');
assert.equal(linked.modules.at(-4).to,'SV');
assert.deepEqual(toConfig(fromConfig(linked)),linked);
const layer=coronary.nodes.at(-1);
assert.ok(connectionError(coronary,layer.id,1));
layer.data.depth=1.1;
reject(coronary,/depth/);
layer.data.depth=.5;
layer.data.heart='unknown';
reject(coronary,/四腔耦合/);

m.nodes[3].data.muAV=.05;
reject(m,/muAV/);
m.nodes[3].data.muAV=0;
m.nodes[5].data.zeta0=2;
reject(m,/zeta0/);
delete m.nodes[5].data.zeta0;
m.nodes[6].data.Ptm0=m.nodes[6].data.Pzf;
reject(m,/Ptm0/);

assert.equal(portCount('Diaphragm'), 2);
assert.equal(portCount('Valve'), 1);
assert.throws(() => makeModule('__proto__'));
const g = create('C','R','C','RL','Valve','RLC');
assert.notEqual(g.nodes[0].data.name, g.nodes[2].data.name);
assert.ok(connectionError(g,1,3));
assert.ok(connectionError(g,2,4));
assert.ok(connectionError(g,6,2));
assert.ok(connectionError(g,1,2,2));
connect(g,1,2);
assert.ok(connectionError(g,1,2));
assert.ok(connectionError(g,3,2));
assert.ok(connectionError(g,2,1));
connect(g,2,3);
assert.ok(connectionError(g,2,6));
connect(g,1,4);
connect(g,4,3);
connect(g,3,5);
connect(g,5,6);
reject(g,/出口/);
connect(g,6,1);
assert.ok(connectionError(g,6,3));
assert.deepEqual(toConfig(fromConfig(toConfig(g))), toConfig(g));
g.nodes[3].data.Qinit = -1;
assert.deepEqual(issues(g), []);
g.nodes[4].data.Qinit = -1;
reject(g,/Qinit/);
g.nodes[4].data.Qinit = 1;
reject(g,/Qinit/);
g.nodes[4].data.L = 0.001;
g.settings.integrator = 'rk4';
assert.deepEqual(issues(g), []);
g.edges.push({from:999,to:3,port:1});
reject(g,/端点/);

const j = create('C','R','Junction','RCR','C','RC');
connect(j,1,2);
connect(j,2,3);
connect(j,3,4);
connect(j,4,5);
connect(j,6,3);
assert.deepEqual(issues(j), []);
j.nodes[1].data.K = 1;
j.nodes[2].data.Qsource = -3;
assert.deepEqual(issues(j), []);
assert.deepEqual(toConfig(fromConfig(toConfig(j))), toConfig(j));
delete j.nodes[2].data.Qsource;
delete j.nodes[1].data.K;
j.settings.integrator = 'rk4';
assert.deepEqual(issues(j), []);

const d = create('Chamber','Chamber','Diaphragm','Orifice');
connect(d,1,3,1);
assert.ok(connectionError(d,1,3,2));
assert.ok(connectionError(d,4,3,2));
connect(d,2,3,2);
reject(d,/未连通/);
connect(d,1,4);
connect(d,4,2);
reject(d,/rk4/);
d.settings.integrator = 'rk4';
assert.deepEqual(issues(d), []);
assert.equal(toConfig(d).modules[2].ventricle,d.nodes[1].data.name);
d.nodes[0].data.S = 0.01;
assert.deepEqual(issues(d), []);

for (const [key,value] of Object.entries({hr:0, tol:1, steps_per_cycle:2.5, min_cycles:100,
  max_cycles:1, integrator:'invalid', cycle_norm:'invalid', leaflet_contact:'bounded', unknown:1})) {
  assert.throws(() => fromConfig({...mixed,[key]:value}));
}
for (const change of [
  c => c.modules[0].name = 'LV',
  c => c.modules[0].Ep = '1',
  c => c.modules[0].Ea = NaN,
  c => delete c.modules[0].activation,
  c => c.modules[1].unused = 1,
  c => c.modules[4].from = 'missing',
  c => c.modules[4].from = 'bed', // private RCR node
  c => c.modules[4].from = 'AO',  // extra branch on combined inlet
  c => c.modules[4].name = 'Q_AV',
  c => c.modules[8].from = 'LV',
  c => c.modules[8].L = 0,
  c => c.modules[9].C = -1,
]) {
  const c = example('mixed');
  change(c);
  assert.throws(() => fromConfig(c));
}
const leaking = example('ks_full');
leaking.modules[4].min_deg = 25;
fromConfig(leaking);
leaking.modules[4].min_deg = leaking.modules[4].max_deg;
assert.throws(() => fromConfig(leaking), /min_deg/);
const ks = example('ks_full');
ks.modules[0].rise = 1;
assert.throws(() => fromConfig(ks), /rise/);
ks.modules[0].rise = 0.045;
ks.modules[4].max_deg = 90;
assert.throws(() => fromConfig(ks), /max_deg/);
console.log('Graph model OK: 7 example round trips, authoring, wiring and parameter validation');
