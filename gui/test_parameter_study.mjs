import assert from "node:assert/strict";
import {collectChannels,sampleTimes,parseTargets,collectParameters,designRows} from "./static/parameter_study.js";
const a=collectChannels({fields:[{time_s:"0",domain:"1",vessel:"a",cell:"0",pressure_pa:"100",flow_m3_s:"1",area_m2:"2"},{time_s:"1",domain:"1",vessel:"a",cell:"0",pressure_pa:"110",flow_m3_s:"2",area_m2:"3"}],
lumped:[{time_s:"0",domain:"0",name:"LV",quantity:"volume_m3",value_si:"1"},{time_s:"1",domain:"0",name:"LV",quantity:"volume_m3",value_si:"2"}]});
assert.equal(a.length,4);assert.deepEqual(sampleTimes(a[0].points),[0,1]);
const text="channel,time_s,observed_si,sigma_si\n1,0,100,1\n1,1,110,1\n2,0,1,0.1\n2,1,2,0.1";
const parsed=parseTargets(text,[a[0],a[1]]);assert.equal(parsed.length,2);assert.equal(parsed[0].samples[1][1],110);
assert.throws(()=>parseTargets(text.replace("110,1","110,0"),[a[0],a[1]]));
assert.throws(()=>parseTargets(text.replace("110,1",",1"),[a[0],a[1]]));
assert.throws(()=>parseTargets(text.replace("1,1,110","1,0,110"),[a[0],a[1]]));
assert.throws(()=>parseTargets(text,[a[0]]));
console.log("parameter-study GUI data contracts passed");

const ps=collectParameters({nodes:[{id:"tree",type:"Network1D",params:{config:{network:[
    {label:"a",E:700000,R0:.003,h0:.0003,sn:1,tn:2},
    {label:"b",E:500000,Rp:.002,Rd:.0018,h0:.0002},
    {label:"v",vesselType:"vein",E:70000,R0:.005,h0:.0005}
]}}}]});
assert.equal(ps.length,10);
assert.ok(ps.some(p=>p.vessel==="b"&&p.key==="Rp"));
assert.ok(!ps.some(p=>p.key==="sn"));
assert.equal(designRows("morris",8,4),36);
assert.equal(designRows("sobol",8,8),80);
assert.throws(()=>designRows("sobol",9,8));
assert.throws(()=>designRows("morris",2,1));
