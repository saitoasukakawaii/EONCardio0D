import assert from "node:assert/strict";
import {BACKENDS,parseStrictJSON,validateJob,exportJob,switchBackend,exampleJob,parseJob,modelOf,validateModel} from "./static/phase_inverse_job.js";

const sample=exampleJob();
assert.equal(validateJob(sample).training,1);
assert.equal(validateJob(sample).holdout,1);
assert.equal(validateJob(parseJob(exportJob(sample))).backend,"native_adjoint");
assert.doesNotThrow(()=>validateModel(modelOf(sample)));
for(const backend of BACKENDS)assert.equal(validateJob({...sample,backend}).backend,backend);
for(const raw of ['{"a":1,"\\u0061":2}','[1e400]','{"a":1,}','[1] []','{"x":"\\ud800"}','['.repeat(33)+'0'+']'.repeat(33)])
    assert.throws(()=>parseStrictJSON(raw));
assert.throws(()=>parseStrictJSON('"'+ "x".repeat(1024*1024)+'"'));
for(const backend of [null,"other",1])assert.throws(()=>validateJob({...sample,backend}));
assert.throws(()=>validateJob({...sample,options:null}));
assert.throws(()=>validateJob({...sample,unknown:1}));
assert.throws(()=>validateJob({...sample,variables:[...sample.variables,{...sample.variables[0],phase:"rest"}]}));
assert.throws(()=>validateJob({...sample,observations:sample.observations.map(x=>({...x,role:"holdout"}))}));
const changed=structuredClone(sample);changed.variables[0].initial=2;
assert.throws(()=>validateJob(changed));
changed.variables[0].initial=0;changed.variables[0].upper=10000;
assert.throws(()=>validateJob(changed));
for(const edit of [o=>o.step=41,o=>o.weight=-1,o=>o.name="missing",o=>o.target=Infinity,o=>o.id=sample.observations[1].id]){
    const job=structuredClone(sample);edit(job.observations[0]);assert.throws(()=>validateJob(job));
}
const big={...sample,backend:"eonopt_matrix_free_trust",observations:Array.from({length:4096},(_,i)=>({...sample.observations[0],id:"o"+i}))};
assert.equal(validateJob(big).training,4096);
assert.equal(parseJob(exportJob(big)).observations.length,4096);
assert.throws(()=>validateJob({...big,backend:"native_adjoint"}));
assert.throws(()=>validateJob({...big,observations:[...big.observations,{...big.observations[0],id:"extra"}]}));
assert.throws(()=>validateJob({...sample,backend:"eonopt_trust",observations:big.observations.slice(0,17)}));
assert.doesNotThrow(()=>validateJob({...sample,backend:"eonopt_trust",observations:big.observations.slice(0,16)}));
assert.throws(()=>validateJob({...sample,backend:"eonopt_trust",options:{min_radius:20}}));
assert.throws(()=>validateJob({...sample,backend:"eonopt_trust",options:{max_actions:50001}}));
assert.throws(()=>validateJob({...sample,backend:"eonopt_pattern",options:{initial_step:.1,step_tolerance:.2}}));
assert.throws(()=>switchBackend({...sample,options:{max_backtracks:4}},"eonopt_trust"));
const source={...sample,options:{max_backtracks:4,max_evaluations:10}};
const switched=switchBackend(source,"eonopt_matrix_free_trust",true);
assert.deepEqual(switched.options,{max_evaluations:10});
assert.equal(source.options.max_backtracks,4);
assert.equal(switched.observations,source.observations);
console.log("phase inverse editor: strict JSON, native schema, backend limits, coordinate bounds, work and option guards passed");
