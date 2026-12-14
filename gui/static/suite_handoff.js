// Read-only, local interoperability checks. No subprocess, network request,
// source-file mutation, release publication or patient-data upload.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const hash=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
const positiveInt=x=>Number.isSafeInteger(x)&&x>0;
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const canonical=x=>JSON.stringify(x,(_,v)=>obj(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const same=(a,b)=>canonical(a)===canonical(b);
const keys=(x,k)=>obj(x)&&Object.keys(x).length===k.length&&k.every(y=>Object.hasOwn(x,y));
export const PLAN_LIMIT=4*1024*1024;
export const PACKAGE_LIMIT=256*1024*1024;
export const localTools=Object.freeze({
    mesh:Object.freeze({name:"EONMesh",port:8501,command:"eonmesh gui"}),
    medimage:Object.freeze({name:"EONMedImage",port:8502,command:"eonmedimage gui --port 8502"})
});
export function localToolUrl(tool){
    require(Object.hasOwn(localTools,tool),"未知本机工具");
    return "http://127.0.0.1:"+localTools[tool].port+"/";
}
export function classifySuiteDocument(d){
    if(!obj(d))return null;
    if(d.schema==="eonopt.inverse-plan.v1")return {kind:"inverse-plan",label:"EONOpt 反演计划",guide:"在套件交接页选择原始计划与 problem 文件；本地复核摘要，不自动运行。"};
    if(d.schema==="eonopt.inverse-plan-request.v1")return {kind:"inverse-request",label:"EONOpt 反演计划请求",guide:"使用上游 gui_inverse_plan.py preview/build/verify；请求本身不代表已经生成计划。"};
    if(d.format==="eon-linux-gui-candidate-smoke")return {kind:"linux-smoke",label:"Linux 候选包浏览器收据",guide:"在套件交接页复核候选包和构建环境字节；不是正式发布。"};
    if(d.format==="eon-windows-mixed-smoke-receipt")return {kind:"windows-smoke",label:"Windows 混合求解冒烟收据",guide:"在套件交接页查看收据范围；不能仅凭收据宣告发布通过。"};
    if(d.version===1&&["m","cm","mm","um"].includes(d.units)&&obj(d.geometry)&&typeof d.geometry.type==="string"&&d.geometry.type.length>0&&!Object.hasOwn(d,"graph")&&!Object.hasOwn(d,"modules"))
        return {kind:"mesh-recipe",label:"EONMesh 网格配方候选",guide:"请由独立 EONMesh 读取原文件和相对几何路径，并执行原生校验；不转换为 0D–1D 工程。"};
    return null;
}
export function inspectInversePlan(plan){
    require(keys(plan,["schema","contract_sha256","request_sha256","problem_sha256","problem","bindings","max_declared_model_callbacks","max_model_callbacks","scope","plan_sha256"])&&plan.schema==="eonopt.inverse-plan.v1","不是支持的 EONOpt 计划");
    require(["contract_sha256","request_sha256","problem_sha256","plan_sha256"].every(k=>hash(plan[k])),"计划摘要格式错误");
    require(typeof plan.scope==="string"&&plan.scope.length>0,"缺少计划范围");
    const p=plan.problem;
    require(keys(p,["schema","parameters","experiments","options"])&&p.schema===1,"不支持的反演 problem");
    require(Array.isArray(p.parameters)&&p.parameters.length>=1&&p.parameters.length<=32,"参数数目超出 legacy 反演范围");
    require(Array.isArray(p.experiments)&&p.experiments.length>=2&&p.experiments.length<=64,"观测组数目无效");
    require(Array.isArray(plan.bindings)&&plan.bindings.length===p.experiments.length,"绑定数目不一致");
    const names=new Set(),paths=new Set();
    let train=0,holdout=0;
    for(let i=0;i<p.experiments.length;i++){
        const e=p.experiments[i],b=plan.bindings[i];
        require(obj(e)&&typeof e.name==="string"&&e.name.trim()&&["train","holdout"].includes(e.role)&&typeof e.spec==="string"&&e.spec.length>0&&!e.spec.includes("\u0000"),"观测组或 spec 路径无效");
        require(!names.has(e.name)&&!paths.has(e.spec),"重复观测组或 spec 路径");
        require(keys(b,["name","role","spec_sha256"])&&b.name===e.name&&b.role===e.role&&hash(b.spec_sha256),"观测组绑定或摘要不一致");
        names.add(e.name);paths.add(e.spec);
        if(e.role==="train")train++;else holdout++;
    }
    require(train>0&&holdout>0,"必须有训练和留出观测");
    const o=p.options;
    require(keys(o,["budget","iterations","fd_step","gradient_tolerance"])&&positiveInt(o.budget)&&o.budget<=100000&&positiveInt(o.iterations)&&o.iterations<=1000&&finite(o.fd_step)&&o.fd_step>0&&o.fd_step<.1&&finite(o.gradient_tolerance)&&o.gradient_tolerance>0&&o.gradient_tolerance<1,"反演选项无效");
    const bound=(o.budget+2+2*p.parameters.length)*train+2*holdout;
    require(positiveInt(plan.max_model_callbacks)&&plan.max_declared_model_callbacks===bound&&bound<=plan.max_model_callbacks,"声明的回调预算不一致");
    return {parameters:p.parameters.length,train,holdout,bound,cap:plan.max_model_callbacks,problem_sha256:plan.problem_sha256,plan_sha256:plan.plan_sha256,scope:"metadata_only_upstream_verify_required"};
}
export async function verifyInverseProblem(plan,raw,{digest,decode}){
    const result=inspectInversePlan(plan);
    require(raw instanceof Uint8Array&&raw.byteLength>0&&raw.byteLength<=PLAN_LIMIT,"problem 超过大小限制或为空");
    require(await digest(raw)===plan.problem_sha256,"problem 原始字节 SHA-256 不一致");
    require(same(decode(raw),plan.problem),"problem 内容与计划不一致");
    return {...result,status:"problem_bytes_and_plan_content_matched",scope:"not_authenticated; upstream config/request/spec verification and runtime preflight still required"};
}
export function inspectWindowsSmoke(receipt){
    require(obj(receipt)&&receipt.format==="eon-windows-mixed-smoke-receipt","不是 Windows 混合冒烟收据");
    const version=Object.hasOwn(receipt,"schema_version")?receipt.schema_version:1;
    require(version===1||version===2,"不支持的 Windows 冒烟收据版本");
    let packageIdentity=null;
    if(version===2){
        const p=receipt.package;
        require(keys(p,["sha256","bytes","method"])&&hash(p.sha256)&&positiveInt(p.bytes)&&p.bytes<=PACKAGE_LIMIT&&p.method==="extracted_from_hashed_private_snapshot","无效候选包绑定");
        packageIdentity={sha256:p.sha256,bytes:p.bytes,method:p.method};
    }else require(!Object.hasOwn(receipt,"package"),"旧版冒烟收据不得声明候选包绑定");
    require(receipt.scope==="relocated Windows short native transient qualification, not a release or literature claim","未知冒烟验收范围");
    require(typeof receipt.job_id==="string"&&/^[0-9a-f]{32}$/.test(receipt.job_id)&&positiveInt(receipt.accepted_steps)&&positiveInt(receipt.raw_fields_rows),"冒烟计数或作业编号无效");
    require(finite(receipt.max_interface_residual_m3)&&receipt.max_interface_residual_m3>=0&&receipt.max_interface_residual_m3<1e-11,"接口残差不满足原冒烟门槛");
    const inv=receipt.native_file_inventory,p=receipt.provenance;
    const expected=["graph.json","manifest.json","complete.json","interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"];
    require(obj(inv)&&Object.keys(inv).length===expected.length&&expected.every(k=>Object.hasOwn(inv,k)),"原生文件清单不完整或有额外条目");
    let total=0;
    for(const [name,item] of Object.entries(inv)){
        require(/^[A-Za-z0-9_.-]+$/.test(name)&&![".",".."].includes(name)&&keys(item,["bytes","sha256"])&&Number.isSafeInteger(item.bytes)&&item.bytes>=0&&hash(item.sha256),"无效清单条目");
        total+=item.bytes;
    }
    require(Number.isSafeInteger(total)&&total<=64*1024*1024,"原生文件清单超过限额");
    require(obj(p)&&obj(p.runtime)&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime[k])),"缺少运行时来源摘要");
    for(const [key,file] of [["source_graph_sha256","graph.json"],["manifest_sha256","manifest.json"],["completion_sha256","complete.json"]])
        require(hash(p[key])&&p[key]===inv[file].sha256,"原生来源与清单摘要不一致："+file);
    return {status:"short_windows_smoke_metadata_consistent",job_id:receipt.job_id,accepted_steps:receipt.accepted_steps,raw_fields_rows:receipt.raw_fields_rows,max_interface_residual_m3:receipt.max_interface_residual_m3,inventory_files:Object.keys(inv).length,package:packageIdentity,scope:"receipt metadata only; raw native files and smoke execution are not independently reverified"};
}
export function readPackageSha(text){
    require(typeof text==="string"&&text.length<=8192,"摘要文本超限");
    const s=text.replace(/^\uFEFF/,"").trim();
    if(/^[0-9a-fA-F]{64}$/.test(s))return s.toLowerCase();
    const matches=[...s.matchAll(/^\s*Hash\s*:\s*([0-9a-fA-F]{64})\s*$/gm)];
    require(matches.length===1,"请选择单个 SHA-256 或 PowerShell Get-FileHash 收据");
    return matches[0][1].toLowerCase();
}
export async function verifyPackageBytes(raw,expected,{digest}){
    require(raw instanceof Uint8Array&&raw.byteLength>0&&raw.byteLength<=PACKAGE_LIMIT,"包超过 256 MiB 或为空；大包请使用本机 SHA-256 工具");
    require(hash(expected),"预期包摘要无效");
    require(await digest(raw)===expected,"包原始字节 SHA-256 不一致");
    return {status:"package_bytes_matched",sha256:expected,bytes:raw.byteLength,scope:"checksum match only; no package execution or signature"};
}
// Linux host-dependent candidate metadata. Binding the candidate and its
// dependency receipt does not authenticate the smoke or grant a license.
export function inspectLinuxSmoke(r){
    const id=(v,limit)=>keys(v,["sha256","bytes"])&&hash(v.sha256)&&positiveInt(v.bytes)&&v.bytes<=limit;
    require(obj(r)&&r.format==="eon-linux-gui-candidate-smoke"&&r.schema_version===1&&r.platform==="linux-x86_64-ubuntu-24.04","不支持的 Linux 候选收据");
    require(id(r.package,PACKAGE_LIMIT)&&id(r.candidate_manifest,PLAN_LIMIT)&&id(r.dependency_receipt,PLAN_LIMIT),"候选或环境摘要无效");
    require(keys(r.source_revisions,["gui_cardio0d","coupling","coupled_cardio0d","coupled_cardio1d"])&&Object.values(r.source_revisions).every(x=>typeof x==="string"&&/^[a-f0-9]{40}$/.test(x)),"缺少固定原生源码提交");
    require(r.browser_scope==="relocated home, opt-in suite defaults, mixed short native transient, original ZIP readback"&&r.redistribution==="not_reviewed_no_binary_publication"&&r.scope==="host-dependent Linux short browser qualification; not full GUI, all-platform, external-suite or release acceptance","不支持的候选验收或再分发范围");
    const n=r.native,p=n?.provenance;
    require(typeof n?.job_id==="string"&&/^[a-f0-9]{32}$/.test(n.job_id)&&positiveInt(n.accepted_steps)&&finite(n.max_interface_residual_m3)&&n.max_interface_residual_m3>=0&&n.max_interface_residual_m3<1e-11,"Linux 短瞬态收据无效");
    require(obj(p)&&["source_graph_sha256","manifest_sha256","completion_sha256"].every(k=>hash(p[k]))&&["compiler_sha256","runner_sha256","python_sha256"].every(k=>hash(p.runtime?.[k])),"Linux 原生来源摘要缺失");
    return {status:"linux_short_browser_metadata_consistent",package:{...r.package},candidate_manifest:{...r.candidate_manifest},
        dependency_receipt:{...r.dependency_receipt},source_revisions:{...r.source_revisions},scope:r.scope};
}
export async function verifyLinuxDependencyReceipt(raw,linux,{digest}){
    require(linux?.status==="linux_short_browser_metadata_consistent"&&raw instanceof Uint8Array&&raw.byteLength>0&&raw.byteLength<=PLAN_LIMIT,"缺少 Linux 环境收据");
    require(raw.byteLength===linux.dependency_receipt.bytes&&await digest(raw)===linux.dependency_receipt.sha256,"Linux 构建环境字节不匹配");
    return {status:"dependency_receipt_bytes_matched",bytes:raw.byteLength,sha256:linux.dependency_receipt.sha256};
}

// Only a v2 receipt created by the private-snapshot workflow can declare a
// package identity. Matching it is an unsigned receipt/content consistency
// check, not an independent replay of that smoke test.
export function releaseReview({smoke=null,packageCheck=null,linux=null,linuxPackageCheck=null,linuxDependencyCheck=null}={}){
    const smokePresent=smoke?.status==="short_windows_smoke_metadata_consistent";
    const packagePresent=packageCheck?.status==="package_bytes_matched";
    const p=smoke?.package;
    let binding="unverified";
    if(smokePresent&&packagePresent&&p&&hash(p.sha256)&&positiveInt(p.bytes)&&p.bytes<=PACKAGE_LIMIT&&p.method==="extracted_from_hashed_private_snapshot"&&hash(packageCheck.sha256)&&positiveInt(packageCheck.bytes))
        binding=p.sha256===packageCheck.sha256&&p.bytes===packageCheck.bytes?"receipt_bound_match":"mismatch";
    let linuxBinding="unverified",dependencyBinding="unverified";
    if(linux?.status==="linux_short_browser_metadata_consistent"){
        if(linuxPackageCheck?.status==="package_bytes_matched")linuxBinding=linux.package.sha256===linuxPackageCheck.sha256&&linux.package.bytes===linuxPackageCheck.bytes?"receipt_bound_match":"mismatch";
        if(linuxDependencyCheck?.status==="dependency_receipt_bytes_matched")dependencyBinding=linux.dependency_receipt.sha256===linuxDependencyCheck.sha256&&linux.dependency_receipt.bytes===linuxDependencyCheck.bytes?"matched":"mismatch";
    }
    return {scope:"local unsigned evidence review only",windows_smoke_metadata:smokePresent?"present":"missing",package_identity:packagePresent?"matched":"missing",smoke_package_binding:binding,
        linux_target_acceptance:linuxBinding,linux_dependency_receipt:dependencyBinding,full_gui_acceptance:"unverified",external_suite_acceptance:"unverified",redistribution_review:"unverified",release_ready:false};
}
