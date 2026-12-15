// All writers consume the same scene. Coordinates are in logical pixels.
export const formats=["pdf","eps","svg","emf","tif","png","jpg","webp","gif"];
const mime={png:"image/png",jpg:"image/jpeg",webp:"image/webp",tif:"image/tiff",gif:"image/gif",
    svg:"image/svg+xml",pdf:"application/pdf",eps:"application/postscript",emf:"image/emf"};
const color=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const fixed=n=>String(Math.round(n*1000)/1000);
const rgb=h=>color(h).map(x=>fixed(x/255)).join(" ");
const blob=(format,...parts)=>new Blob(parts,{type:mime[format]});

export function svgView(scene){
    function node(tag,attrs){
        const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
        for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
        return el;
    }
    const {width,height,paths,labels}=scene;
    const root=node("svg",{width,height,viewBox:[0,0,width,height].join(" "),role:"img","aria-label":labels[0].text});
    root.append(node("rect",{width,height,fill:"#ffffff"}));
    for(const p of paths){
        root.append(node("polyline",{points:p.xy.map(([x,y])=>fixed(x)+","+fixed(y)).join(" "),
            fill:"none",stroke:p.color,"stroke-width":p.size,"stroke-linejoin":"round"}));
    }
    for(const t of labels){
        const el=node("text",{x:t.x,y:t.y,fill:t.color,"font-family":t.font||"sans-serif","font-size":t.size,"text-anchor":t.anchor});
        el.textContent=t.text;root.append(el);
    }
    return root;
}

function canvas(scene,scale,textOnly=false){
    const c=document.createElement("canvas");
    c.width=scene.width*scale;c.height=scene.height*scale;
    const ctx=c.getContext("2d");ctx.scale(scale,scale);
    if(!textOnly){
        ctx.fillStyle="white";ctx.fillRect(0,0,scene.width,scene.height);ctx.lineJoin="round";
        for(const s of scene.paths){
            ctx.strokeStyle=s.color;ctx.lineWidth=s.size;ctx.beginPath();
            for(const [x,y] of s.xy)ctx.lineTo(x,y);
            ctx.stroke();
        }
    }
    for(const t of scene.labels){
        ctx.font=t.size+"px "+(t.font||"sans-serif");ctx.fillStyle=t.color;
        ctx.textAlign=({middle:"center",end:"right",start:"left"})[t.anchor];
        ctx.fillText(t.text,t.x,t.y);
    }
    return c;
}

// Run-length masks keep CJK labels portable without embedding fonts or
// substituting viewer-specific encodings. Traces remain vector polylines.
function labelRuns(scene,emit){
    const c=canvas(scene,3,true),data=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
    for(let y=0;y<c.height;y++){
        let start=-1;
        for(let x=0;x<=c.width;x++){
            if(x<c.width && data[4*(y*c.width+x)+3]>100){
                if(start<0)start=x;
            }else if(start>=0){emit(start,y,x-start);start=-1;}
        }
    }
}

function paper(scene,eps){
    const {width:w,height:h}=scene;
    const out=[eps?"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 "+w+" "+h+"\n%%EndComments\n1 setlinejoin":"1 j"];
    for(const p of scene.paths){
        out.push(rgb(p.color)+(eps?" setrgbcolor":" RG"),p.size+(eps?" setlinewidth":" w"));
        p.xy.forEach(([x,y],i)=>out.push(fixed(x)+" "+fixed(h-y)+(eps?(i?" lineto":" moveto"):(i?" l":" m"))));
        out.push(eps?"stroke":"S");
    }
    out.push(eps?"0.12 0.19 0.27 setrgbcolor 1 3 div dup scale":"0.12 0.19 0.27 rg 0.33333333 0 0 0.33333333 0 0 cm");
    labelRuns(scene,(x,y,n)=>out.push([x,3*h-y-1,n,1].join(" ")+(eps?" rectfill":" re f")));
    if(eps)return blob("eps",out.join("\n"),"\nshowpage\n%%EOF\n");
    const stream=out.join("\n")+"\n";
    const objects=["<< /Type /Catalog /Pages 2 0 R >>","<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "+w+" "+h+"] /Resources << >> /Contents 4 0 R >>",
        "<< /Length "+stream.length+" >>\nstream\n"+stream+"endstream"];
    let pdf="%PDF-1.4\n",xref="xref\n0 5\n0000000000 65535 f \n";
    objects.forEach((obj,i)=>{
        xref+=String(pdf.length).padStart(10,"0")+" 00000 n \n";
        pdf+=(i+1)+" 0 obj\n"+obj+"\nendobj\n";
    });
    return blob("pdf",pdf,xref,"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n"+pdf.length+"\n%%EOF\n");
}

// Enhanced metafile, little endian, MM_TEXT. Use integer coordinates at 3x.
function emf(scene){
    const w=scene.width*3,h=scene.height*3,records=[];
    function record(type,words){
        const buffer=new ArrayBuffer(8+words.length*4),view=new DataView(buffer);
        [type,buffer.byteLength,...words].forEach((n,i)=>view.setUint32(i*4,n,true));
        records.push(buffer);
    }
    const bounds=[0,0,w-1,h-1];
    function pen(hex,size){
        const [r,g,b]=color(hex);
        record(38,[1,0,size,0,r+(g<<8)+(b<<16)]);record(37,[1]);
    }
    function release(){record(37,[0x80000007]);record(40,[1]);}
    for(const p of scene.paths){
        pen(p.color,Math.round(3*p.size));
        record(4,[...bounds,p.xy.length,...p.xy.flatMap(([x,y])=>[Math.round(x*3),Math.round(y*3)])]);release();
    }
    pen("#203045",1);
    // A single PolyPolyline record per chunk avoids thousands of GDI handles.
    let segments=[];
    function flush(){
        const count=segments.length/4;
        if(count)record(7,[...bounds,count,2*count,...Array(count).fill(2),...segments]);
        segments=[];
    }
    labelRuns(scene,(x,y,n)=>{segments.push(x,y,x+n,y);if(segments.length>=8192)flush();});
    flush();release();record(14,[0,0,20]);
    const bytes=88+records.reduce((s,r)=>s+r.byteLength,0);
    record(1,[...bounds,0,0,Math.round(w*2540/288),Math.round(h*2540/288),
        0x464d4520,0x10000,bytes,records.length+1,2,0,0,0,w,h,Math.round(w*25.4/288),Math.round(h*25.4/288)]);
    return new Blob([records.pop(),...records],{type:mime.emf});
}

function tiff(w,h,data){
    // One chunky RGB strip, baseline TIFF (uncompressed).
    const tags=[[256,4,w],[257,4,h],[258,3,134,3],[259,3,1],[262,3,2],
        [273,4,140],[277,3,3],[278,4,h],[279,4,w*h*3],[284,3,1]];
    const bytes=new Uint8Array(140+3*w*h),v=new DataView(bytes.buffer);
    bytes.set([73,73,42,0,8,0,0,0,10,0]);
    tags.forEach(([tag,type,value,count=1],i)=>{
        const pos=10+12*i;v.setUint16(pos,tag,true);v.setUint16(pos+2,type,true);
        v.setUint32(pos+4,count,true);v.setUint32(pos+8,value,true);
    });
    bytes.set([8,0,8,0,8,0],134);
    for(let i=0,j=140;i<data.length;i+=4){bytes[j++]=data[i];bytes[j++]=data[i+1];bytes[j++]=data[i+2];}
    return blob("tif",bytes);
}

function gif(w,h,data){
    const bytes=new Uint8Array(1024+Math.ceil(w*h*1.2));let pos=0;
    function put(...nums){bytes.set(nums,pos);pos+=nums.length;}
    put(71,73,70,56,57,97,w&255,w>>8,h&255,h>>8,247,0,0);
    for(let i=0;i<256;i++)put(Math.round((i>>5)*255/7),Math.round(((i>>2)&7)*255/7),(i&3)*85);
    put(44,0,0,0,0,w&255,w>>8,h&255,h>>8,0,8);
    let block=pos++,bits=0,stream=0;
    function byte(x){
        if(pos-block===256){bytes[block]=255;block=pos++;}
        bytes[pos++]=x;
    }
    // Reset before the 9-bit LZW table fills. This is a single still frame.
    function code(x){
        stream|=x<<bits;bits+=9;
        while(bits>=8){byte(stream&255);stream>>>=8;bits-=8;}
    }
    for(let i=0;i<data.length;i+=4){
        if(i%960===0)code(256);
        code((data[i]&224)|((data[i+1]&224)>>3)|(data[i+2]>>6));
    }
    code(257);if(bits)byte(stream);bytes[block]=pos-block-1;put(0,59);
    return blob("gif",bytes.subarray(0,pos));
}

export async function encodeFigure(scene,format,scale=2){
    if(!formats.includes(format)||![1,2,3].includes(scale))throw Error("未知图片格式或倍率");
    if(format==="svg")return blob("svg",new XMLSerializer().serializeToString(svgView(scene)));
    if(format==="eps"||format==="pdf")return paper(scene,format==="eps");
    if(format==="emf")return emf(scene);
    const c=canvas(scene,scale);
    if(format==="tif"||format==="gif"){
        const data=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
        return (format==="gif"?gif:tiff)(c.width,c.height,data);
    }
    const file=await new Promise(resolve=>c.toBlob(resolve,mime[format],.96));
    if(file?.type!==mime[format])throw Error("当前浏览器无法编码所选格式，请更换格式");
    return file;
}
