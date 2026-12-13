import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {restoreGraph,portsFor} from "./static/multiscale_model.js";
const catalog=JSON.parse(readFileSync(new URL("./static/multiscale-catalog.json",import.meta.url)));
const demo=JSON.parse(readFileSync(new URL("./static/multiscale-example.json",import.meta.url)));
const g=restoreGraph(demo,catalog);assert.equal(g.nodes.length,5);assert.equal(g.edges.length,4);
assert.deepEqual(restoreGraph(JSON.parse(JSON.stringify(g)),catalog),g);
const old={version:1,graph:{nodes:[{id:1,x:1,y:1,data:{name:"a",type:"C",C:1,Vinit:5}},{id:2,x:2,y:2,data:{name:"r",type:"R",R:.1}},{id:3,x:3,y:3,data:{name:"b",type:"Pressure",P:5}}],edges:[{from:1,to:2,port:1},{from:2,to:3,port:1}],settings:{hr:60,integrator:"backward_euler"}}};
const m=restoreGraph(old,catalog);assert.deepEqual(m.edges[0],{a:{node:"a",port:"p"},b:{node:"r",port:"in"}});assert.equal(m.settings.hr,60);
old.graph.nodes[0].data.beta=.1;assert.throws(()=>restoreGraph(old,catalog),/未支持参数/);
for(const mutate of [
  x=>x.nodes[0].type="constructor",
  x=>x.nodes[0].params={unknown:1},
  x=>x.edges.push(x.edges[0]),
  x=>x.edges[0].a.port="unknown",
]){const x=structuredClone(demo);mutate(x);assert.throws(()=>restoreGraph(x,catalog));}
const wrapped={id:"tree",type:"Network1D",params:{config:{network:[{sn:1,tn:2},{sn:2,tn:3}]}},x:10,y:10};
const imported=restoreGraph({version:2,nodes:[wrapped],edges:[]},catalog);
assert.deepEqual(portsFor(imported.nodes[0],catalog),["n1","n3"]);
console.log("mixed project roundtrip and supported v1 migration PASS");
