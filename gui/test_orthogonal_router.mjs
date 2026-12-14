import assert from "node:assert/strict";
import {routeOrthogonal,intersects,pathData} from "./static/orthogonal_router.js";
const rects=[{id:"a",left:20,right:165,top:100,bottom:165},{id:"b",left:500,right:645,top:200,bottom:265},{id:"block",left:280,right:395,top:80,bottom:280}];
const a={node:"a",x:164,y:130,side:1},b={node:"b",x:501,y:230,side:-1};
const r=routeOrthogonal(a,b,rects);
assert.equal(r.safe,true);
assert.deepEqual(r.points[0],{x:a.x,y:a.y});assert.deepEqual(r.points.at(-1),{x:b.x,y:b.y});
for(let i=1;i<r.points.length;i++){
    const l=r.points[i-1],h=r.points[i];
    assert.ok(l.x===h.x||l.y===h.y);
    assert.equal(intersects(l,h,rects[2]),false);
}
assert.deepEqual(routeOrthogonal(a,b,rects),r);
assert.equal(pathData([{x:0,y:1},{x:4,y:1},{x:4,y:5}]),"M0 1 L4 1 L4 5");
const aligned=routeOrthogonal(a,{...b,y:130},rects.slice(0,2).map((q,i)=>i?{...q,top:100,bottom:165}:q));
assert.equal(aligned.safe,true);assert.equal(aligned.points.length,2);
const blocked=routeOrthogonal(a,b,[...rects,{id:"overlap",left:160,right:200,top:110,bottom:160}]);
assert.equal(blocked.safe,false);
const reverse=routeOrthogonal(b,a,rects);assert.equal(reverse.safe,true);
assert.equal(intersects({x:280,y:80},{x:280,y:280},rects[2]),false);
console.log("orthogonal route, obstacle avoidance, fallback and deterministic endpoints passed");
