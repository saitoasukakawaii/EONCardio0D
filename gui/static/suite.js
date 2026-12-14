import {localToolUrl,PLAN_LIMIT,PACKAGE_LIMIT,verifyInverseProblem,inspectWindowsSmoke,readPackageSha,verifyPackageBytes,inspectLinuxSmoke,verifyLinuxDependencyReceipt,releaseReview} from "./suite_handoff.js";
const $=id=>document.getElementById(id);
const decode=raw=>JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
async function digest(raw){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),b=>b.toString(16).padStart(2,"0")).join("");}
async function read(id,max){const f=$(id).files[0];if(!f||f.size<=0||f.size>max)throw Error("请选择限额内的非空文件");const b=new Uint8Array(await f.arrayBuffer());if(b.length!==f.size||b.length>max)throw Error("读取长度不一致");return b;}
$("mesh-open").href=localToolUrl("mesh");$("medimage-open").href=localToolUrl("medimage");
let smoke=null,packageCheck=null,planEpoch=0,smokeEpoch=0,packageEpoch=0,linux=null,linuxPackageCheck=null,linuxDependencyCheck=null,linuxEpoch=0;
function renderRelease(){
    const review=releaseReview({smoke,packageCheck,linux,linuxPackageCheck,linuxDependencyCheck}),rows=$("release-rows");rows.replaceChildren();
    const labels={windows_smoke_metadata:"Windows 短瞬态冒烟收据",package_identity:"候选包字节身份",smoke_package_binding:"冒烟收据与同一候选包绑定",linux_target_acceptance:"Linux 候选包浏览器收据绑定",linux_dependency_receipt:"Linux 构建环境原始字节",full_gui_acceptance:"完整 GUI 验收",external_suite_acceptance:"外部套件真实集成",redistribution_review:"依赖再分发审查"};
    const states={present:"收据结构一致（未复核原始结果）",matched:"摘要匹配",receipt_bound_match:"收据所述包与候选字节一致（未独立复演）",mismatch:"冒烟收据与候选包不一致",missing:"未提供或未匹配",unverified:"未验收"};
    for(const [k,label] of Object.entries(labels)){const tr=document.createElement("tr");for(const t of [label,states[review[k]]]){const td=document.createElement("td");td.textContent=t;tr.append(td);}rows.append(tr);}
    $("release-status").textContent="正式发布未验收：本页不能授予发布资格。";
}
for(const id of ["plan-file","problem-file"])$(id).onchange=()=>{planEpoch++;$("plan-status").textContent="输入已改变，请重新检查。";$("plan-result").textContent="";};
$("verify-plan").onclick=async()=>{const epoch=++planEpoch;$("verify-plan").disabled=true;$("plan-result").textContent="";$("plan-status").textContent="本地读取…";try{
    const plan=decode(await read("plan-file",PLAN_LIMIT));
    const result=await verifyInverseProblem(plan,await read("problem-file",PLAN_LIMIT),{digest,decode});if(epoch!==planEpoch)return;
    $("plan-result").textContent=JSON.stringify(result,null,2);
    $("plan-status").textContent="problem 字节、嵌入内容及声明预算一致；仍需上游配置、请求、spec 和运行时验证。";
}catch(e){if(epoch===planEpoch)$("plan-status").textContent="未通过："+e.message;}finally{$("verify-plan").disabled=false;}};
$("smoke-file").onchange=()=>{smokeEpoch++;smoke=null;$("smoke-status").textContent="输入已改变，请重新检查。";renderRelease();};
$("check-smoke").onclick=async()=>{const epoch=++smokeEpoch;smoke=null;renderRelease();$("check-smoke").disabled=true;try{const v=inspectWindowsSmoke(decode(await read("smoke-file",PLAN_LIMIT)));if(epoch!==smokeEpoch)return;smoke=v;$("smoke-status").textContent="收据结构一致："+v.accepted_steps+" 个接受步，最大接口残差 "+v.max_interface_residual_m3+" m³。"+(v.package?"新版收据包含候选包身份。":"旧版收据未绑定候选包。")+" 未复核原始求解文件。";}catch(e){if(epoch===smokeEpoch)$("smoke-status").textContent="未通过："+e.message;}finally{$("check-smoke").disabled=false;renderRelease();}};
function invalidatePackage(){packageEpoch++;packageCheck=null;$("package-status").textContent="输入已改变，请重新检查。";renderRelease();}
$("package-file").onchange=invalidatePackage;$("package-sha").oninput=invalidatePackage;
$("verify-package").onclick=async()=>{const epoch=++packageEpoch;packageCheck=null;renderRelease();$("verify-package").disabled=true;try{const sha=readPackageSha($("package-sha").value);const v=await verifyPackageBytes(await read("package-file",PACKAGE_LIMIT),sha,{digest});if(epoch!==packageEpoch)return;packageCheck=v;$("package-status").textContent="候选包字节摘要匹配："+v.sha256+"；同包一致性见下方发布门禁。";}catch(e){if(epoch===packageEpoch)$("package-status").textContent="未通过："+e.message;}finally{$("verify-package").disabled=false;renderRelease();}};
function invalidateLinux(){linuxEpoch++;linux=null;linuxPackageCheck=null;linuxDependencyCheck=null;$("linux-status").textContent="输入已改变，请重新核对。";renderRelease();}
for(const id of ["linux-smoke","linux-package","linux-environment"])$(id).onchange=invalidateLinux;
$("linux-review").onclick=async()=>{
    const epoch=++linuxEpoch;linux=null;linuxPackageCheck=null;linuxDependencyCheck=null;renderRelease();$("linux-review").disabled=true;
    try{
        const r=inspectLinuxSmoke(decode(await read("linux-smoke",PLAN_LIMIT)));
        const p=await verifyPackageBytes(await read("linux-package",PACKAGE_LIMIT),r.package.sha256,{digest});
        const e=await verifyLinuxDependencyReceipt(await read("linux-environment",PLAN_LIMIT),r,{digest});
        if(p.bytes!==r.package.bytes)throw Error("Linux 候选包长度不一致");
        if(epoch!==linuxEpoch)return;
        linux=r;linuxPackageCheck=p;linuxDependencyCheck=e;
        $("linux-status").textContent="Linux 候选包与构建环境字节符合短浏览器冒烟收据；源码提交："+JSON.stringify(r.source_revisions)+"。尚未独立复演或完成许可审查。";
    }catch(e){if(epoch===linuxEpoch)$("linux-status").textContent="未通过："+e.message;}
    finally{$("linux-review").disabled=false;renderRelease();}
};
renderRelease();
