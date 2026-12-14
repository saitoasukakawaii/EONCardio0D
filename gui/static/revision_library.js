// Named, explicit workspace snapshots; never store or restore solver evidence.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const canonical=x=>JSON.stringify(x,(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const clone=x=>JSON.parse(JSON.stringify(x));
const bytes=x=>new TextEncoder().encode(JSON.stringify(x)).length;
const MAX_REVISIONS=16,MAX_BYTES=8*1024*1024;
const edgeKey=e=>[e.a.node+":"+e.a.port,e.b.node+":"+e.b.port].sort().join("|");
export function compareWorkspaces(a,b){
    const left=new Map(a.graph.nodes.map(n=>[n.id,n])),right=new Map(b.graph.nodes.map(n=>[n.id,n]));
    const added=[],removed=[],changed=[],moved=[];
    for(const [id,n] of right){
        if(!left.has(id)){added.push(id);continue;}
        const old=left.get(id);
        if(n.type!==old.type||canonical(n.params)!==canonical(old.params))changed.push(id);
        if(n.x!==old.x||n.y!==old.y)moved.push(id);
    }
    for(const id of left.keys())if(!right.has(id))removed.push(id);
    const ae=new Set(a.graph.edges.map(edgeKey)),be=new Set(b.graph.edges.map(edgeKey));
    const settings=[...new Set([...Object.keys(a.graph.settings),...Object.keys(b.graph.settings)])].filter(k=>canonical(a.graph.settings[k])!==canonical(b.graph.settings[k])).sort();
    return {added,removed,changed,moved,edgesAdded:[...be].filter(k=>!ae.has(k)),edgesRemoved:[...ae].filter(k=>!be.has(k)),settings,layoutChanged:canonical(a.layout)!==canonical(b.layout)};
}
export function createRevisionStore(normalize){
    let revisions=[];
    const validate=raw=>{
        require(raw?.format==="eon-multiscale-revisions"&&raw.schema_version===1&&Object.keys(raw).length===3&&Array.isArray(raw.revisions)&&raw.revisions.length<=MAX_REVISIONS,"无效版本归档");
        require(bytes(raw)<=MAX_BYTES,"版本归档超过 8 MiB");
        const ids=new Set();
        const result=raw.revisions.map(r=>{
            require(r&&Object.keys(r).length===4&&typeof r.id==="string"&&/^revision_[1-9][0-9]{0,5}$/.test(r.id)&&!ids.has(r.id),"无效或重复版本编号");
            require(typeof r.name==="string"&&r.name.trim()&&r.name.length<=80,"版本名称须为 1–80 字符");
            require(typeof r.created_at==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(r.created_at)&&Number.isFinite(Date.parse(r.created_at))&&new Date(r.created_at).toISOString()===r.created_at,"无效版本时间");
            require(r.workspace?.format==="eon-multiscale-workspace"&&r.workspace.schema_version===1,"版本缺少原始工作台工程");
            ids.add(r.id);return {id:r.id,name:r.name.trim(),created_at:r.created_at,workspace:normalize(r.workspace)};
        });
        require(bytes({format:"eon-multiscale-revisions",schema_version:1,revisions:result})<=MAX_BYTES,"规范化版本归档超过 8 MiB");return result;
    };
    const envelope=items=>({format:"eon-multiscale-revisions",schema_version:1,revisions:items});
    function add(name,workspace,created_at=new Date().toISOString()){
        let i=1;while(revisions.some(r=>r.id==="revision_"+i))i++;
        const id="revision_"+i,next=validate(envelope([...revisions,{id,name,created_at,workspace}]));
        revisions=next;return id;
    }
    function remove(id){revisions=revisions.filter(r=>r.id!==id);}
    function load(raw){revisions=validate(raw);}
    return {add,remove,load,list:()=>clone(revisions.map(({id,name,created_at})=>({id,name,created_at}))),get:id=>{const r=revisions.find(r=>r.id===id);return r?clone(r):null;},archive:()=>clone(envelope(revisions))};
}
export function createRevisionLibrary({getWorkspace,normalize,restore,download,isLocked}){
    const $=id=>document.getElementById(id),store=createRevisionStore(normalize),dialog=$("version-library"),select=$("version-select"),message=s=>{$("version-status").textContent=s;};
    let loading=false;
    function update(){
        const selected=store.get(select.value),locked=isLocked()||loading;
        $("version-add").disabled=locked||!$("version-name").value.trim()||store.list().length>=MAX_REVISIONS;
        for(const id of ["version-restore","version-remove"])$(id).disabled=locked||!selected;
        $("version-export").disabled=locked||!store.list().length;$("version-import").disabled=locked;
        if(!selected){$("version-diff").textContent="选择版本后比较当前工程。";return;}
        const d=compareWorkspaces(selected.workspace,getWorkspace());
        const lines=[["新增模块",d.added],["删除模块",d.removed],["物理参数/类型变化",d.changed],["移动模块",d.moved],["新增连接",d.edgesAdded],["删除连接",d.edgesRemoved],["求解设置变化",d.settings]].map(([n,x])=>n+" "+x.length+(x.length?"："+x.slice(0,8).join("、")+(x.length>8?"…":""):""));
        $("version-diff").textContent=lines.join("\n")+"\n布局分组/布线变化："+(d.layoutChanged?"是":"否");
    }
    function refresh(id=select.value){
        select.replaceChildren(new Option("选择已保存版本",""));
        for(const r of store.list())select.append(new Option(r.name+" · "+r.created_at,r.id));
        if([...select.options].some(o=>o.value===id))select.value=id;
        $("version-count").textContent=store.list().length+"/"+MAX_REVISIONS+" 个命名版本 · 最多 8 MiB";
        update();
    }
    $("version-open").onclick=()=>{if(isLocked())return;message("");refresh();dialog.showModal();};
    $("version-close").onclick=()=>{if(!loading)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(loading)e.preventDefault();});
    $("version-name").oninput=update;select.onchange=update;
    $("version-add").onclick=()=>{if(isLocked()||loading)return;try{const id=store.add($("version-name").value,getWorkspace());$("version-name").value="";refresh(id);message("已创建命名版本；不包含运行结果。");}catch(e){message(e.message);}};
    $("version-remove").onclick=()=>{if(isLocked()||loading||!select.value)return;store.remove(select.value);refresh("");message("已删除选定版本；当前工程未改变。");};
    $("version-restore").onclick=()=>{
        if(isLocked()||loading)return;const r=store.get(select.value);if(!r)return;
        try{restore(r.workspace,"恢复版本 "+r.name);dialog.close();}catch(e){message(e.message);}
    };
    $("version-export").onclick=()=>{if(!isLocked()&&!loading)download(store.archive(),"multiscale-revisions.json");};
    $("version-import").onclick=()=>{if(!isLocked()&&!loading)$("version-file").click();};
    $("version-file").onchange=async()=>{
        const f=$("version-file").files[0];
        if(!f||isLocked()||loading)return;
        if(store.list().length&&!window.confirm("导入会替换当前命名版本库，但不会修改当前工程。继续？")){$("version-file").value="";return;}
        loading=true;update();
        try{require(f.size<=MAX_BYTES,"版本归档超过 8 MiB");store.load(JSON.parse(await f.text()));refresh("");message("已导入版本库；尚未恢复任何工程。");}
        catch(e){message(e.message);}
        finally{loading=false;$("version-file").value="";update();}
    };
    return {refresh};
}
