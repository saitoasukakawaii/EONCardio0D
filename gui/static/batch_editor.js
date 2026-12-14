// A batch modifies exactly one type-specific physical parameter. In particular
// a 0D RCR Rp is never treated as a tapered artery's proximal radius.
import {restoreGraph} from "./multiscale_model.js";
import {inspectNetwork,validateVesselParams,parameterLabels} from "./network_editor.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const clone=x=>JSON.parse(JSON.stringify(x));
const positive=x=>typeof x==="number"&&Number.isFinite(x)&&x>0;
const identity=(node,vessel)=>JSON.stringify([node,vessel??null]);
export const MAX_BATCH_TARGETS=512;
const resistance="mmHg·s/mL",elastance="mmHg/mL",compliance="mL/mmHg";
const definitions={
    R:{R:resistance},RL:{R:resistance,L:"mmHg·s²/mL"},Valve:{R:resistance},
    C:{C:compliance,Vinit:"mL"},Chamber:{Ep:elastance,Ea:elastance,Vinit:"mL"},
    RCR:{Rp:resistance,Rd:resistance,C:compliance,Vinit:"mL"},
    Vessel1D:{L:"m",M:"单元",R0:"m",E:"Pa",h0:"m"},
    TaperedVessel1D:{L:"m",M:"单元",Rp:"m",Rd:"m",E:"Pa",h0:"m"},
    Vein1D:{L:"m",M:"单元",R0:"m",E:"Pa",h0:"m",Pinit:"Pa"}
};
export function batchKinds(catalog){return Object.keys(definitions).filter(k=>Object.hasOwn(catalog,k));}
export function batchFields(kind,catalog){
    return Object.entries(definitions[kind]??{}).filter(([key])=>Object.hasOwn(catalog[kind]?.defaults??{},key)).map(([key,unit])=>({key,unit,label:catalog[kind].dimension==="1d"?(parameterLabels[key]??key):key+" ("+unit+")"}));
}
const vesselKind=v=>v?.vesselType==="vein"?"Vein1D":v&&("Rp" in v||"Rd" in v)?"TaperedVessel1D":"Vessel1D";
export function batchTargets(graph,catalog,kind,key,{scope=null,query=""}={}){
    require(batchFields(kind,catalog).some(f=>f.key===key),"不支持的模块参数或单位");
    const result=[],members=scope===null?null:new Set(scope),q=String(query).trim().toLowerCase();
    for(const n of graph.nodes){
        if(members&&!members.has(n.id))continue;
        const add=(params,vessel=null)=>{
            const label=vessel===null?n.id:n.id+"/"+vessel;
            if(q&&!label.toLowerCase().includes(q))return;
            if(!positive(params?.[key])||key==="M"&&(!Number.isInteger(params[key])||params[key]<2||params[key]>4000))return;
            result.push({id:identity(n.id,vessel),node:n.id,vessel,label,value:params[key]});
        };
        if(n.type===kind)add(n.params);
        else if(n.type==="Network1D"&&catalog[kind].dimension==="1d"){
            const network=n.params?.config?.network;
            if(!Array.isArray(network))continue;
            const counts=new Map();
            for(const v of network)counts.set(v?.label,(counts.get(v?.label)??0)+1);
            for(const v of network)if(v&&typeof v.label==="string"&&v.label&&counts.get(v.label)===1&&vesselKind(v)===kind)add(v,v.label);
        }
    }
    return result;
}
// All edits resolve against the same unmodified baseline and are committed
// together. Validate the FINAL combined mesh, not intermediate row ordering.
export function prepareParameterChanges(graph,catalog,changes){
    require(Array.isArray(changes)&&changes.length>0&&changes.length<=MAX_BATCH_TARGETS,"请选择 1–512 个参数修改");
    const next=clone(graph),nodes=new Map(next.nodes.map(n=>[n.id,n])),trees=new Set(),standalone=new Set(),rows=[],seen=new Set(),cache=new Map();
    for(const change of changes){
        const {kind,key,node,vessel,unit,expected,value}=change;
        const field=batchFields(kind,catalog).find(f=>f.key===key);
        require(batchKinds(catalog).includes(kind)&&field&&field.unit===unit,"模块类型、参数或单位不匹配");
        require(typeof node==="string"&&(vessel===null||typeof vessel==="string"),"无效参数目标身份");
        require(positive(expected)&&positive(value),"原值及候选值必须为有限正数");
        const target=identity(node,vessel),editId=JSON.stringify([node,vessel,key]);
        require(!seen.has(editId),"同一物理参数重复修改："+node+(vessel===null?"":"/"+vessel)+"."+key);
        seen.add(editId);
        const cacheKey=JSON.stringify([kind,key]);
        if(!cache.has(cacheKey))cache.set(cacheKey,new Map(batchTargets(graph,catalog,kind,key).map(t=>[t.id,t])));
        const t=cache.get(cacheKey).get(target);
        require(t,"批量编辑目标不存在、原始值无效或类型不一致");
        require(t.value===expected,"原始值与当前工程不一致："+t.label+"."+key);
        const n=nodes.get(t.node),after=value;
        if(key==="M")require(Number.isInteger(after)&&after>=2&&after<=4000,"候选单元数必须为 2–4000 整数，不自动取整："+t.label);
        let params;
        if(t.vessel!==null){
            if(!trees.has(n.id))inspectNetwork(n,next.settings,catalog);
            trees.add(n.id);
            const hits=n.params.config.network.filter(v=>v.label===t.vessel);
            require(hits.length===1&&vesselKind(hits[0])===kind,"封装血管身份发生变化");
            params=hits[0];
        }else{if(catalog[kind].dimension==="1d")standalone.add(n.id);params=n.params;}
        require(params[key]===expected,"原始参数与预览不一致");
        params[key]=after;
        const relative=(after-t.value)/t.value*100;
        rows.push({...t,kind,key,unit,before:t.value,after,relative_percent:Number.isFinite(relative)?relative:null,changed:after!==t.value});
    }
    for(const id of trees)inspectNetwork(nodes.get(id),next.settings,catalog);
    for(const id of standalone){const n=nodes.get(id);validateVesselParams(n.type,n.params,catalog);}
    let cells=0;
    for(const n of next.nodes){
        if(n.type==="Network1D")for(const v of n.params.config.network){require(Number.isInteger(v.M)&&v.M>=2&&v.M<=4000,"原生血管单元数无效");cells+=v.M;}
        else if(catalog[n.type].dimension==="1d"){require(Number.isInteger(n.params.M)&&n.params.M>=2&&n.params.M<=4000,"原生血管单元数无效");cells+=n.params.M;}
    }
    require(cells<=20000,"候选工程超过原生 20000 单元预算");
    const candidate=restoreGraph(next,catalog);
    return {candidate,rows,total_cells:cells,changed:rows.filter(r=>r.changed).length};
}
export function prepareBatch(graph,catalog,{kind,key,operation,value,targets}){
    const field=batchFields(kind,catalog).find(f=>f.key===key);
    require(field,"无效模块类型或参数");
    require(["set","multiply"].includes(operation)&&positive(value),"请输入有限正数或正倍率");
    require(Array.isArray(targets)&&targets.length>0&&targets.length<=MAX_BATCH_TARGETS&&new Set(targets).size===targets.length,"请选择 1–512 个不重复的参数目标");
    const candidates=new Map(batchTargets(graph,catalog,kind,key).map(t=>[t.id,t]));
    const changes=targets.map(id=>{
        const t=candidates.get(id);require(t,"批量编辑目标不存在、原始值无效或类型不一致");
        const after=operation==="set"?value:t.value*value;
        require(positive(after),"候选参数非正或溢出："+t.label);
        return {kind,key,node:t.node,vessel:t.vessel,unit:field.unit,expected:t.value,value:after};
    });
    return {...prepareParameterChanges(graph,catalog,changes),kind,key,unit:field.unit,operation,value};
}
export function createBatchEditor({getGraph,getLayout,catalog,isLocked,canCompile,compile,applyGraph}){
    const $=id=>document.getElementById(id),dialog=$("batch-dialog"),kind=$("batch-kind"),field=$("batch-field"),scope=$("batch-scope"),search=$("batch-search"),op=$("batch-operation"),value=$("batch-value");
    const msg=s=>{$("batch-status").textContent=s;};
    let selection=[],checked=new Set(),preview=null,baseline=null,checking=false,compileState="none";
    const current=()=>baseline!==null&&JSON.stringify(getGraph())===baseline;
    const locked=()=>checking||isLocked();
    function controls(){
        $("batch-close").disabled=checking;
        for(const e of [kind,field,scope,search,op,value])e.disabled=locked();
        $("batch-select-all").disabled=locked()||!selection.length;
        $("batch-clear").disabled=locked()||!checked.size;
        for(const e of $("batch-targets").querySelectorAll("input"))e.disabled=locked();
        $("batch-preview").disabled=locked()||!checked.size||!positive(value.valueAsNumber);
        $("batch-native-check").disabled=locked()||!preview?.changed||!current()||!canCompile();
        $("batch-apply").disabled=locked()||!preview?.changed||!current()||compileState==="failed";
        $("batch-preview-count").textContent=checked.size+" 项已选 / "+selection.length+" 项可编辑";
    }
    function clearPreview(){
        preview=null;baseline=null;compileState="none";$("batch-preview-rows").replaceChildren();
        $("batch-preview-summary").textContent="尚未生成候选。";
    }
    function renderTargets(){
        clearPreview();checked.clear();
        const g=getLayout().groups.find(g=>g.id===scope.value);
        selection=batchTargets(getGraph(),catalog,kind.value,field.value,{scope:g?g.members:null,query:search.value});
        const body=$("batch-targets");body.replaceChildren();
        if(selection.length>MAX_BATCH_TARGETS){selection=[];msg("匹配目标超过 512 项，请缩小名称或视觉分组范围。");}
        else{
            for(const t of selection){
                const tr=document.createElement("tr"),td=document.createElement("td"),ck=document.createElement("input");
                ck.type="checkbox";ck.dataset.batchTarget=t.id;ck.setAttribute("aria-label","选择 "+t.label);
                ck.onchange=()=>{if(ck.checked)checked.add(t.id);else checked.delete(t.id);clearPreview();controls();};
                td.append(ck);tr.append(td);
                for(const v of [t.label,String(t.value)]){const e=document.createElement("td");e.textContent=v;tr.append(e);}
                body.append(tr);
            }
            msg(selection.length?"请选择目标并生成预览。":"当前筛选下没有可批量修改的正值参数。");
        }
        controls();
    }
    function chooseKind(){
        field.replaceChildren();
        for(const f of batchFields(kind.value,catalog))field.append(new Option(f.label,f.key));
        renderTargets();
    }
    function open(){
        if(isLocked())return;
        kind.replaceChildren();for(const k of batchKinds(catalog))kind.append(new Option(k,k));
        scope.replaceChildren(new Option("全部物理模块",""));
        for(const g of getLayout().groups)scope.append(new Option(g.name+" ("+g.members.length+")",g.id));
        search.value="";op.value="multiply";value.value="1";chooseKind();dialog.showModal();
    }
    $("batch-open").onclick=open;
    $("batch-close").onclick=()=>{if(!checking){clearPreview();dialog.close();}};
    dialog.addEventListener("cancel",e=>{if(checking)e.preventDefault();else clearPreview();});
    kind.onchange=chooseKind;field.onchange=renderTargets;scope.onchange=renderTargets;search.oninput=renderTargets;
    function setChecked(on){
        checked=new Set(on?selection.map(t=>t.id):[]);
        for(const e of $("batch-targets").querySelectorAll("input"))e.checked=on;
        clearPreview();controls();
    }
    $("batch-select-all").onclick=()=>setChecked(true);$("batch-clear").onclick=()=>setChecked(false);
    op.onchange=value.oninput=()=>{clearPreview();controls();};
    $("batch-preview").onclick=()=>{
        if(locked())return;clearPreview();
        try{
            baseline=JSON.stringify(getGraph());
            preview=prepareBatch(getGraph(),catalog,{kind:kind.value,key:field.value,operation:op.value,value:value.valueAsNumber,targets:selection.filter(t=>checked.has(t.id)).map(t=>t.id)});
            for(const r of preview.rows){
                const tr=document.createElement("tr");
                for(const v of [r.label,String(r.before),String(r.after),r.relative_percent===null?"不可表示":r.relative_percent.toPrecision(6),r.changed?"变更":"不变"]){const td=document.createElement("td");td.textContent=v;tr.append(td);}
                $("batch-preview-rows").append(tr);
            }
            $("batch-preview-summary").textContent=preview.kind+"."+preview.key+" ["+preview.unit+"] · "+preview.changed+"/"+preview.rows.length+" 项发生变化 · 全工程 "+preview.total_cells+" 个 1D 单元";
            msg(preview.changed?"本地结构预览通过。可选原生预编译；尚未修改当前工程。":"所有目标值不变，不生成编辑历史。");
        }catch(e){clearPreview();msg(e.message);}
        controls();
    };
    $("batch-native-check").onclick=async()=>{
        if(locked()||!preview?.changed||!current()||!canCompile())return;
        checking=true;compileState="none";controls();msg("正在预编译候选工程；不执行求解…");
        try{
            await compile(preview.candidate);
            require(current(),"原工程已变化，请重新预览");
            compileState="passed";msg("候选原生拓扑编译通过；尚未执行数值求解。");
        }catch(e){compileState="failed";msg("原生预编译未通过："+e.message+"；拒绝应用此预览，请调整后重新生成。");}
        finally{checking=false;controls();}
    };
    $("batch-apply").onclick=()=>{
        if(locked()||!preview?.changed||!current()||compileState==="failed")return;
        const label="批量修改 "+preview.kind+"."+preview.key+" ("+preview.changed+" 项)";
        try{applyGraph(preview.candidate,label,compileState);clearPreview();dialog.close();}
        catch(e){msg(e.message);controls();}
    };
    return {refresh:()=>{if(dialog.open)controls();}};
}
