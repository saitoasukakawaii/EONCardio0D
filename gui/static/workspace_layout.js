// View metadata is never sent to the strict native v2 graph compiler.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
export const defaultLayout=()=>({routing:"orthogonal",groups:[]});
export function validateLayout(raw,graph){
    require(object(raw)&&Object.keys(raw).every(k=>["routing","groups"].includes(k)),"无效工作台布局字段");
    require(["straight","orthogonal"].includes(raw.routing)&&Array.isArray(raw.groups)&&raw.groups.length<=128,"无效布线模式或分组数量");
    const nodes=new Set(graph.nodes.map(n=>n.id)),used=new Set(),ids=new Set();
    const groups=raw.groups.map(g=>{
        require(object(g)&&Object.keys(g).every(k=>["id","name","members","collapsed"].includes(k))&&typeof g.id==="string"&&/^group_[1-9][0-9]{0,5}$/.test(g.id)&&!ids.has(g.id),"无效或重复分组 ID");
        require(typeof g.name==="string"&&g.name.trim().length>0&&g.name.length<=64,"分组名称须为1–64字符");
        require(Array.isArray(g.members)&&g.members.length>=2&&g.members.length<=256,"每组需要至少两个模块");
        ids.add(g.id);
        for(const id of g.members){require(nodes.has(id)&&!used.has(id),"分组成员缺失、重复或已属于其他组");used.add(id);}
        require(g.collapsed===undefined||typeof g.collapsed==="boolean","无效折叠状态");
        return {id:g.id,name:g.name.trim(),members:[...g.members],...(g.collapsed===true?{collapsed:true}:{})};
    });
    return {routing:raw.routing,groups};
}
export function pruneLayout(layout,graph){
    const ids=new Set(graph.nodes.map(n=>n.id));
    return validateLayout({...layout,groups:layout.groups.map(g=>({...g,members:g.members.filter(id=>ids.has(id))})).filter(g=>g.members.length>=2)},graph);
}
export function workspaceDocument(graph,layout){
    return {format:"eon-multiscale-workspace",schema_version:1,graph,layout:validateLayout(layout,graph)};
}
export function restoreWorkspace(doc,restoreGraph){
    if(doc?.format==="eon-multiscale-workspace"){
        require(Object.keys(doc).length===4&&doc.schema_version===1,"不支持的工作台工程版本");
        const graph=restoreGraph(doc.graph);
        require(doc.graph?.version===2,"工作台工程须包含 v2 原生图");
        return {graph,layout:validateLayout(doc.layout,graph)};
    }
    return {graph:restoreGraph(doc),layout:defaultLayout()};
}
export function addLayoutGroup(layout,graph,name,members){
    let i=1;const ids=new Set(layout.groups.map(g=>g.id));
    while(ids.has("group_"+i))i++;
    const id="group_"+i;
    return {id,layout:validateLayout({...layout,groups:[...layout.groups,{id,name,members:[...members]}]},graph)};
}
export function replaceGroupMember(layout,oldId,newIds,graph){
    return pruneLayout({...layout,groups:layout.groups.map(g=>({...g,members:g.members.flatMap(id=>id===oldId?newIds:[id])}))},graph);
}
export function translatedPositions(positions,dx,dy,min=8,max=10000){
    require(positions.length>0&&positions.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=0&&p.y>=0&&p.x<=max&&p.y<=max)&&Number.isFinite(dx)&&Number.isFinite(dy),"无效移动坐标");
    // The same displacement is applied to every node; preserve group geometry.
    // Existing nodes at 0–7 px remain valid and can move back to that origin.
    const loX=Math.max(...positions.map(p=>Math.min(min,p.x)-p.x)),hiX=Math.min(...positions.map(p=>max-p.x));
    const loY=Math.max(...positions.map(p=>Math.min(min,p.y)-p.y)),hiY=Math.min(...positions.map(p=>max-p.y));
    dx=Math.min(hiX,Math.max(loX,dx));dy=Math.min(hiY,Math.max(loY,dy));
    return positions.map(p=>({...p,x:p.x+dx,y:p.y+dy}));
}

// Collapse is a projection of the exact physical graph. A boundary proxy
// represents one original endpoint, never an invented hydraulic node.
export function collapsedProjection(layout,graph){
    const owners=new Map(),groups=new Map(),internalEdges=new Set();
    for(const g of layout.groups.filter(g=>g.collapsed)){
        const members=new Set(g.members);
        const nodes=graph.nodes.filter(n=>members.has(n.id));
        const entry={id:g.id,name:g.name,members:g.members,owner:"@"+g.id,
            x:Math.min(...nodes.map(n=>n.x)),y:Math.min(...nodes.map(n=>n.y)),ports:new Map()};
        groups.set(g.id,entry);
        for(const id of members)owners.set(id,entry);
    }
    const key=p=>JSON.stringify([p.node,p.port]);
    for(const [i,e] of graph.edges.entries()){
        const a=owners.get(e.a.node),b=owners.get(e.b.node);
        if(a&&a===b){internalEdges.add(i);continue;}
        if(a)a.ports.set(key(e.a),{...e.a});
        if(b)b.ports.set(key(e.b),{...e.b});
    }
    for(const g of groups.values())g.ports=[...g.ports.values()].sort((a,b)=>key(a).localeCompare(key(b)));
    return {owners,groups,internalEdges};
}
export function setGroupCollapsed(layout,graph,id,collapsed){
    require(layout.groups.some(g=>g.id===id)&&typeof collapsed==="boolean","无效分组折叠操作");
    return validateLayout({...layout,groups:layout.groups.map(g=>g.id===id?{...g,collapsed}:g)},graph);
}
