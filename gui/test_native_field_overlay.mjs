import assert from "node:assert/strict";
import {mapFieldVessels,nativeFieldFrames,fieldColors} from "./static/native_field_overlay.js";
const catalog={Vessel1D:{dimension:"1d"},Network1D:{dimension:"1d"},R:{dimension:"0d"}};
const graph={nodes:[{id:"a",type:"Vessel1D"},{id:"tree",type:"Network1D",params:{config:{network:[{label:"root"},{label:"distal"}]}}},{id:"r",type:"R"}]};
const manifest={domains:[{dimension:"0d"},{dimension:"1d",config:{network:[{label:"a",M:2,L:.1},{label:"tree__root",M:2,L:.2}]}},{dimension:"1d",config:{network:[{label:"tree__distal",M:2,L:.1}]}}]};
const mapping=mapFieldVessels(graph,catalog,manifest);
assert.equal(mapping.size,3);assert.equal(mapping.get('["1","tree__root"]').inner,"root");
const fields=[];
for(const [time,shift] of [[0,0],[.1,10]])for(const v of mapping.values())for(let cell=0;cell<v.M;cell++){
    fields.push({time_s:String(time),domain:v.domain,vessel:v.vessel,cell:String(cell),x_m:String((cell+.5)*v.L/v.M),pressure_pa:String(100+cell+shift),flow_m3_s:String((cell===0?-2:3)*1e-6)});
}
const d=nativeFieldFrames(graph,catalog,manifest,{fields,id:"job1"});
assert.deepEqual(d.times,[0,.1]);
assert.deepEqual(d.ranges.pressure_pa,{min:100,max:111});
assert.deepEqual(d.ranges.flow_m3_s,{min:-3e-6,max:3e-6});
assert.deepEqual([...d.frames.get(.1).get('["1","a"]').pressure_pa],[110,111]);
assert.deepEqual(fieldColors(-3e-6,d.ranges.flow_m3_s,"flow_m3_s"),[36,91,156,255]);
assert.deepEqual(fieldColors(0,d.ranges.flow_m3_s,"flow_m3_s"),[244,246,248,255]);
assert.deepEqual(fieldColors(3e-6,d.ranges.flow_m3_s,"flow_m3_s"),[174,80,43,255]);
assert.deepEqual(fieldColors(NaN,d.ranges.flow_m3_s,"flow_m3_s"),[168,178,189,255]);
assert.throws(()=>nativeFieldFrames(graph,catalog,manifest,{fields:fields.slice(1)}));
assert.throws(()=>nativeFieldFrames(graph,catalog,manifest,{fields:[...fields,fields[0]]}));
const bad=fields.map((r,i)=>i===0?{...r,vessel:"wrong"}:r);
assert.throws(()=>nativeFieldFrames(graph,catalog,manifest,{fields:bad}));
const missing=fields.map((r,i)=>i===0?{...r,pressure_pa:""}:r);
assert.ok(Number.isNaN(nativeFieldFrames(graph,catalog,manifest,{fields:missing}).frames.get(0).get('["1","a"]').pressure_pa[0]));
const channels=[],last=[{phase_s:".05"},{phase_s:".1"}];
for(const v of mapping.values())for(let cell=0;cell<v.M;cell++)for(const kind of ["pressure_pa","flow_m3_s"]){
    const channel=v.vessel+"_"+cell+"_"+kind;
    channels.push({channel,domain:v.domain,object:v.vessel,kind,cell:String(cell),x_m:String((cell+.5)*v.L/v.M)});
    last[0][channel]=kind==="pressure_pa"?"100":"-0.000001";last[1][channel]=kind==="pressure_pa"?"110":"0.000002";
}
const per=nativeFieldFrames(graph,catalog,manifest,{periodic:{channels,last,converged:false}});
assert.equal(per.mode,"periodic");assert.equal(per.converged,false);assert.deepEqual(per.times,[.05,.1]);
assert.deepEqual(per.ranges.flow_m3_s,{min:-2e-6,max:2e-6});
assert.throws(()=>nativeFieldFrames(graph,catalog,manifest,{periodic:{channels:channels.slice(1),last}}));
console.log("native manifest identity, complete cell frame coverage, fixed signed color scale and periodic fields passed");
