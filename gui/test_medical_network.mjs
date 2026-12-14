import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,mkdtempSync,writeFileSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {spawnSync} from "node:child_process";
import {verifyNetworkFiles,buildMedicalGraph} from "./static/medical_network.js";
import {restoreGraph} from "./static/multiscale_model.js";
const enc=x=>new TextEncoder().encode(JSON.stringify(x)),decode=x=>JSON.parse(new TextDecoder().decode(x));
const digest=async x=>createHash("sha256").update(x).digest("hex"),copy=x=>JSON.parse(JSON.stringify(x));
const branch=(id,parent,tag,points,r)=>{
    const s=[0];for(let i=1;i<points.length;i++)s.push(s.at(-1)+Math.hypot(...points[i].map((v,j)=>v-points[i-1][j])));
    return {id,parent,from_node:parent===null?"inlet":parent+"_end",to_node:id+"_end",outlet_tag:tag,points_m:points,s_m:s,
        radius_m:r,area_m2:r.map(x=>Math.PI*x*x),wall_thickness_m:r.map(()=>.0002),young_pa:700000,wall_source:"user_assumption",length_m:s.at(-1)};
};
const network={schema:"eonmedimage.cardio-network",version:1,units:"SI",coordinate_system:"LPS",eoncardio1d_native_import_qualified:false,
    root:"b0001",density_kg_m3:1060,viscosity_pa_s:.004,branches:[
        branch("b0001",null,null,[[0,0,0],[0,0,.01],[0,0,.02]],[.003,.0028,.0027]),
        branch("b0002","b0001",2,[[0,0,.02],[.005,0,.03]],[.002,.002]),
        branch("b0003","b0001",100,[[0,0,.02],[-.005,0,.03]],[.002,.0018])
    ]};
const raw=enc(network),sha=await digest(raw),manifest={schema:"eonmedimage.network-bundle",version:1,native_1d_qualified:false,files:{"network.si.json":sha}};
const entries=[{path:"manifest.json",bytes:enc(manifest)},{path:"network.si.json",bytes:raw}];
const verified=await verifyNetworkFiles(entries,{digest,decode});
assert.equal(verified.network_sha256,sha);
assert.equal(verified.manifest_sha256,await digest(entries[0].bytes));
assert.equal(verified.native_0d_present,false);
await assert.rejects(()=>verifyNetworkFiles([...entries,{path:"other.json",bytes:raw}],{digest,decode}));
await assert.rejects(()=>verifyNetworkFiles([entries[0],{...entries[1],bytes:enc({...network,root:"b0002"})}],{digest,decode}));
await assert.rejects(()=>verifyNetworkFiles([entries[0],entries[1],entries[1]],{digest,decode}));
const options={inlet_pressure_pa:11000,inlet_R_pa_s_m3:1e7,reference_pressure_pa:10000,target_cell_length_m:.002,
    terminal_loads:{"2":{R_pa_s_m3:1e8,distal_pressure_pa:9000},"100":{R_pa_s_m3:2e8,distal_pressure_pa:8500}},
    settings:{hr:75,duration_s:.004,macro_dt_s:.0004,max_0d_dt_s:.0002,cfl:.5,initial_pressure_pa:10000,field_stride:1}};
const result=buildMedicalGraph(network,options),g=result.graph;
assert.equal(result.segments.length,4);
assert.equal(g.nodes.filter(n=>n.type==="TaperedVessel1D").length,3);
assert.equal(g.nodes.filter(n=>n.type==="Vessel1D").length,1);
assert.equal(g.nodes.filter(n=>n.type==="Junction").length,1);
assert.equal(g.nodes.find(n=>n.id==="med_inlet_R").params.R,1e7*1e-6/133.322387415);
assert.equal(g.nodes.find(n=>n.id==="b0003_distal").params.P,8500/133.322387415);
assert.equal(result.segments[0].radius_end_m,result.segments[1].radius_start_m);
assert.equal(g.settings.rho,network.density_kg_m3);
assert.equal(g.settings.mu,network.viscosity_pa_s);
assert.equal(g.settings.integrator,"backward_euler");
assert.equal(result.total_cells,result.segments.reduce((n,s)=>n+s.cells,0));
assert.deepEqual(network,verified.network);
for(const [key,mutate] of [
    ["wall",n=>n.branches[0].wall_thickness_m[1]=.001],
    ["radius",n=>n.branches[0].radius_m[1]=.005],
    ["arc",n=>n.branches[0].s_m[1]=.005],
    ["endpoint",n=>n.branches[1].points_m[0][2]=.03],
    ["parent",n=>n.branches[1].parent="b9999"],
    ["tag",n=>n.branches[1].outlet_tag=100],
    ["cycle",n=>n.branches[0].parent="b0003"]
]){const n=copy(network);mutate(n);assert.throws(()=>buildMedicalGraph(n,options),undefined,key);}
assert.throws(()=>buildMedicalGraph(network,{...options,terminal_loads:{}}));
assert.throws(()=>buildMedicalGraph(network,{...options,inlet_R_pa_s_m3:0}));
assert.throws(()=>buildMedicalGraph(network,{...options,target_cell_length_m:1e-10}));
assert.throws(()=>buildMedicalGraph(network,{...options,settings:{...options.settings,field_stride:0}}));
const catalog=JSON.parse(readFileSync(new URL("./static/multiscale-catalog.json",import.meta.url),"utf8"));
const restored=restoreGraph(g,catalog);
assert.deepEqual(restored.nodes,g.nodes);
assert.deepEqual(restored.edges,g.edges);
// Matching native compiler, not a numerical solve.
if(process.env.EON_MULTISCALE_COMPILER){
    const dir=mkdtempSync(join(tmpdir(),"eon-med-native-"));
    try{
        const input=join(dir,"graph.json"),out=join(dir,"manifest.json");writeFileSync(input,JSON.stringify(restored));
        const r=spawnSync("python3",[process.env.EON_MULTISCALE_COMPILER,input,"--out",out],{encoding:"utf8"});
        assert.equal(r.status,0,r.stderr);
        const compiled=JSON.parse(readFileSync(out,"utf8"));
        assert.equal(compiled.version,1);
        assert.ok(compiled.junctions.length>=3);
        assert.equal(compiled.domains.filter(d=>d.dimension==="1d").flatMap(d=>d.config.network).length,4);
        assert.ok(compiled.domains.filter(d=>d.dimension==="1d").every(d=>d.config.solver.couplingConservativeJunctions===true));
    }finally{rmSync(dir,{recursive:true,force:true});}
}
console.log("verified MEDIMG network files, explicit SI conversion, sample topology and unsupported geometry guards passed");
