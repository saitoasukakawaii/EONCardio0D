import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {spawnSync} from "node:child_process";
import {restoreGraph} from "./static/multiscale_model.js";
import {mixedGroups} from "./static/coupling_visualization.js";
import {inspectNetwork,updateNetworkVessel,expandNetwork,validateVesselParams,storageAssessment,treeLayout,geometrySummary} from "./static/network_editor.js";
const read=name=>JSON.parse(fs.readFileSync(new URL("static/"+name,import.meta.url),"utf8"));
const catalog=read("multiscale-catalog.json");
const graph=restoreGraph(read("multiscale-imported_tree.json"),catalog);
const tree=graph.nodes.find(n=>n.id==="tree");
const inspect=n=>inspectNetwork(n,graph.settings,catalog);
const original=JSON.stringify(graph);
const info=inspect(tree);
assert.equal(info.vessels.length,2);
assert.deepEqual([...info.terminals.keys()],["n1","n3"]);
assert.equal(info.internal.length,1);
assert.equal(treeLayout(info).positions.size,3);
assert.match(geometrySummary(info.vessels[0].kind,info.vessels[0].params),/6\.0000 mm/);
const updated=updateNetworkVessel(tree,"root",{...info.vessels[0].params,E:500000},graph.settings,catalog);
assert.equal(updated.params.config.network[0].E,500000);
assert.equal(updated.params.config.network[0].inlet,"external");
assert.equal(updated.params.config.network[1].E,700000);
assert.equal(updated.params.config.solver.couplingConservativeJunctions,true);
for(const value of [undefined,false,null,0,1,"true"]){
    const old=structuredClone(tree);
    if(value===undefined)delete old.params.config.solver.couplingConservativeJunctions;
    else old.params.config.solver.couplingConservativeJunctions=value;
    const original=JSON.stringify(old);
    assert.throws(()=>inspect(old),/couplingConservativeJunctions=true/);
    assert.throws(()=>expandNetwork({...graph,nodes:graph.nodes.map(n=>n.id===old.id?old:n)},old.id,catalog),/couplingConservativeJunctions=true/);
    assert.equal(JSON.stringify(old),original);
}
assert.throws(()=>updateNetworkVessel(tree,"root",{...info.vessels[0].params,M:1.5},graph.settings,catalog));
assert.throws(()=>updateNetworkVessel(tree,"root",{...info.vessels[0].params,R0:0},graph.settings,catalog));
assert.throws(()=>inspectNetwork(tree,{...graph.settings,hr:90},catalog));
for(const bad of [n=>n.params.config.blood.rho=null,n=>n.params.config.network[0].foo=1,n=>delete n.params.config.network[0].inlet,n=>n.params.config.network[0].E=null]){
    const copy=JSON.parse(JSON.stringify(tree));bad(copy);assert.throws(()=>inspect(copy));
}
const expanded=restoreGraph(expandNetwork(graph,"tree",catalog),catalog);
assert.equal(expanded.nodes.length,6);
assert.equal(expanded.edges.length,5);
assert.ok(expanded.nodes.some(n=>n.id==="tree__root"));
assert.ok(expanded.edges.some(e=>e.a.node==="inR"&&e.b.node==="tree__root"&&e.b.port==="in"));
assert.ok(expanded.edges.some(e=>e.a.node==="tree__distal"&&e.b.node==="outR"));
assert.equal(JSON.stringify(graph),original);
assert.throws(()=>expandNetwork({...graph,nodes:[...graph.nodes,{...expanded.nodes.find(n=>n.id==="tree__root")}]},"tree",catalog));
const direct=restoreGraph(read("multiscale-direct_storage.json"),catalog);
const group=mixedGroups(direct,catalog).find(g=>g.endpoints.some(p=>p.node==="supply"));
const a=storageAssessment(direct,group);
assert.equal(a.kind,"storage");assert.ok(Math.abs(a.pressurePa-75*133.322387415)<1e-9);
const explicit={...direct,nodes:[...direct.nodes,{id:"init",type:"Junction",params:{P_pa:10000},x:50,y:20}],edges:[...direct.edges,{a:{node:"supply",port:"p"},b:{node:"init",port:"p"}}]};
const eg=mixedGroups(explicit,catalog).find(g=>g.endpoints.some(p=>p.node==="supply"));
assert.equal(storageAssessment(explicit,eg).consistent,false);
explicit.nodes.at(-1).params.P_pa=a.pressurePa;
assert.equal(storageAssessment(explicit,eg).consistent,true);
const pressure={...direct,nodes:direct.nodes.map(n=>n.id==="supply"?{...n,type:"Pressure",params:{P:75}}:n)};
assert.equal(storageAssessment(pressure,group).kind,"invalid");
for(const activation of ["liang_atrium","liang_ventricle"]){
    const chamber={...direct,nodes:direct.nodes.map(n=>n.id==="supply"?{...n,type:"Chamber",params:{...catalog.Chamber.defaults,activation}}:n)};
    assert.ok(Number.isFinite(storageAssessment(chamber,group).pressurePa));
}
assert.throws(()=>validateVesselParams("Vein1D",{...catalog.Vein1D.defaults,E:-1},catalog));
// The same authoritative compiler must produce identical physics before and after expansion.
if(process.env.EON_MULTISCALE_COMPILER){
    const dir=fs.mkdtempSync(path.join(os.tmpdir(),"eon-tree-"));
    try{
        function compile(g){
            const input=path.join(dir,"graph.json"),output=path.join(dir,"manifest.json");
            fs.writeFileSync(input,JSON.stringify(g));fs.rmSync(output,{force:true});
            const p=spawnSync(process.env.EON_MULTISCALE_PYTHON||"python3",["-I",process.env.EON_MULTISCALE_COMPILER,input,"--out",output],{encoding:"utf8"});
            assert.equal(p.status,0,p.stderr||p.stdout);return JSON.parse(fs.readFileSync(output,"utf8"));
        }
        const compiled=compile(graph);
        assert.ok(compiled.domains.filter(d=>d.dimension==="1d").every(d=>d.config.solver.couplingConservativeJunctions===true));
        assert.deepEqual(compiled,compile(expanded));
        const edited={...graph,nodes:graph.nodes.map(n=>n.id==="tree"?updated:n)};
        assert.deepEqual(compile(edited),compile(expandNetwork(edited,"tree",catalog)));
        assert.ok(compile(explicit).domains.some(d=>d.dimension==="storage"));
        for(const activation of ["liang_atrium","liang_ventricle"]){
            const chamber={...direct,nodes:direct.nodes.map(n=>n.id==="supply"?{...n,type:"Chamber",params:{...catalog.Chamber.defaults,activation}}:n)};
            const result=compile(chamber);assert.ok(result.domains.some(d=>d.dimension==="storage"&&d.config.activation===activation));
            const predicted=storageAssessment(chamber,group).pressurePa;
            const j={...chamber,nodes:[...chamber.nodes,{id:"init",type:"Junction",params:{P_pa:predicted},x:50,y:20}],edges:[...chamber.edges,{a:{node:"supply",port:"p"},b:{node:"init",port:"p"}}]};
            assert.ok(compile(j).junctions.some(q=>q.storage_initial!==undefined&&Math.abs(q.initial_pressure_pa-predicted)<1e-8));
        }
    }finally{fs.rmSync(dir,{recursive:true,force:true});}
}
console.log("tree topology, parameter preservation, expansion and direct storage configuration passed");
