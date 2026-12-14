import assert from "node:assert/strict";
import {auditCoupling} from "./static/coupling_audit.js";
const interfaces=[],ledger=[],exchanges=[];
const receipt={status:"completed",accepted_steps:2};
for(const [t0_s,t1_s,v] of [["0","0.1",2e-6],["0.1","0.2",-3e-6]]){
    interfaces.push({time_s:t1_s,junction:"J",residual_m3:"0",iterations:"3",rejected_steps:"1"});
    for(const [domain,q] of [["0",v],["1",-v]]){
        exchanges.push({t0_s,t1_s,junction:"J",domain,port:"0",inward_volume_m3:String(q)});
        ledger.push({t0_s,t1_s,domain,delta_storage_m3:String(q),port_inward_m3:String(q),other_inward_m3:"0",residual_m3:"0"});
    }
}
const run=(i=interfaces,l=ledger,e=exchanges,r=receipt)=>auditCoupling(i,l,e,r);
const a=run();
assert.equal(a.accepted_steps,2);assert.equal(a.rejected_steps,2);assert.equal(a.max_newton_iterations,3);
assert.equal(a.global_storage_minus_external_m3,0);assert.equal(a.junctions[0].max_abs_residual,0);
assert.ok(Math.abs(a.ports[0].cumulative_inward+1e-6)<1e-20);
assert.ok(Math.abs(a.ports[0].last_mean_flow+3e-5)<1e-18);
assert.deepEqual(run([...interfaces].reverse(),[...ledger].reverse(),[...exchanges].reverse()),a);
assert.throws(()=>run(interfaces,ledger,exchanges.slice(1)));
assert.throws(()=>run(interfaces,ledger,[...exchanges,exchanges[0]]));
assert.throws(()=>run(interfaces,ledger,exchanges.map((r,i)=>i===0?{...r,inward_volume_m3:""}:r)));
assert.throws(()=>run(interfaces,ledger,exchanges,{...receipt,accepted_steps:3}));
assert.throws(()=>run(interfaces.map((r,i)=>i===0?{...r,time_s:"0.11"}:r)));
assert.equal(run(interfaces.map((r,i)=>i===0?{...r,residual_m3:"1e-7"}:r)).max_reported_discrepancy_m3,1e-7);
// Two independent junctions share one accepted-step clock: count retries once.
const j2=interfaces.map(r=>({...r,junction:"K"}));
const e2=exchanges.map(r=>({...r,junction:"K",domain:String(Number(r.domain)+2)}));
const l2=ledger.map(r=>({...r,domain:String(Number(r.domain)+2)}));
const b=run([...interfaces,...j2],[...ledger,...l2],[...exchanges,...e2]);
assert.equal(b.rejected_steps,2);assert.equal(b.junctions.length,2);assert.equal(b.domains.length,4);
assert.throws(()=>run([...interfaces,...j2.map(r=>({...r,rejected_steps:"5"}))],[...ledger,...l2],[...exchanges,...e2]));
console.log("coupling audit reconstruction, reversal, clock integrity and discrepancy checks passed");
