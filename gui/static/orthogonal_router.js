// Bounded deterministic orthogonal router. This is visual geometry only.
const equal=(a,b)=>a.x===b.x&&a.y===b.y;
const axis=(a,b)=>a.x===b.x||a.y===b.y;
const length=(a,b)=>Math.abs(a.x-b.x)+Math.abs(a.y-b.y);
function simplify(points){
    const out=[];
    for(const p of points){
        if(out.length&&equal(out.at(-1),p))continue;
        while(out.length>=2){
            const a=out.at(-2),b=out.at(-1);
            if((a.x===b.x&&b.x===p.x&&(b.y-a.y)*(p.y-b.y)>=0)||(a.y===b.y&&b.y===p.y&&(b.x-a.x)*(p.x-b.x)>=0))out.pop();
            else break;
        }
        out.push(p);
    }
    return out;
}
export function intersects(a,b,r){
    if(a.x===b.x)return a.x>r.left&&a.x<r.right&&Math.max(a.y,b.y)>r.top&&Math.min(a.y,b.y)<r.bottom;
    if(a.y===b.y)return a.y>r.top&&a.y<r.bottom&&Math.max(a.x,b.x)>r.left&&Math.min(a.x,b.x)<r.right;
    return true;
}
export function routeOrthogonal(a,b,rects){
    // Ports have outward-facing horizontal reference sides. Stub exits
    // are checked against other nodes; internal route checks all obstacles.
    const margin=4,stub=14;
    const boxes=rects.map(r=>({...r,left:r.left-margin,right:r.right+margin,top:r.top-margin,bottom:r.bottom+margin}));
    const A={x:a.x+a.side*stub,y:a.y},B={x:b.x+b.side*stub,y:b.y};
    const fallback={points:[{x:a.x,y:a.y},{x:b.x,y:b.y}],safe:false};
    if(boxes.some(r=>r.id!==a.node&&intersects(a,A,r)||r.id!==b.node&&intersects(B,b,r)))return fallback;
    const point=(x,y)=>({x,y}),candidates=[];
    const add=ps=>{const p=simplify(ps);if(p.every((v,i)=>!i||axis(p[i-1],v)))candidates.push(p);};
    add([A,B]);add([A,point(B.x,A.y),B]);add([A,point(A.x,B.y),B]);
    const score=p=>p.slice(1).reduce((s,v,i)=>s+length(p[i],v),0)+8*Math.max(0,p.length-2);
    function choose(){
        candidates.sort((p,q)=>score(p)-score(q));
        for(const p of candidates){
            if(p.slice(1).some((v,i)=>boxes.some(r=>intersects(p[i],v,r))))continue;
            return {points:simplify([{x:a.x,y:a.y},...p,{x:b.x,y:b.y}]),safe:true};
        }
        return null;
    }
    const direct=choose();if(direct)return direct;candidates.length=0;
    const nearest=(values,center)=>[...new Set(values)].sort((x,y)=>Math.abs(x-center)-Math.abs(y-center)||x-y).slice(0,24);
    const xs=nearest([(A.x+B.x)/2,A.x,B.x,...boxes.flatMap(r=>[r.left-2,r.right+2])],(A.x+B.x)/2);
    const ys=nearest([(A.y+B.y)/2,A.y,B.y,...boxes.flatMap(r=>[r.top-2,r.bottom+2])],(A.y+B.y)/2);
    for(const x of xs)add([A,point(x,A.y),point(x,B.y),B]);
    for(const y of ys)add([A,point(A.x,y),point(B.x,y),B]);
    // Limited detours beyond both endpoint obstacles, not an unbounded maze search.
    for(const x of xs.slice(0,8))for(const y of ys.slice(0,8)){
        add([A,point(x,A.y),point(x,y),point(B.x,y),B]);
        add([A,point(A.x,y),point(x,y),point(x,B.y),B]);
    }
    return choose()??fallback;
}
export const pathData=points=>points.map((p,i)=>(i?"L":"M")+p.x+" "+p.y).join(" ");
