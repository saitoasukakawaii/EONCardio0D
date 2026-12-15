import {encodeFigure} from "./figure_formats.js";
import {crc32} from "./crc32.js";

// Split by cumulative arc length so EMF, PostScript and canvas agree even
// for irregularly sampled data. Work is bounded for oscillatory paths.
export function stroke(pen,points,style){
    const {color,width,pattern}=style;
    if(pattern==="实线"){pen(points,color,width);return;}
    const lengths=pattern==="虚线"?[10,5]:pattern==="点线"?[2,4]:[10,4,2,4];
    let phase=0,left=lengths[0],path=[points[0]];
    for(let i=1;i<points.length;i++){
        let [x,y]=points[i-1];
        const [tx,ty]=points[i];
        let len=Math.hypot(tx-x,ty-y);
        while(len>=left){
            x+=(tx-x)*left/len;y+=(ty-y)*left/len;
            if(!(phase%2)){path.push([x,y]);pen(path,color,width);}
            path=[[x,y]];len-=left;
            phase=(phase+1)%lengths.length;left=lengths[phase];
        }
        if(!(phase%2))path.push([tx,ty]);
        left-=len;
    }
    if(!(phase%2)&&path.length>1)pen(path,color,width);
}

export function annotations(items,limits,pen,label){
    const [a,b,c,d]=limits,X=x=>115+800*(x-a)/(b-a),Y=y=>480-400*(y-c)/(d-c);
    for(const m of items){
        const x=X(m.x),y=Y(m.y),r=m.size/3;
        if(m.kind==="点"){
            const circle=Array.from({length:25},(_,i)=>[x+r*Math.cos(i*Math.PI/12),y+r*Math.sin(i*Math.PI/12)]);
            pen(circle,m.color,2);
        }else if(m.kind==="箭头"){
            const u=X(m.x2),v=Y(m.y2),t=Math.atan2(v-y,u-x);
            const tip=angle=>[u-2*r*Math.cos(angle),v-2*r*Math.sin(angle)];
            pen([[x,y],[u,v]],m.color,Math.max(1,r/2));
            pen([tip(t-.45),[u,v],tip(t+.45)],m.color,Math.max(1,r/2));
        }
        if(m.text)label(m.text,x+(m.kind==="文字"?0:r+3),y-3,m.size,x>715?"end":"start",Math.min(550,x>715?x-10:975-x));
    }
}

const album=[];
function header(size,fields){
    const data=new Uint8Array(size),view=new DataView(data.buffer);
    for(const [offset,value,n=2] of fields){
        if(n===4)view.setUint32(offset,value,true);else view.setUint16(offset,value,true);
    }
    return data;
}
async function archive(items,ext,scale,progress){
    const parts=[],directory=[];
    let offset=0,size=0;
    for(const [i,item] of items.entries()){
        progress(i+1);await new Promise(resolve=>setTimeout(resolve,0));
        const name=new TextEncoder().encode(String(i+1).padStart(2,"0")+"-"+item.title.slice(0,55).replace(/[\\/:*?"<>|\x00-\x1f]/g,"-")+"."+ext);
        const bytes=new Uint8Array(await (await encodeFigure(item.scene,ext,scale)).arrayBuffer());
        const len=bytes.length;
        if(offset+len>128*1024*1024)throw Error("图集超过 128 MiB，请降低倍率或分批导出");
        const fields=[[4,20],[6,2048],[12,33],[14,crc32(bytes),4],[18,len,4],[22,len,4],[26,name.length]];
        parts.push(header(30,[[0,0x04034b50,4],...fields]),name,bytes);
        directory.push(header(46,[[0,0x02014b50,4],[4,20],...fields.map(([o,v,n])=>[o+2,v,n]),[42,offset,4]]),name);
        offset+=30+name.length+len;size+=46+name.length;
    }
    return new Blob([...parts,...directory,header(22,[[0,0x06054b50,4],[8,items.length],[10,items.length],[12,size,4],[16,offset,4]])],{type:"application/zip"});
}

export function editor(dialog,draft,limits,refresh,snapshot,split){
    const tools=document.createElement("section");
    tools.className="figure-tools";
    tools.innerHTML='<div class="research-row"><button id="figure-style" aria-expanded="false">样式与标注</button><button id="figure-add">加入图集</button><button id="figure-split">分曲线批量制图</button><button id="figure-zip"></button></div>'+
        '<div class="figure-settings" hidden><div class="figure-options"></div><div class="figure-series"></div>'+
        '<div class="figure-marks"><strong>数据标注</strong>　点击图中位置设置起点，按 Shift 点击设置箭头终点。可选中已有标注修改。</div></div>'+
        '<div class="figure-album"></div><output role="status"></output>';
    dialog.append(tools);
    const $=s=>tools.querySelector(s),status=$("output"),options=$(".figure-options"),settings=$(".figure-settings");
    const button=(parent,name,fn)=>{
        const e=document.createElement("button");e.type="button";e.textContent=name;e.onclick=fn;parent.append(e);return e;
    };
    $("#figure-style").onclick=e=>{
        settings.hidden=!settings.hidden;e.target.setAttribute("aria-expanded",String(!settings.hidden));
    };
    function control(parent,name,obj,key,type,min,max,change=refresh){
        const label=document.createElement("label"),menu=Array.isArray(type);
        const e=document.createElement(menu?"select":"input");label.textContent=name;e.setAttribute("aria-label",name);
        if(menu)for(const v of type)e.add(new Option(v,v));
        else{
            e.type=type;
            if(type==="number"){e.min=min;e.max=max;e.step=["width","x","x2","y","y2"].includes(key)?"any":"1";}
            if(type==="text")e.maxLength=120;
        }
        if(type==="checkbox")e.checked=obj[key];else e.value=obj[key];
        e.onchange=()=>{
            if(type==="number"&&(!Number.isFinite(e.valueAsNumber)||!e.checkValidity())){
                e.value=obj[key];status.textContent=name+" 应在 "+min+" 到 "+max+" 之间";return;
            }
            status.textContent="";
            const old=obj[key];
            obj[key]=type==="number"?e.valueAsNumber:type==="checkbox"?e.checked:e.value;
            try{change();}catch(err){obj[key]=old;e.value=old;status.textContent=err.message;refresh();}
        };
        label.append(e);parent.append(label);return e;
    }
    control(options,"字体",draft,"font",["sans-serif","serif","monospace","Arial","Times New Roman","Georgia","Microsoft YaHei","SimSun"]);
    for(const [name,key,max] of [["标题字号","titleSize",32],["轴标题字号","axisSize",24],["刻度字号","tickSize",22],["图例字号","legendSize",22],["X 分格","nx",16],["Y 分格","ny",12],["有效位数","digits",10]])
        control(options,name,draft,key,"number",max>=20?8:1,max);
    for(const [name,key] of [["X 刻度位置","xticks"],["Y 刻度位置","yticks"]]){
        const e=control(options,name,draft,key,"text");
        e.placeholder="逗号分隔，留空按分格";
    }
    control(options,"网格",draft,"grid","checkbox");
    control(options,"网格色",draft,"gridColor","color");
    draft.series.forEach((s,i)=>{
        const row=document.createElement("div");row.className="figure-options";$(".figure-series").append(row);
        const prefix="曲线 "+(i+1);
        control(row,prefix+" 颜色",s,"color","color");
        control(row,prefix+" 线宽",s,"width","number",.25,12);
        if(!s.discrete)control(row,prefix+" 线型",s,"pattern",["实线","虚线","点线","点划线"]);
    });
    const area=$(".figure-marks"),menu=document.createElement("select"),row=document.createElement("div");
    menu.setAttribute("aria-label","标注列表");row.className="figure-options";area.append(menu,row);
    const [a,b,c,d]=limits;
    let mark;
    function edit(i=-1){
        menu.replaceChildren(new Option("新增标注","-1"));
        draft.marks.forEach((m,j)=>menu.add(new Option((j+1)+" · "+m.kind+" "+m.text,j)));
        menu.value=String(i);
        mark=i<0?{kind:"点",x:(a+b)/2,y:(c+d)/2,x2:a+.7*(b-a),y2:c+.7*(d-c),color:"#bf4522",size:15,text:""}:{...draft.marks[i]};
        function fields(){
            row.replaceChildren();
            control(row,"标注类型",mark,"kind",["点","文字","箭头"],null,null,fields);
            for(const k of mark.kind==="箭头"?["x","y","x2","y2"]:["x","y"]){
                const x=k.startsWith("x");
                control(row,k,mark,k,"number",x?a:c,x?b:d,()=>{});
            }
            control(row,"标注文字",mark,"text","text",null,null,()=>{});
            control(row,"标注色",mark,"color","color",null,null,()=>{});
            control(row,"尺寸",mark,"size","number",8,36,()=>{});
            button(row,i<0?"添加标注":"更新标注",()=>{
                if(mark.kind==="文字"&&!mark.text.trim()){status.textContent="请输入标注文字";return;}
                if(i<0&&draft.marks.length>=64){status.textContent="每张图最多 64 个标注";return;}
                const {fields:build,...saved}=mark;
                if(i<0)draft.marks.push(saved);else draft.marks[i]=saved;
                status.textContent="";refresh();edit();
            });
            if(i>=0)button(row,"删除标注",()=>{draft.marks.splice(i,1);refresh();edit();});
        }
        fields();mark.fields=fields;
    }
    menu.onchange=()=>edit(Number(menu.value));edit();
    dialog.querySelector(".research-preview").onclick=e=>{
        if(settings.hidden)return;
        const svg=dialog.querySelector(".research-preview svg");
        const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
        if(p.x<115||p.x>915||p.y<80||p.y>480)return;
        const suffix=e.shiftKey?"2":"";
        mark["x"+suffix]=a+(b-a)*(p.x-115)/800;mark["y"+suffix]=d-(d-c)*(p.y-80)/400;
        mark.fields();
    };
    function list(){
        const box=$(".figure-album");box.replaceChildren();
        album.forEach((item,i)=>button(box,(i+1)+" · "+item.title+" ×",()=>{album.splice(i,1);list();}).title="从图集移除");
        $("#figure-zip").textContent="导出图集 ZIP ("+album.length+")";$("#figure-zip").disabled=!album.length;
    }
    function add(many){
        try{
            if(album.length+(many?draft.series.length:1)>32)throw Error("图集上限 32 张，请分批导出");
            const items=many?split():[{title:draft.title||"figure",scene:snapshot()}];
            const count=[...album,...items].reduce((n,item)=>item.scene.paths.reduce((sum,p)=>sum+p.xy.length,n),0);
            if(count>600000)throw Error("图集超过 60 万个绘图坐标，请分批导出");
            album.push(...items);list();status.textContent="已加入 "+items.length+" 张。点击图名可移除，刷新页面会清空图集。";
        }catch(err){status.textContent=err.message;}
    }
    $("#figure-add").onclick=()=>add(false);$("#figure-split").onclick=()=>add(true);list();
    $("#figure-zip").onclick=async()=>{
        const ext=dialog.querySelector('[aria-label="图片格式"]').value,scale=Number(dialog.querySelector('[aria-label="位图倍率"]').value);
        const jobs=album.slice();$("#figure-zip").disabled=true;
        try{
            const zip=await archive(jobs,ext,scale,i=>{if(!dialog.open)throw Error("已关闭");status.textContent="正在导出 "+i+" / "+jobs.length;});
            if(!dialog.open)return;
            const a=document.createElement("a");a.download="EON-"+ext+".zip";a.href=URL.createObjectURL(zip);a.click();
            setTimeout(()=>URL.revokeObjectURL(a.href),30000);status.textContent="已打包 "+jobs.length+" 张图";
        }catch(err){status.textContent=err.message;}finally{list();}
    };
}
