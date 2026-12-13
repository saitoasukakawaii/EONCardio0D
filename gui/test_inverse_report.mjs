import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('./static/inverse-report.js',import.meta.url),'utf8');
const {parseInverseReport}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const fixture={schema:1,names:['R','<img src=x onerror=alert(1)>'],initial:[1,1],calibration:{parameters:[1.2,0.8],reason:'converged',trace:[{iteration:1,objective:0.01}]},posterior:{standard_deviation:[0.2,0.3],covariance:[[0.04,0.01],[0.01,0.09]]},data_objective_initial:1,data_objective_final:0.01,holdout_initial:2,holdout_final:0.02,actual_solver_calls:12};
const parse=x=>parseInverseReport(JSON.stringify(x));
assert.deepEqual(parse(fixture).recovered,[1.2,0.8]);
assert.equal(parse(fixture).names[1],fixture.names[1]); // literal text, never HTML
for(const mutate of [r=>r.schema=2,r=>r.names=['R','R'],r=>r.posterior.covariance[0][1]=0.02,r=>r.posterior.standard_deviation[0]=0,r=>r.actual_solver_calls=-1,r=>r.calibration.reason='PASS',r=>r.calibration.parameters.push(1),r=>r.holdout_final=null]){
  const bad=structuredClone(fixture);mutate(bad);assert.throws(()=>parse(bad));
}
assert.throws(()=>parseInverseReport('{'));
console.log('inverse report parser: valid and 9 invalid cases PASS');
