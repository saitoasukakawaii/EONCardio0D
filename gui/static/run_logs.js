// In-memory and tab-local. Never persist input decks, request bodies or session tokens.
const limit=500,records={run:[],error:[]},dropped={run:0,error:0},last=new Map();
let count=0,view="run",unread=0,dialog,launcher,render=()=>{};
function clean(message){
    return String(message?.message??message).replace(/\r\n?/g,"\n")
        .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g,"")
        .replace(/(X-EON-Session\s*[:=]\s*)\S+/gi,"$1[hidden]").slice(0,2000);
}
export function logEvent(source,message,level="info",id=""){
    const key=level==="error"?"error":"run",list=records[key];
    const text=clean(message);
    if(!text)return;
    list.push({time:new Date().toISOString(),source:clean(source),id:clean(id),level,text});
    if(list.length>limit){list.shift();dropped[key]++;}
    if(key==="error"&&(!dialog?.open||view!=="error"))unread++;
    render();
}

export function beginRun(source,message){
    const id="#"+(++count),start=performance.now();
    const write=(message,level)=>logEvent(source,message,level,id);
    write(message);
    return {
        info:text=>write(text),warn:text=>write(text,"warn"),error:err=>write(err,"error"),
        finish:(text,warn=false)=>write(text+" · "+((performance.now()-start)/1000).toFixed(2)+" s",warn?"warn":"info")
    };
}

// Job polling can deliver the same snapshot many times, even after clearing.
export function logJob(source,job){
    const id=job.id??job.job_id,state=job.status??job.state;
    if(!id||!state)return;
    const key=source+"/"+id,prev=last.get(key)||{};
    const stage=job.stage||"",progress=job.progress||"",error=job.error||"";
    const warning=job.warning||"",diag=job.diagnostic;
    const failed=["failed","interrupted","invalid_receipt","expired","service_changed"].includes(state);
    const status=({queued:"已排队",running:"运行中",completed:"完成",failed:"失败",interrupted:"已中断",
        cancelled:"已取消",cancelling:"请求取消中",converged:"已收敛",unconverged:"未收敛",
        invalid_receipt:"收据无效",expired:"已过期",service_changed:"服务实例已变化"})[state]||state;
    const outcome=job.summary?.converged===false?"未收敛":job.summary?.converged===true?"已收敛":"";
    if(prev.state!==state||prev.stage!==stage||prev.progress!==progress){
        const values=diag?Object.entries(diag).filter(([,v])=>typeof v==="number").map(([k,v])=>k+"="+v).join(" "):"";
        if(!failed)logEvent(source,[status,stage,progress!==state?progress:"",outcome,values].filter(Boolean).join(" · "),
            ["unconverged","cancelled"].includes(state)||job.summary?.converged===false?"warn":"info",id);
    }
    if((failed||error)&&(prev.state!==state||prev.error!==error||prev.stage!==stage))
        logEvent(source,[status,stage,error].filter(Boolean).join(" · "),state==="cancelled"?"warn":"error",id);
    if(warning&&prev.warning!==warning)logEvent(source,warning,"warn",id);
    last.set(key,{state,stage,progress,error,warning});
    if(last.size>128)last.delete(last.keys().next().value);
}

function install(){
    const head=document.querySelector("body>header,body>nav");
    if(!head)return;
    launcher=document.createElement("button");launcher.id="open-logs";launcher.type="button";
    launcher.title="运行日志与报错日志";launcher.setAttribute("aria-haspopup","dialog");
    const before=head.querySelector("#run,#onboarding-open,#help");
    if(before)before.before(launcher);else head.append(launcher);
    dialog=document.createElement("dialog");
    dialog.id="job-logs";dialog.setAttribute("aria-label","求解日志");
    dialog.innerHTML='<div class="jl-row"><strong>求解日志</strong><button type="button" data-action="close" autofocus>关闭</button></div>'+
        '<div class="jl-row"><button type="button" data-view="run"></button><button type="button" data-view="error"></button>'+
        '<input type="search" aria-label="筛选日志" placeholder="筛选模块、任务标识或内容"></div>'+
        '<div class="jl-lines" tabindex="0" aria-label="日志内容"></div>'+
        '<div class="jl-row"><label><input type="checkbox" checked> 跟随最新</label>'+
        '<button type="button" data-action="copy">复制筛选结果</button><button type="button" data-action="save">下载筛选结果</button>'+
        '<button type="button" data-action="clear">清空当前分类</button></div>'+
        '<div class="jl-note" role="status"></div>';
    const $=s=>dialog.querySelector(s),action=k=>$('[data-action="'+k+'"]');
    const box=$(".jl-lines"),query=$("input[type=search]"),note=$(".jl-note");
    let visible=[];
    render=()=>{
        launcher.textContent="日志"+(unread?" · "+unread:"");
        launcher.classList.toggle("has-errors",unread>0);
        if(!dialog.open)return;
        for(const e of dialog.querySelectorAll("[data-view]")){
            const key=e.dataset.view;
            e.textContent=(key==="run"?"运行日志":"报错日志")+" ("+records[key].length+")";
            e.setAttribute("aria-pressed",String(view===key));
        }
        const q=query.value.trim().toLowerCase(),pos=box.scrollTop;
        visible=[];const fragment=document.createDocumentFragment();
        for(const r of records[view]){
            const level={info:"运行",warn:"警告",error:"报错"}[r.level];
            const line=[r.time,"["+level+"]",r.source,r.id,r.text].filter(Boolean).join(" ");
            if(!line.toLowerCase().includes(q))continue;
            visible.push(line);
            const row=document.createElement("div");row.className="jl-"+r.level;row.textContent=line;fragment.append(row);
        }
        if(visible.length)box.replaceChildren(fragment);
        else box.textContent=q?"无匹配记录":view==="run"?"等待运行任务":"暂无报错";
        box.scrollTop=$("input[type=checkbox]").checked?box.scrollHeight:pos;
        action("copy").disabled=action("save").disabled=!visible.length;
        action("clear").disabled=!records[view].length;
        note.textContent="当前页面 · UTC 时间 · 每类保留最近 "+limit+" 条，刷新后清空。"+(dropped[view]?"已移除较早的 "+dropped[view]+" 条。":"");
    };
    function select(key){
        view=key;if(key==="error")unread=0;
        query.value="";render();
    }
    function open(){
        document.body.append(dialog);dialog.showModal();select(unread?"error":view);
    }
    launcher.onclick=open;
    dialog.onclose=()=>dialog.remove();
    action("close").onclick=()=>dialog.close();
    for(const tab of dialog.querySelectorAll("[data-view]"))tab.onclick=()=>select(tab.dataset.view);
    query.oninput=render;$("input[type=checkbox]").onchange=render;
    action("clear").onclick=()=>{records[view].length=0;dropped[view]=0;render();};
    const report=()=>visible.join("\n")+"\n";
    action("copy").onclick=async()=>{
        try{await navigator.clipboard.writeText(report());note.textContent="已复制当前筛选结果";}
        catch{note.textContent="浏览器未允许复制，可以下载日志文件。";}
    };
    action("save").onclick=()=>{
        const a=document.createElement("a");a.download="EON-"+view+"-"+new Date().toISOString().replace(/[:.]/g,"-")+".log";
        a.href=URL.createObjectURL(new Blob([report()],{type:"text/plain;charset=utf-8"}));
        a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
    };
    render();
}
if(typeof document!=="undefined")install();
