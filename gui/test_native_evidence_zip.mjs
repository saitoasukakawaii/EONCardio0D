import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {readNativeEvidenceZip,crc32} from "./static/native_evidence_zip.js";
import {verifyEvidence} from "./static/native_evidence_verifier.js";
import {caseGraphJson} from "./static/case_recovery.js";
import {prepareRetainedCase,prepareOfflineCase,readBoundedCaseZipResponse} from "./static/case_result_reopen.js";
import {restoreGraph,defaultPeriodic} from "./static/multiscale_model.js";
import {restoreEvidenceGraph} from "./static/network_editor.js";
import {buildRunReport} from "./static/result_archive.js";
const encoder=new TextEncoder(),enc=s=>encoder.encode(s),digest=async raw=>createHash("sha256").update(new Uint8Array(raw)).digest("hex"),h="a".repeat(64);
assert.equal(crc32(enc("123456789")),0xcbf43926);
// A deterministic ZIP_STORED fixture written with the documented ZIP32 headers.
function zip(members){
    const local=[],central=[];let offset=0,cdSize=0;
    for(const [name,data] of members){
        const n=enc(name),sum=crc32(data),l=new Uint8Array(30+n.length+data.length),c=new Uint8Array(46+n.length);
        const a=new DataView(l.buffer),b=new DataView(c.buffer);
        a.setUint32(0,0x04034b50,true);a.setUint16(4,20,true);a.setUint32(14,sum,true);
        a.setUint32(18,data.length,true);a.setUint32(22,data.length,true);a.setUint16(26,n.length,true);l.set(n,30);l.set(data,30+n.length);
        b.setUint32(0,0x02014b50,true);b.setUint16(4,20,true);b.setUint16(6,20,true);b.setUint32(16,sum,true);
        b.setUint32(20,data.length,true);b.setUint32(24,data.length,true);b.setUint16(28,n.length,true);b.setUint32(42,offset,true);c.set(n,46);
        local.push(l);central.push(c);offset+=l.length;cdSize+=c.length;
    }
    const out=new Uint8Array(offset+cdSize+22);let cursor=0;
    for(const a of [...local,...central]){out.set(a,cursor);cursor+=a.length;}
    const e=new DataView(out.buffer,cursor,22);e.setUint32(0,0x06054b50,true);e.setUint16(8,members.length,true);e.setUint16(10,members.length,true);
    e.setUint32(12,cdSize,true);e.setUint32(16,offset,true);return out.buffer;
}
async function fixture(periodic,graph=null){
    const manifest={version:1,domains:[],junctions:[]},receipt={status:"completed",mode:periodic?"periodic":"transient",...(periodic?{converged:false}:{})},meta=periodic?{converged:false,cycles:2}:null;
    const members=[["graph.json",enc(graph?caseGraphJson(graph):'{"version":2}')],["manifest.json",enc(JSON.stringify(manifest))],["complete.json",enc(JSON.stringify(receipt))]];
    if(periodic){members.push(["periodic.json",enc(JSON.stringify(meta))]);for(const n of ["periodic_last.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv","periodic_previous.csv"])members.push([n,enc("fixture\n")]);}
    else for(const n of ["interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"])members.push([n,enc("fixture\n")]);
    const inventory={};for(const [n,b] of members)inventory[n]={bytes:b.length,sha256:await digest(b)};
    const provenance={source_graph_sha256:inventory["graph.json"].sha256,manifest_sha256:inventory["manifest.json"].sha256,completion_sha256:inventory["complete.json"].sha256,runtime:{compiler_sha256:h,runner_sha256:h,python_sha256:h}};
    if(periodic)provenance.periodic_metadata_sha256=inventory["periodic.json"].sha256;
    const report={format:"eon-native-computation-report",schema_version:1,job_id:"1".repeat(32),mode:receipt.mode,converged:periodic?false:null,manifest,native_completion:receipt,periodic_metadata:meta,provenance,native_file_inventory:inventory,retained_native_files:Object.keys(inventory)};
    members.push(["native-computation-report.json",enc(JSON.stringify(report))]);return {members,report};
}
for(const periodic of [false,true]){
    const {members,report}=await fixture(periodic),raw=zip(members),loaded=readNativeEvidenceZip(raw);
    assert.deepEqual(loaded.report,report);
    assert.equal((await verifyEvidence(loaded.report,loaded.files,{digest})).matched_files,members.length-1);
    assert.throws(()=>readNativeEvidenceZip(zip([...members,members[0]])));
    assert.throws(()=>readNativeEvidenceZip(zip([...members,["../graph.json",enc("bad")]])));
    assert.throws(()=>readNativeEvidenceZip(zip(members.slice(1))));
    const bad=raw.slice(0);new DataView(bad).setUint16(8,8,true);
    assert.throws(()=>readNativeEvidenceZip(bad));
    const overlap=raw.slice(0),dv=new DataView(overlap),cd=dv.getUint32(overlap.byteLength-6,true);
    dv.setUint32(cd+42,1,true);assert.throws(()=>readNativeEvidenceZip(overlap));
    const altered=raw.slice(0),ar=new Uint8Array(altered);ar[30+enc(members[0][0]).length]^=1;
    const badCRC=readNativeEvidenceZip(altered);await assert.rejects(()=>verifyEvidence(badCRC.report,badCRC.files,{digest}),/CRC32/);
    // Recomputed container CRC cannot hide a mismatch with the native SHA-256.
    const changed=members.map(([n,b])=>[n,n==="graph.json"?enc('{"version":3}'):b]);
    const wrong=readNativeEvidenceZip(zip(changed));await assert.rejects(()=>verifyEvidence(wrong.report,wrong.files,{digest}),/SHA-256/);
    const trailing=new Uint8Array(raw.byteLength+1);trailing.set(new Uint8Array(raw));assert.throws(()=>readNativeEvidenceZip(trailing.buffer));
}
console.log("strict native ZIP32 reader, transient/periodic evidence, CRC, SHA-256 and malformed archive rejection passed");

// Retained result restoration binds every loaded file to the same completed
// service job and exact submitted graph; both transient and periodic modes.
for(const periodic of [false,true]){
    const graph={version:2,settings:periodic?{periodic:{}}:{},nodes:[],edges:[]},workspace={graph};
    const {members,report}=await fixture(periodic,graph),raw=zip(members),job_id=report.job_id;
    const receipt={service_id:"2".repeat(32),job_id,graph_sha256:report.provenance.source_graph_sha256};
    const info={id:job_id,status:"completed",campaign_receipt:receipt,files:Object.fromEntries(report.retained_native_files.map(name=>[name,"/api/multiscale/jobs/"+job_id+"/"+name])),summary:{mode:report.mode,converged:report.converged,cycles:periodic?2:undefined,manifest_sha256:report.provenance.manifest_sha256,provenance:report.provenance,native_file_inventory:report.native_file_inventory}};
    let fetches=0;
    const options={workspace,receipt,info,readZip:async id=>{assert.equal(id,job_id);fetches++;return raw;},verify:(r,f)=>verifyEvidence(r,f,{digest})};
    const loaded=await prepareRetainedCase(options);
    assert.equal(fetches,1);assert.deepEqual(loaded.json("graph.json"),JSON.parse(caseGraphJson(graph)));
    assert.deepEqual(loaded.json("complete.json"),report.native_completion);
    assert.equal(loaded.csv(periodic?"periodic_last.csv":"fields.csv"),"fixture\n");
    assert.throws(()=>loaded.json("absent.json"));assert.equal(fetches,1);
    await assert.rejects(()=>prepareRetainedCase({...options,info:{...info,status:"running"}}),/提交身份/);
    await assert.rejects(()=>prepareRetainedCase({...options,info:{...info,files:{...info.files,"graph.json":"/other"}}}),/文件链接/);
    assert.equal(fetches,1);
    await assert.rejects(()=>prepareRetainedCase({...options,workspace:{graph:{...graph,nodes:[{id:"other"}]}}}),/提交图/);
    const corrupted=members.map(([name,b])=>[name,name===(periodic?"periodic_last.csv":"fields.csv")?enc("fixturE\n"):b]);
    await assert.rejects(()=>prepareRetainedCase({...options,readZip:async()=>zip(corrupted)}),/SHA-256/);
    const wrongReceipt={...receipt,graph_sha256:"0".repeat(64)};
    await assert.rejects(()=>prepareRetainedCase({...options,receipt:wrongReceipt}),/提交身份/);
}
console.log("verified retained case restoration, exact original graph, cached raw files and corruption rejection passed");

// Offline restoration uses the same original evidence bytes but must not
// invent a live job URL or replace historical physical parameters.
for(const periodic of [false,true]){
    const graph={version:2,settings:periodic?{periodic:{}}:{},nodes:[],edges:[]};
    const {members,report}=await fixture(periodic,graph),raw=zip(members);
    const options={raw,normalize:g=>g,verify:(r,f)=>verifyEvidence(r,f,{digest})};
    const loaded=await prepareOfflineCase(options);
    assert.equal(loaded.info.offline,true);
    assert.equal(loaded.info.id,report.job_id);
    assert.equal(loaded.info.summary.mode,report.mode);
    assert.equal(loaded.info.summary.converged,report.converged);
    assert.deepEqual(loaded.graph,JSON.parse(caseGraphJson(graph)));
    assert.equal(Object.values(loaded.info.files).every(x=>x===true),true);
    assert.equal(loaded.csv(periodic?"periodic_last.csv":"fields.csv"),"fixture\n");
    assert.deepEqual(loaded.json("manifest.json"),report.manifest);
    await assert.rejects(()=>prepareOfflineCase({...options,normalize:g=>({...g,settings:{...g.settings,hr:90}})}),/物理参数/);
    const corrupted=members.map(([name,b])=>[name,name===(periodic?"periodic_last.csv":"fields.csv")?enc("fixturE\n"):b]);
    await assert.rejects(()=>prepareOfflineCase({...options,raw:zip(corrupted)}),/SHA-256/);
    const wrong=await fixture(periodic,{...graph,settings:periodic?{}:{periodic:{}}});
    await assert.rejects(()=>prepareOfflineCase({...options,raw:zip(wrong.members)}),/求解模式/);
}
console.log("offline verified native evidence: transient/periodic restoration, no live links, no silent defaults and corruption guards passed");

// Historical native trees remain evidence, not editable input to the current
// compiler. These are synthetic byte-identity fixtures, not numerical tests.
const readStatic=name=>JSON.parse(readFileSync(new URL("static/"+name,import.meta.url),"utf8"));
const catalog=readStatic("multiscale-catalog.json"),currentGraph=restoreGraph(readStatic("multiscale-imported_tree.json"),catalog);
const treeConfig=graph=>graph.nodes.find(n=>n.type==="Network1D").params.config;
const evidenceOptions=raw=>({raw,restoreView:g=>restoreEvidenceGraph(g,catalog),verify:(r,f)=>verifyEvidence(r,f,{digest})});
for(const periodic of [false,true])for(const setting of ["missing",false,"no-solver",true]){
    const graph=structuredClone(currentGraph),config=treeConfig(graph);
    if(periodic)graph.settings.periodic={...defaultPeriodic};
    if(setting==="missing")delete config.solver.couplingConservativeJunctions;
    else if(setting==="no-solver")delete config.solver;
    else config.solver.couplingConservativeJunctions=setting;
    const original=caseGraphJson(graph),{members,report}=await fixture(periodic,graph);
    const options=evidenceOptions(zip(members)),loaded=await prepareOfflineCase(options);
    assert.equal(loaded.info.legacy_read_only,setting!==true);
    assert.equal(loaded.info.offline,true);
    assert.equal(loaded.csv("graph.json"),original);
    assert.equal(caseGraphJson(loaded.graph),original);
    assert.equal(caseGraphJson(graph),original);
    assert.deepEqual(loaded.info.summary.provenance,report.provenance);
    assert.deepEqual(loaded.info.summary.native_file_inventory,report.native_file_inventory);
    if(setting!==true){
        assert.throws(()=>restoreGraph(loaded.graph,catalog),/couplingConservativeJunctions=true/);
        // A future accidental normalizer must not rewrite historical physics,
        // even if it mutates the argument it received.
        await assert.rejects(()=>prepareOfflineCase({...options,restoreView:g=>{
            treeConfig(g).solver={...treeConfig(g).solver,couplingConservativeJunctions:true};
            return {graph:g,readOnly:true};
        }}),/物理参数/);
        const run=buildRunReport(loaded.info,report.manifest,report.native_completion,{periodic:report.periodic_metadata});
        assert.match(run.scope,/read-only historical network evidence/);
        assert.match(run.scope,/not an online computation or calibration baseline/);
        assert.deepEqual(run.provenance,report.provenance);
    }else assert.deepEqual(restoreGraph(loaded.graph,catalog),loaded.graph);
    let restores=0;
    const corrupted=members.map(([name,b])=>[name,name==="graph.json"?enc(original.replace('"version":2','"version":3')):b]);
    await assert.rejects(()=>prepareOfflineCase({...options,raw:zip(corrupted),restoreView:g=>{
        restores++;return restoreEvidenceGraph(g,catalog);
    }}),/SHA-256/);
    assert.equal(restores,0,"all evidence hashes must be checked before historical normalization");
    await assert.rejects(()=>prepareOfflineCase({...options,normalize:g=>g}),/明确选择/);
}
for(const invalid of [null,0,1,"true","false",{},[]]){
    const graph=structuredClone(currentGraph);treeConfig(graph).solver.couplingConservativeJunctions=invalid;
    const original=caseGraphJson(graph),{members}=await fixture(false,graph);
    await assert.rejects(()=>prepareOfflineCase(evidenceOptions(zip(members))),/必须为布尔值/);
    assert.equal(caseGraphJson(graph),original);
}
for(const mutate of [
    g=>{treeConfig(g).solver.unrecognizedPolicy=true;},
    g=>{treeConfig(g).network[0].sn=2;},
    g=>{treeConfig(g).network[0].E=-1;},
    g=>{delete treeConfig(g).network[0].inlet;},
    g=>{treeConfig(g).network[1].label=treeConfig(g).network[0].label;},
    g=>{g.edges[0].b.port="missing";},
    g=>{g.nodes[0].id=g.nodes[1].id;},
    g=>{g.settings.unrecognizedSetting=1;}
]){
    const graph=structuredClone(currentGraph);delete treeConfig(graph).solver.couplingConservativeJunctions;mutate(graph);
    const original=caseGraphJson(graph),{members}=await fixture(false,graph);
    await assert.rejects(()=>prepareOfflineCase(evidenceOptions(zip(members))));
    assert.equal(caseGraphJson(graph),original);
}
console.log("historical native ZIP: explicit read-only policy, original hashes, strict editable rejection, flag types and topology guards passed");


/* A retained-result transfer must reject oversized or truncated responses
 * before ZIP parsing, preserve exact bytes, and release/cancel the stream.
 * Fixtures do not issue HTTP requests or run the native solver. */
function streamResponse(header,chunks,encoding=null){
    let index=0,cancelled=0,released=0,reads=0;
    const reader={
        async read(){reads++;if(index>=chunks.length)return {done:true};const value=chunks[index++];if(value instanceof Error)throw value;return {done:false,value};},
        async cancel(){cancelled++;},
        releaseLock(){released++;}
    };
    const response={
        headers:{get:key=>key==="Content-Length"?header:encoding},
        body:{getReader:()=>reader,async cancel(){cancelled++;}},
        async arrayBuffer(){throw Error("unbounded arrayBuffer must not be used");}
    };
    return {response,stats:()=>({cancelled,released,reads})};
}
const validTransfer=streamResponse("22",[new Uint8Array(10).fill(1),new Uint8Array(12).fill(2)]);
assert.deepEqual(new Uint8Array(await readBoundedCaseZipResponse(validTransfer.response)),new Uint8Array([...Array(10).fill(1),...Array(12).fill(2)]));
assert.deepEqual(validTransfer.stats(),{cancelled:0,released:1,reads:3});
const realResponse=new Response(new Uint8Array(22).fill(3),{headers:{"Content-Length":"22","Content-Encoding":"identity"}});
assert.deepEqual(new Uint8Array(await readBoundedCaseZipResponse(realResponse)),new Uint8Array(22).fill(3));
for(const [header,chunks,encoding,pattern,expectedReads] of [
    ["22",[new Uint8Array(21)],null,/下载不完整/,2],
    ["22",[new Uint8Array(22),new Uint8Array(1),new Uint8Array(1)],null,/超出声明长度/,2],
    [String(80*1024*1024+65537),[],null,/超过预算/,0],
    [null,[],null,/超过预算/,0],
    ["2.2e1",[],null,/超过预算/,0],
    ["21",[],null,/超过预算/,0],
    ["22",[],"gzip",/内容压缩/,0],
    ["22",[new Uint8Array(0)],null,/响应块无效/,1],
    ["22",[new Uint8Array(10),Error("connection lost")],null,/connection lost/,2]
]){
    const fixture=streamResponse(header,chunks,encoding);
    await assert.rejects(()=>readBoundedCaseZipResponse(fixture.response),pattern);
    assert.deepEqual(fixture.stats(),{cancelled:1,released:expectedReads?1:0,reads:expectedReads});
}
console.log("bounded retained evidence transport: exact bytes, real Response, overrun, truncation, bad headers, interrupted stream and cleanup passed");
