// View metadata is never sent to the strict native v2 graph compiler.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
export const defaultLayout=()=>({routing:"orthogonal",groups:[]});
export function validateLayout(raw,graph){
    require(object(raw)&&Object.keys(raw).every(k=>["routing","groups"].includes(k)),"无效工作台布局字段");
    require(["straight","orthogonal"].includes(raw.routing)&&Array.isArray(raw.groups)&&raw.groups.length<=128,"无效布线模式或分组数量");
    const nodes=new Set(graph.nodes.map(n=>n.id)),ids=new Set();
    const groups=raw.groups.map(g=>{
        require(object(g)&&Object.keys(g).every(k=>["id","name","members","collapsed"].includes(k))&&typeof g.id==="string"&&/^group_[1-9][0-9]{0,5}$/.test(g.id)&&!ids.has(g.id),"无效或重复分组 ID");
        require(typeof g.name==="string"&&g.name.trim().length>0&&g.name.length<=64,"分组名称须为1–64字符");
        require(Array.isArray(g.members)&&g.members.length>=2&&g.members.length<=256,"每组需要至少两个模块");
        ids.add(g.id);
        const used=new Set();
        for(const id of g.members){require(nodes.has(id)&&!used.has(id),"分组成员缺失或重复");used.add(id);}
        require(g.collapsed===undefined||typeof g.collapsed==="boolean","无效折叠状态");
        return {id:g.id,name:g.name.trim(),members:[...g.members],...(g.collapsed===true?{collapsed:true}:{})};
    });
    // Laminar member sets uniquely define a forest, without storing mutable
    // parent pointers. Partial overlap and identical member sets are ambiguous.
    const sets=groups.map(g=>new Set(g.members));
    for(let i=0;i<groups.length;i++)for(let j=i+1;j<groups.length;j++){
        const a=sets[i],b=sets[j],overlap=[...a].filter(x=>b.has(x)).length;
        require(!overlap||(overlap===Math.min(a.size,b.size)&&a.size!==b.size),"分组必须严格包含或完全独立，禁止部分重叠或相同成员");
    }
    const layout={routing:raw.routing,groups};
    require([...groupHierarchy(layout).values()].every(g=>g.depth<=8),"视觉分组最多支持 9 层");
    return layout;
}
export function groupHierarchy(layout){
    const hierarchy=new Map(),sets=new Map(layout.groups.map(g=>[g.id,new Set(g.members)]));
    for(const g of layout.groups){
        const parent=layout.groups.filter(p=>p.members.length>g.members.length&&g.members.every(x=>sets.get(p.id).has(x))).sort((a,b)=>a.members.length-b.members.length||a.id.localeCompare(b.id))[0];
        hierarchy.set(g.id,{id:g.id,parent:parent?.id??null,depth:0,hiddenBy:null});
    }
    for(const h of hierarchy.values()){
        let parent=h.parent;
        while(parent){
            h.depth++;
            if(layout.groups.find(g=>g.id===parent).collapsed)h.hiddenBy=parent;
            parent=hierarchy.get(parent).parent;
        }
    }
    return hierarchy;
}
export function pruneLayout(layout,graph){
    const ids=new Set(graph.nodes.map(n=>n.id));
    // Deletion may make a parent and child identical. Keep the original
    // outer group in that case, dropping only redundant visual metadata.
    const ranked=[...layout.groups].sort((a,b)=>b.members.length-a.members.length||a.id.localeCompare(b.id));
    const seen=new Set(),survivors=new Map();
    for(const g of ranked){
        const members=g.members.filter(id=>ids.has(id)),key=JSON.stringify([...members].sort());
        if(members.length<2||seen.has(key))continue;
        seen.add(key);survivors.set(g.id,{...g,members});
    }
    return validateLayout({...layout,groups:layout.groups.map(g=>survivors.get(g.id)).filter(Boolean)},graph);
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
    const hierarchy=groupHierarchy(layout);
    for(const g of layout.groups.filter(g=>g.collapsed&&!hierarchy.get(g.id).hiddenBy)){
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
    return {owners,groups,internalEdges,hierarchy};
}
export function setGroupCollapsed(layout,graph,id,collapsed){
    require(layout.groups.some(g=>g.id===id)&&typeof collapsed==="boolean","无效分组折叠操作");
    return validateLayout({...layout,groups:layout.groups.map(g=>g.id===id?{...g,collapsed}:g)},graph);
}
