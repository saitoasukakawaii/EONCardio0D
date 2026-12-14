import assert from "node:assert/strict";
import {freezeReferenceProtocol,evaluateReferenceProtocol} from "./static/reference_protocol.js";
import {parseReference,nativeSeries,compareWaveforms} from "./static/waveform_compare.js";

const eq=(a,b)=>assert.ok(Math.abs(a-b)<1e-10, a+" != "+b);
const ref=parseReference("\ufeffphase_s,pressure_mmhg\r\n0,10\r\n0.5,20\r\n1,30\r\n","pressure_pa");
assert.equal(ref.unit,"mmHg");assert.deepEqual(ref.points,[[0,10],[.5,20],[1,30]]);
const si=parseReference("phase_s,pressure_pa\n0,133.322387415\n1,266.64477483","pressure_pa");
eq(si.points[0][1],1);eq(si.points[1][1],2);
const native=nativeSeries([{phase_s:"0",p:"1333.22387415"},{phase_s:"1",p:"3999.67162245"}],"p","pressure_pa");
const exact=compareWaveforms(native,ref.points);eq(exact.rmse,0);eq(exact.mae,0);eq(exact.bias,0);assert.equal(exact.matched_samples,3);
const partial=compareWaveforms([[0,0],[1,10]], [[-1,99],[0,1],[.5,4],[1,8],[2,0]]);
assert.equal(partial.matched_samples,3);eq(partial.sample_coverage,.6);eq(partial.bias,2/3);eq(partial.mae,4/3);eq(partial.rmse,Math.sqrt(2));eq(partial.max_abs_error,2);
const shifted=compareWaveforms([[0,0],[1,10]],[[-.25,0],[.75,10]],.25);eq(shifted.rmse,0);assert.equal(shifted.pairs[0].reference_phase_s,-.25);
assert.throws(()=>parseReference("phase_s,volume_ml\n0,1\n1,2","pressure_pa"),/表头/);
assert.throws(()=>parseReference("phase_s,flow_ml_s\n0,1\n1,2","interface_inward_flow_m3_s"),/表头/);
for(const s of ["0,1\n0,2","1,1\n0,2","0,\n1,2","0,NaN\n1,2","0,0x10\n1,2","0,1,3\n1,2","0,1\n\n1,2"])assert.throws(()=>parseReference("phase_s,pressure_mmhg\n"+s,"pressure_pa"));
assert.throws(()=>nativeSeries([{phase_s:"0",p:""},{phase_s:"1",p:"2"}],"p","pressure_pa"));
assert.throws(()=>compareWaveforms([[0,1],[1,2]],[[3,1],[4,2]]),/重叠/);
assert.throws(()=>compareWaveforms([[0,1],[1,2]],[[0,1],[1,2]],""));
assert.throws(()=>compareWaveforms([[0,1],[1,2]],[[0,1],[1,2]],Infinity));
for(const [kind,alternate,siValue,displayValue] of [
    ["volume_m3","volume_ml",.000001,1],
    ["flow_m3_s","flow_ml_s",-.000002,-2],
    ["area_m2","area_mm2",.000003,3],
    ["interface_pressure_pa","interface_pressure_mmhg",133.322387415,1],
    ["interface_inward_flow_m3_s","interface_inward_flow_ml_s",-.000004,-4]
]){
    const si=parseReference("phase_s,"+kind+"\n0,"+siValue+"\n1,"+siValue,kind);
    const display=parseReference("phase_s,"+alternate+"\n0,"+displayValue+"\n1,"+displayValue,kind);
    eq(compareWaveforms(si.points,display.points).rmse,0);
}
assert.throws(()=>compareWaveforms([[-1e308,0],[1e308,1]],[[-1,0],[1,1]]),/跨度/);
console.log("Reference waveform tests passed");

const h=c=>c.repeat(64),run={id:"a".repeat(32),cycles:3,converged:true,period_s:1,provenance:{source_graph_sha256:h("1"),manifest_sha256:h("2"),completion_sha256:h("3"),periodic_metadata_sha256:h("4")}};
const channel={channel:"p",kind:"pressure_pa",object:"artery",domain:"1",cell:"0",x_m:".01"};
const opts={run,channel,reference:{source:"synthetic fixture",file:"ref.csv",sha256:h("5")},offset:"0",limits:{max_rmse:"0.1",max_abs_error:"0.2",min_sample_coverage:"1",max_native_gap_s:"1"}};
const protocol=freezeReferenceProtocol(opts);
assert.equal(protocol.unit,"mmHg");assert.equal(protocol.reference.sha256,h("5"));
assert.equal(exact.max_native_interpolation_gap_s,1);
assert.equal(evaluateReferenceProtocol(protocol,exact).criteria_met,true);
const strict=freezeReferenceProtocol({...opts,limits:{...opts.limits,max_native_gap_s:"0.5"}});
assert.equal(evaluateReferenceProtocol(strict,exact).criteria_met,false);
assert.equal(evaluateReferenceProtocol(protocol,partial).criteria_met,false);
const exactSamples=compareWaveforms([[0,1],[1,2]],[[0,1],[1,2]]);
assert.equal(exactSamples.max_native_interpolation_gap_s,0);
const diagnostic=freezeReferenceProtocol({...opts,run:{...run,converged:false}});
assert.equal(evaluateReferenceProtocol(diagnostic,exact).status,"diagnostic_only_nonconverged");
assert.equal(evaluateReferenceProtocol(diagnostic,exact).criteria_met,false);
assert.throws(()=>evaluateReferenceProtocol(protocol,shifted),/冻结协议/);
assert.throws(()=>freezeReferenceProtocol({...opts,limits:{...opts.limits,min_sample_coverage:"1.01"}}));
assert.throws(()=>freezeReferenceProtocol({...opts,limits:{...opts.limits,max_rmse:""}}));
assert.throws(()=>freezeReferenceProtocol({...opts,reference:{...opts.reference,sha256:"bad"}}));
assert.throws(()=>freezeReferenceProtocol({...opts,run:{...run,provenance:{}}}));
console.log("reference byte identity, frozen thresholds, interpolation gap and convergence qualification guards passed");
