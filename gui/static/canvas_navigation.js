// Display-only canvas camera. Logical graph coordinates remain in CSS px.
export const clampZoom=z=>Math.max(.25,Math.min(2.5,Number.isFinite(z)?z:1));
export function logicalPoint(x,y,rect,zoom){
    return {x:(x-rect.left)/zoom,y:(y-rect.top)/zoom};
}
export function fitZoom(width,height,viewWidth,viewHeight){
    if(![width,height,viewWidth,viewHeight].every(x=>Number.isFinite(x)&&x>0))return 1;
    return clampZoom(Math.min(viewWidth/width,viewHeight/height,1));
}
export function zoomScroll(scroll,anchor,previous,next){
    return Math.max(0,(scroll+anchor)*next/previous-anchor);
}
export function mapViewport(width,height,viewportWidth,viewportHeight,left,top,zoom){
    const w=Math.min(1,viewportWidth/zoom/width),h=Math.min(1,viewportHeight/zoom/height);
    return {x:Math.max(0,Math.min(1-w,left/zoom/width)),y:Math.max(0,Math.min(1-h,top/zoom/height)),w,h};
}
export function createCanvasNavigation({getRectangles,isDragging,onChange}){
    const $=id=>document.getElementById(id),workspace=$("workspace"),stage=$("stage"),shell=$("stage-shell"),map=$("canvas-map"),ns="http://www.w3.org/2000/svg";
    let zoom=1,width=1050,height=620,pan=false,gesture=null;
    const svg=(tag,attrs)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
    function size(w,h){
        width=Math.max(1,w);height=Math.max(1,h);
        stage.style.width=width+"px";stage.style.height=height+"px";
        shell.style.width=width*zoom+"px";shell.style.height=height*zoom+"px";
        stage.style.transform="scale("+zoom+")";
    }
    function refresh(){
        map.replaceChildren();map.setAttribute("viewBox","0 0 "+width+" "+height);
        map.append(svg("rect",{width,height,fill:"#f5f7fa"}));
        for(const r of getRectangles()){
            map.append(svg("rect",{x:r.left,y:r.top,width:Math.max(1,r.right-r.left),height:Math.max(1,r.bottom-r.top),fill:r.id.startsWith("@")?"#7444a0":"#8195a8"}));
        }
        const v=mapViewport(width,height,workspace.clientWidth,workspace.clientHeight,workspace.scrollLeft,workspace.scrollTop,zoom);
        map.append(svg("rect",{x:v.x*width,y:v.y*height,width:v.w*width,height:v.h*height,fill:"none",stroke:"#155d9a","stroke-width":Math.max(width,height)/100,"data-map-viewport":"true"}));
    }
    function setZoom(value,anchorX=workspace.clientWidth/2,anchorY=workspace.clientHeight/2){
        if(isDragging()||gesture)return;
        const next=clampZoom(value),left=zoomScroll(workspace.scrollLeft,anchorX,zoom,next),top=zoomScroll(workspace.scrollTop,anchorY,zoom,next);
        zoom=next;size(width,height);workspace.scrollLeft=left;workspace.scrollTop=top;
        $("canvas-zoom-value").textContent=Math.round(zoom*100)+"%";
        $("canvas-zoom").value=String(Math.round(zoom*100));onChange();refresh();
    }
    $("canvas-zoom").oninput=()=>setZoom(Number($("canvas-zoom").value)/100);
    $("canvas-zoom-in").onclick=()=>setZoom(zoom*1.25);
    $("canvas-zoom-out").onclick=()=>setZoom(zoom/1.25);
    $("canvas-fit").onclick=()=>{setZoom(fitZoom(width,height,workspace.clientWidth,workspace.clientHeight));if(!isDragging()&&!gesture){workspace.scrollLeft=0;workspace.scrollTop=0;refresh();}};
    $("canvas-reset").onclick=()=>setZoom(1);
    $("canvas-pan").onchange=()=>{pan=$("canvas-pan").checked;workspace.classList.toggle("pan-mode",pan);};
    workspace.addEventListener("wheel",e=>{if(!e.ctrlKey)return;e.preventDefault();const r=workspace.getBoundingClientRect();setZoom(zoom*Math.exp(-e.deltaY*.002),e.clientX-r.left,e.clientY-r.top);},{passive:false});
    // Capture before node pointer handlers. Ordinary wheel scrolling is unchanged.
    workspace.addEventListener("pointerdown",e=>{
        if(isDragging()||gesture||!(e.button===1||e.button===0&&pan))return;
        e.preventDefault();e.stopPropagation();gesture={id:e.pointerId,x:e.clientX,y:e.clientY,left:workspace.scrollLeft,top:workspace.scrollTop};
        workspace.setPointerCapture(e.pointerId);workspace.classList.add("panning");
    },true);
    workspace.addEventListener("pointermove",e=>{if(!gesture||gesture.id!==e.pointerId)return;workspace.scrollLeft=gesture.left-(e.clientX-gesture.x);workspace.scrollTop=gesture.top-(e.clientY-gesture.y);});
    const end=e=>{if(gesture?.id===e.pointerId){gesture=null;workspace.classList.remove("panning");}};
    for(const event of ["pointerup","pointercancel","lostpointercapture"])workspace.addEventListener(event,end);
    workspace.addEventListener("click",e=>{if(pan&&e.target.closest("#stage")){e.preventDefault();e.stopPropagation();}},true);
    workspace.addEventListener("scroll",refresh,{passive:true});
    function mapTo(e){
        if(isDragging()||gesture)return;
        const r=map.getBoundingClientRect(),scale=Math.min(r.width/width,r.height/height);
        if(scale<=0)return;
        const x=(e.clientX-r.left-(r.width-width*scale)/2)/scale,y=(e.clientY-r.top-(r.height-height*scale)/2)/scale;
        workspace.scrollLeft=x*zoom-workspace.clientWidth/2;workspace.scrollTop=y*zoom-workspace.clientHeight/2;refresh();
    }
    map.addEventListener("pointerdown",e=>{if(e.button!==0)return;map.setPointerCapture(e.pointerId);mapTo(e);});
    map.addEventListener("pointermove",e=>{if(e.buttons&1)mapTo(e);});
    size(width,height);
    return {size,refresh,zoom:()=>zoom,point:(x,y)=>logicalPoint(x,y,stage.getBoundingClientRect(),zoom)};
}
