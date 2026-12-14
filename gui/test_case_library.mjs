import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import {spawnSync} from "node:child_process";
import {caseLibrary,filterCases,caseById} from "./static/case_library.js";
import {physicalIdentity} from "./static/graph_history.js";
import {restoreGraph} from "./static/multiscale_model.js";
const read=name=>JSON.parse(fs.readFileSync(new URL("static/"+name,import.meta.url),"utf8"));
const catalog=read("multiscale-catalog.json");
const couplingRevision=JSON.parse(fs.readFileSync(new URL("../tools/release/native-source-lock.json",import.meta.url),"utf8")).source_revisions.coupling;
assert.equal(new Set(caseLibrary.map(c=>c.id)).size,caseLibrary.length);
assert.equal(filterCases("","synthetic").length,7);
assert.equal(filterCases("","literature_pending").length,1);
assert.deepEqual(filterCases("四腔心 周期").map(c=>c.id),["closed_loop","two_beat_closed_loop","periodic_closed_loop"]);
assert.equal(filterCases("Boileau").length,1);
assert.equal(caseById("absent"),null);
const pending=caseById("boileau2015");
assert.equal(pending.file,undefined);
assert.match(pending.dataset,/^https:\/\/doi\.org\//);
for(const c of filterCases("","synthetic")){
    assert.match(c.file,/^multiscale-[a-z_]+\.json$/);
    assert.equal(c.source,"https://github.com/saitoasukakawaii/EONCardioCoupling/blob/"+couplingRevision+"/examples/multiscale/"+c.native+".eon");
    const g=restoreGraph(read(c.file),catalog);
    assert.equal(g.nodes.length,c.nodes);
    assert.equal(g.edges.length,c.edges);
    assert.equal(g.settings.periodic?"periodic":"transient",c.mode);
}
if(process.env.EON_MULTISCALE_COMPILER){
    const compiler=path.resolve(process.env.EON_MULTISCALE_COMPILER),root=path.dirname(path.dirname(compiler)),dir=fs.mkdtempSync(path.join(os.tmpdir(),"eon-library-"));
    try{
        function compile(g){
            const input=path.join(dir,"graph.json"),output=path.join(dir,"manifest.json");
            fs.writeFileSync(input,JSON.stringify(g));fs.rmSync(output,{force:true});
            const p=spawnSync(process.env.EON_MULTISCALE_PYTHON||"python3",["-I",compiler,input,"--out",output],{encoding:"utf8"});
            assert.equal(p.status,0,p.stderr||p.stdout);return JSON.parse(fs.readFileSync(output,"utf8"));
        }
        for(const c of filterCases("","synthetic")){
            const gui=restoreGraph(read(c.file),catalog);
            const upstream=restoreGraph(JSON.parse(fs.readFileSync(path.join(root,"examples","multiscale",c.native+".eon"),"utf8")),catalog);
            assert.deepEqual(JSON.parse(physicalIdentity(gui)),JSON.parse(physicalIdentity(upstream)));
            assert.deepEqual(compile(gui),compile(upstream));
        }
    }finally{fs.rmSync(dir,{recursive:true,force:true});}
}
console.log("case library provenance, template inventory and optional native manifest equivalence passed");
