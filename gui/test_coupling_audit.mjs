import assert from "node:assert/strict";
import {reviewRunDiagnostics,parseReviewLimits} from "./static/run_diagnostics.js";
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

const h=c=>c.repeat(64),manifest={version:1,domains:[{},{}],junctions:[{name:"J",ports:[{model:0,port:0},{model:1,port:0}]}]};
const report={format:"eon-native-computation-report",schema_version:1,job_id:"a".repeat(32),mode:"transient",converged:null,manifest,native_completion:receipt,
    provenance:{manifest_sha256:h("a"),source_graph_sha256:h("b"),completion_sha256:h("c")},independent_transient_audit:a};
const review=reviewRunDiagnostics(report,{interface_step_m3:0,interface_flow_m3_s:"1e-10",domain_step_m3:"0",global_budget_m3:0,reconstruction_m3:0},"captured_in_current_session");
assert.equal(review.status_counts.within_declared_limit,6);
assert.equal(review.status_counts.exceeds_declared_limit,0);
assert.equal(review.facts.rejected_steps,2);
assert.equal(review.checks.find(c=>c.kind==="interface_flow_m3_s").unit,"m³/s");
assert.equal(reviewRunDiagnostics(report).status_counts.not_configured,6);
assert.equal(reviewRunDiagnostics({...report,independent_transient_audit:null},{global_budget_m3:1e-9}).status_counts.unavailable,5);
const discrepancy=reviewRunDiagnostics({...report,independent_transient_audit:{...a,max_reported_discrepancy_m3:1e-7}},{reconstruction_m3:1e-9});
assert.equal(discrepancy.status_counts.exceeds_declared_limit,1);
assert.throws(()=>reviewRunDiagnostics({...report,manifest:{...manifest,junctions:[{...manifest.junctions[0],name:"wrong"}]}}),/未覆盖/);
assert.throws(()=>reviewRunDiagnostics({...report,independent_transient_audit:{...a,ports:a.ports.slice(1)}}),/端口身份/);
assert.throws(()=>parseReviewLimits({global_budget_m3:"-1"}));
assert.throws(()=>parseReviewLimits({global_budget_m3:"Infinity"}));
assert.throws(()=>parseReviewLimits({unrecognized:0}));
const periodic={...report,mode:"periodic",converged:true,native_completion:{status:"completed",mode:"periodic",converged:true},periodic_metadata:{cycles:4,max_cycles:10,stable_cycles:2,required_stable_cycles:2,worst_scaled_error:.3,converged:true,global_budget_m3:-1e-8}};
const p=reviewRunDiagnostics(periodic,{global_budget_m3:1e-7},"imported_archive_raw_files_not_reverified");
assert.equal(p.status_counts.within_declared_limit,1);assert.equal(p.status_counts.unavailable,4);
assert.equal(p.checks[0].source,"native_periodic_metadata");assert.equal(p.checks[0].value,1e-8);
assert.equal(p.facts.native_worst_scaled_error,.3);
assert.throws(()=>reviewRunDiagnostics({...periodic,periodic_metadata:{...periodic.periodic_metadata,worst_scaled_error:1.2}}),/收敛声明/);
assert.throws(()=>reviewRunDiagnostics({...periodic,periodic_metadata:{...periodic.periodic_metadata,stable_cycles:4}}),/拍数/);
console.log("manifest-covered diagnostic review, explicit limits, missing evidence and native periodic receipt guards passed");
