import {referenceUnits,parseReference,nativeSeries,compareWaveforms} from "./waveform_compare.js";
import {freezeReferenceProtocol,evaluateReferenceProtocol} from "./reference_protocol.js";

export function createReferenceWorkbench({getRun,getChannel,plot,resetPlot}){
    const $=id=>document.getElementById(id);
    let referenceText=null,referenceName="",referenceHash=null,report=null,protocol=null,revision=0;
    const state=s=>{$("reference-status").textContent=s;};
    const criteria=["max_rmse","max_abs_error","min_sample_coverage","max_native_gap_s"];
    const protocolState=s=>{$("reference-protocol-status").textContent=s;};
    function clearProtocol(){
        protocol=null;$("reference-freeze").disabled=!referenceHash||!getRun()||!Object.hasOwn(referenceUnits,getChannel()?.kind??"");
        protocolState("未冻结对照协议；比较仅为诊断。");
    }
    function getProtocol(){
        return freezeReferenceProtocol({run:getRun(),channel:getChannel(),reference:{source:$("reference-source").value.trim(),file:referenceName,sha256:referenceHash},
            offset:$("reference-offset").value,limits:Object.fromEntries(criteria.map(k=>[k,$("reference-limit-"+k).value]))});
    }
    function clearReport(){const hadReport=report!==null;report=null;$("reference-export").disabled=true;$("reference-metrics").textContent="";if(hadReport)resetPlot();}
    function invalidate(){revision++;referenceText=null;referenceName="";referenceHash=null;clearReport();clearProtocol();$("reference-file").value="";$("reference-source").value="";$("reference-offset").value="0";for(const k of criteria)$("reference-limit-"+k).value="";state("导入参考 CSV 后可比较。");}
    function channelChanged(){
        clearReport();clearProtocol();
        const c=getChannel();
        const u=c&&Object.hasOwn(referenceUnits,c.kind)?referenceUnits[c.kind]:null;
        $("reference-format").textContent=u?"phase_s,"+c.kind+" 或 phase_s,"+u.alternate:"当前通道不支持参考波形";
        $("reference-compare").disabled=!u;
        state(referenceText?"参考文件已加载，请核对物理量并重新比较。":"导入参考 CSV 后可比较。");
    }
    $("reference-file").addEventListener("change",async()=>{
        const ticket=++revision;referenceText=null;referenceName="";referenceHash=null;clearReport();clearProtocol();
        const file=$("reference-file").files[0];
        if(!file){state("未选参考文件");return;}
        try{
            if(file.size>4*1024*1024)throw Error("参考 CSV 超过 4 MiB");
            const bytes=await file.arrayBuffer();if(bytes.byteLength!==file.size||bytes.byteLength>4*1024*1024)throw Error("参考文件读取长度不一致");
            const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),raw=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
            if(ticket!==revision)return;
            referenceText=raw;referenceName=file.name;referenceHash=Array.from(digest,v=>v.toString(16).padStart(2,"0")).join("");clearProtocol();
            state("已加载 "+file.name+"；已记录原始字节 SHA-256，请填写来源并比较。");
        }catch(e){if(ticket===revision)state(e.message);}
    });
    for(const id of ["reference-source","reference-offset",...criteria.map(k=>"reference-limit-"+k)])$(id).addEventListener("input",()=>{
        clearReport();clearProtocol();state("参数已修改，请重新比较。");
    });
    $("reference-freeze").onclick=()=>{
        clearReport();clearProtocol();
        try{
            if(referenceText===null)throw Error("缺少参考文件");
            parseReference(referenceText,getChannel()?.kind);
            protocol=getProtocol();protocolState("已冻结本次协议 · "+protocol.unit+" · 参考 SHA-256 "+protocol.reference.sha256.slice(0,12)+"…；修改任一输入将清除协议。");
        }catch(e){protocolState(e.message);}
    };
    $("reference-compare").onclick=()=>{
        clearReport();
        try{
            const run=getRun(),c=getChannel();
            if(!run||!c||referenceText===null)throw Error("需要原生周期结果和参考 CSV");
            const source=$("reference-source").value.trim();
            if(!source||source.length>500)throw Error("请填写参考来源（文献、DOI 或实验标识）");
            const u=Object.hasOwn(referenceUnits,c.kind)?referenceUnits[c.kind]:null;
            if(!u)throw Error("不支持该物理量");
            const ref=parseReference(referenceText,c.kind),sim=nativeSeries(run.last,c.channel,c.kind);
            if(protocol&&JSON.stringify(protocol)!==JSON.stringify(getProtocol()))throw Error("冻结协议已过期，请重新冻结");
            const result=compareWaveforms(sim,ref.points,$("reference-offset").value);
            const evaluation=protocol?evaluateReferenceProtocol(protocol,result):null;
            const fmt=n=>Number(n).toPrecision(5);
            $("reference-metrics").textContent="RMSE "+fmt(result.rmse)+" "+ref.unit+" · MAE "+fmt(result.mae)+" · Bias (计算−参考) "+fmt(result.bias)+" · 最大绝对误差 "+fmt(result.max_abs_error)+" · 采样覆盖 "+result.matched_samples+"/"+result.reference_samples+" · "+(100*result.sample_coverage).toFixed(1)+"% · 重叠相位跨度 "+fmt(result.matched_span_s)+" s";
            const shifted=result.pairs.map(p=>({phase:p.phase_s,value:p.reference}));
            plot([{name:"原生末拍",rows:sim.map(([t,v])=>({phase:t,value:v}))},{name:"参考数据",rows:shifted}], "phase","value",c.object+" · "+c.kind+" ("+ref.unit+")");
            report={schema_version:1,purpose:"reference_waveform_comparison_not_validation_acceptance",run_id:run.id,converged:run.converged,cycles:run.cycles,
                channel:{id:c.channel,kind:c.kind,object:c.object,domain:c.domain,cell:c.cell,x_m:c.x_m},
                reference:{source,file:referenceName,column:ref.column,sha256:referenceHash},native_provenance:run.provenance??null,native_source_status:run.source_status??"not_provided",unit:ref.unit,...result,declared_protocol_evaluation:evaluation};
            $("reference-export").disabled=false;
            if(evaluation)protocolState(evaluation.status==="diagnostic_only_nonconverged"?"原生末拍未收敛，协议结果仅诊断。":evaluation.criteria_met?"本次波形达到全部声明限值；不代表文献复现通过。":"本次波形未达到全部声明限值。");
            state((run.converged?"原生周期已收敛":"警告：原生末拍未收敛")+"；手工偏移 "+result.offset_s+" s；无外推、无自动拟合。误差指标不代表文献验证通过。");
        }catch(e){state("比较失败："+e.message);}
    };
    $("reference-export").onclick=()=>{
        if(!report)return;
        const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
        const a=document.createElement("a");a.href=url;a.download="waveform-comparison.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    return {invalidate,channelChanged};
}
