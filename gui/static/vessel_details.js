import {validateVesselParams,geometrySummary,parameterLabels,inspectNetworkForView,updateNetworkVessel} from "./network_editor.js";
import {modelReference,vesselHelp} from "./model_reference.js";

export function vesselDetails(node,settings,catalog,selected,readOnly,commit){
    const tree=node.type==="Network1D";
    const vessels=tree?inspectNetworkForView(node,settings,catalog,readOnly).vessels:
        [{label:node.id,kind:node.type,params:node.params}];
    let current=vessels.find(v=>v.label===selected)||vessels[0];
    const dialog=document.createElement("dialog");
    dialog.className="research-dialog";dialog.id="vessel-details";
    dialog.setAttribute("aria-labelledby","vessel-title");
    dialog.innerHTML='<form novalidate><div class="research-row"><strong id="vessel-title"></strong><button type="button">取消</button></div>'+
        '<label>内部血管 <select></select></label><section></section><div class="vessel-fields"></div>'+
        '<p role="status"></p><div class="research-row"><span>长度用 m，压力用 Pa。每次修改一段，切换前请应用或取消。</span>'+
        '<button class="research-save" type="submit">应用修改</button></div></form>';
    const form=dialog.querySelector("form"),select=form.querySelector("select"),fields=form.querySelector(".vessel-fields"),
        summary=form.querySelector("p"),[close,apply]=form.querySelectorAll("button");
    form.querySelector("strong").textContent=node.id+" · 1D 血管参数"+(readOnly?" · 历史只读":"");
    select.parentElement.hidden=!tree;
    if(tree)for(const v of vessels)select.add(new Option(v.label+" · n"+v.sn+" → n"+v.tn,v.label));
    close.onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
    if(readOnly){apply.hidden=true;close.textContent="关闭";}
    function validate(){
        const values=Object.fromEntries(Array.from(fields.querySelectorAll("input"),el=>[el.name,el.valueAsNumber]));
        try{
            validateVesselParams(current.kind,values,catalog);
            summary.textContent=geometrySummary(current.kind,values);summary.removeAttribute("data-error");
            apply.disabled=readOnly||Object.keys(values).every(k=>values[k]===current.params[k]);
            select.disabled=!apply.disabled;
            return values;
        }catch(error){
            summary.textContent=error.message;summary.dataset.error="true";apply.disabled=true;select.disabled=true;
            return null;
        }
    }
    function draw(){
        select.value=current.label;form.querySelector("section").replaceChildren(modelReference(current.kind,true));
        fields.replaceChildren();
        for(const [key,value] of Object.entries(current.params)){
            const label=document.createElement("label"),input=document.createElement("input"),hint=document.createElement("small");
            label.textContent=parameterLabels[key];input.name=key;input.type="number";input.step=key==="M"?"1":"any";
            input.required=true;input.readOnly=readOnly;input.value=value;input.oninput=validate;
            hint.textContent=vesselHelp[key];label.append(input,hint);fields.append(label);
        }
        validate();
    }
    select.onchange=()=>{current=vessels.find(v=>v.label===select.value);draw();};
    form.onsubmit=event=>{
        event.preventDefault();
        const values=validate();
        if(readOnly||!values||apply.disabled)return;
        try{
            const next=tree?updateNetworkVessel(node,current.label,values,settings,catalog):{...node,params:values};
            commit(next,current.label);dialog.close();
        }catch(error){summary.textContent=error.message;summary.dataset.error="true";}
    };
    draw();document.body.append(dialog);dialog.showModal();
}
