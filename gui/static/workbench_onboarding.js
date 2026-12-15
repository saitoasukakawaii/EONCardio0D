// A reading aid only: this module receives a read-only state snapshot. It has
// no model, restore, compilation, submission, cancellation or download API.
const STORAGE_KEY="eon-mixed-onboarding-v1";
const mixedLabels=["选起点","看模型","做检查","运行","看结果","保存"];
const $=id=>document.getElementById(id);
const text=(element,value)=>{if(element.textContent!==value)element.textContent=value;};

function remembered(STORAGE_KEY,labels){
    try{
        const value=JSON.parse(localStorage.getItem(STORAGE_KEY));
        if(value?.version===1&&Number.isInteger(value.step)&&value.step>=0&&value.step<labels.length)
            return {version:1,step:value.step,dismissed:value.dismissed===true,completed:value.completed===true};
    }catch{/* Storage may be disabled; the guide still works for this visit. */}
    return {version:1,step:0,dismissed:false,completed:false};
}

function shown(element){
    if(!element?.isConnected||element.closest("[hidden],dialog:not([open])"))return false;
    const style=getComputedStyle(element),box=element.getBoundingClientRect();
    if(style.display==="none"||style.visibility==="hidden"||box.width<=0||box.height<=0)return false;
    for(let p=element.parentElement;p;p=p.parentElement)
        if(p.tagName==="DETAILS"&&!p.open&&!p.querySelector("summary")?.contains(element))return false;
    return true;
}

function viewport(){
    const v=window.visualViewport;
    return {left:v?.offsetLeft??0,top:v?.offsetTop??0,
        width:Math.min(v?.width??innerWidth,document.documentElement.clientWidth),height:v?.height??innerHeight};
}

// Intersect with scroll containers as well as the viewport. In particular the
// parameter inspector can clip a target whose page coordinates look visible.
function visibleBox(element){
    if(!shown(element))return null;
    const v=viewport(),r=element.getBoundingClientRect();
    let left=Math.max(r.left,v.left),top=Math.max(r.top,v.top),
        right=Math.min(r.right,v.left+v.width),bottom=Math.min(r.bottom,v.top+v.height);
    for(let p=element.parentElement;p&&p!==document.body;p=p.parentElement){
        const style=getComputedStyle(p),b=p.getBoundingClientRect();
        if(/auto|scroll|hidden|clip/.test(style.overflowX)){
            left=Math.max(left,b.left+p.clientLeft);right=Math.min(right,b.left+p.clientLeft+p.clientWidth);
        }
        if(/auto|scroll|hidden|clip/.test(style.overflowY)){
            top=Math.max(top,b.top+p.clientTop);bottom=Math.min(bottom,b.top+p.clientTop+p.clientHeight);
        }
    }
    return right>left&&bottom>top?{left,top,right,bottom,width:right-left,height:bottom-top}:null;
}

function stepContent(index,s){
    const busy=s.loading?"工程正在载入，请稍候。":s.checking?"正在检查拓扑，请等待检查结束。":
        s.running?"原生任务正在运行；可在状态区查看进度，必要时使用原有取消按钮。":
        s.dragging?"正在移动模块，请先结束当前拖动。":"";
    switch(index){
    case 0:return {
        title:"从一个模型开始",target:"example",secondary:["preset","定位算例选择"],
        description:"首次练习可选择「单段血管」，再点击「载入算例」。已有工程可以直接下一步。载入算例会替换当前工程，需要保留时请先保存。",
        state:s.readOnly?"当前是历史只读结果。可以保留现有结果继续阅读；新建或打开独立工程后再建模。":busy||
            (s.nodeCount?"当前画布已有 "+s.nodeCount+" 个模块，可直接沿用。":"当前画布为空，可载入算例或打开自己的工程。")};
    case 1:return {
        title:"看懂连接与参数",target:"workspace",secondary:["params","定位参数面板"],
        description:"画布展示 0D 元件、1D 血管和它们的连接。单击模块查看公式，双击 1D 血管或血管树修改详细参数。0D 常用 mmHg、mL、s，1D 使用 SI 单位。",
        state:s.readOnly?"历史只读模式允许查看模块与波形，参数保持原值。":busy||"先确认连接方向、边界条件和参数单位，再进行计算。"};
    case 2:return {
        title:"检查当前工程",target:"check",secondary:["settings","定位求解设置"],
        description:"核对求解设置，再点击「检查拓扑」。检查可定位连接或配置问题；通过后可查看原生求解域与接口摘要。",
        state:s.readOnly?"历史只读证据不能重新编译。打开独立工程后才能检查。":busy||
            (!s.compilerAvailable?"原生编译器尚未配置，检查暂不可用；可以继续阅读引导。":
            s.checked?"当前工程已通过拓扑检查。它不代表数值收敛；修改物理参数或连接后需要重新检查。":
            "当前工程尚未通过拓扑检查。请点击高亮按钮，按状态区提示处理问题。"),
        tone:s.checked&&!s.readOnly&&!busy?"ready":"info"};
    case 3:return {
        title:"明确提交一次计算",target:"run",secondary:["status","定位任务状态"],
        description:"准备好后，点击工作台的「运行原生求解」。任务提交后在状态区查看进度，运行期间部分编辑操作会暂停。",
        state:s.readOnly?"历史只读证据不能重新运行。需要计算时，请新建或打开独立工程。":busy||
            (!s.available?"原生求解器尚未配置，运行暂不可用；可以继续阅读引导。":
            s.hasResults?"当前已有结果。再次运行会更新当前结果，需要保留时请先保存工程和原始证据。":
            "运行按钮已可用。引导的「下一步」只翻页，计算由您点击工作台按钮提交。")};
    case 4:return {
        title:"阅读结果与诊断",target:s.hasResults?(s.periodicConverged!==null?"periodic-controls":"plot-controls"):
            s.running?"native-monitor":"status",fallback:"status",secondary:["status","定位任务状态"],
        description:"计算后选择血管和变量，查看压力、流量与空间变化。点击「科研绘图与导出」保存图片。请同时阅读任务状态、耦合诊断；周期算例还需要查看周期收敛情况。",
        state:s.running?busy:s.hasResults?
            (s.periodicConverged===false?"当前周期结果未收敛，只能用于诊断；请检查误差和收支。":
            s.periodicConverged===true?"当前结果已达到设置的周期收敛条件，仍需检查守恒诊断和模型适用范围。":
            "界面已有结果。运行完成与数值验收是不同状态，请结合原始报告复核。"):
            "当前没有可显示的结果。先看状态区；失败或取消的任务不能视为成功计算。",
        tone:s.periodicConverged===false?"attention":"info"};
    default:return {
        title:"保留工程与原始证据",target:"save-workspace",
        secondary:s.evidenceAvailable?["#links a[download='native_evidence.zip']","定位原始证据 ZIP"]:["save","定位 .eon 模型保存"],
        description:"「保存含分组工作台」保留模型和画布布局；「保存 .eon v2」保存模型。计算结果另存完整原始证据 ZIP，便于之后复核。",
        state:busy|| (s.offlineEvidence?"正在查看离线证据。请保留原本打开的 ZIP；保存工程不会重新打包其中的结果。":
            s.evidenceAvailable?"原始证据 ZIP 已可下载。工程与结果需要分别保存到您选择的位置。":
            "现在可以保存工程。完整原始证据 ZIP 在原生计算结果可用后提供。")};
    }
}

export function createWorkbenchOnboarding({getState=()=>({}),steps=null,key=STORAGE_KEY}){
    const labels=steps?steps.map(s=>s.title):mixedLabels;
    const launcher=$("onboarding-open");
    if(!launcher)return {refresh(){},destroy(){}};
    const root=document.createElement("div");root.id="onboarding-layer";
    root.innerHTML=`
      <section id="onboarding-invite" aria-label="首次使用提示" hidden>
        <span class="onboarding-invite-mark" aria-hidden="true">?</span>
        <div><strong>第一次使用 0D–1D 工作台？</strong><p>跟随 6 步提示，了解从模型到结果的操作顺序。</p></div>
        <button id="onboarding-start" type="button">开始 6 步引导</button>
        <button id="onboarding-dismiss" type="button">暂时跳过</button>
      </section>
      <div id="onboarding-spotlight" aria-hidden="true" hidden></div>
      <section id="onboarding-card" role="region" aria-labelledby="onboarding-title" hidden>
        <div class="onboarding-heading"><span id="onboarding-progress"></span><button id="onboarding-close" type="button" aria-label="关闭新手引导（Esc）">退出引导</button></div>
        <ol class="onboarding-steps" aria-label="引导步骤"></ol>
        <div class="onboarding-content">
          <h2 id="onboarding-title" tabindex="-1"></h2>
          <p id="onboarding-description"></p>
          <p id="onboarding-state" role="status" aria-live="polite" aria-atomic="true"></p>
          <div class="onboarding-targets"><button id="onboarding-locate" type="button">定位当前操作</button><button id="onboarding-secondary" type="button"></button></div>
          <p id="onboarding-target-message"></p>
        </div>
        <div class="onboarding-bottom"><p>按步骤阅读，可随时退出或重开。</p><div><button id="onboarding-back" type="button">上一步</button><button id="onboarding-next" type="button">下一步</button></div></div>
      </section>
      <p id="onboarding-announcement" class="onboarding-sr-only" role="status"></p>`;
    document.querySelector("header,body>nav").after(root);
    const card=$("onboarding-card"),invite=$("onboarding-invite"),spotlight=$("onboarding-spotlight"),title=$("onboarding-title");
    let saved=remembered(key,labels),step=saved.completed?0:saved.step,active=false,frame=0,geometryFrame=0,destroyed=false,
        returnFocus=launcher,override=null,target=null,targetFallback=false,focusCleanup=null;
    const stepButtons=labels.map((label,index)=>{
        const li=document.createElement("li"),button=document.createElement("button");
        button.type="button";button.textContent=String(index+1);button.title=label;
        button.setAttribute("aria-label",`第 ${index+1} 步：${label}`);
        button.onclick=()=>move(index);li.append(button);card.querySelector("ol").append(li);return button;
    });
    const modalOpen=()=>!!document.querySelector("dialog[open]");
    const resolve=selector=>selector?.startsWith("#")?document.querySelector(selector):$(selector);
    function save(completed=false){
        saved={version:1,step,dismissed:true,completed};
        try{localStorage.setItem(key,JSON.stringify(saved));}catch{/* Visit-only fallback. */}
    }
    function current(){return steps?{...steps[step],...getState(step)}:stepContent(step,getState(step));}
    function locateTarget(candidate,focus=false){
        if(!shown(candidate))return;
        candidate.scrollIntoView({block:"start",inline:"nearest",behavior:"instant"});
        // Leave breathing room at the top, including narrow-screen layouts.
        if(candidate.getBoundingClientRect().top<12)window.scrollBy({top:-12,behavior:"instant"});
        if(focus){
            focusCleanup?.();focusCleanup=null;
            if(candidate.matches(":disabled"))title.focus({preventScroll:true});
            else{
                if(!candidate.matches("a[href],button,input,select,textarea,[tabindex]")){
                    candidate.setAttribute("tabindex","-1");
                    focusCleanup=()=>candidate.removeAttribute("tabindex");
                    candidate.addEventListener("blur",focusCleanup,{once:true});
                }
                candidate.focus({preventScroll:true});
            }
        }
        refresh();
    }
    function updateTarget(content){
        const candidate=resolve(override||content.target);
        targetFallback=!shown(candidate);
        target=shown(candidate)?candidate:resolve(content.fallback||"status");
        if(!shown(target))target=null;
    }
    function paintPosition(){
        if(!active||modalOpen()){spotlight.hidden=true;return;}
        const v=viewport(),margin=12,gap=15,box=visibleBox(target);
        card.style.maxWidth=Math.max(0,v.width-24)+"px";
        const heightBudget=v.width<620&&v.height>=480?v.height*.6:v.height<480?v.height-72:v.height-24;
        card.style.maxHeight=Math.max(0,heightBudget)+"px";
        const w=card.offsetWidth,h=card.offsetHeight;
        const clamp=(x,a,b)=>Math.min(Math.max(x,a),Math.max(a,b));
        const clampPoint=([x,y])=>[clamp(x,v.left+margin,v.left+v.width-w-margin),clamp(y,v.top+margin,v.top+v.height-h-margin)];
        let candidates=box?[
            [box.right+gap,box.top],[box.left-w-gap,box.top],
            [box.left,box.bottom+gap],[box.left,box.top-h-gap]
        ]:[[v.left+v.width-w-margin,v.top+v.height-h-margin]];
        if(v.width<620)candidates=box?[[v.left+margin,v.top+v.height-h-margin],[v.left+margin,v.top+margin]]:candidates;
        candidates=candidates.map(clampPoint);
        const score=([x,y])=>{
            if(!box)return 0;
            const overlap=Math.max(0,Math.min(x+w,box.right+5)-Math.max(x,box.left-5))*
                Math.max(0,Math.min(y+h,box.bottom+5)-Math.max(y,box.top-5));
            return overlap*1000+Math.hypot(x+w/2-(box.left+box.right)/2,y+h/2-(box.top+box.bottom)/2);
        };
        candidates.sort((a,b)=>score(a)-score(b));
        card.style.left=candidates[0][0]+"px";card.style.top=candidates[0][1]+"px";
        spotlight.hidden=!box;
        if(box){
            const pad=4,left=Math.max(v.left+2,box.left-pad),top=Math.max(v.top+2,box.top-pad);
            Object.assign(spotlight.style,{left:left+"px",top:top+"px",width:(Math.min(v.left+v.width-2,box.right+pad)-left)+"px",
                height:(Math.min(v.top+v.height-2,box.bottom+pad)-top)+"px"});
            spotlight.dataset.target=target.id||"native-evidence";
        }else delete spotlight.dataset.target;
        text($("onboarding-target-message"),!target?"当前区域不可用，可继续阅读下一步。":
            !box?"目标暂不在可见区域，点击「定位当前操作」查看。":
            targetFallback?"当前区域暂不可用，蓝框显示相关区域；可继续阅读。":
            target.matches(":disabled")?"蓝框标出的位置当前不可操作；请参考上方状态说明。":"蓝框标出当前介绍的位置，可直接操作工作台。");
    }
    function render(){
        cancelAnimationFrame(frame);frame=0;if(destroyed||!active)return;
        const paused=modalOpen();card.hidden=paused;
        if(paused){spotlight.hidden=true;return;}
        const content=current();updateTarget(content);
        card.dataset.step=String(step+1);
        text($("onboarding-progress"),`新手引导 · ${step+1} / ${labels.length}`);
        text(title,content.title);text($("onboarding-description"),content.description);text($("onboarding-state"),content.state);
        $("onboarding-state").dataset.tone=content.tone||"info";
        for(const [index,button] of stepButtons.entries()){
            if(index===step)button.setAttribute("aria-current","step");else button.removeAttribute("aria-current");
        }
        $("onboarding-back").disabled=step===0;
        text($("onboarding-next"),step===labels.length-1?"完成引导":"下一步");
        const secondary=content.secondary;
        $("onboarding-secondary").hidden=!secondary;
        if(secondary)text($("onboarding-secondary"),secondary[1]);
        paintPosition();
    }
    function refresh(){if(active&&!frame&&!destroyed)frame=requestAnimationFrame(render);}
    // Scrolling/zooming only moves the coach; it need not serialize a large
    // imported vessel tree to re-check the physical model on every frame.
    function refreshPosition(event){
        if(event?.target instanceof Node&&root.contains(event.target))return;
        if(active&&!geometryFrame&&!destroyed)geometryFrame=requestAnimationFrame(()=>{geometryFrame=0;paintPosition();});
    }
    function move(index){
        if(!active||modalOpen())return;
        step=index;override=null;save();render();card.querySelector(".onboarding-content").scrollTop=0;
        locateTarget(target);title.focus({preventScroll:true});refresh();
    }
    function start(){
        if(modalOpen())return;
        returnFocus=shown(document.activeElement)&&document.activeElement!==document.body&&document.activeElement!==document.documentElement?
            document.activeElement:launcher;
        if(saved.completed)step=0;
        observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:["hidden","open","disabled"]});
        resize.observe(card);resize.observe(document.body);
        active=true;invite.hidden=true;launcher.setAttribute("aria-expanded","true");save();move(step);
    }
    function close(completed=false){
        observer.disconnect();resize.disconnect();cancelAnimationFrame(frame);cancelAnimationFrame(geometryFrame);frame=0;geometryFrame=0;
        active=false;card.hidden=true;spotlight.hidden=true;invite.hidden=true;save(completed);focusCleanup?.();focusCleanup=null;
        launcher.setAttribute("aria-expanded","false");
        text($("onboarding-announcement"),completed?"已看完 6 步引导。实际计算和验收请以工作台状态为准；可从新手引导入口重新查看。":"已退出引导，可从新手引导入口继续查看。");
        const previous=shown(returnFocus)&&!returnFocus.matches(":disabled")?returnFocus:launcher;
        previous.focus();
    }
    launcher.setAttribute("aria-controls","onboarding-card");launcher.setAttribute("aria-expanded","false");
    launcher.onclick=start;$("onboarding-start").onclick=start;
    $("onboarding-dismiss").onclick=()=>{invite.hidden=true;save();launcher.focus({preventScroll:true});};
    $("onboarding-close").onclick=()=>close();
    $("onboarding-back").onclick=()=>move(Math.max(0,step-1));
    $("onboarding-next").onclick=()=>step===labels.length-1?close(true):move(step+1);
    $("onboarding-locate").onclick=()=>{override=null;render();locateTarget(target,true);};
    $("onboarding-secondary").onclick=()=>{
        override=current().secondary?.[0]||null;render();locateTarget(target,true);
    };
    // Reading the guide must never invoke the editor's undo/delete shortcuts.
    root.addEventListener("keydown",event=>{
        if(event.key==="Delete"||event.key==="Backspace"||((event.ctrlKey||event.metaKey)&&["z","y"].includes(event.key.toLowerCase())))event.stopPropagation();
    });
    function escape(event){
        if(active&&!modalOpen()&&event.key==="Escape"&&!event.defaultPrevented){event.preventDefault();event.stopPropagation();close();}
    }
    window.addEventListener("keydown",escape,true);
    window.addEventListener("resize",refreshPosition);
    window.addEventListener("scroll",refreshPosition,true);
    window.visualViewport?.addEventListener("resize",refreshPosition);
    window.visualViewport?.addEventListener("scroll",refreshPosition);
    const observer=new MutationObserver(records=>{
        if(records.some(record=>!root.contains(record.target)))refresh();
    });
    const resize=new ResizeObserver(refreshPosition);
    let requested=false;
    try{
        const url=new URL(location.href);requested=url.searchParams.get("guide")==="1";
        if(requested){url.searchParams.delete("guide");history.replaceState(history.state,"",url);}
    }catch{/* Explicit launch still works without history access. */}
    if(requested){step=0;start();}else invite.hidden=!!steps||saved.dismissed||saved.completed;
    return {refresh,start,destroy(){
        destroyed=true;active=false;cancelAnimationFrame(frame);cancelAnimationFrame(geometryFrame);observer.disconnect();resize.disconnect();focusCleanup?.();root.remove();
        window.removeEventListener("keydown",escape,true);window.removeEventListener("resize",refreshPosition);window.removeEventListener("scroll",refreshPosition,true);
        window.visualViewport?.removeEventListener("resize",refreshPosition);window.visualViewport?.removeEventListener("scroll",refreshPosition);
        launcher.onclick=null;launcher.setAttribute("aria-expanded","false");
    }};
}
