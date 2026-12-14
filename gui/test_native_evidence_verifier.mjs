import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {checkEvidenceReport,verifyEvidence} from "./static/native_evidence_verifier.js";
const digest=async raw=>createHash("sha256").update(new Uint8Array(raw)).digest("hex");
const enc=new TextEncoder(),clone=v=>JSON.parse(JSON.stringify(v)),h="a".repeat(64);
function file(name,text){const raw=enc.encode(text);return {name,size:raw.length,arrayBuffer:async()=>raw.buffer};}
async function fixture(periodic=false){
 const manifest={version:1,domains:[],junctions:[]},completion=periodic?{status:"completed",mode:"periodic",converged:false}:{status:"completed",accepted_steps:1};
 const meta=periodic?{converged:false}:null;
 const files=[file("graph.json",'{"version":2}'),file("manifest.json",JSON.stringify(manifest)),file("complete.json",JSON.stringify(completion))];
 if(periodic){files.push(file("periodic.json",JSON.stringify(meta)));for(const name of ["periodic_last.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv"])files.push(file(name,"fixture\n"));}
 else for(const name of ["interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"])files.push(file(name,"fixture\n"));
 const inventory={};for(const f of files)inventory[f.name]={bytes:f.size,sha256:await digest(await f.arrayBuffer())};
 const provenance={source_graph_sha256:inventory["graph.json"].sha256,manifest_sha256:inventory["manifest.json"].sha256,completion_sha256:inventory["complete.json"].sha256,runtime:{compiler_sha256:h,runner_sha256:h,python_sha256:h}};
 if(periodic)provenance.periodic_metadata_sha256=inventory["periodic.json"].sha256;
 return {files,report:{format:"eon-native-computation-report",schema_version:1,job_id:"b".repeat(32),mode:periodic?"periodic":"transient",converged:periodic?false:null,manifest,native_completion:completion,periodic_metadata:meta,provenance,native_file_inventory:inventory,retained_native_files:Object.keys(inventory)}};
}
for(const periodic of [false,true]){
 const {report,files}=await fixture(periodic),seen=[];
 assert.deepEqual(checkEvidenceReport(report),report.native_file_inventory);
 const result=await verifyEvidence(report,files,{digest,onFile:name=>seen.push(name)});
 assert.equal(result.matched_files,files.length);assert.equal(result.converged,report.converged);assert.equal(seen.length,files.length);
 await assert.rejects(()=>verifyEvidence(report,files.slice(1),{digest}));
 await assert.rejects(()=>verifyEvidence(report,[...files,files[0]],{digest}));
 await assert.rejects(()=>verifyEvidence(report,[...files,file("extra.csv","x")],{digest}));
 const tampered=files.map(f=>f.name.endsWith(".csv")?file(f.name,"fixturE\n"):f);
 await assert.rejects(()=>verifyEvidence(report,tampered,{digest}));
 const wrong=clone(report);wrong.manifest.domains.push({dimension:"0d"});
 await assert.rejects(()=>verifyEvidence(wrong,files,{digest}));
 const inventory=clone(report);inventory.native_file_inventory["graph.json"].sha256=h;
 assert.throws(()=>checkEvidenceReport(inventory));
}
console.log("native byte identity, transient/periodic receipts, missing and tampered evidence rejected");
