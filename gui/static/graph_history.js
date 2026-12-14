// Bounded in-session history of complete v2 graph documents; no results are stored.
export function physicalIdentity(g){
    return JSON.stringify({version:g.version,settings:g.settings,nodes:g.nodes.map(({id,type,params})=>({id,type,params})),edges:g.edges});
}
export function createGraphHistory({maxEntries=64,maxBytes=16*1024*1024}={}){
    if(!Number.isInteger(maxEntries)||maxEntries<2||!Number.isSafeInteger(maxBytes)||maxBytes<1)throw Error("invalid graph history budget");
    const encoder=new TextEncoder();
    let entries=[],cursor=-1,bytes=0;
    const snapshot=(g,label)=>{
        const json=JSON.stringify(g);
        return {json,bytes:encoder.encode(json).byteLength,label:String(label).slice(0,120)};
    };
    function reset(g,label="初始工程"){
        const e=snapshot(g,label);entries=[e];cursor=0;bytes=e.bytes;
    }
    function record(g,label="编辑工程"){
        const e=snapshot(g,label);
        if(cursor<0){reset(g,label);return true;}
        if(entries[cursor].json===e.json)return false;
        while(entries.length>cursor+1)bytes-=entries.pop().bytes;
        entries.push(e);cursor++;bytes+=e.bytes;
        // Keep the current graph even when it exceeds the total history budget.
        // Never retain a partially serialized graph or a broken undo chain.
        while(entries.length>1&&(entries.length>maxEntries||bytes>maxBytes)){
            bytes-=entries.shift().bytes;cursor--;
        }
        return true;
    }
    function move(delta,validate){
        const next=cursor+delta;
        if(next<0||next>=entries.length)return null;
        const graph=JSON.parse(entries[next].json);
        // A rejected restoration leaves cursor and both branches unchanged.
        const value=validate?validate(graph):graph;
        const label=delta<0?entries[cursor].label:entries[next].label;
        cursor=next;return {graph:value,label};
    }
    function info(){
        return {canUndo:cursor>0,canRedo:cursor>=0&&cursor<entries.length-1,
            undoLabel:cursor>0?entries[cursor].label:"",redoLabel:cursor<entries.length-1?entries[cursor+1]?.label??"":"",
            length:entries.length,cursor,bytes};
    }
    return {reset,record,undo:v=>move(-1,v),redo:v=>move(1,v),info};
}
