import assert from "node:assert/strict";
import {createProbeDataset} from "./static/probe_workbench.js";
import {nativeWaveInput,analyzeLocalWaves} from "./static/wave_analysis.js";
const close=(a,b,tol=1e-9)=>assert.ok(Math.abs(a-b)<=tol*Math.max(1,Math.abs(a),Math.abs(b)),a+" != "+b);
const rho=1060,c=5,z=rho*c;
const times=[0,.001,.004,.009,.017];
const f=[0,10,35,15,5],b=[0,2,-3,-8,5];
const source="analytic fixture";
function fixture(forward=f,backward=b){
    return times.map((t,i)=>{
        const area=.0001+i*.000002;
        const velocity=.2+(forward[i]-backward[i])/z;
        return {time_s:String(t),domain:"0",vessel:"artery",cell:"2",x_m:"0.1",pressure_pa:String(10000+forward[i]+backward[i]),flow_m3_s:String(velocity*area),area_m2:String(area)};
    });
}
const manifest={domains:[{dimension:"1d",config:{blood:{rho},network:[{label:"artery"}]}}]};
const probe={group:JSON.stringify(["1d","0","artery"]),cell:"2"};
function input(fields=fixture(),m=manifest){
    return nativeWaveInput(createProbeDataset({fields,id:"test"}),probe,m);
}
const options={waveSpeed:c,source,start:times[0],end:times.at(-1)};
const result=analyzeLocalWaves(input(),options);
assert.equal(result.samples.length,5);
assert.equal(result.intervals.length,4);
assert.equal(result.probe.cell,"2");
assert.equal(result.rho_kg_m3,rho);
assert.equal(result.wave_speed_source,source);
result.samples.forEach((s,i)=>{
    close(s.forward_pressure_change_pa,f[i]);
    close(s.backward_pressure_change_pa,b[i]);
    close(s.velocity_m_s,.2+(f[i]-b[i])/z);
});
result.intervals.forEach((s,i)=>{
    const dpF=f[i+1]-f[i],dpB=b[i+1]-b[i],dt=times[i+1]-times[i];
    close(s.dt_s,dt);
    close(s.t,(times[i]+times[i+1])/2);
    close(s.intensity_forward_w_m2,dpF*dpF/z);
    close(s.intensity_backward_w_m2,-dpB*dpB/z);
    close(s.rate_forward_w_m2_s2,dpF*dpF/(z*dt*dt));
    close(s.rate_backward_w_m2_s2,-dpB*dpB/(z*dt*dt));
    close(s.rate_net_w_m2_s2,s.rate_forward_w_m2_s2+s.rate_backward_w_m2_s2);
});
close(result.summary.backward_forward_pressure_range_ratio,13/35);
assert.equal(result.intervals[0].forward_kind,"compression");
assert.equal(result.intervals[1].backward_kind,"decompression");
const onlyF=analyzeLocalWaves(input(fixture(f,[0,0,0,0,0])),options);
for(const row of onlyF.intervals)close(row.intensity_backward_w_m2,0);
const onlyB=analyzeLocalWaves(input(fixture([0,0,0,0,0],b)),options);
for(const row of onlyB.intervals)close(row.intensity_forward_w_m2,0);
assert.equal(onlyB.summary.backward_forward_pressure_range_ratio,null);
const window=analyzeLocalWaves(input(),{...options,start:.001,end:.009});
assert.equal(window.samples.length,3);
assert.equal(window.samples[0].forward_pressure_change_pa,0);
assert.equal(window.samples[0].backward_pressure_change_pa,0);
for(const bad of [0,-1,Infinity,NaN])assert.throws(()=>analyzeLocalWaves(input(),{...options,waveSpeed:bad}));
assert.throws(()=>analyzeLocalWaves(input(),{...options,source:" "}));
assert.throws(()=>analyzeLocalWaves(input(),{...options,start:-1}));
assert.throws(()=>analyzeLocalWaves(input(),{...options,end:.001}));
assert.throws(()=>input(fixture(),null));
assert.throws(()=>input(fixture(),{domains:[{dimension:"1d",config:{blood:{rho},network:[{label:"other"}]}}]}));
assert.throws(()=>input(fixture(),{domains:[{dimension:"1d",config:{blood:{rho:-1},network:[{label:"artery"}]}}]}));
for(const field of ["pressure_pa","flow_m3_s","area_m2"])assert.throws(()=>input(fixture().map((r,i)=>i===2?{...r,[field]:""}:r)));
assert.throws(()=>input(fixture().map((r,i)=>i===2?{...r,area_m2:"0"}:r)));
assert.throws(()=>input([...fixture(),fixture()[0]]));
const periodic={converged:false,channels:[
    {domain:"0",object:"artery",cell:"2",x_m:"0.1",kind:"pressure_pa",channel:"p"},
    {domain:"0",object:"artery",cell:"2",x_m:"0.1",kind:"flow_m3_s",channel:"q"},
    {domain:"0",object:"artery",cell:"2",x_m:"0.1",kind:"area_m2",channel:"a"}
],last:fixture().map(r=>({phase_s:r.time_s,p:r.pressure_pa,q:r.flow_m3_s,a:r.area_m2}))};
const pd=createProbeDataset({periodic,id:"last-beat"});
const pr=analyzeLocalWaves(nativeWaveInput(pd,probe,manifest),options);
assert.equal(pr.mode,"periodic");
assert.equal(pr.converged,false);
close(pr.samples[2].forward_pressure_change_pa,f[2]);
console.log("native wave analysis: analytic forward/backward waves, irregular time grid, units, source identity, invalid data and periodic tests passed");
