import {referenceUnits,parseReference,nativeSeries,compareWaveforms} from "./waveform_compare.js";

export function createReferenceWorkbench({getRun,getChannel,plot,resetPlot}){
    const $=id=>document.getElementById(id);
    let referenceText=null,referenceName="",report=null,revision=0;
    const state=s=>{$("reference-status").textContent=s;};
    function clearReport(){const hadReport=report!==null;report=null;$("reference-export").disabled=true;$("reference-metrics").textContent="";if(hadReport)resetPlot();}
    function invalidate(){revision++;referenceText=null;referenceName="";clearReport();$("reference-file").value="";$("reference-source").value="";$("reference-offset").value="0";state("导入参考 CSV 后可比较。");}
    function channelChanged(){
        clearReport();
        const c=getChannel();
        const u=c&&Object.hasOwn(referenceUnits,c.kind)?referenceUnits[c.kind]:null;
        $("reference-format").textContent=u?"phase_s,"+c.kind+" 或 phase_s,"+u.alternate:"当前通道不支持参考波形";
        $("reference-compare").disabled=!u;
        state(referenceText?"参考文件已加载，请核对物理量并重新比较。":"导入参考 CSV 后可比较。");
    }
    $("reference-file").addEventListener("change",async()=>{
        const ticket=++revision;referenceText=null;referenceName="";clearReport();
        const file=$("reference-file").files[0];
        if(!file){state("未选参考文件");return;}
        try{
            if(file.size>4*1024*1024)throw Error("参考 CSV 超过 4 MiB");
            const raw=await file.text();if(ticket!==revision)return;
            referenceText=raw;referenceName=file.name;state("已加载 "+file.name+"；请填写来源并比较。");
        }catch(e){if(ticket===revision)state(e.message);}
    });
    for(const id of ["reference-source","reference-offset"])$(id).addEventListener("input",()=>{
        clearReport();state("参数已修改，请重新比较。");
    });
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
            const result=compareWaveforms(sim,ref.points,$("reference-offset").value);
            const fmt=n=>Number(n).toPrecision(5);
            $("reference-metrics").textContent="RMSE "+fmt(result.rmse)+" "+ref.unit+" · MAE "+fmt(result.mae)+" · Bias (计算−参考) "+fmt(result.bias)+" · 最大绝对误差 "+fmt(result.max_abs_error)+" · 采样覆盖 "+result.matched_samples+"/"+result.reference_samples+" · "+(100*result.sample_coverage).toFixed(1)+"% · 重叠相位跨度 "+fmt(result.matched_span_s)+" s";
            const shifted=result.pairs.map(p=>({phase:p.phase_s,value:p.reference}));
            plot([{name:"原生末拍",rows:sim.map(([t,v])=>({phase:t,value:v}))},{name:"参考数据",rows:shifted}], "phase","value",c.object+" · "+c.kind+" ("+ref.unit+")");
            report={schema_version:1,purpose:"reference_waveform_comparison_not_validation_acceptance",run_id:run.id,converged:run.converged,cycles:run.cycles,
                channel:{id:c.channel,kind:c.kind,object:c.object,domain:c.domain,cell:c.cell,x_m:c.x_m},
                reference:{source,file:referenceName,column:ref.column},unit:ref.unit,...result};
            $("reference-export").disabled=false;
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
