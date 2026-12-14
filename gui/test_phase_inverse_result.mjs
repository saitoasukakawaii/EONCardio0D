import assert from "node:assert/strict";
import {exampleJob,modelOf,parseJob} from "./static/phase_inverse_job.js";
import {inspectResult,parseReport} from "./static/phase_inverse_result.js";
const clone=x=>JSON.parse(JSON.stringify(x));
const job=exampleJob(),model=clone(modelOf(job));
model.phases[0].storage[0].compliance=3;
const fit={schema_version:1,backend:"native_adjoint",status:"converged",converged:true,stationary:true,
    gradient_tolerance:1e-8,projected_gradient_inf:0,coordinates:[Math.log(1.5)],gradient:[0],
    evaluations:3,data_loss:0,regularization_loss:0,optimizer:{stop:"converged"},
    observations:job.observations.map(o=>({id:o.id,role:o.role,target:o.target,weight:o.weight,predicted:o.target,residual:0})),
    fitted_model:model};
const ok=inspectResult(parseJob(JSON.stringify(job)),parseReport(JSON.stringify(fit)));
assert.equal(ok.groups.length,2);
assert.equal(ok.rank,null);
assert.equal(ok.rows[1].time_s,1);
const noisy=clone(fit);noisy.observations[1].predicted=12;noisy.observations[1].residual=2;
assert.equal(inspectResult(job,noisy).groups[1].rmse,2);
assert.equal(inspectResult(job,noisy).data_loss,0);
for(const change of [
    r=>r.observations.reverse(),r=>r.observations[0].weight=2,r=>r.observations[0].residual=1,
    r=>r.data_loss=3,r=>r.coordinates[0]=2,r=>r.fitted_model.phases[0].storage[0].compliance=4,
    r=>r.gradient[0]=1,r=>r.stationary=false,r=>r.converged=false,r=>r.evaluations=0,
]){
    const bad=clone(fit);change(bad);assert.throws(()=>inspectResult(job,bad));
}
const wide=clone(job);wide.backend="eonopt_trust";
wide.variables.push({...wide.variables[0],name:"b"});
const wideFit=clone(fit);wideFit.backend=wide.backend;wideFit.coordinates.push(0);wideFit.gradient.push(0);
wideFit.optimizer.training_data_rank={rank:1,nullity:1,singular_values:[1],cutoff:1e-8,full_column_condition:null};
assert.equal(inspectResult(wide,wideFit).rank.nullity,1);
wideFit.optimizer.training_data_rank.singular_values.push(0);
assert.throws(()=>inspectResult(wide,wideFit));
wide.backend="eonopt_matrix_free_trust";wideFit.backend=wide.backend;
wideFit.optimizer.training_data_rank={rank:1,nullity:1,singular_values:[1],cutoff:1e-8,full_column_condition:null};
assert.throws(()=>inspectResult(wide,wideFit));
wideFit.optimizer.training_data_rank=null;assert.equal(inspectResult(wide,wideFit).rank,null);
assert.throws(()=>parseReport('{"a":1,"a":2}'));
assert.throws(()=>parseReport('{"x":1e999}'));
console.log("native report pairing, independent grouped errors and loss, rectangular rank, holdout and rejection passed");
