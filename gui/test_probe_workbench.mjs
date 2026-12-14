import assert from "node:assert/strict";
import {createProbeDataset,compareProbes,localPwv} from "./static/probe_workbench.js";
const times=Array.from({length:12},(_,i)=>i*.01);
const p=t=>10000+1000*Math.max(0,Math.min(1,(t-.02)/.03));
const fields=[];
for(const [cell,x,lag] of [["0",.01,0],["1",.11,.03]])for(const t of times)fields.push({domain:"2",vessel:"artery",cell,x_m:String(x),time_s:String(t),pressure_pa:String(p(t-lag)),flow_m3_s:"1e-6",area_m2:"1e-5"});
const lumped=times.map(t=>({domain:"0",name:"AO",quantity:"pressure_pa",time_s:String(t),value_si:String(p(t))}));
const group=JSON.stringify(["1d","2","artery"]),zero=JSON.stringify(["0d","0","AO"]);
const data=createProbeDataset({fields,lumped,id:"fixture"});
const probes=[{group,cell:"0"},{group,cell:"1"}];
const report=compareProbes(data,probes,"pressure_pa");
assert.equal(report.job_id,"fixture");assert.equal(report.series[0].rows.length,12);
assert.equal(report.series[0].unit,undefined);assert.equal(report.unit,"mmHg");
assert.ok(Math.abs(report.series[0].rows[0].value-10000/133.322387415)<1e-10);
assert.equal(compareProbes(data,[probes[0],{group:zero,cell:""}],"pressure_pa").series.length,2);
const pwv=localPwv(report,0,.11);
assert.ok(Math.abs(pwv.pwv_m_s-10/3)<1e-9);assert.ok(Math.abs(pwv.delay_s-.03)<1e-10);
assert.throws(()=>compareProbes(data,[probes[0],probes[0]],"pressure_pa"));
assert.throws(()=>compareProbes(data,[{group:zero,cell:""}],"area_m2"));
assert.throws(()=>localPwv(report,.02,.025));
assert.throws(()=>localPwv(compareProbes(data,[probes[0],{group:zero,cell:""}],"pressure_pa"),0,.11));
const missing=fields.filter((_,i)=>i!==0);
assert.throws(()=>compareProbes(createProbeDataset({fields:missing}),probes,"pressure_pa"),/时间网格/);
const bad=fields.map((r,i)=>i===0?{...r,pressure_pa:""}:r);
assert.throws(()=>compareProbes(createProbeDataset({fields:bad}),probes,"pressure_pa"),/缺失/);
const duplicate=[...fields,fields[0]];
assert.throws(()=>compareProbes(createProbeDataset({fields:duplicate}),probes,"pressure_pa"),/重复/);
const previous={...report,series:report.series.map((s,i)=>({...s,rows:s.rows.map((r,j)=>({...r,value_si:10000+(j%2?1000:0)}))}))};
assert.throws(()=>localPwv(previous,0,.11),/唯一/);
const identical={...report,series:[report.series[0],{...report.series[1],rows:report.series[0].rows}]};
assert.throws(()=>localPwv(identical,0,.11),/正向/);
const periodic={converged:false,channels:[
    {domain:"2",object:"artery",cell:"0",x_m:".01",kind:"pressure_pa",channel:"p"},
    {domain:"2",object:"artery",cell:"0",x_m:".01",kind:"area_m2",channel:"d2_artery_prev_a_0"},
    {domain:"2",object:"artery",cell:"0",x_m:".01",kind:"area_m2",channel:"a"},
    {domain:"0",object:"AO",cell:"",x_m:"",kind:"pressure_pa",channel:"z"},
    {domain:"2",object:"EON_J1 / port 0",cell:"",kind:"interface_inward_flow_m3_s",channel:"q"}],
    last:times.map(t=>({phase_s:String(t),p:String(p(t)),a:"1e-5",z:String(p(t))}))};
const per=createProbeDataset({periodic,id:"periodic"});
const pr=compareProbes(per,[probes[0],{group:zero,cell:""}],"pressure_pa");
assert.equal(pr.converged,false);assert.equal(pr.mode,"periodic");assert.equal(pr.series.length,2);
assert.equal(per.groups.size,2);assert.equal(per.groups.get(group).locations.get("0").channels.get("area_m2").channel,"a");
console.log("multi-probe physical identity, native time grid and guarded PWV tests passed");
