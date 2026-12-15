import {stroke,editor,annotations} from "./figure_editor.js";
import {formats,svgView,encodeFigure} from "./figure_formats.js";

const colors=["#1764a8","#c35420","#087958","#824cb0","#995b02","#ae346c","#137c92","#344663"];
function range(series){
    let a=Infinity,b=-Infinity,c=Infinity,d=-Infinity,count=0;
    for(const s of series)for(const [x,y] of s.p){
        if(!Number.isFinite(x)||!Number.isFinite(y))throw Error("存在缺失或非有限坐标，请核对数据");
        a=Math.min(a,x);b=Math.max(b,x);c=Math.min(c,y);d=Math.max(d,y);count++;
    }
    if(series.reduce((n,s)=>n+(s.discrete?s.p.length:0),0)>10000)throw Error("离散点超过 10000 个，请缩小范围");
    if(!count||count>200000||series.length>32)throw Error("请选择 1–32 条曲线，总计 1–200000 个采样点");
    // Snap the outer limits outwards. Include the origin when already
    // near it, without forcing small variations onto a zero-based axis.
    function axis(lo,hi){
        if(hi===lo){
            const pad=Math.max(1e-9,Math.abs(hi)*.05);
            lo-=pad;hi+=pad;
        }
        const power=10**Math.floor(Math.log10((hi-lo)/5));
        const step=[1,2,2.5,5,10].map(x=>x*power).find(x=>(hi-lo)/x<=7);
        if(!step||!Number.isFinite(step))throw Error("坐标范围超出可绘制精度");
        const l=Math.floor(lo/step),h=Math.ceil(hi/step);
        if(!Number.isSafeInteger(l)||!Number.isSafeInteger(h)||h<=l)throw Error("坐标跨度过小，请先减去参考值");
        return [Math.min(lo,l*step),Math.max(hi,h*step),h-l];
    }
    const [x0,x1,nx]=axis(a,b),[y0,y1,ny]=axis(c,d);
    return {limits:[x0,x1,y0,y1],nx,ny};
}

function ticks(text,lo,hi,n,max){
    if(!text.trim())return Array.from({length:n+1},(_,i)=>{
        const v=lo+(hi-lo)*i/n;
        return Math.abs(v)<(hi-lo)*1e-14?0:v;
    });
    const values=text.trim().split(/[,，\s]+/).map(s=>s?Number(s):NaN);
    if(values.length>max||values.some((v,i)=>!Number.isFinite(v)||v<lo||v>hi||
        (i>0&&v-values[i-1]<(hi-lo)/(max*1.5))))
        throw Error("刻度须升序、避免重叠，最多 "+max+" 项。范围 "+(+lo.toPrecision(10))+" 至 "+(+hi.toPrecision(10)));
    return values;
}

async function project(series,limits,signal,localOnly){
    async function request(path,options){
        const r=await fetch(path,{...options,signal});
        const data=await r.json();
        if(!r.ok)throw Error(data.error||"绘图服务不可用");
        return data;
    }
    const capability=localOnly?{}:await request("/api/plot");
    const [a,b,c,d]=limits;
    if(!capability.available)return {engine:"浏览器本地绘图",paths:series.map(s=>s.p.map(([x,y])=>[800*(x-a)/(b-a),400*(d-y)/(d-c)]))};
    const headers={"Content-Type":"application/json"};
    if(capability.session)headers["X-EON-Session"]=(await request("/api/session")).token;
    // Keep each request below 1 MiB without decimating data or separating a PV loop.
    const paths=series.map(()=>[]);
    let batch=[],indices=[],remaining=14000;
    async function flush(){
        const result=await request("/api/plot",{method:"POST",headers,body:JSON.stringify({limits,series:batch})});
        if(result.engine!=="Matplot++"||result.paths.length!==batch.length)throw Error("绘图响应无效");
        result.paths.forEach((points,i)=>paths[indices[i]].push(...points));
        batch=[];indices=[];remaining=14000;
    }
    for(const [i,s] of series.entries()){
        for(let j=0;j<s.p.length;){
            const part=s.p.slice(j,j+remaining);
            batch.push(part);indices.push(i);remaining-=part.length;j+=part.length;
            if(!remaining)await flush();
        }
    }
    if(batch.length)await flush();
    return {engine:"Matplot++",paths};
}

function compose({title,xlabel,ylabel,series,marks,font,titleSize,axisSize,tickSize,legendSize,nx,ny,xticks,yticks,digits,grid,gridColor},[a,b,c,d],coords){
    const paths=[],labels=[],ink="#23384d";
    const pen=(xy,color=ink,size=1.4)=>{
        if(paths.length>=40000)throw Error("虚线段过多，请使用实线或减少采样");
        paths.push({xy,color,size});
    };
    const ctx=document.createElement("canvas").getContext("2d");
    function label(value,x,y,size=16,anchor="start",width=800){
        const text=String(value);
        ctx.font=size+"px "+font;
        const fit=Math.min(1,width/Math.max(1,ctx.measureText(text).width));
        labels.push({font,text,x,y,size:size*fit,color:ink,anchor});
    }
    const fmt=n=>String(+n.toPrecision(digits));
    label(title,115,34,titleSize);
    label(ylabel,115,65,axisSize);
    const xs=ticks(xticks,a,b,nx,17),ys=ticks(yticks,c,d,ny,13);
    for(const [i,value] of xs.entries()){
        const x=115+800*(value-a)/(b-a);
        const gap=Math.min(value-(xs[i-1]??a-(b-a)),(xs[i+1]??b+(b-a))-value);
        if(grid)pen([[x,80],[x,480]],gridColor,1);
        pen([[x,480],[x,486]]);
        label(fmt(value),x,507,tickSize,"middle",Math.min(150,760*gap/(b-a)));
    }
    for(const value of ys){
        const y=480-400*(value-c)/(d-c);
        if(grid)pen([[115,y],[915,y]],gridColor,1);
        pen([[109,y],[115,y]]);
        label(fmt(value),103,y+5,tickSize,"end",96);
    }
    pen([[115,80],[115,480],[915,480]]);
    label(xlabel,515,537,axisSize,"middle");
    for(const [i,s] of series.entries()){
        const color=s.color,xy=coords[i].map(([x,y])=>[115+x,80+y]);
        const lx=115+410*(i%2),ly=568+Math.floor(i/2)*27;
        if(s.discrete||xy.length===1){
            const r=3+i%4;
            const point=(x,y)=>pen([[x-r,y],[x,y-r],[x+r,y],[x,y+r],[x-r,y]],color,s.width);
            for(const [x,y] of xy)point(x,y);
            point(lx+15,ly-5);
        }else{
            stroke(pen,xy,s);stroke(pen,[[lx,ly-5],[lx+30,ly-5]],s);
        }
        label(s.name,lx+42,ly,legendSize,"start",355);
    }
    annotations(marks,[a,b,c,d],pen,label);
    return {width:1000,height:565+Math.ceil(series.length/2)*27,paths,labels};
}

export async function openFigure(spec){
    const dialog=document.createElement("dialog"),controller=new AbortController();
    dialog.className="research-dialog";dialog.setAttribute("aria-label","科研绘图与导出");
    dialog.innerHTML='<div class="research-row"><strong>科研绘图与导出</strong><button type="button" autofocus>关闭</button></div>'+
        '<p role="status">正在生成图形…</p><div class="research-preview"></div><details><summary>编辑图题、坐标轴和图例</summary><div class="research-fields"></div></details>'+
        '<div class="research-row"><label>图片格式 <select aria-label="图片格式"></select></label>'+
        '<label>位图倍率 <select aria-label="位图倍率"><option>1</option><option selected>2</option><option>3</option></select></label>'+
        '<button type="button" class="research-save" disabled>下载图片</button></div>';
    const [format,scale]=dialog.querySelectorAll("select"),[close,save]=dialog.querySelectorAll("button"),status=dialog.querySelector("p");
    for(const f of formats)format.add(new Option(f==="webp"?"WebP":f.toUpperCase(),f));
    close.onclick=()=>dialog.close();
    dialog.onclose=()=>{controller.abort();dialog.remove();};
    document.body.append(dialog);dialog.showModal();
    try{
        const {limits,nx,ny}=range(spec.series);
        const {engine,paths}=await project(spec.series,limits,controller.signal,spec.localOnly);
        if(!dialog.open)return;
        const draft={...spec,font:"sans-serif",titleSize:23,axisSize:16,tickSize:15,legendSize:16,
            grid:true,gridColor:"#dbe4eb",nx,ny,xticks:'',yticks:'',digits:6,marks:[],
            series:spec.series.map((s,i)=>({...s,color:colors[i%colors.length],width:s.discrete?1.8:2.2,pattern:"实线"}))};
        const preview=dialog.querySelector(".research-preview");
        let scene;
        function refresh(){
            scene=compose(draft,limits,paths);
            preview.replaceChildren(svgView(scene));
        }
        function field(title,owner,key){
            const label=document.createElement("label"),input=document.createElement("input");
            label.textContent=title;input.type="text";input.maxLength=160;input.value=owner[key];
            input.onchange=()=>{owner[key]=input.value.trim();refresh();};
            label.append(input);dialog.querySelector(".research-fields").append(label);
        }
        field("图题",draft,"title");field("横轴与单位",draft,"xlabel");field("纵轴与单位",draft,"ylabel");
        draft.series.forEach((s,i)=>field("图例 "+(i+1),s,"name"));
        refresh();
        editor(dialog,draft,limits,refresh,()=>scene,()=>draft.series.map((s,i)=>{
            const title=[draft.title,s.name].filter(Boolean).join(" · ");
            return {title,scene:compose({...draft,title,series:[s]},limits,[paths[i]])};
        }));
        function describe(){
            scale.disabled=["svg","pdf","eps","emf"].includes(format.value);
            status.textContent=engine+" · "+paths.reduce((n,p)=>n+p.length,0)+" 个采样点 · "+
                (scale.disabled?(format.value==="svg"?"矢量图，可编辑文字":"矢量曲线，文字按字形绘制"):
                scene.width*scale.value+" × "+scene.height*scale.value+" px"+(format.value==="gif"?" · 静态单帧":""));
        }
        format.onchange=scale.onchange=describe;describe();save.disabled=false;
        save.onclick=async()=>{
            save.disabled=true;
            try{
                const ext=format.value,file=await encodeFigure(scene,ext,Number(scale.value));
                if(!dialog.open)return;
                const a=document.createElement("a");
                a.href=URL.createObjectURL(file);a.download="EON-"+(draft.title||"figure").slice(0,64).replace(/[\\/:*?"<>|]/g,"-")+"."+ext;
                a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
            }catch(error){status.textContent=error.message;}
            finally{save.disabled=false;}
        };
    }catch(error){status.textContent="无法生成图形 · "+error.message;}
}

const bindings=new WeakMap();
export function attachPlot(svg,spec,toolbar=null){
    const owner=toolbar||svg;
    bindings.get(owner)?.();
    const button=document.createElement("button"),marker=svg.firstChild;
    button.type="button";button.className="research-open";button.textContent="科研绘图与导出";
    if(toolbar)toolbar.append(button);else svg.after(button);
    function clear(){observer.disconnect();button.remove();bindings.delete(owner);}
    function sync(){
        if(!svg.isConnected||marker?.parentNode!==svg){clear();return;}
        button.hidden=svg.hasAttribute("hidden")||svg.style.display==="none";
    }
    const observer=new MutationObserver(sync);
    observer.observe(svg,{childList:true,attributes:true,attributeFilter:["hidden","style"]});
    bindings.set(owner,clear);
    button.onclick=()=>openFigure(spec);
    sync();
}
