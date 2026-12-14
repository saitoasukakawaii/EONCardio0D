import assert from "node:assert/strict";
import {defaultLayout,addLayoutGroup,setGroupCollapsed,collapsedProjection,restoreWorkspace,workspaceDocument} from "./static/workspace_layout.js";
import {physicalIdentity} from "./static/graph_history.js";
import {nativeTerminalPorts,transientPortFrames,periodicPortFrames,arrowDirection} from "./static/native_flow_overlay.js";

const ep=(node,port)=>({node,port}),edge=(a,b)=>({a,b});
const catalog={R:{dimension:"0d"},C:{dimension:"0d"},Junction:{dimension:"topology"},Vessel1D:{dimension:"1d"},Network1D:{dimension:"1d"}};
const graph={version:2,settings:{},nodes:[
    {id:"r",type:"R",x:0,y:20},{id:"hub",type:"Junction",x:100,y:20},{id:"a",type:"Vessel1D",x:200,y:20},
    {id:"tree",type:"Network1D",x:200,y:120,params:{config:{network:[{label:"branch",sn:1,tn:2}]}}},
    {id:"c",type:"C",x:400,y:20}],edges:[
    edge(ep("r","out"),ep("hub","p")),edge(ep("hub","p"),ep("a","in")),
    edge(ep("hub","p"),ep("tree","n1")),edge(ep("a","out"),ep("c","p"))]};
const original=physicalIdentity(graph);
const group=addLayoutGroup(defaultLayout(),graph,"subsystem",["hub","a"]);
const folded=setGroupCollapsed(group.layout,graph,group.id,true);
const p=collapsedProjection(folded,graph);
assert.equal(p.groups.size,1);
assert.deepEqual([...p.internalEdges],[1]);
assert.deepEqual(p.groups.get(group.id).ports,[ep("a","out"),ep("hub","p")]);
assert.equal(p.owners.get("hub").owner,"@group_1");
assert.equal(physicalIdentity(graph),original);
const roundtrip=restoreWorkspace(JSON.parse(JSON.stringify(workspaceDocument(graph,folded))),g=>g);
assert.deepEqual(roundtrip.layout,folded);
assert.equal(collapsedProjection(setGroupCollapsed(folded,graph,group.id,false),graph).internalEdges.size,0);
assert.throws(()=>setGroupCollapsed(folded,graph,"missing",true));
assert.throws(()=>restoreWorkspace({...workspaceDocument(graph,folded),layout:{...folded,groups:[{...folded.groups[0],collapsed:"yes"}]}},g=>g));
const second=addLayoutGroup(folded,graph,"two",["r","tree"]);
const two=collapsedProjection(setGroupCollapsed(second.layout,graph,second.id,true),graph);
assert.equal(two.groups.size,2);
assert.equal(two.internalEdges.size,1);
assert.deepEqual(two.groups.get(second.id).ports,[ep("r","out"),ep("tree","n1")]);

const manifest={domains:[{dimension:"0d",ports:["J"]},{dimension:"1d",ports:[1,2,3],config:{network:[{label:"a",sn:1,tn:3,inlet:"external",outletType:"external"},{label:"tree__branch",sn:2,tn:4,inlet:"external"}]}},{dimension:"storage",ports:[0]}],junctions:[{name:"J",ports:[{model:0,port:0},{model:1,port:0},{model:1,port:1}]},{name:"K",ports:[{model:1,port:2},{model:2,port:0}]}]};
const ports=nativeTerminalPorts(graph,catalog,manifest);
assert.deepEqual(ports.map(p=>[p.key,p.junction,p.domain,p.port]),[["a:in","J",1,0],["a:out","K",1,2],["tree:n1","J",1,1]]);
const rows=[];
for(const [t0,t1,vs] of [["0","0.1",["2e-6","-3e-6","0"]],["0.1","0.3",["-2e-6","4e-6","1e-6"]]]){
    ports.forEach((p,i)=>rows.push({junction:p.junction,domain:String(p.domain),port:String(p.port),t0_s:t0,t1_s:t1,inward_volume_m3:vs[i]}));
}
const audit={accepted_steps:2,t0_s:0,t1_s:.3};
const frames=transientPortFrames(ports,rows,audit);
assert.equal(frames.length,2);
assert.ok(Math.abs(frames[0].values.get("a:in")-20)<1e-12);
assert.ok(Math.abs(frames[0].values.get("a:out")+30)<1e-12);
assert.equal(frames[0].values.get("tree:n1"),0);
assert.ok(Math.abs(frames[1].values.get("a:in")+10)<1e-12);
assert.throws(()=>transientPortFrames(ports,rows.slice(1),audit));
assert.throws(()=>transientPortFrames(ports,[...rows,rows[0]],audit));
assert.throws(()=>transientPortFrames(ports,rows.slice(0,3),audit));
assert.throws(()=>nativeTerminalPorts(graph,catalog,{...manifest,junctions:manifest.junctions.slice(0,1)}));
const channels=ports.map(p=>({channel:"q_d"+p.domain+"_p"+p.port,kind:"interface_inward_flow_m3_s",domain:String(p.domain),junction:p.junction,object:p.junction+" / port "+p.port}));
const periodic={channels,period_s:.3,last:[{phase_s:"0.1",q_d1_p0:"1e-6",q_d1_p1:"0",q_d1_p2:"-2e-6"},{phase_s:"0.3",q_d1_p0:"-1e-6",q_d1_p1:"3e-6",q_d1_p2:"1e-6"}]};
const phases=periodicPortFrames(ports,periodic);
assert.equal(phases[0].t0,0);
assert.equal(phases[0].values.get("a:in"),1);
assert.equal(phases[1].values.get("a:in"),-1);
assert.throws(()=>periodicPortFrames(ports,{...periodic,last:periodic.last.slice(0,1)}));
assert.throws(()=>periodicPortFrames(ports,{...periodic,channels:channels.slice(1)}));
assert.equal(arrowDirection(1,1),-1);
assert.equal(arrowDirection(-1,1),1);
assert.equal(arrowDirection(1,-1),1);
assert.equal(arrowDirection(-1,-1),-1);
assert.equal(arrowDirection(0,1),0);
console.log("collapsed endpoint projection, native terminal mapping, accepted flow frames, sign and phase coverage passed");
