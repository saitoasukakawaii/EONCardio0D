import {logEvent,logJob} from "./run_logs.js";
import {treeLab} from "./tree_lab.js";
import {vesselDetails} from "./vessel_details.js";
import {modelReference} from "./model_reference.js";
import {attachPlot} from "./research_plot.js";
import {createCaseCampaign} from "./case_campaign.js";
import {createWorkbenchOnboarding} from "./workbench_onboarding.js";
import {prepareRetainedCase,prepareOfflineCase} from "./case_result_reopen.js";
import {MAX_EVIDENCE_ZIP_BYTES} from "./native_evidence_zip.js";
import {campaignJsonRequest} from "./case_recovery.js";
import {createParameterPlanEditor} from "./parameter_plan.js";
import {createBatchEditor} from "./batch_editor.js";
import {takeProject} from "./home_router.js";
import {createResultArchive} from "./result_archive.js";
import {createSynchronizedPlayback} from "./synchronized_playback.js";
import {createFieldOverlay,drawNativeStrip} from "./native_field_overlay.js";
import {createRevisionLibrary} from "./revision_library.js";
import {createCanvasNavigation} from "./canvas_navigation.js";
import {createStudyCanvas} from "./study_canvas.js";
import {createNativeFlowOverlay,arrowDirection} from "./native_flow_overlay.js";
import {defaultLayout,validateLayout,pruneLayout,workspaceDocument,restoreWorkspace,addLayoutGroup,replaceGroupMember,translatedPositions,collapsedProjection,setGroupCollapsed,groupHierarchy} from "./workspace_layout.js";
import {routeOrthogonal,pathData} from "./orthogonal_router.js";
import {createGraphHistory,physicalIdentity} from "./graph_history.js";
import {createCaseLibrary,caseById} from "./case_library.js";
import {createWaveWorkbench} from "./wave_analysis.js";
import {moduleGlyph} from "./flat_symbols.js";
import {createProbeWorkbench} from "./probe_workbench.js";
import {defaultCoupling,validateCoupling,controlBounds,diagnosticLines,failureCandidates} from "./native_controls.js";
import {restoreGraph,defaultSettings,defaultPeriodic,portsFor} from "./multiscale_model.js";
import {createStudyWorkbench} from "./parameter_study.js";
import {createReferenceWorkbench} from "./waveform_workbench.js";
import {auditCoupling,createCouplingAudit} from "./coupling_audit.js";
import {mixedGroups,nativeGroupMapping,exchangeSeries,vesselKey,vesselProfile,endpointKey} from "./coupling_visualization.js";
import {renderNetworkEditor,restoreEvidenceGraph,expandNetwork,updateNetworkVessel,validateVesselParams,geometrySummary,parameterLabels,storageAssessment} from "./network_editor.js";
const couplingAudit=createCouplingAudit();
const treeSelection=new Map();
const $=id=>document.getElementById(id), ns="http://www.w3.org/2000/svg";
let jobSource="0D–1D";
const fetchJson=async(url,options)=>{
    const r=await fetch(url,options),j=await r.json();
    if(!r.ok)throw Error(j.error||r.status);
    return j;
};
async function campaignRequest(path,options){
    try{
        const data=await campaignJsonRequest(path,options);
        if(data.status&&data.id)logJob("批量工况",data);
        return data;
    }catch(e){logEvent("批量工况",e,"error");throw e;}
}
const post=(url,body)=>fetchJson(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
const catalog=await fetchJson("multiscale-catalog.json");
let campaignServiceId=null;
let graph={version:2,nodes:[],edges:[],settings:{...defaultSettings}},selected=null,selectedEdge=null,first=null,job=null,available=false,compilerAvailable=false,checking=false,compiled=null,compiledSnapshot=null,fieldRows=[],interfaceRows=[],lumpedRows=[],frames=[],timer=null,periodicData=null;
let interfaceGroups=[],groupMapping=new Map(),mappingSource="",mappingError="",exchangeRows=[],failureNodes=new Set(),failureGroup=null;
const graphHistory=createGraphHistory();
let layout=defaultLayout(),selectedLayoutGroup=null;
let projectLoading=false,dragging=false,legacyReadOnly=false;
const operationLocked=()=>!!job||checking||projectLoading||dragging;
const editingLocked=()=>legacyReadOnly||operationLocked();
const status=s=>{$("status").textContent=s;};
const lookup=id=>graph.nodes.find(n=>n.id===id);
const same=(a,b)=>a.node===b.node&&a.port===b.port;
const portEl=p=>[...document.querySelectorAll(".port")].find(b=>b.dataset.node===p.node&&b.dataset.port===p.port);
const style=t=>({"0d":"zero","1d":"one",topology:"topology"})[catalog[t].dimension];
const svg=(tag,attrs)=>{const e=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));return e;};
function stop(){if(timer!==null){clearInterval(timer);timer=null;}$("play").textContent="播放空间传播";}
function updateHistoryButtons(){
    const h=graphHistory.info(),locked=editingLocked();
    $("undo").disabled=locked||!h.canUndo;$("redo").disabled=locked||!h.canRedo;
    $("undo").title=h.canUndo?"撤销："+h.undoLabel:"无可撤销操作";
    $("redo").title=h.canRedo?"重做："+h.redoLabel:"无可重做操作";
    $("history-status").textContent=h.length?"历史 "+(h.cursor+1)+"/"+h.length:"";
}
function recordHistory(label){layout=pruneLayout(layout,graph);graphHistory.record(workspaceDocument(graph,layout),label);updateHistoryButtons();}
function moveHistory(direction){
    if(editingLocked())return;
    try{
        const before=physicalIdentity(graph),step=graphHistory[direction](g=>restoreWorkspace(g,d=>restoreGraph(d,catalog)));
        if(!step)return;
        graph=step.graph.graph;layout=step.graph.layout;selectedLayoutGroup=null;selected=null;selectedEdge=null;first=null;treeSelection.clear();
        const physicalChanged=before!==physicalIdentity(graph);
        if(physicalChanged)invalidate("",false);
        render();updateHistoryButtons();
        status((direction==="undo"?"已撤销：":"已重做：")+step.label+(physicalChanged?"；旧原生结果已清除。":"；仅布局变化，保留原生结果。"));
    }catch(e){status("历史恢复失败："+e.message);}
}
$("undo").onclick=()=>moveHistory("undo");
$("redo").onclick=()=>moveHistory("redo");
function invalidate(label="编辑工程",record=true){if(job)return;resultArchive.clearCurrent();syncPlayback.clear();fieldOverlay.clear();flowOverlay.clear();if(record)recordHistory(label);else updateHistoryButtons();waveWorkbench.invalidate();probeWorkbench.invalidate();clearNativeMonitor();couplingAudit.clear();groupMapping=new Map();mappingSource="";mappingError="";exchangeRows=[];$("exchange-controls").hidden=true;setPlotView(false);refreshMixedGroups();wires();stop();frames=[];fieldRows=[];interfaceRows=[];lumpedRows=[];periodicData=null;referenceWorkbench.invalidate();studyWorkbench.invalidate();$("periodic-controls").hidden=true;compiled=null;compiledSnapshot=null;$("manifest").disabled=true;$("compile-details").hidden=true;$("plot").replaceChildren();$("links").replaceChildren();$("plot-controls").hidden=true;}
function edge(a,b){
    if(editingLocked()||!a||!b||a.node===b.node||!lookup(a.node)||!lookup(b.node))return;
    if(!portsFor(lookup(a.node),catalog).includes(a.port)||!portsFor(lookup(b.node),catalog).includes(b.port))return;
    if(graph.edges.some(e=>same(a,e.a)&&same(b,e.b)||same(a,e.b)&&same(b,e.a)))return;
    if(graph.edges.length>=1024){status("连线达到上限");return;}
    graph.edges.push({a,b});selectedEdge=null;first=null;invalidate("添加连线");render();
}
const edgeKey=e=>[e.a.node+":"+e.a.port,e.b.node+":"+e.b.port].sort().join("|");
function chooseEdge(e){
    if(editingLocked())return;
    selected=null;selectedEdge=edgeKey(e);first=null;
    document.querySelectorAll(".node").forEach(el=>el.classList.remove("selected"));
    wires();inspector();
}
function deleteEdge(){
    if(editingLocked()||!selectedEdge)return;
    graph.edges=graph.edges.filter(e=>edgeKey(e)!==selectedEdge);
    selectedEdge=null;invalidate("删除连线");render();
}
function nodeRectangles(box){
    return [...$("nodes").querySelectorAll(".node")].map(n=>{
        const a=n.getBoundingClientRect();
        const z=canvasNavigation.zoom();return {id:n.dataset.nodeId,left:(a.left-box.left)/z,right:(a.right-box.left)/z,top:(a.top-box.top)/z,bottom:(a.bottom-box.top)/z};
    });
}
function refreshGroupFrames(rects,projection=collapsedProjection(layout,graph)){
    const layer=$("group-frames");layer.replaceChildren();const byId=new Map(rects.map(r=>[r.id,r]));
    const active=layout.groups.find(g=>g.id===selectedLayoutGroup),hierarchy=projection.hierarchy;
    const owns=(g,visible)=>g.members.includes(visible)||[...projection.groups.values()].some(p=>p.owner===visible&&p.members.every(id=>g.members.includes(id)));
    for(const node of $("nodes").querySelectorAll(".node"))node.classList.toggle("layout-member",!!active&&owns(active,node.dataset.nodeId));
    const ordered=[...layout.groups].sort((a,b)=>hierarchy.get(a.id).depth-hierarchy.get(b.id).depth||a.id.localeCompare(b.id));
    for(const g of ordered){
        if(g.collapsed||hierarchy.get(g.id).hiddenBy)continue;
        const members=[...new Set(g.members.map(id=>projection.owners.get(id)?.owner??id))].map(id=>byId.get(id)).filter(Boolean);if(!members.length)continue;
        const frame=document.createElement("div"),label=document.createElement("span");
        frame.className="layout-frame"+(g.id===selectedLayoutGroup?" active":"");frame.dataset.layoutGroup=g.id;
        const depth=hierarchy.get(g.id).depth,maxChildDepth=Math.max(depth,...layout.groups.filter(p=>p.members.every(id=>g.members.includes(id))).map(p=>hierarchy.get(p.id).depth)),extra=(maxChildDepth-depth);
        const left=Math.max(0,Math.min(...members.map(r=>r.left))-12-8*extra),top=Math.max(0,Math.min(...members.map(r=>r.top))-24-18*extra);
        frame.style.left=left+"px";frame.style.top=top+"px";
        frame.style.width=(Math.max(...members.map(r=>r.right))+12+8*extra-left)+"px";
        frame.style.height=(Math.max(...members.map(r=>r.bottom))+12+8*extra-top)+"px";
        label.textContent=g.name+" · "+g.members.length;frame.append(label);layer.append(frame);
    }
}
function groupControls(){
    const locked=editingLocked(),hierarchy=groupHierarchy(layout);
    if(!layout.groups.some(g=>g.id===selectedLayoutGroup))selectedLayoutGroup=null;
    const group=$("layout-group"),members=$("group-members"),old=[...members.selectedOptions].map(o=>o.value);
    group.replaceChildren(new Option("未选择分组",""));
    const appendChildren=parent=>{for(const g of layout.groups.filter(x=>hierarchy.get(x.id).parent===parent)){const h=hierarchy.get(g.id);group.append(new Option("　".repeat(h.depth)+g.name+" ("+g.members.length+")"+(g.collapsed?" · 已折叠":"")+(h.hiddenBy?" · 外层隐藏":""),g.id));appendChildren(g.id);}};appendChildren(null);
    group.value=selectedLayoutGroup??"";members.replaceChildren();
    for(const n of graph.nodes){
        const memberships=layout.groups.filter(g=>g.members.includes(n.id)).sort((a,b)=>b.members.length-a.members.length).map(g=>g.name);
        const op=new Option(n.id+" · "+n.type+(memberships.length?" ["+memberships.join(" / ")+"]":""),n.id);op.selected=old.includes(n.id);members.append(op);
    }
    $("routing-mode").value=layout.routing;
    for(const id of ["routing-mode","layout-group","group-move","group-name","group-members"])$(id).disabled=locked;
    $("group-delete").disabled=locked||!selectedLayoutGroup;$("group-locate").disabled=!selectedLayoutGroup;
    const g=layout.groups.find(g=>g.id===selectedLayoutGroup);$("group-collapse").disabled=locked||!g||!!hierarchy.get(g?.id)?.hiddenBy;$("group-collapse").textContent=g?.collapsed?"展开子系统":"折叠子系统";
    updateGroupCreate();
}
function updateGroupCreate(){$("group-create").disabled=editingLocked()||!$("group-name").value.trim()||$("group-members").selectedOptions.length<2;}
$("group-name").oninput=updateGroupCreate;$("group-members").onchange=updateGroupCreate;
$("group-create").onclick=()=>{
    if(editingLocked())return;
    try{
        const result=addLayoutGroup(layout,graph,$("group-name").value,[...$("group-members").selectedOptions].map(o=>o.value));
        layout=result.layout;selectedLayoutGroup=result.id;$("group-name").value="";recordHistory("创建视觉分组");render();
        $("group-status").textContent="已创建视觉分组；原生求解配置不变。";
    }catch(e){$("group-status").textContent=e.message;}
};
$("layout-group").onchange=()=>{if(editingLocked())return;selectedLayoutGroup=$("layout-group").value||null;groupControls();wires();};
$("group-delete").onclick=()=>{
    if(editingLocked()||!selectedLayoutGroup)return;
    layout=validateLayout({...layout,groups:layout.groups.filter(g=>g.id!==selectedLayoutGroup)},graph);selectedLayoutGroup=null;
    recordHistory("取消视觉分组");render();$("group-status").textContent="分组已移除，所有物理模块和连线保留。";
};
function toggleGroup(id){
    if(editingLocked())return;
    const g=layout.groups.find(v=>v.id===id);if(!g||groupHierarchy(layout).get(id).hiddenBy)return;
    layout=setGroupCollapsed(layout,graph,id,!g.collapsed);selectedLayoutGroup=id;
    selected=null;selectedEdge=null;first=null;
    recordHistory(g.collapsed?"展开子系统":"折叠子系统");render();
    $("group-status").textContent=g.collapsed?"已展开；原生物理拓扑保持不变。":"已折叠；外部端口保留真实身份，展开后编辑内部。";
}
$("group-collapse").onclick=()=>toggleGroup(selectedLayoutGroup);
$("group-locate").onclick=()=>{
    const g=layout.groups.find(v=>v.id===selectedLayoutGroup);
    if(g){const p=collapsedProjection(layout,graph),owner=p.owners.get(g.members[0])?.owner??g.members[0];[...$("nodes").querySelectorAll(".node")].find(n=>n.dataset.nodeId===owner)?.scrollIntoView({block:"nearest",inline:"nearest"});}
};
$("routing-mode").onchange=()=>{
    if(editingLocked())return;
    layout=validateLayout({...layout,routing:$("routing-mode").value},graph);recordHistory("切换图形布线");wires();
};
function wires(){
    const layer=$("wires"),box=$("stage").getBoundingClientRect();layer.replaceChildren();
    const projection=collapsedProjection(layout,graph);
    const rects=nodeRectangles(box);refreshGroupFrames(rects,projection);
    const nodeById=new Map(rects.map(r=>[r.id,r]));
    const portByKey=new Map([...$("nodes").querySelectorAll(".port")].map(p=>[endpointKey({node:p.dataset.node,port:p.dataset.port}),p]));
    const preview=dragging&&graph.edges.length>96;let fallbacks=0;
    const focus=interfaceGroups.find(g=>g.key===$("mixed-group").value),mixed=new Set(interfaceGroups.flatMap(g=>g.edges)),focused=new Set(focus?.edges??[]),ports=new Set((focus?.endpoints??[]).map(endpointKey));
    for(const b of document.querySelectorAll(".port"))b.classList.toggle("interface-focus",ports.has(endpointKey({node:b.dataset.node,port:b.dataset.port})));
    for(const n of document.querySelectorAll(".node")){
        const proxy=n.dataset.nodeId.startsWith("@")?projection.groups.get(n.dataset.nodeId.slice(1)):null;
        n.classList.toggle("native-failure",failureNodes.has(n.dataset.nodeId)||!!proxy?.members.some(id=>failureNodes.has(id)));
    }
    graph.edges.forEach((e,i)=>{
        if(projection.internalEdges.has(i))return;
        const a=portByKey.get(endpointKey(e.a)),b=portByKey.get(endpointKey(e.b));if(!a||!b)return;
        const point=(p,ep)=>{const r=p.getBoundingClientRect(),owner=projection.owners.get(ep.node)?.owner??ep.node,node=nodeById.get(owner),x=(r.left+r.width/2-box.left)/canvasNavigation.zoom(),y=(r.top+r.height/2-box.top)/canvasNavigation.zoom();return {x,y,node:owner,side:node&&x<(node.left+node.right)/2?-1:1};};
        const pa=point(a,e.a),pb=point(b,e.b);
        const routed=layout.routing==="orthogonal"&&!preview?routeOrthogonal(pa,pb,rects):{points:[pa,pb],safe:true};
        if(!routed.safe)fallbacks++;
        const geometry={d:pathData(routed.points)},key=edgeKey(e),line=svg("path",{...geometry,class:"edge"+(mixed.has(key)?" mixed-interface":"")+(focused.has(key)?" interface-focus":"")+(selectedEdge===key?" chosen":"")+(!routed.safe?" routing-fallback":""),"data-route-safe":String(routed.safe)});
        const hit=svg("path",{...geometry,class:"edge-hit","data-edge":key,fill:"none"});
        hit.addEventListener("click",()=>chooseEdge(e));layer.append(line,hit);
    });
    drawFlowArrows();paintStudyMarks(projection);paintFieldStrips();canvasNavigation.refresh();
    $("routing-status").textContent=layout.routing==="straight"?"直线参考布线。":preview?"大型网络拖动时使用直线预览，松开后重算。":fallbacks?fallbacks+" 条连线未找到安全正交路径，使用虚线直连提示；物理连接不变。":"正交布线完成；未发现模块遮挡。";
}
function paintStudyMarks(projection=collapsedProjection(layout,graph)){
    const mark=studyCanvas.marking();
    for(const node of $("nodes").querySelectorAll(".node")){
        const id=node.dataset.nodeId,ids=id.startsWith("@")?projection.groups.get(id.slice(1))?.members??[]:[id],m=mark(ids);
        node.classList.toggle("study-marked",!!m);node.classList.toggle("study-mark-negative",!!m&&m.value<0);node.classList.toggle("study-mark-zero",!!m&&m.value===0);
        let badge=node.querySelector(".study-mark");
        if(!m){if(badge)badge.remove();continue;}
        if(!badge){badge=document.createElement("span");badge.className="study-mark";node.append(badge);}
        badge.textContent=m.label+" "+m.value.toPrecision(4)+(m.count>1?" · "+m.count+"项":"");
        badge.title=m.parameter+" · "+m.label+" "+m.value.toPrecision(8);
        node.style.setProperty("--study-opacity",String(.5+.5*m.ratio));
    }
}
function locateStudyParameter(p){
    if(editingLocked())return;
    const n=lookup(p.node);if(!n)return;
    const before=JSON.stringify(layout);
    layout=validateLayout({...layout,groups:layout.groups.map(g=>g.members.includes(n.id)?{...g,collapsed:false}:g)},graph);
    if(before!==JSON.stringify(layout))recordHistory("展开研究参数所在子系统");
    selected=n.id;selectedEdge=null;first=null;
    if(p.vessel)treeSelection.set(n.id,p.vessel);
    render();
    [...$("nodes").querySelectorAll(".node")].find(el=>el.dataset.nodeId===n.id)?.scrollIntoView({block:"nearest",inline:"nearest"});
    status("已定位研究参数 "+p.id+"；未修改物理配置。");
}
function paintFieldStrips(){
    const current=fieldOverlay.current();
    const byNode=new Map();
    if(current){
        for(const v of current.data.vessels.values()){
            if(v.inner===null||current.selected?.id===v.id)byNode.set(v.node,v);
        }
    }
    for(const node of $("nodes").querySelectorAll(".node")){
        const v=byNode.get(node.dataset.nodeId),values=v&&current.frame.get(v.id)?.[current.q];
        let strip=node.querySelector(".native-cell-strip");
        if(!values){strip?.remove();continue;}
        if(!strip){strip=document.createElement("canvas");strip.className="native-cell-strip";node.append(strip);}
        strip.dataset.fieldVessel=v.vessel;strip.dataset.fieldQuantity=current.q;
        strip.title=v.vessel+" · "+current.q+" · t="+current.t+" s";
        drawNativeStrip(strip,values,current.range,current.q);
    }
}
function drawFlowArrows(){
    const layer=$("flow-arrows");layer.replaceChildren();const values=flowOverlay.values();if(!values.size)return;
    const box=$("stage").getBoundingClientRect(),nodeById=new Map(nodeRectangles(box).map(r=>[r.id,r]));
    const portByKey=new Map([...$("nodes").querySelectorAll(".port")].map(p=>[endpointKey({node:p.dataset.node,port:p.dataset.port}),p]));
    for(const [key,q] of values){
        const p=portByKey.get(key);if(!p||q===0)continue;
        const r=p.getBoundingClientRect(),owner=p.closest(".node")?.dataset.nodeId,node=nodeById.get(owner);
        if(!node)continue;
        const x=(r.left+r.width/2-box.left)/canvasNavigation.zoom(),y=(r.top+r.height/2-box.top)/canvasNavigation.zoom(),side=x<(node.left+node.right)/2?-1:1,dir=arrowDirection(q,side);
        const x0=x+side*12,x1=x+side*30,from=dir===side?x0:x1,to=dir===side?x1:x0;
        const arrow=svg("path",{d:"M"+from+" "+(y-8)+" H"+to+" M"+(to-dir*5)+" "+(y-12)+" L"+to+" "+(y-8)+" L"+(to-dir*5)+" "+(y-4),class:"native-flow-arrow "+(q>0?"inward":"outward"),"data-flow-endpoint":key,"data-flow-sign":q>0?"in":"out"});
        layer.append(arrow);
    }
}
function syncVisiblePositions(els){
    const p=collapsedProjection(layout,graph);
    for(const n of graph.nodes){const el=els.get(n.id);if(el){el.style.left=n.x+"px";el.style.top=n.y+"px";}}
    for(const g of p.groups.values()){const el=els.get(g.owner);if(el){el.style.left=g.x+"px";el.style.top=g.y+"px";}}
}
function openVessel(n){
    if(operationLocked()||lookup(n.id)!==n||document.querySelector("dialog[open]"))return;
    const before=physicalIdentity(graph);
    try{
        vesselDetails(n,graph.settings,catalog,treeSelection.get(n.id),legacyReadOnly,(next,label)=>{
            if(editingLocked()||lookup(n.id)!==n||physicalIdentity(graph)!==before)throw Error("工程已变化，请重新打开参数窗口");
            graph=restoreGraph({...graph,nodes:graph.nodes.map(v=>v===n?next:v)},catalog);
            if(n.type==="Network1D")treeSelection.set(n.id,label);
            selected=n.id;selectedEdge=null;invalidate("修改血管 "+label);render();
            status(label+" 参数已更新，请重新检查拓扑。");
        });
    }catch(error){status(error.message);}
}
function render(){
    $("nodes").replaceChildren();const projection=collapsedProjection(layout,graph);
    const visibleNodes=graph.nodes.filter(n=>!projection.owners.has(n.id));
    canvasNavigation.size(Math.max(1050,...visibleNodes.map(n=>n.x+220),...[...projection.groups.values()].map(g=>g.x+260)),Math.max(620,...visibleNodes.map(n=>n.y+Math.max(100,40+portsFor(n,catalog).length*22)),...[...projection.groups.values()].map(g=>g.y+100+g.ports.length*23)));
    for(const n of graph.nodes){
        if(projection.owners.has(n.id))continue;
        const e=document.createElement("div");e.dataset.nodeId=n.id;e.className="node "+style(n.type)+(selected===n.id?" selected":"");e.style.left=n.x+"px";e.style.top=n.y+"px";
        const ports=portsFor(n,catalog);
        if(n.type==="Network1D"){e.classList.add("network");e.style.minHeight=Math.max(65,40+ports.length*22)+"px";}
        const b=document.createElement("b"),s=document.createElement("small");b.textContent=n.id;s.textContent=n.type;e.append(moduleGlyph(n.type),b,s);
        if(catalog[n.type].dimension==="1d"||n.type==="Network1D"){
            e.tabIndex=0;e.title="双击或按 Enter 查看血管详细参数";
            e.ondblclick=ev=>{if(!ev.target.closest("button"))openVessel(n);};
            e.onkeydown=ev=>{if(ev.target===e&&ev.key==="Enter"){ev.preventDefault();openVessel(n);}};
        }
        e.addEventListener("pointerdown",ev=>{
            if(ev.target.closest("button")||operationLocked())return;
            selected=n.id;selectedEdge=null;wires();document.querySelectorAll(".node").forEach(el=>el.classList.toggle("selected",el===e));inspector();
            if(legacyReadOnly)return;
            const a=ev.clientX,b=ev.clientY,pointer=ev.pointerId;
            const g=layout.groups.find(g=>g.id===selectedLayoutGroup&&g.members.includes(n.id));
            const targets=g&&$("group-move").checked?graph.nodes.filter(v=>g.members.includes(v.id)):[n];
            const positions=targets.map(v=>({id:v.id,x:v.x,y:v.y})),els=new Map([...$("nodes").querySelectorAll(".node")].map(v=>[v.dataset.nodeId,v]));
            let finished=false;dragging=true;updateHistoryButtons();
            e.setPointerCapture(pointer);
            function apply(points){for(const p of points){const v=lookup(p.id);v.x=p.x;v.y=p.y;}syncVisiblePositions(els);}
            e.onpointermove=m=>{if(m.pointerId!==pointer||finished)return;apply(translatedPositions(positions,(m.clientX-a)/canvasNavigation.zoom(),(m.clientY-b)/canvasNavigation.zoom()));wires();};
            const finish=(m,cancel)=>{
                if(m.pointerId!==pointer||finished)return;finished=true;dragging=false;e.onpointermove=null;
                if(cancel)apply(positions);
                else if(!positions.some(p=>{const v=lookup(p.id);return v.x!==p.x||v.y!==p.y;})){
                    // Keep the original click target alive for the browser's dblclick.
                    groupControls();updateHistoryButtons();return;
                }else recordHistory(targets.length>1?"移动分组 "+g.name:"移动 "+n.id);
                render();updateHistoryButtons();
            };
            e.onpointerup=m=>finish(m,false);e.onpointercancel=m=>finish(m,true);e.onlostpointercapture=m=>finish(m,true);
        });
        for(const [idx,p] of ports.entries()){
            const btn=document.createElement("button"),ep={node:n.id,port:p};
            btn.className="port "+p+(first&&same(first,ep)?" active":"");btn.dataset.node=n.id;btn.dataset.port=p;btn.title=n.id+":"+p;btn.setAttribute("aria-label",n.id+":"+p);btn.draggable=true;
            if(n.type==="Network1D"){
                btn.classList.add("network-port");btn.style.top=(34+idx*22)+"px";
                const t=document.createElement("span");t.className="network-port-label";t.style.top=(34+idx*22)+"px";t.textContent=p;e.append(t);
            }
            btn.addEventListener("dragstart",ev=>{if(editingLocked()){ev.preventDefault();return;}ev.dataTransfer.setData("application/x-eon-port",JSON.stringify(ep));});
            btn.addEventListener("dragover",ev=>{if(!editingLocked())ev.preventDefault();});
            btn.addEventListener("drop",ev=>{ev.stopPropagation();ev.preventDefault();if(editingLocked())return;try{edge(JSON.parse(ev.dataTransfer.getData("application/x-eon-port")),ep);}catch{}});
            btn.addEventListener("click",()=>{if(editingLocked())return;if(first&&!same(first,ep)){edge(first,ep);first=null;}else first=first?null:ep;render();});
            e.append(btn);
        }
        $("nodes").append(e);
    }
    for(const g of projection.groups.values()){
        const e=document.createElement("div");e.dataset.nodeId=g.owner;e.className="node subsystem-proxy"+(g.id===selectedLayoutGroup?" layout-member":"");
        e.style.left=g.x+"px";e.style.top=g.y+"px";e.style.minHeight=Math.max(80,79+g.ports.length*23)+"px";
        const b=document.createElement("b"),s=document.createElement("small"),expand=document.createElement("button");
        b.textContent=g.name;s.textContent=g.members.length+" 个模块 · "+g.ports.length+" 个外部端点";
        expand.type="button";expand.className="proxy-expand";expand.textContent="展开";expand.disabled=editingLocked();expand.onclick=()=>toggleGroup(g.id);e.append(b,s,expand);
        for(const [i,p] of g.ports.entries()){
            const btn=document.createElement("button"),label=document.createElement("span"),key=endpointKey(p);
            btn.type="button";btn.className="port proxy-port";btn.dataset.node=p.node;btn.dataset.port=p.port;btn.style.top=(73+i*23)+"px";
            btn.title="真实端点 "+key+"（展开后编辑）";btn.setAttribute("aria-label","折叠端点 "+key);
            btn.onclick=()=>{status("折叠端点 "+key+"；展开子系统后修改连接。");};
            label.className="proxy-port-label";label.style.top=(73+i*23)+"px";label.textContent=key;e.append(label,btn);
        }
        e.onpointerdown=ev=>{
            if(ev.target.closest("button")||editingLocked())return;
            const active=layout.groups.find(x=>x.id===selectedLayoutGroup&&g.members.every(id=>x.members.includes(id)));
            const target=active&&$("group-move").checked?active:g;
            selectedLayoutGroup=target.id;selected=null;selectedEdge=null;first=null;groupControls();inspector();
            const a=ev.clientX,b=ev.clientY,pointer=ev.pointerId,positions=graph.nodes.filter(v=>target.members.includes(v.id)).map(v=>({id:v.id,x:v.x,y:v.y})),els=new Map([...$("nodes").querySelectorAll(".node")].map(v=>[v.dataset.nodeId,v]));
            let finished=false;dragging=true;updateHistoryButtons();e.setPointerCapture(pointer);
            const apply=points=>{for(const p of points){const v=lookup(p.id);v.x=p.x;v.y=p.y;}syncVisiblePositions(els);};
            e.onpointermove=m=>{if(m.pointerId!==pointer||finished)return;apply(translatedPositions(positions,(m.clientX-a)/canvasNavigation.zoom(),(m.clientY-b)/canvasNavigation.zoom()));wires();};
            const finish=(m,cancel)=>{if(m.pointerId!==pointer||finished)return;finished=true;dragging=false;e.onpointermove=null;if(cancel)apply(positions);else if(positions.some(p=>lookup(p.id).x!==p.x||lookup(p.id).y!==p.y))recordHistory("移动折叠子系统 "+g.name);render();updateHistoryButtons();};
            e.onpointerup=m=>finish(m,false);e.onpointercancel=m=>finish(m,true);e.onlostpointercapture=m=>finish(m,true);
        };
        $("nodes").append(e);
    }
    refreshMixedGroups();groupControls();wires();inspector();
}
function field(container,k,v,change,display=k){
    const label=document.createElement("label");label.textContent=display;let input;
    if(k==="integrator"||k==="activation"){
        input=document.createElement("select");for(const a of k==="integrator"?["backward_euler","rk4"]:["liang_ventricle","liang_atrium"]){const op=document.createElement("option");op.value=a;op.textContent=a;input.append(op);}
    }else{input=document.createElement("input");input.type="number";input.step=["M","field_stride","phases","max_cycles","consecutive"].includes(k)?"1":"any";}
    input.dataset.setting=k;input.value=v;input.disabled=editingLocked();let current=v;
    input.addEventListener("change",()=>{
        const val=input.type==="number"?input.valueAsNumber:input.value;
        if(editingLocked()||input.type==="number"&&!Number.isFinite(val)){input.value=current;return;}
        if(val===current)return;
        const before=JSON.stringify(graph);
        try{change(val);restoreGraph(graph,catalog);current=val;invalidate("修改 "+display);}
        catch(e){
            if(JSON.stringify(graph)!==before){graph=JSON.parse(before);render();}
            else input.value=current;
            status(e.message);
        }
    });
    label.append(input);container.append(label);
}
function inspector(){
    const n=lookup(selected);$("params").replaceChildren();
    if(n?.type==="Network1D"){
        renderNetworkEditor($("params"),n,graph.settings,catalog,{selectedLabel:treeSelection.get(n.id),disabled:editingLocked(),legacyView:legacyReadOnly,
            onSelect:label=>{treeSelection.set(n.id,label);inspector();},
            onApply:(label,params)=>{
                if(editingLocked()||lookup(n.id)!==n)throw Error("工程状态已变化，请重新选择血管");
                const updated=updateNetworkVessel(n,label,params,graph.settings,catalog);
                graph.nodes=graph.nodes.map(v=>v.id===n.id?updated:v);treeSelection.set(n.id,label);
                invalidate("修改内部血管 "+label);inspector();status("内部血管 "+label+" 参数已更新；原生拓扑与边界标记保持不变。请重新检查拓扑。");
            },
            onExpand:()=>expandSelectedNetwork(n)});
    }else if(n&&catalog[n.type].dimension==="1d"){
        const summary=document.createElement("p");summary.id="vessel-geometry";summary.textContent=geometrySummary(n.type,n.params);$("params").append(summary);
        for(const [k,v] of Object.entries(n.params))field($("params"),k,v,x=>{
            const next={...n.params,[k]:x};validateVesselParams(n.type,next,catalog);n.params=next;summary.textContent=geometrySummary(n.type,next);
        },parameterLabels[k]??k);
    }else if(n)for(const [k,v] of Object.entries(n.params))field($("params"),k,v,x=>n.params[k]=x);
    else $("params").textContent="选择模块";
    if(n){
        $("params").prepend(modelReference(n.type,true));
        if(catalog[n.type].dimension==="1d"||n.type==="Network1D"){
            const details=document.createElement("button");details.id="vessel-details-open";details.type="button";
            details.textContent="血管详细参数";details.disabled=operationLocked();details.onclick=()=>openVessel(n);
            $("params").prepend(details);
            if(n.type==="Network1D"){
                const tree=document.createElement("button");
                tree.type="button";tree.id="tree-lab";tree.className="research-open";
                tree.textContent="动脉树编辑与波形";tree.disabled=editingLocked();
                tree.onclick=()=>{
                    if(editingLocked())return;
                    const before=physicalIdentity(graph);
                    try{
                        treeLab(n,graph.settings,catalog,post,next=>{
                            if(editingLocked()||lookup(n.id)!==n||physicalIdentity(graph)!==before)throw Error("工程已变化，请重新打开动脉树");
                            graph=restoreGraph({...graph,nodes:graph.nodes.map(v=>v===n?next:v)},catalog);
                            invalidate("编辑动脉树 "+n.id);render();status("血管树已更新，请重新检查拓扑。");
                        });
                    }catch(e){status(e.message);}
                };
                $("params").prepend(tree);
            }
        }
    }
    $("remove").disabled=!n||editingLocked();
    $("edge-list").replaceChildren();
    const projection=collapsedProjection(layout,graph);
    for(const [i,e] of graph.edges.entries()){
        const b=document.createElement("button");b.type="button";b.className="edge-choice";
        b.textContent=e.a.node+":"+e.a.port+" ↔ "+e.b.node+":"+e.b.port;
        b.setAttribute("aria-pressed",String(selectedEdge===edgeKey(e)));
        b.disabled=editingLocked()||projection.internalEdges.has(i);if(projection.internalEdges.has(i))b.title="折叠内部连接；展开后编辑";b.onclick=()=>chooseEdge(e);$("edge-list").append(b);
    }
    $("remove-edge").disabled=editingLocked()||!graph.edges.some(e=>edgeKey(e)===selectedEdge);
    $("settings").replaceChildren();
    const mode=document.createElement("select");mode.id="periodic-toggle";mode.disabled=editingLocked();
    for(const [v,t] of [["transient","固定时长瞬态"],["periodic","自动周期收敛"]]){
        const op=document.createElement("option");op.value=v;op.textContent=t;mode.append(op);
    }
    mode.value=graph.settings.periodic?"periodic":"transient";
    mode.addEventListener("change",()=>{
        if(editingLocked())return;
        if(mode.value==="periodic")graph.settings.periodic={...defaultPeriodic};
        else delete graph.settings.periodic;
        invalidate("切换求解模式");inspector();
    });
    const modeLabel=document.createElement("label");modeLabel.textContent="求解模式";modeLabel.append(mode);$("settings").append(modeLabel);
    for(const [k,v] of Object.entries(graph.settings)){
        if(k==="periodic"||k==="coupling"||graph.settings.periodic&&["duration_s","field_stride"].includes(k))continue;
        field($("settings"),k,v,x=>graph.settings[k]=x);
    }
    if(graph.settings.periodic){
        const title=document.createElement("p");title.textContent="周期设置（SI 绝对容差，比较同一心动相位）";$("settings").append(title);
        for(const [k,v] of Object.entries(graph.settings.periodic))field($("settings"),k,v,x=>graph.settings.periodic[k]=x);
    }
    renderCouplingControls();
}
function renderCouplingControls(){
    const panel=$("coupling-controls");panel.replaceChildren();
    const label=document.createElement("label"),toggle=document.createElement("input");
    toggle.type="checkbox";toggle.id="coupling-enable";toggle.checked=Object.hasOwn(graph.settings,"coupling");toggle.disabled=editingLocked();
    label.append(toggle,document.createTextNode(" 自定义原生耦合控制"));panel.append(label);
    toggle.onchange=()=>{if(editingLocked())return;if(toggle.checked)graph.settings.coupling=defaultCoupling(!!graph.settings.periodic);else delete graph.settings.coupling;invalidate("切换自定义耦合控制");inspector();};
    const note=document.createElement("p");note.textContent=toggle.checked?"需要支持 EON_MULTISCALE_CONTROLS_1 的原生运行器；旧运行器将明确拒绝，而非忽略。":"沿用原生瞬态/周期默认容差；不写入额外配置。";panel.append(note);
    if(!toggle.checked)return;
    const controls={...defaultCoupling(!!graph.settings.periodic),...graph.settings.coupling};
    const change=(k,v)=>{graph.settings.coupling=validateCoupling({...graph.settings.coupling,[k]:v});};
    const l=document.createElement("label"),s=document.createElement("select");l.textContent="接口线性求解器";s.id="coupling-solver";s.disabled=editingLocked();
    for(const [value,text] of [["dense","Dense Newton"],["sparse_gmres","Sparse GMRES Newton"]]){const o=document.createElement("option");o.value=value;o.textContent=text;s.append(o);}
    s.value=controls.linear_solver;s.onchange=()=>{if(editingLocked())return;change("linear_solver",s.value);invalidate("修改接口线性求解器");inspector();};l.append(s);panel.append(l);
    const names={abs_flow_tol_m3_s:"绝对流量容差 (m³/s)",rel_flow_tol:"相对流量容差",max_iterations:"Newton 迭代上限",max_backtracks:"线搜索上限",gmres_restart:"GMRES restart",gmres_max_iterations:"GMRES 迭代上限",gmres_relative_tol:"GMRES 相对容差"};
    for(const [k,[lo,hi,integer]] of Object.entries(controlBounds)){
        if(k.startsWith("gmres_")&&controls.linear_solver!=="sparse_gmres")continue;
        field(panel,k,controls[k],v=>change(k,v),names[k]);
        const input=panel.querySelector('[data-setting="'+k+'"]');input.min=lo;input.max=hi;input.step=integer?"1":"any";input.disabled=editingLocked();
    }
    const fixed=document.createElement("p");fixed.textContent="压力保持型接口 · 串行子域试算 · CFL 设置为 1D 配置值，不是实测 CFL。";panel.append(fixed);
}
function clearNativeMonitor(){
    failureNodes.clear();failureGroup=null;
    $("native-monitor").hidden=true;$("native-telemetry").textContent="";$("native-failure-info").textContent="";$("native-locate").disabled=true;
}
function renderNativeMonitor(d){
    $("native-monitor").hidden=false;
    const stages={compiler:"拓扑编译",negotiating:"耦合控制协议检查",native:"原生计算",receipt:"结果收据核验"};
    $("native-stage").textContent="阶段："+(stages[d.stage]??d.progress??d.status);
    $("native-telemetry").textContent=diagnosticLines(d.diagnostic).join("\n");
    if(d.status!=="failed")return;
    const where=d.failure_location,topology=d.diagnostic_topology;
    if(!where||!topology){$("native-failure-info").textContent="原生失败未提供可核验的接口或子域位置；不推测故障位置。";return;}
    const found=failureCandidates(topology,where,graph);
    failureNodes=new Set(found.nodes);
    if(found.junction){
        mapManifest(topology,"本次失败作业原生拓扑");
        const match=[...groupMapping].find(([,j])=>j===found.junction);
        if(match){failureGroup=match[0];$("mixed-group").value=failureGroup;updateMixedInfo();}
    }
    const bits=[];
    if(Number.isInteger(where.domain))bits.push("原生报错子域 "+where.domain+(Number.isInteger(where.port)?" / 端口 "+where.port:""));
    if(where.worst_residual_junction)bits.push("最后有效 Newton 迭代最大归一化残差接口 "+where.worst_residual_junction+"（不等同根因）");
    else if(found.junction)bits.push("原生报错端口所属接口 "+found.junction);
    if(found.nodes.length)bits.push("对应画布模块："+found.nodes.join(", "));
    $("native-failure-info").textContent=bits.join("；");
    $("native-locate").disabled=!failureGroup&&!failureNodes.size;
    wires();
}
$("native-locate").onclick=()=>{
    if(failureGroup){
        $("mixed-group").value=failureGroup;updateMixedInfo();wires();$("locate-mixed").click();
    }else{
        const node=[...document.querySelectorAll(".node")].find(n=>n.classList.contains("native-failure"));
        node?.scrollIntoView({block:"nearest",inline:"nearest"});
    }
};
async function expandSelectedNetwork(n){
    if(editingLocked()||lookup(n.id)!==n)return;
    try{
        const next=restoreGraph(expandNetwork(graph,n.id,catalog),catalog);
        const before=compiled&&compiledSnapshot===physicalSnapshot()?compiled:null;
        const snapshot=JSON.stringify(graph);
        // If an authoritative precheck exists, demand exact manifest equality
        // before committing an expansion. Drafts can be expanded offline.
        if(before&&compilerAvailable){
            checking=true;busy(false);
            const result=await post("/api/multiscale/compile",{graph:next});
            if(snapshot!==JSON.stringify(graph))throw Error("工程已修改，展开取消");
            const canonical=o=>JSON.stringify(o,(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
            if(canonical(before)!==canonical(result.manifest))throw Error("展开前后原生 manifest 不一致，原工程未修改");
        }
        layout=replaceGroupMember(layout,n.id,next.nodes.filter(v=>!graph.nodes.some(old=>old.id===v.id)).map(v=>v.id),next);
        graph=next;selected=next.nodes.find(v=>v.id.startsWith(n.id+"__"))?.id??null;selectedEdge=null;first=null;treeSelection.delete(n.id);
        invalidate("展开血管树 "+n.id);render();status(before?"血管树已展开；原生 manifest 完全一致，未改变方程。":"血管树已展开为可编辑 1D 元件；请执行原生拓扑检查。");
    }catch(e){status("展开失败："+e.message);}
    finally{if(checking){checking=false;busy(false);}}
}
function add(t,x=40,y=40){
    if(editingLocked()||!Object.hasOwn(catalog,t)||catalog[t].importOnly||graph.nodes.length>=256)return;
    let k=1;while(lookup(t+k))k++;
    const id=t+k;graph.nodes.push({id,type:t,params:{...catalog[t].defaults},x:Math.max(8,Math.min(10000,x)),y:Math.max(8,Math.min(10000,y))});selected=id;selectedEdge=null;invalidate("添加 "+id);render();
}
for(const [t,d] of Object.entries(catalog)){
    if(d.importOnly)continue;
    const e=document.createElement("button");e.className="palette-item "+style(t);e.textContent=(d.dimension==="1d"?"1D · ":"")+t;e.prepend(moduleGlyph(t));e.draggable=true;
    e.addEventListener("dragstart",ev=>{if(editingLocked()){ev.preventDefault();return;}ev.dataTransfer.setData("application/x-eon-module",t);});
    e.addEventListener("click",()=>add(t,35+graph.nodes.length%5*170,35+Math.floor(graph.nodes.length/5)*100));$("palette").append(e);
}
$("stage").addEventListener("dragover",e=>e.preventDefault());
$("stage").addEventListener("drop",e=>{e.preventDefault();const t=e.dataTransfer.getData("application/x-eon-module"),p=canvasNavigation.point(e.clientX,e.clientY);if(t)add(t,p.x,p.y);});
function applyRestoredWorkspace(restored,label,readOnly=false){
    // A legacy evidence view never shares editable undo/redo history. Leaving
    // it requires a separately validated fresh document, not a mode toggle.
    const resetHistory=legacyReadOnly||readOnly;legacyReadOnly=readOnly;
    graph=restored.graph;layout=restored.layout;selectedLayoutGroup=null;treeSelection.clear();selected=null;selectedEdge=null;first=null;
    if(resetHistory)graphHistory.reset(workspaceDocument(graph,layout),label);
    invalidate(label,!resetHistory);render();
}
function restore(d,label="载入工程"){
    const migrated=d.version===1;
    const restored=restoreWorkspace(d,g=>restoreGraph(g,catalog));applyRestoredWorkspace(restored,label);
    if(migrated)status("已将支持的 v1 拓扑迁移为 v2 草稿。旧周期收敛设置不适用于混合时间域；请检查新时间设置后加入 1D 血管。");
}
async function withProjectLoad(action){
    if(operationLocked())throw Error("原生任务或编辑操作进行中");
    projectLoading=true;busy(false);
    try{return await action();}finally{projectLoading=false;busy(false);}
}
async function loadCase(entry){
    if(!entry?.file)throw Error("该文献候选尚无可加载的混合模型");
    await withProjectLoad(async()=>{
        const doc=await fetchJson(entry.file);
        if(doc.nodes?.length!==entry.nodes||doc.edges?.length!==entry.edges)throw Error("算例元数据与本地模板不一致");
        restore(doc,"载入算例 "+entry.title);$("preset").value=entry.id;
        status("已载入数值回归模板："+entry.title+"；不是文献复现，修改后需重新验证。");
    });
}
createCaseLibrary({load:loadCase,isLocked:operationLocked});
$("new").onclick=()=>{if(!operationLocked()){restore({version:2,nodes:[],edges:[]},"新建工程");busy(false);}};
$("example").onclick=async()=>{try{await loadCase(caseById($("preset").value));}catch(e){status(e.message);}};
$("open").onclick=()=>{if(!operationLocked())$("file").click();};
$("file").onchange=async()=>{try{const f=$("file").files[0];if(!f)return;if(f.size>1048576)throw Error("工程文件超过 1 MiB");await withProjectLoad(async()=>restore(JSON.parse(await f.text()),"打开工程"));}catch(e){status(e.message);}finally{$("file").value="";}};
$("import-network").onclick=()=>{if(!editingLocked())$("network-file").click();};
$("network-file").onchange=async()=>{
    try{
        if(editingLocked())return;
        const f=$("network-file").files[0];if(!f)return;
        if(f.size>800000)throw Error("原生网络文件过大");
        await withProjectLoad(async()=>{
        const text=await f.text();
        const d=await post("/api/multiscale/parse-network",{text});
        let k=1;while(lookup("Network1D"+k))k++;
        const n={id:"Network1D"+k,type:"Network1D",params:{config:d.config},x:40+graph.nodes.length%5*170,y:40+Math.floor(graph.nodes.length/5)*100};
        const ports=portsFor(n,catalog);if(!ports.length)throw Error("没有外部端口");
        const next={...graph,nodes:[...graph.nodes,n],settings:{...graph.settings}};
        if(!graph.nodes.length){
            const b=d.config.blood||{},v=d.config.solver||{};
            for(const key of ["rho","mu"])if(Number.isFinite(b[key]))next.settings[key]=b[key];
            if(Number.isFinite(v.Period)&&v.Period>0)next.settings.hr=60/v.Period;
            if(Number.isFinite(v.Ccfl))next.settings.cfl=v.Ccfl;
        }
        graph=restoreGraph(next,catalog);selected=n.id;selectedEdge=null;first=null;invalidate("导入血管树 "+n.id);render();
        status("血管树已封装。请连接其外部端口，并确保全局血液参数、心率和 CFL 一致。求解前编译器将检查所有原生字段。");
        });
    }catch(e){status(e.message);}finally{$("network-file").value="";}
};
// Attach the download anchor to the active document and retain its Blob URL
// beyond the click dispatch. Chromium may start a download asynchronously,
// especially after a sequence of report exports in the same workbench.
function downloadBlob(raw,type,name){
    const url=URL.createObjectURL(new Blob([raw],{type})),a=document.createElement("a");
    a.href=url;a.download=name;a.hidden=true;
    try{document.body.append(a);a.click();}
    finally{a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
}
function saveDocument(doc,name,pretty=true){downloadBlob(JSON.stringify(doc,null,pretty?2:0),"application/json",name);}
$("save").onclick=()=>{if(!operationLocked())saveDocument(graph,legacyReadOnly?"historical-multiscale.eon":"multiscale.eon");};
$("save-workspace").onclick=()=>{if(!operationLocked())saveDocument(workspaceDocument(graph,layout),legacyReadOnly?"historical-multiscale-workspace.json":"multiscale-workspace.json");};
$("remove").onclick=()=>{if(editingLocked()||!selected)return;const id=selected;graph.nodes=graph.nodes.filter(n=>n.id!==id);graph.edges=graph.edges.filter(e=>e.a.node!==id&&e.b.node!==id);first=null;selected=null;selectedEdge=null;invalidate("删除 "+id);render();};
$("remove-edge").onclick=deleteEdge;
window.addEventListener("keydown",e=>{
    if(document.querySelector("dialog[open]")||editingLocked()||e.target?.closest?.("input,textarea,select,[contenteditable]"))return;
    const k=e.key.toLowerCase();
    if((e.ctrlKey||e.metaKey)&&!e.altKey&&(k==="z"||k==="y")){
        e.preventDefault();moveHistory(k==="y"||e.shiftKey?"redo":"undo");return;
    }
    if(e.key==="Delete"&&selectedEdge&&!e.target?.closest?.("button")){e.preventDefault();deleteEdge();}
});
function busy(v){
    const blocked=v||operationLocked(),locked=blocked||legacyReadOnly;
    renderStorageInfo(interfaceGroups.find(g=>g.key===$("mixed-group").value));studyWorkbench.setBusy(locked);syncPlayback.setBusy(blocked);resultArchive.setBusy(blocked);
    $("run").disabled=locked||!available;$("check").disabled=locked||!compilerAvailable;$("manifest").disabled=locked||!compiled;$("cancel").disabled=!v;
    for(const id of ["new","example","open","preset","case-library-open","save","save-workspace","offline-evidence-open"])$(id).disabled=blocked;
    for(const id of ["import-network","version-open","batch-open","plan-open","campaign-open"])$(id).disabled=locked;
    for(const b of $("nodes").querySelectorAll(".proxy-expand"))b.disabled=locked;
    updateHistoryButtons();groupControls();inspector();batchEditor.refresh();parameterPlanEditor.refresh();caseCampaign.refresh();
}
function refreshMixedGroups(){
    interfaceGroups=mixedGroups(graph,catalog);
    const select=$("mixed-group"),previous=select.value;
    select.replaceChildren();const all=document.createElement("option");all.value="";all.textContent="全部混合接口组";select.append(all);
    for(const [i,g] of interfaceGroups.entries()){
        const op=document.createElement("option");op.value=g.key;
        op.textContent=(groupMapping.get(g.key)??"候选 "+(i+1))+" · "+g.endpoints.map(endpointKey).join(" / ");select.append(op);
    }
    if(interfaceGroups.some(g=>g.key===previous))select.value=previous;
    updateMixedInfo();
}
function updateMixedInfo(){
    const g=interfaceGroups.find(g=>g.key===$("mixed-group").value);
    $("locate-mixed").disabled=!g;
    const prefix=mappingSource?mappingSource+" · "+groupMapping.size+" 个已映射原生接口":interfaceGroups.length+" 个画布候选接口组（待原生编译确认）";
    $("mixed-info").textContent=prefix+(g?" · "+g.endpoints.map(endpointKey).join(" ↔ "):"")+(mappingError?"；映射不可用："+mappingError:"");
    renderStorageInfo(g);
}
function renderStorageInfo(group){
    const panel=$("storage-diagnostics"),sync=$("storage-sync");panel.hidden=!group;sync.disabled=true;
    $("storage-message").textContent="";$("storage-pressure").textContent="";
    if(!group)return;
    const a=storageAssessment(graph,group);
    $("storage-message").textContent=a.message;
    if(a.kind==="storage"){
        $("storage-pressure").textContent="储血初始压力："+a.pressurePa.toPrecision(10)+" Pa / "+(a.pressurePa/133.322387415).toPrecision(8)+" mmHg"+(a.junctionId?(a.consistent?"；显式 Junction 初压一致。":"；显式 Junction 初压不一致（差 "+a.mismatchPa.toPrecision(6)+" Pa），原生编译将拒绝。"):"；未指定 Junction 初压，由原生储血模型确定。");
        sync.disabled=editingLocked()||!a.junctionId||a.consistent;
    }
}
$("storage-sync").onclick=()=>{
    if(editingLocked())return;
    const g=interfaceGroups.find(g=>g.key===$("mixed-group").value),a=storageAssessment(graph,g);
    if(a.kind!=="storage"||!a.junctionId||a.consistent)return;
    lookup(a.junctionId).params.P_pa=a.pressurePa;invalidate("同步 Junction 初压");inspector();status("已显式同步 Junction 初压；请重新检查拓扑。");
};
function mapManifest(manifest,source){
    groupMapping=new Map();mappingSource="";mappingError="";
    try{groupMapping=nativeGroupMapping(graph,catalog,manifest);mappingSource=source;}catch(e){mappingError=e.message;}
    refreshMixedGroups();wires();
}
$("mixed-group").onchange=()=>{
    updateMixedInfo();wires();
    const j=groupMapping.get($("mixed-group").value);
    if(j&&[...$("junction").options].some(o=>o.value===j)){$("junction").value=j;configureExchange();}
};
$("locate-mixed").onclick=()=>{
    const g=interfaceGroups.find(g=>g.key===$("mixed-group").value);
    if(g){const visible=g.endpoints.map(portEl).find(Boolean);if(visible)visible.scrollIntoView({block:"nearest",inline:"nearest"});else{const owner=collapsedProjection(layout,graph).owners.get(g.endpoints[0].node);if(owner)[...$("nodes").querySelectorAll(".node")].find(n=>n.dataset.nodeId===owner.owner)?.scrollIntoView({block:"nearest",inline:"nearest"});}}
};
function physicalSnapshot(){
    return physicalIdentity(graph);
}
function compileSummary(m){
    const lines=["原生求解域 "+m.domains.length+" · 耦合接口 "+m.junctions.length];
    for(const [i,d] of m.domains.entries()){
        const labels=d.dimension==="0d"?d.config.modules.map(n=>n.name):d.dimension==="1d"?d.config.network.map(n=>n.label):[d.config.name];
        lines.push("域 "+i+" ["+d.dimension+"] · "+labels.join(", "));
        lines.push("  端口："+d.ports.map((p,k)=>k+"="+p).join(", "));
    }
    for(const j of m.junctions)lines.push(j.name+" : "+j.ports.map(p=>"域 "+p.model+" / 端口 "+p.port).join(" ↔ "));
    return lines.join("\n");
}
$("check").onclick=async()=>{
    if(editingLocked())return;
    const snapshot=physicalSnapshot();checking=true;busy(false);compiled=null;compiledSnapshot=null;groupMapping=new Map();mappingSource="";mappingError="";refreshMixedGroups();wires();$("manifest").disabled=true;$("compile-details").hidden=true;
    try{
        const r=await post("/api/multiscale/compile",{graph});
        if(snapshot!==physicalSnapshot()){status("拓扑已修改，请重新检查");return;}
        compiled=r.manifest;compiledSnapshot=snapshot;mapManifest(compiled,"原生拓扑预检查");
        $("compile-summary").textContent=compileSummary(compiled);
        $("compile-details").hidden=false;$("compile-details").open=true;
        status("拓扑编译通过（不是数值收敛判据）");
    }catch(e){logEvent("拓扑检查",e,"error");status("拓扑检查失败："+e.message);}
    finally{checking=false;busy(false);}
};
$("manifest").onclick=()=>{
    if(editingLocked()||!compiled||compiledSnapshot!==physicalSnapshot())return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(compiled,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="multiscale-manifest.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
function parseCSV(raw){const lines=raw.trim().split(/\r?\n/),header=lines.shift().split(",");return lines.filter(Boolean).map(l=>Object.fromEntries(l.split(",").map((v,i)=>[header[i],v])));}
function options(id,values){$(id).replaceChildren();for(const v of new Set(values)){const op=document.createElement("option");op.value=v;op.textContent=v;$(id).append(op);}}
// SVGElement does not reflect HTMLElement.hidden; set the actual attribute.
function setPlotView(joint){$("joint-profile").hidden=!joint;$("plot").toggleAttribute("hidden",joint);}
function plotSeries(series,x,y,title,xunit="s",target="plot",discrete=false){
    if(target==="plot")setPlotView(false);
    const svgEl=$(target);svgEl.replaceChildren();
    const groups=series.map(({name,rows})=>({name,p:rows.filter(r=>r[x]!==""&&r[y]!==""&&r[x]!==undefined&&r[y]!==undefined).map(r=>[Number(r[x]),Number(r[y])]).filter(a=>a.every(Number.isFinite))})).filter(g=>g.p.length);
    if(!groups.length)return;
    let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
    for(const g of groups)for(const [t,v] of g.p){xmin=Math.min(xmin,t);xmax=Math.max(xmax,t);ymin=Math.min(ymin,v);ymax=Math.max(ymax,v);}
    if(xmax===xmin)xmax=xmin+1;if(ymin===ymax){const pad=Math.max(1e-12,Math.abs(ymin)*1e-8);ymin-=pad;ymax+=pad;}
    for(let i=0;i<=4;i++){const py=23+125*i/4;svgEl.append(svg("line",{x1:65,y1:py,x2:680,y2:py,stroke:"#e2e8f0","stroke-width":1}));}
    svgEl.append(svg("path",{d:"M65 18V148H680",stroke:"#8996a5",fill:"none"}));
    const colors=["#2467aa","#c26533","#23866b","#8b5aab"];
    groups.forEach((g,i)=>{
        const points=g.p.filter((_,j)=>j%Math.max(1,Math.ceil(g.p.length/3000))===0||j===g.p.length-1);
        if(discrete){
            // Each observed cell is a point. Do not connect or interpolate
            // sparse axial observations; distinct radii keep coincident cases visible.
            for(const [t,v] of g.p)svgEl.append(svg("circle",{cx:65+615*(t-xmin)/(xmax-xmin),cy:148-125*(v-ymin)/(ymax-ymin),r:3+i*1.4,stroke:colors[i%4],"stroke-width":1.8,fill:"none","class":"native-spatial-point"}));
        }else svgEl.append(svg("polyline",{points:points.map(([t,v])=>[65+615*(t-xmin)/(xmax-xmin),148-125*(v-ymin)/(ymax-ymin)].join(",")).join(" "),stroke:colors[i%4],"stroke-width":2,fill:"none"}));
        if(groups.length>1){const label=svg("text",{x:75+i*115,y:174,fill:colors[i%4],"font-size":10});label.textContent=g.name;svgEl.append(label);}
    });
    for(const [a,b,t] of [[65,12,title],[3,25,ymax.toPrecision(5)],[3,148,ymin.toPrecision(5)],[65,161,xmin.toPrecision(4)+" "+xunit],[600,161,xmax.toPrecision(4)+" "+xunit]]){const label=svg("text",{x:a,y:b,fill:"#35465b","font-size":11});label.textContent=t;svgEl.append(label);}
    attachPlot(svgEl,{title,xlabel:({s:"时间 (s)",m:"位置 (m)",mL:"容积 (mL)"})[xunit]||xunit,
        ylabel:y==="p"&&x==="v"?"压力 (mmHg)":y,series:groups.map(g=>({...g,discrete}))});
}
function fieldPlot(){
    const key=$("vessel").value;if(!key)return;
    const [domain,label]=JSON.parse(key),vessel=label+" [域 "+domain+"]",rows=fieldRows.filter(r=>vesselKey(r)===key),q=$("quantity").value;
    if($("mode").value==="joint"){
        const t=frames[Number($("frame").value)],p=vesselProfile(rows,key,t);
        setPlotView(true);
        const pressure=p.length>0&&p.every(r=>r.pressure_mmhg!==null),flow=p.length>0&&p.every(r=>r.flow_ml_s!==null);
        $("joint-info").textContent=vessel+" · t="+(t??"")+" s · 相同原生采样时刻、相同空间坐标"+(!pressure?"；压力记录不完整，未绘制":"")+(!flow?"；流量记录不完整，未绘制":"");
        plotSeries([{name:vessel,rows:pressure?p:[]}],"x_m","pressure_mmhg","压力 (mmHg)","m","pressure-profile");
        plotSeries([{name:vessel,rows:flow?p:[]}],"x_m","flow_ml_s","流量 (mL/s)","m","flow-profile");return;
    }
    if($("mode").value==="profile"){
        const t=frames[Number($("frame").value)];
        plotSeries([{name:vessel,rows:rows.filter(r=>r.time_s===t)}],"x_m",q,vessel+" · "+q+" · t="+(t??"")+" s","m");
    }else{
        const probes=[...new Set($("cell").value.split(",").map(s=>s.trim()).filter(s=>/^\d+$/.test(s)))].slice(0,4);
        plotSeries(probes.map(p=>({name:"cell "+p,rows:rows.filter(r=>Number(r.cell)===Number(p))})),"time_s",q,vessel+" · "+q);
    }
}
function configureFrames(){
    frames=[...new Set(fieldRows.filter(r=>vesselKey(r)===$("vessel").value).map(r=>r.time_s))].sort((a,b)=>Number(a)-Number(b));
    $("frame").max=Math.max(0,frames.length-1);$("frame").value=0;
}
$("vessel").onchange=()=>{stop();configureFrames();fieldPlot();};
for(const id of ["cell","quantity","mode"])$(id).onchange=()=>{stop();fieldPlot();};
$("frame").oninput=()=>{if($("mode").value==="trace")$("mode").value="profile";fieldPlot();};
$("play").onclick=()=>{
    if(timer!==null){stop();return;}if(frames.length<2)return;
    if($("mode").value==="trace")$("mode").value="profile";$("play").textContent="暂停";
    timer=setInterval(()=>{$("frame").value=(Number($("frame").value)+1)%frames.length;fieldPlot();},150);
};
$("show-interface").onclick=()=>{stop();const q=$("interface-quantity").value;plotSeries([{name:$("junction").value,rows:interfaceRows.filter(r=>r.junction===$("junction").value)}],"time_s",q,$("junction").value+" · "+q);};
function configureExchange(){
    const junction=$("junction").value,select=$("exchange-ports");
    select.replaceChildren();
    const keys=[...new Set(exchangeRows.filter(r=>r.junction===junction).map(r=>JSON.stringify([r.domain,r.port])))];
    for(const [i,k] of keys.entries()){
        const [domain,port]=JSON.parse(k),o=document.createElement("option");o.value=k;o.textContent="域 "+domain+" / 端口 "+port;select.append(o);o.selected=i<4;
    }
    const count=exchangeRows.filter(r=>r.junction===junction&&JSON.stringify([r.domain,r.port])===keys[0]).length;
    $("exchange-start").max=Math.max(0,count-1000);$("exchange-start").value=0;
    $("exchange-controls").hidden=!keys.length;$("exchange-info").textContent=keys.length?junction+" · "+count+" 个接受宏步；每次最多绘制 1000 步。":"";
}
$("junction").onchange=()=>{
    const match=[...groupMapping].find(([,j])=>j===$("junction").value);
    if(match){$("mixed-group").value=match[0];updateMixedInfo();wires();}
    configureExchange();
};
function plotExchange(){
    stop();const keys=[...$("exchange-ports").selectedOptions].map(o=>o.value),start=Number($("exchange-start").value);
    try{
        const series=exchangeSeries(exchangeRows,$("junction").value,keys),total=series[0].rows.length/2;
        const window=series.map(s=>({...s,rows:s.rows.slice(start*2,(start+1000)*2)}));
        $("exchange-info").textContent=$("junction").value+" · 宏步 "+(start+1)+"–"+Math.min(total,start+1000)+"/"+total+"；有符号平均流量，正值流入所属子域。";
        plotSeries(window,"time_s","flow_ml_s","端口交换流量 (mL/s)");
    }catch(e){$("exchange-info").textContent=e.message;setPlotView(false);$("plot").replaceChildren();}
}
$("exchange-plot").onclick=plotExchange;
$("exchange-start").oninput=plotExchange;
const quantityUnits={pressure_pa:[1/133.322387415,"mmHg"],volume_m3:[1e6,"mL"],flow_m3_s:[1e6,"mL/s"]};
const lumpedKey=r=>JSON.stringify([r.domain,r.name,r.quantity]);
const pvKey=r=>JSON.stringify([r.domain,r.name]);
function labeledOptions(id,items){
    $(id).replaceChildren();for(const [value,label] of items){
        const op=document.createElement("option");op.value=value;op.textContent=label;$(id).append(op);
    }
}
function configureLumped(){
    const channels=new Map(),stored=new Map();
    for(const r of lumpedRows){
        if(!quantityUnits[r.quantity])continue;
        channels.set(lumpedKey(r),r.name+" · "+r.quantity+" [域 "+r.domain+"]");
        if(r.quantity==="volume_m3"&&Number(r.value_si)>0)stored.set(pvKey(r),r.name+" [域 "+r.domain+"]");
    }
    labeledOptions("lumped-channel",channels);
    labeledOptions("pv-node",stored);
    $("show-lumped").disabled=!channels.size;$("show-pv").disabled=!stored.size;
}
$("show-lumped").onclick=()=>{
    stop();const selected=$("lumped-channel").value;if(!selected)return;
    const [domain,name,q]=JSON.parse(selected),[scale,unit]=quantityUnits[q];
    const rows=lumpedRows.filter(r=>lumpedKey(r)===selected&&r.value_si!=="").map(r=>({...r,display:Number(r.value_si)*scale}));
    plotSeries([{name,rows}],"time_s","display",name+" · "+q+" ("+unit+")");
};
$("show-pv").onclick=()=>{
    stop();const selected=$("pv-node").value;if(!selected)return;
    const [domain,name]=JSON.parse(selected),byTime=new Map();
    for(const r of lumpedRows){
        if(pvKey(r)!==selected||!["pressure_pa","volume_m3"].includes(r.quantity)||r.value_si==="")continue;
        const a=byTime.get(r.time_s)||{t:Number(r.time_s)};a[r.quantity]=Number(r.value_si);byTime.set(r.time_s,a);
    }
    const rows=[...byTime.values()].sort((a,b)=>a.t-b.t).filter(r=>Number.isFinite(r.volume_m3)&&Number.isFinite(r.pressure_pa)).map(r=>({v:r.volume_m3*1e6,p:r.pressure_pa/133.322387415}));
    plotSeries([{name,rows}],"v","p",name+" · P–V (mmHg / mL)","mL");
};
const periodicUnits={...quantityUnits,area_m2:[1e6,"mm²"],interface_pressure_pa:[1/133.322387415,"mmHg"],interface_inward_flow_m3_s:[1e6,"mL/s"]};
const periodicKey=r=>JSON.stringify([r.domain,r.object]);
function periodicBeats(){
    return periodicData.previous.length?[["上一拍",periodicData.previous],["末拍",periodicData.last]]:[["末拍",periodicData.last]];
}
function periodicTrace(){
    if(!periodicData)return;stop();
    const c=periodicData.channels.find(r=>r.channel===$("periodic-channel").value);
    if(!c)return;
    const [scale,unit]=periodicUnits[c.kind]||[1,c.kind];
    plotSeries(periodicBeats().map(([name,rows])=>({name,rows:rows.map(r=>({phase:r.phase_s,value:r[c.channel]===""?"":Number(r[c.channel])*scale}))})),"phase","value",c.object+" · "+c.kind+" ("+unit+")");
}
function periodicPV(){
    if(!periodicData)return;stop();
    const key=$("periodic-pv-node").value;
    const p=periodicData.channels.find(r=>periodicKey(r)===key&&r.cell===""&&r.kind==="pressure_pa");
    const v=periodicData.channels.find(r=>periodicKey(r)===key&&r.cell===""&&r.kind==="volume_m3");
    if(!p||!v)return;
    plotSeries(periodicBeats().map(([name,rows])=>({name,rows:rows.map(r=>({p:Number(r[p.channel])/133.322387415,v:Number(r[v.channel])*1e6}))})),"v","p",p.object+" · P–V (mmHg / mL)","mL");
}
function periodicSpace(){
    if(!periodicData)return;stop();
    const key=$("periodic-vessel").value,q=$("periodic-quantity").value;
    const cs=periodicData.channels.filter(r=>periodicKey(r)===key&&r.kind===q&&r.cell!==""&&!/_prev_a_\d+$/.test(r.channel)).sort((a,b)=>Number(a.cell)-Number(b.cell));
    if(!cs.length)return;
    const phase=Number($("periodic-frame").value),[scale,unit]=periodicUnits[q];
    const series=periodicBeats().map(([name,rows])=>({name,rows:cs.map(c=>({x:c.x_m,y:Number(rows[phase]?.[c.channel])*scale}))}));
    plotSeries(series,"x","y",cs[0].object+" · "+q+" ("+unit+") · phase "+(periodicData.last[phase]?.phase_s||"")+" s","m");
}
const parameterEditOptions={getGraph:()=>graph,getLayout:()=>layout,catalog,isLocked:editingLocked,canCompile:()=>compilerAvailable,
    compile:async candidate=>{if(legacyReadOnly)throw Error("历史证据只读，不能编译在线候选");const r=await post("/api/multiscale/compile",{graph:candidate});if(r.manifest?.version!==1)throw Error("未收到原生 manifest");},
    applyGraph:(candidate,label,compileState)=>{
        if(editingLocked())throw Error("工程正在运行");
        graph=candidate;invalidate(label);render();
        status(label+"；已清除旧原生结果。"+(compileState==="passed"?"候选已通过原生预编译，":"候选仅通过本地结构预览，")+"请检查并重新求解。");
    }};
const batchEditor=createBatchEditor(parameterEditOptions);
const parameterPlanEditor=createParameterPlanEditor({...parameterEditOptions,saveCase:(name,candidate)=>caseCampaign.capture(name,workspaceDocument(candidate,layout))});
const caseCampaign=createCaseCampaign({getWorkspace:()=>workspaceDocument(graph,layout),catalog,
    normalize:d=>{const w=restoreWorkspace(d,g=>restoreGraph(g,catalog));return workspaceDocument(w.graph,w.layout);},
    isLocked:editingLocked,available:()=>available,serviceId:()=>campaignServiceId,withLock:withProjectLoad,
    submit:request=>{if(legacyReadOnly)throw Error("历史证据只读，不能提交在线工况");return campaignRequest("/api/multiscale/campaign-jobs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)});},
    get:r=>campaignRequest("/api/multiscale/campaign-jobs/"+r.service_id+"/"+r.job_id),
    cancel:r=>campaignRequest("/api/multiscale/campaign-cancel",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r)}),
    seal:r=>campaignRequest("/api/multiscale/campaign-seal",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r)}),
    reopenResult:reopenCampaignResult,restore,download:saveDocument});
createRevisionLibrary({getWorkspace:()=>workspaceDocument(graph,layout),normalize:d=>{const w=restoreWorkspace(d,g=>restoreGraph(g,catalog));return workspaceDocument(w.graph,w.layout);},restore,download:(d,n)=>saveDocument(d,n,false),isLocked:editingLocked});
const canvasNavigation=createCanvasNavigation({getRectangles:()=>nodeRectangles($("stage").getBoundingClientRect()),isDragging:()=>dragging,onChange:wires});
const fieldOverlay=createFieldOverlay({download:saveDocument,redraw:paintFieldStrips,onEnable:()=>{$("flow-overlay-enable").checked=false;flowOverlay.stop();drawFlowArrows();}});
const flowOverlay=createNativeFlowOverlay({redraw:drawFlowArrows,onEnable:()=>{$("field-overlay-enable").checked=false;fieldOverlay.stop();paintFieldStrips();}});
function downloadHtml(html,name){downloadBlob(html,"text/html;charset=utf-8",name);}
function downloadCsv(csv,name){downloadBlob(csv,"text/csv;charset=utf-8",name);}
const resultArchive=createResultArchive({plot:(series,x,y,title,target="run-compare-plot",xunit="s",discrete=false)=>plotSeries(series,x,y,title,xunit,target,discrete),download:saveDocument,downloadHtml,downloadCsv,isLocked:operationLocked});
const syncPlayback=createSynchronizedPlayback({field:fieldOverlay,flow:flowOverlay,stopOther:()=>{stop();fieldOverlay.stop();flowOverlay.stop();}});
const probeWorkbench=createProbeWorkbench({plot:(series,x,y,title)=>plotSeries(series,x,y,title,"s","probe-plot"),stop});
const waveWorkbench=createWaveWorkbench({plot:(series,x,y,title,target)=>plotSeries(series,x,y,title,"s",target),stop});
const studyCanvas=createStudyCanvas({getGraph:()=>graph,redraw:()=>paintStudyMarks(),locate:locateStudyParameter,normalizeGraph:d=>restoreGraph(d,catalog)});
const studyWorkbench=createStudyWorkbench({canvas:studyCanvas,submit:submitStudy,plot:plotSeries,resetPlot:()=>{if(periodicData)periodicTrace();else if(fieldRows.length)fieldPlot();},applyGraph:d=>{if(!editingLocked()){const next=restoreGraph(d,catalog);restore(workspaceDocument(next,pruneLayout(layout,next)),"应用反演参数");}},fetchJson});
async function submitStudy(source_job,study){
    if(editingLocked())throw Error("已有原生任务或编辑操作");
    fieldOverlay.stop();flowOverlay.stop();clearNativeMonitor();job="submitting";busy(true);$("cancel").disabled=true;
    jobSource="参数研究 · "+study.mode;
    try{const d=await post("/api/multiscale/studies",{source_job,study});job=d.id;logJob(jobSource,d);busy(true);poll(job);}
    catch(e){job=null;busy(false);throw e;}
}
const referenceWorkbench=createReferenceWorkbench({getRun:()=>periodicData,getChannel:()=>periodicData?.channels.find(r=>r.channel===$("periodic-channel").value),plot:plotSeries,resetPlot:periodicTrace});
$("periodic-trace").onclick=periodicTrace;$("periodic-channel").onchange=()=>{referenceWorkbench.channelChanged();periodicTrace();};
$("periodic-pv").onclick=periodicPV;$("periodic-space").onclick=periodicSpace;
$("periodic-frame").oninput=periodicSpace;
$("periodic-error").onclick=()=>{
    if(!periodicData)return;stop();
    const rows=periodicData.history.filter(r=>r.worst_scaled_error!=="");
    if(!rows.length)return;
    plotSeries([{name:"误差",rows:rows.map(r=>({cycle:r.cycle,error:r.worst_scaled_error}))},
        {name:"达标阈值",rows:[{cycle:rows[0].cycle,error:1},{cycle:rows.at(-1).cycle,error:1}]}],"cycle","error","最大归一化周期误差（≤1 达标）","拍");
};
async function getPeriodicResults(info,csv,manifest,json){
    const meta=await json("periodic.json");
    $("periodic-summary").textContent=(meta.converged?"已达到周期收敛":"计算完成 · 未收敛")+" · "+meta.cycles+"/"+meta.max_cycles+" 拍 · 连续达标 "+meta.stable_cycles+"/"+meta.required_stable_cycles+" · 最大归一化误差 "+(meta.worst_scaled_error===null?"首拍无比较":Number(meta.worst_scaled_error).toPrecision(5))+" · 净体积残差 "+Number(meta.global_budget_m3).toExponential(3)+" m³";
    status("completed · "+(meta.converged?"已达到周期收敛":"达到拍数上限，未收敛"));
    $("periodic-controls").hidden=false;
    const [channels,labels,last,history,previous]=await Promise.all([
        csv("periodic_channels.csv"),csv("periodic_labels.csv"),csv("periodic_last.csv"),csv("periodic_history.csv"),
        info.files["periodic_previous.csv"]?csv("periodic_previous.csv"):Promise.resolve(null)]);
    const labelMap=new Map(parseCSV(labels).map(r=>[r.channel,r]));
    const all=parseCSV(channels).map(r=>({...r,...labelMap.get(r.channel)}));
    periodicData={id:info.id,converged:meta.converged,cycles:meta.cycles,period_s:meta.period_s,provenance:info.summary?.provenance??null,source_status:info.offline?"offline_verified_native_evidence":"captured_in_current_session",channels:all,last:parseCSV(last),history:parseCSV(history),previous:previous?parseCSV(previous):[]};
    labeledOptions("periodic-channel",all.map(c=>[c.channel,c.object+" · "+c.kind+(c.cell!==""?" · cell "+c.cell:"")+(c.domain!==""?" [域 "+c.domain+"]":"")]));
    const stored=new Map(),vessels=new Map();
    for(const r of all){
        if(r.cell!==""&&r.x_m!=="")vessels.set(periodicKey(r),r.object+" [域 "+r.domain+"]");
        if(r.cell===""&&r.kind==="volume_m3"&&periodicData.last.some(v=>Number(v[r.channel])>0))
            stored.set(periodicKey(r),r.object+" [域 "+r.domain+"]");
    }
    labeledOptions("periodic-pv-node",stored);labeledOptions("periodic-vessel",vessels);
    $("periodic-pv").disabled=!stored.size;$("periodic-space").disabled=!vessels.size;
    $("periodic-error").disabled=periodicData.history.length<2;
    $("periodic-frame").max=Math.max(0,periodicData.last.length-1);$("periodic-frame").value=0;
    referenceWorkbench.channelChanged();periodicTrace();
    probeWorkbench.configure({periodic:periodicData,id:info.id});
    waveWorkbench.configure(probeWorkbench.dataset(),manifest);
    flowOverlay.configure(graph,catalog,manifest,{periodic:periodicData,id:info.id});
    fieldOverlay.configure(graph,catalog,manifest,{periodic:periodicData,id:info.id});
    syncPlayback.configure(probeWorkbench.dataset());
    resultArchive.configure(info,manifest,await json("complete.json"),{periodic:meta,sync:syncPlayback.summary()},probeWorkbench.dataset());
    if(!info.offline)studyWorkbench.configure(info,graph,{periodic:periodicData});
}
async function getResults(info,loaded=null){
    if(info.offline&&!loaded)throw Error("离线结果必须从已核对的本地证据读取");
    if(info.summary?.mode==="study"){studyWorkbench.render(info,await fetchJson(info.files["study_report.json"]));return;}
    $("links").replaceChildren();
    if(info.offline){
        const note=document.createElement("p");note.id="offline-evidence-notice";note.textContent=info.legacy_read_only?
            "历史血管树只读视图：保留原有未设置/false 的结点选项及原始文件摘要，不改变原计算。可查看、导出和比较波形；不能编辑、编译、运行或作为在线参数研究基线。新建或打开独立工程可退出只读视图。":
            "离线原生证据：已核对本地 ZIP 文件摘要及元数据，不是当前服务作业；原始文件仍在您打开的 ZIP 中。在线参数研究不可用。";$("links").append(note);
    }else for(const [name,url] of Object.entries(info.files)){
        const link=document.createElement("a");link.href=url;link.download=name;link.textContent=name;$("links").append(link);
    }
    if(!info.offline&&info.summary?.native_file_inventory){
        const link=document.createElement("a");
        link.href="/api/multiscale/jobs/"+info.id+"/evidence.zip";
        link.download="native_evidence.zip";link.textContent="下载完整原始证据 ZIP";
        link.title="原始文件与最小原生计算报告；独立守恒/同步诊断请另行导出界面报告";
        $("links").prepend(link);
    }
    // Bound the interactive parse; full raw files remain downloadable.
    const csv=loaded?loaded.csv:async name=>{const r=await fetch(info.files[name]);if(!r.ok)throw Error("结果已过期");const raw=await r.text();if(raw.length>8*1024*1024)throw Error("结果过大，请下载 CSV 后处理");return raw;};
    const json=loaded?loaded.json:name=>fetchJson(info.files[name]);
    let manifest=null;
    if(info.files["manifest.json"])try{manifest=await json("manifest.json");mapManifest(manifest,info.offline?"离线原生证据 manifest":"本次原生求解 manifest");}catch(e){mappingError=e.message;refreshMixedGroups();}
    if(info.summary?.mode==="periodic"){await getPeriodicResults(info,csv,manifest,json);return;}
    interfaceRows=parseCSV(await csv("interfaces.csv"));
    let receipt=null,audit=null;
    try{
        receipt=await json("complete.json");
        const [ledger,exchanges]=await Promise.all([csv("ledger.csv"),csv("exchanges.csv")]);
        const raw=parseCSV(exchanges);audit=auditCoupling(interfaceRows,parseCSV(ledger),raw,receipt);couplingAudit.render(audit);exchangeRows=raw;
        flowOverlay.configure(graph,catalog,manifest,{rows:raw,audit,id:info.id});
    }catch(e){exchangeRows=[];couplingAudit.unavailable("收支重建不可用："+e.message+"；原始文件仍可下载。");flowOverlay.unavailable("独立交换量审计未通过，端口箭头不可用。");}
    fieldRows=parseCSV(await csv("fields.csv"));lumpedRows=parseCSV(await csv("lumped.csv"));configureLumped();
    fieldOverlay.configure(graph,catalog,manifest,{fields:fieldRows,id:info.id});
    labeledOptions("vessel",new Map(fieldRows.map(r=>[vesselKey(r),r.vessel+" [域 "+r.domain+"]"])));
    options("junction",interfaceRows.map(r=>r.junction));
    const active=groupMapping.get($("mixed-group").value);if(active&&[...$("junction").options].some(o=>o.value===active))$("junction").value=active;
    $("plot-controls").hidden=false;configureExchange();configureFrames();fieldPlot();
    probeWorkbench.configure({fields:fieldRows,lumped:lumpedRows,id:info.id});
    syncPlayback.configure(probeWorkbench.dataset());
    resultArchive.configure(info,manifest,receipt,{audit,sync:syncPlayback.summary()},probeWorkbench.dataset());
    waveWorkbench.configure(probeWorkbench.dataset(),manifest);
    if(!info.offline)studyWorkbench.configure(info,graph,{fields:fieldRows,lumped:lumpedRows,interfaces:interfaceRows});
}
async function reopenCampaignResult(workspace,receipt,info,name){
    // Verify all retained bytes before replacing the current editor graph.
    const loaded=await prepareRetainedCase({workspace,receipt,info});
    restore(workspace,"恢复已完成工况 "+name);
    try{
        await getResults(info,loaded);
        $("run-name").value=name;
        $("run-name").dispatchEvent(new Event("input"));
        status("已恢复原生工况 "+name+" · "+info.id+"；未重新求解"+(info.summary.mode==="periodic"&&!info.summary.converged?"；周期未收敛，仅诊断。":"。"));
    }catch(e){
        invalidate("",false);render();
        status("已恢复工况工程，但结果显示失败；未重新求解："+e.message);
        throw Error("工程已恢复，旧结果已清除；无法显示本次原生结果："+e.message);
    }
}
$("offline-evidence-open").onclick=()=>{if(!operationLocked())$("offline-evidence-file").click();};
$("offline-evidence-file").onchange=async()=>{
    const input=$("offline-evidence-file"),file=input.files[0];input.value="";
    if(!file||operationLocked())return;
    if(!window.confirm("打开离线原生证据 ZIP？核对成功后将替换当前画布和当前结果，保留历史观测档案；不会运行求解器。ZIP 不含视觉分组布局。"))return;
    try{
        await withProjectLoad(async()=>{
            if(file.size>MAX_EVIDENCE_ZIP_BYTES)throw Error("原生证据 ZIP 超过容量限制");
            status("正在核对离线原生证据，尚未替换当前工程…");
            const loaded=await prepareOfflineCase({raw:await file.arrayBuffer(),restoreView:g=>restoreEvidenceGraph(g,catalog)});
            applyRestoredWorkspace({graph:loaded.graph,layout:defaultLayout()},"打开离线原生证据",loaded.info.legacy_read_only);
            try{
                await getResults(loaded.info,loaded);
                $("run-name").value="离线-"+loaded.info.id.slice(0,8);
                $("run-name").dispatchEvent(new Event("input"));
                status("已打开"+(loaded.info.legacy_read_only?"历史只读":"离线原生")+"证据 "+loaded.info.id+"；未执行求解，仅为历史数值诊断"+(loaded.info.summary.mode==="periodic"&&!loaded.info.summary.converged?"；原周期未收敛。":"。"));
            }catch(e){
                invalidate("",false);render();
                throw Error("工程已恢复，但离线结果显示失败；已清除部分结果："+e.message);
            }
        });
    }catch(e){status("离线证据打开失败："+e.message);}
};
async function poll(id){
    if(job!==id)return;
    try{
        const d=await fetchJson("/api/multiscale/jobs/"+id);if(job!==id)return;logJob(jobSource,d);status(d.status+" · "+d.progress+(d.error?"\n"+d.error:""));renderNativeMonitor(d);
        if(["completed","failed","cancelled"].includes(d.status)){
            if(d.status==="completed")try{await getResults(d);}catch(e){logEvent("读取结果",e,"error",id);status("completed · "+e.message);}
            job=null;busy(false);return;
        }
        setTimeout(()=>poll(id),400);
    }catch(e){logEvent("查询任务",e,"error",id);status(e.message+"；状态查询重试");if(job===id)setTimeout(()=>poll(id),2000);}
}
$("run").onclick=async()=>{if(editingLocked())return;invalidate();job="submitting";busy(true);$("cancel").disabled=true;jobSource="0D–1D";try{const d=await post("/api/multiscale/jobs",{graph});job=d.id;logJob(jobSource,d);busy(true);poll(job);}catch(e){logEvent(jobSource,e,"error");status(e.message);job=null;busy(false);}};
$("cancel").onclick=async()=>{if(!job||job==="submitting")return;try{await post("/api/multiscale/jobs/"+job+"/cancel",{});logEvent(jobSource,"已请求取消","warn",job);}catch(e){logEvent(jobSource,e,"error",job);status(e.message);}};
window.addEventListener("resize",wires);
try{const d=await fetchJson("/api/multiscale");available=d.available;compilerAvailable=d.compiler_available;campaignServiceId=d.campaign_service_id??null;studyWorkbench.setInverse(d.inverse_available===true);studyWorkbench.setGlobal(d.global_available===true);status(available?"原生混合求解器已配置":"可编辑工程；原生求解器尚未配置（见 GUI README）");}catch(e){status(e.message);}
let handoff=null,homeError=null;
try{
    const doc=takeProject(sessionStorage,"mixed");
    if(doc)handoff=JSON.stringify(doc);
}catch(e){homeError=e.message;}
try{
    const legacy=sessionStorage.getItem("eon-multiscale-handoff-v1");
    if(!handoff&&!homeError)handoff=legacy;
    sessionStorage.removeItem("eon-multiscale-handoff-v1");
}catch(e){status("无法读取原画布："+e.message);}
if(handoff){
    try{restore(JSON.parse(handoff));}
    catch(e){restore({version:2,nodes:[],edges:[]});status("原画布未迁移："+e.message+"。原 0D 工程保持不变。");}
}else{restore(await fetchJson("multiscale-example.json"));if(homeError)status("首页工程未载入："+homeError);}
await caseCampaign.recover();
busy(false);
const mixedGuide={getState:step=>({
    nodeCount:graph.nodes.length,readOnly:legacyReadOnly,running:!!job,checking,
    loading:projectLoading,dragging,available,compilerAvailable,
    checked:step===2&&!!compiled&&compiledSnapshot===physicalSnapshot(),
    hasResults:(!$("plot-controls").hidden&&(fieldRows.length>0||lumpedRows.length>0))||(!$("periodic-controls").hidden&&periodicData!==null),
    periodicConverged:periodicData?.converged??null,
    offlineEvidence:!!$("offline-evidence-notice"),
    evidenceAvailable:!!$("links").querySelector("a[download='native_evidence.zip']")
})};
let guide=createWorkbenchOnboarding(mixedGuide);
const studyGuide={
    key:"eon-guide-study-v1",
    steps:[
        ["study-mode","确定研究问题","局部敏感性考察基准点附近变化。反演寻找拟合观测的参数。Morris 用于筛选，Sobol/Jansen 分解输出方差。"],
        ["study-params","选择待研究参数","选择物理参数并核对范围和单位。先从一个参数开始，确认扰动后的模型仍然有效。"],
        ["study-channels","选择响应通道","核对通道所属对象、位置和量纲。全局敏感性分析以每个通道的时间平均值为响应。"],
        ["study-step","设置研究设计","核对扰动步长。中心差分以 [f(x+h) − f(x−h)] / (2h) 估计导数。步长过小时应检查数值噪声。"],
        ["study-run","核对预算并提交","核对样本或迭代预算、后端可用性和基准模型状态，再手动提交研究。"],
        ["study-downloads","解读与保存","检查失败样本、秩或估计波动，另存结果。若需应用反演参数，请先保存原工程，再独立复算。"]
    ].map(([target,title,description])=>({target,title,description,fallback:"study-status",state:"切换研究类型后，设计提示随之更新。引导不会提交任务。"})),
    getState(i){
        if(i!==3)return {};
        const mode=$("study-mode").value;
        if(mode==="inverse")return {target:"study-targets",description:"导入观测或手动设置目标，检查单位与权重。分开训练和留出数据，核对算法与迭代上限。"};
        if(mode==="morris"||mode==="sobol")return {target:"study-samples",description:mode==="morris"?
            "设置轨迹数、网格级数及随机种子。比较平均绝对基本效应和离散度。":"设置基样本数及种子。比较一阶和总效应，增大样本量后复核排序。"};
        return {};
    }
};
function switchGuide(config){
    guide.destroy();guide=createWorkbenchOnboarding(config);
    $("onboarding-open").onclick=()=>switchGuide(mixedGuide);
    guide.start();
}
$("study-guide").onclick=()=>switchGuide(studyGuide);
$("study-mode").addEventListener("change",()=>guide.refresh());
