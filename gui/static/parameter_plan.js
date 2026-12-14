// A portable, explicit CSV patch bound to one physical graph.
// Layout is excluded from the fingerprint; ordered native objects, parameters,
// settings, and connections are not. This is a baseline guard, not a signature.
import {physicalIdentity} from "./graph_history.js";
import {batchKinds,batchFields,batchTargets,prepareParameterChanges,MAX_BATCH_TARGETS} from "./batch_editor.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const canonical=x=>JSON.stringify(x,(_,v)=>object(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const hash=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const identifier=x=>typeof x==="string"&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(x);
const positive=x=>typeof x==="number"&&Number.isFinite(x)&&x>0;
const HEADER=["baseline_sha256","kind","node","vessel","key","unit","expected","value"];
export const MAX_PLAN_BYTES=256*1024;
export function parameterBaseline(graph){return canonical(JSON.parse(physicalIdentity(graph)));}
async function sha256(raw){
    const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",raw));
    return Array.from(digest,v=>v.toString(16).padStart(2,"0")).join("");
}
export async function parameterFingerprint(graph,digest=sha256){
    const result=await digest(new TextEncoder().encode(parameterBaseline(graph)));
    require(hash(result),"无法生成物理工程 SHA-256");
    return result;
}
// Only single-line cells are needed by the fixed schema. Accept Excel-style
// quotes, doubled quotes, LF/CRLF and UTF-8 BOM; reject malformed CSV.
function csvLine(line){
    const cells=[];let p=0;
    while(true){
        let value="";
        if(line[p]==='"'){
            p++;let closed=false;
            while(p<line.length){
                const c=line[p++];
                if(c==='"'){
                    if(line[p]==='"'){value+='"';p++;}else{closed=true;break;}
                }else value+=c;
            }
            require(closed&&(p===line.length||line[p]===","),"CSV 引号无效");
        }else{
            const start=p;while(p<line.length&&line[p]!==",")p++;
            value=line.slice(start,p);require(!value.includes('"'),"CSV 引号无效");
        }
        cells.push(value);
        if(p===line.length)break;
        require(line[p]===",","CSV 分隔符无效");p++;
    }
    return cells;
}
function numberCell(text,line,column){
    require(/^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/.test(text),"第 "+line+" 行 "+column+" 必须为正十进制数，不支持公式或单位文本");
    const v=Number(text);require(positive(v),"第 "+line+" 行 "+column+" 非正或溢出");return v;
}
export function parseParameterCsv(text){
    require(typeof text==="string"&&new TextEncoder().encode(text).byteLength<=MAX_PLAN_BYTES,"参数表超过 256 KiB");
    require(!text.includes("\0"),"CSV 含非法字符");
    const lines=text.replace(/^\uFEFF/,"").replace(/\r\n/g,"\n").split("\n");
    if(lines.at(-1)==="")lines.pop();
    require(lines.length>=2&&lines.length<=MAX_BATCH_TARGETS+1&&!lines.some(s=>s.includes("\r")),"参数表必须包含 1–512 行，禁止空行和多行单元格");
    require(JSON.stringify(csvLine(lines[0]))===JSON.stringify(HEADER),"参数表列名或顺序不匹配，请使用导出模板");
    const changes=[];let baseline=null;
    for(let i=1;i<lines.length;i++){
        const cells=csvLine(lines[i]),line=i+1;
        require(cells.length===HEADER.length,"第 "+line+" 行列数不匹配");
        const [fingerprint,kind,node,vessel,key,unit,expected,value]=cells;
        require(hash(fingerprint)&&identifier(kind)&&identifier(node)&&(vessel===""||identifier(vessel))&&identifier(key)&&unit.length>=1&&unit.length<=40&&!/[\u0000-\u001f\u007f]/.test(unit),"第 "+line+" 行身份或单位无效");
        if(baseline===null)baseline=fingerprint;
        require(fingerprint===baseline,"参数表混用了不同物理工程摘要");
        changes.push({kind,node,vessel:vessel||null,key,unit,expected:numberCell(expected,line,"expected"),value:numberCell(value,line,"value")});
    }
    return {baseline,changes};
}
const cell=x=>{const s=String(x??"");return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};
export function formatParameterCsv(baseline,changes){
    require(hash(baseline)&&Array.isArray(changes)&&changes.length>0&&changes.length<=MAX_BATCH_TARGETS,"参数表目标数量无效");
    const rows=changes.map(r=>[baseline,r.kind,r.node,r.vessel??"",r.key,r.unit,r.expected,r.value].map(cell).join(","));
    const text="\uFEFF"+HEADER.join(",")+"\r\n"+rows.join("\r\n")+"\r\n";
    // Round-trip guard prevents the export from generating invalid fields.
    parseParameterCsv(text);return text;
}
export function parameterTemplateRows(graph,catalog,{kind="",key="",scope=null,query=""}={}){
    const kinds=kind?[kind]:batchKinds(catalog),rows=[];
    require(kinds.every(k=>batchKinds(catalog).includes(k)),"未知模块类型");
    require(!key||kind&&batchFields(kind,catalog).some(f=>f.key===key),"请选择明确参数类型");
    for(const k of kinds)for(const f of batchFields(k,catalog)){
        if(key&&f.key!==key)continue;
        for(const t of batchTargets(graph,catalog,k,f.key,{scope,query})){
            require(identifier(t.node)&&(t.vessel===null||identifier(t.vessel)),"工程中含无效原生标签");
            rows.push({kind:k,node:t.node,vessel:t.vessel,key:f.key,unit:f.unit,expected:t.value,value:t.value});
            require(rows.length<=MAX_BATCH_TARGETS,"模板超过 512 行，请缩小类型、参数或视觉范围");
        }
    }
    require(rows.length>0,"当前筛选范围没有支持的正值参数");
    return rows;
}
export async function makeParameterTemplate(graph,catalog,filter={},digest){
    const changes=parameterTemplateRows(graph,catalog,filter);
    return formatParameterCsv(await parameterFingerprint(graph,digest),changes);
}
export async function previewParameterCsv(graph,catalog,text,digest){
    const parsed=parseParameterCsv(text);
    require(parsed.baseline===await parameterFingerprint(graph,digest),"参数表基线 SHA-256 与当前物理工程不一致；请重新导出当前工程模板");
    return {...prepareParameterChanges(graph,catalog,parsed.changes),baseline_sha256:parsed.baseline};
}

export function createParameterPlanEditor({getGraph,getLayout,catalog,isLocked,canCompile,compile,applyGraph,saveCase}){
    const $=id=>document.getElementById(id),dialog=$("parameter-plan-dialog"),type=$("plan-type"),key=$("plan-key"),scope=$("plan-scope"),query=$("plan-query");
    let preview=null,baseline=null,pending=false,compileState="none";
    const locked=()=>pending||isLocked();
    const current=()=>baseline!==null&&JSON.stringify(getGraph())===baseline;
    const msg=s=>{$("plan-status").textContent=s;};
    function clear(){
        preview=null;baseline=null;compileState="none";
        $("plan-preview-rows").replaceChildren();$("plan-summary").textContent="尚未导入候选参数方案。";
    }
    function controls(){
        $("plan-close").disabled=pending;
        for(const id of ["plan-type","plan-key","plan-scope","plan-query","plan-template","plan-import","plan-file"])$(id).disabled=locked();
        $("plan-key").disabled=locked()||!type.value;
        $("plan-native-check").disabled=locked()||!preview?.changed||!current()||!canCompile();
        $("plan-apply").disabled=locked()||!preview?.changed||!current()||compileState==="failed";
        $("plan-case-name").disabled=locked();$("plan-save-case").disabled=$("plan-apply").disabled||!$("plan-case-name").value.trim();
    }
    function keys(){
        key.replaceChildren(new Option("所有支持参数",""));
        if(type.value)for(const f of batchFields(type.value,catalog))key.append(new Option(f.label,f.key));
        controls();
    }
    $("plan-open").onclick=()=>{
        if(isLocked())return;clear();msg("");
        type.replaceChildren(new Option("所有支持类型",""));
        for(const k of batchKinds(catalog))type.append(new Option(k,k));
        scope.replaceChildren(new Option("全部物理模块",""));
        for(const g of getLayout().groups)scope.append(new Option(g.name+" ("+g.members.length+")",g.id));
        query.value="";$("plan-case-name").value="";$("plan-file").value="";keys();dialog.showModal();
    };
    type.onchange=keys;
    $("plan-close").onclick=()=>{if(!pending){clear();dialog.close();}};
    dialog.addEventListener("cancel",e=>{if(pending)e.preventDefault();else clear();});
    function download(text){
        const url=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"})),a=document.createElement("a");
        a.href=url;a.download="eon-parameter-plan.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    $("plan-template").onclick=async()=>{
        if(locked())return;
        pending=true;controls();
        try{
            const snapshot=JSON.stringify(getGraph()),g=JSON.parse(snapshot),group=getLayout().groups.find(g=>g.id===scope.value);
            const text=await makeParameterTemplate(g,catalog,{kind:type.value,key:key.value,scope:group?group.members:null,query:query.value});
            require(JSON.stringify(getGraph())===snapshot,"导出期间工程发生变化，请重新导出");
            download(text);msg("已导出模板。仅编辑 value 列；保留摘要、物理对象、单位与 expected 原值。");
        }catch(e){msg(e.message);}
        finally{pending=false;controls();}
    };
    $("plan-import").onclick=()=>{if(!locked())$("plan-file").click();};
    $("plan-file").onchange=async()=>{
        const f=$("plan-file").files[0];$("plan-file").value="";
        if(!f||locked())return;
        clear();pending=true;controls();msg("正在验证参数表基线及全部候选值…");
        try{
            require(f.size<=MAX_PLAN_BYTES,"参数表超过 256 KiB");
            const snapshot=JSON.stringify(getGraph()),candidate=await previewParameterCsv(JSON.parse(snapshot),catalog,await f.text());
            require(JSON.stringify(getGraph())===snapshot,"导入期间工程发生变化，请重新导入");
            baseline=snapshot;preview=candidate;
            for(const r of preview.rows){
                const tr=document.createElement("tr");
                for(const v of [r.label,r.kind+"."+r.key,r.unit,String(r.before),String(r.after),r.relative_percent===null?"不可表示":r.relative_percent.toPrecision(6),r.changed?"变更":"不变"]){const td=document.createElement("td");td.textContent=v;tr.append(td);}
                $("plan-preview-rows").append(tr);
            }
            $("plan-summary").textContent=preview.changed+"/"+preview.rows.length+" 项变更 · "+preview.total_cells+" 个 1D 单元 · 基线 "+preview.baseline_sha256.slice(0,16)+"…";
            msg(preview.changed?"全部候选值和原物理基线一致；尚未修改工程。可原生预编译后应用。":"所有候选值均不变。");
        }catch(e){clear();msg("拒绝参数方案："+e.message);}
        finally{pending=false;controls();}
    };
    $("plan-native-check").onclick=async()=>{
        if(locked()||!preview?.changed||!current()||!canCompile())return;
        pending=true;compileState="none";controls();msg("正在原生预编译全部候选；不执行求解…");
        try{await compile(preview.candidate);require(current(),"工程已变化，请重新导入");compileState="passed";msg("候选原生编译通过；尚未进行数值求解。");}
        catch(e){compileState="failed";msg("原生预编译失败："+e.message+"；拒绝应用此预览。");}
        finally{pending=false;controls();}
    };
    $("plan-case-name").oninput=controls;
    $("plan-save-case").onclick=()=>{
        if($("plan-save-case").disabled)return;
        try{saveCase($("plan-case-name").value,preview.candidate);msg("候选已保存到工况库；当前物理工程及结果未修改。");$("plan-case-name").value="";controls();}
        catch(e){msg(e.message);}
    };
    $("plan-apply").onclick=()=>{
        if(locked()||!preview?.changed||!current()||compileState==="failed")return;
        try{applyGraph(preview.candidate,"导入参数方案 ("+preview.changed+" 项)",compileState);clear();dialog.close();}
        catch(e){msg(e.message);controls();}
    };
    return {refresh:()=>{if(dialog.open)controls();}};
}
