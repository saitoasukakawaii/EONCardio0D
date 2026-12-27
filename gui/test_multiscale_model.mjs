import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {restoreGraph,portsFor} from "./static/multiscale_model.js";
const catalog=JSON.parse(readFileSync(new URL("./static/multiscale-catalog.json",import.meta.url)));
const demo=JSON.parse(readFileSync(new URL("./static/multiscale-example.json",import.meta.url)));
const g=restoreGraph(demo,catalog);assert.equal(g.nodes.length,5);assert.equal(g.edges.length,4);
assert.deepEqual(restoreGraph(JSON.parse(JSON.stringify(g)),catalog),g);
const old={version:1,graph:{nodes:[{id:1,x:1,y:1,data:{name:"a",type:"C",C:1,Vinit:5}},{id:2,x:2,y:2,data:{name:"r",type:"R",R:.1}},{id:3,x:3,y:3,data:{name:"b",type:"Pressure",P:5}}],edges:[{from:1,to:2,port:1},{from:2,to:3,port:1}],settings:{hr:60,integrator:"backward_euler"}}};
const m=restoreGraph(old,catalog);assert.deepEqual(m.edges[0],{a:{node:"a",port:"p"},b:{node:"r",port:"in"}});assert.equal(m.settings.hr,60);
const subdivided=structuredClone(old);
subdivided.graph.settings={hr:60,integrator:"rk4",rk4_substeps:8};
assert.throws(()=>restoreGraph(subdivided,catalog),/RK4/);
old.graph.nodes[0].data.beta=.1;assert.throws(()=>restoreGraph(old,catalog),/未支持参数/);
for(const mutate of [
  x=>x.nodes[0].type="constructor",
  x=>x.nodes[0].params={unknown:1},
  x=>x.edges.push(x.edges[0]),
  x=>x.edges[0].a.port="unknown",
]){const x=structuredClone(demo);mutate(x);assert.throws(()=>restoreGraph(x,catalog));}
const wrapped={id:"tree",type:"Network1D",params:{config:{solver:{couplingConservativeJunctions:true},network:[{sn:1,tn:2},{sn:2,tn:3}]}},x:10,y:10};
const imported=restoreGraph({version:2,nodes:[wrapped],edges:[]},catalog);
assert.deepEqual(portsFor(imported.nodes[0],catalog),["n1","n3"]);
assert.equal(imported.nodes[0].params.config.solver.couplingConservativeJunctions,true);
for(const value of [undefined,false,null,0,1,"true",{},[]]){
    const legacy=structuredClone(wrapped);
    if(value===undefined)delete legacy.params.config.solver.couplingConservativeJunctions;
    else legacy.params.config.solver.couplingConservativeJunctions=value;
    const original=JSON.stringify(legacy);
    assert.throws(()=>restoreGraph({version:2,nodes:[legacy],edges:[]},catalog),/couplingConservativeJunctions=true/);
    assert.equal(JSON.stringify(legacy),original,"rejected import must not rewrite legacy physics");
}
console.log("mixed project roundtrip and supported v1 migration PASS");


const legacy={version:1,graph:{settings:{hr:75,integrator:"backward_euler"},nodes:[
  {id:1,x:-30,y:-20,data:{type:"Chamber",name:"LV",Ep:.056,Ea:2.87,Vinit:125,activation:"liang_ventricle"}},
  {id:2,x:160,y:0,data:{type:"Valve",name:"AV",R:.01}},
  {id:3,x:350,y:0,data:{type:"RCL",name:"aorta",from:"AO",C:1.2,Vinit:90,R:.04,L:.001}},
  {id:4,x:540,y:0,data:{type:"RC",name:"return",from:"SV",C:100,Vinit:690,R:.02}},
],edges:[{from:1,to:2,port:1},{from:2,to:3,port:1},{from:3,to:4,port:1},{from:4,to:1,port:1}]}};
const converted=restoreGraph(legacy,catalog);
assert.equal(converted.nodes.length,6);
assert.equal(converted.edges.length,6);
assert.equal(converted.nodes.find(n=>n.id==="LV").params.V0,0);
assert.deepEqual(converted.nodes.find(n=>n.id==="AO").params,{C:1.2,Vinit:90,V0:0});
assert.equal(converted.nodes.find(n=>n.id==="aorta").type,"RL");
assert.equal(converted.nodes.find(n=>n.id==="return").type,"R");
assert.ok(converted.nodes.every(n=>n.x>=0&&n.y>=0));
assert.ok(converted.edges.some(e=>e.a.node==="AO"&&e.b.node==="aorta"));
assert.ok(converted.edges.some(e=>e.a.node==="aorta"&&e.b.node==="SV"));
const bad=structuredClone(legacy);bad.graph.nodes[2].data.K=0.2;assert.throws(()=>restoreGraph(bad,catalog),/未支持参数/);
const feedback=structuredClone(legacy);feedback.graph.feedback=[{}];assert.throws(()=>restoreGraph(feedback,catalog),/反馈/);
console.log("legacy RC/RCL expansion and fail-closed feedback migration passed");

const periodic=JSON.parse(readFileSync(new URL("./static/multiscale-periodic_closed_loop.json",import.meta.url)));
const pg=restoreGraph(periodic,catalog);
assert.equal(pg.settings.periodic.phases,40);
assert.deepEqual(restoreGraph(JSON.parse(JSON.stringify(pg)),catalog),pg);
for(const bad of [{unknown:1},{phases:1},{max_cycles:201},{relative:.2},{volume_abs_m3:0},null]){
    const x=structuredClone(periodic);x.settings.periodic=bad;
    assert.throws(()=>restoreGraph(x,catalog));
}
console.log("periodic settings roundtrip and fail-closed controls passed");
