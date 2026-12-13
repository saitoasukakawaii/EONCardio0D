export const defaultSettings={hr:75,duration_s:.02,macro_dt_s:.0004,max_0d_dt_s:.0002,rho:1060,mu:.004,cfl:.5,initial_pressure_pa:10000,integrator:"backward_euler",field_stride:10};
const object=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const validId=x=>typeof x==="string"&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(x)&&!x.startsWith("EON_");
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
export function portsFor(n,catalog){
    if(n.type!=="Network1D")return catalog[n.type].ports;
    const c=n.params?.config;
    require(object(c)&&Array.isArray(c.network)&&c.network.length>0&&c.network.length<=256,"无效原生血管树");
    const degree=new Map();
    for(const v of c.network){
        require(object(v)&&Number.isInteger(v.sn)&&Number.isInteger(v.tn)&&v.sn>=1&&v.tn>=1&&v.sn!==v.tn,"无效原生节点编号");
        for(const j of [v.sn,v.tn])degree.set(j,(degree.get(j)||0)+1);
    }
    const ports=[...degree].filter(([,n])=>n===1).map(([j])=>j).sort((a,b)=>a-b);
    require(ports.length>0&&ports.length<=64,"原生网络需有 1–64 个外部端口");
    return ports.map(j=>"n"+j);
}
function v1(doc,catalog){
    const g=doc.graph;require(object(g)&&Array.isArray(g.nodes)&&Array.isArray(g.edges),"无效 v1 工程");
    require(g.nodes.length<=256&&g.edges.length<=1024,"工程过大");
    const map=new Map(),nodes=[],edges=[];
    for(const n of g.nodes){
        const d=n.data;
        require(object(d)&&Object.hasOwn(catalog,d.type)&&catalog[d.type].dimension!=="1d","旧模型含尚不支持的类型："+d?.type);
        require(validId(d.name)&&!map.has(n.id),"旧模块名或 ID 不兼容");
        // Refuse unsupported physical parameters, including mechanical references.
        const p={};for(const [k,v] of Object.entries(d)){
            if(["name","type"].includes(k))continue;
            if(d.type==="Junction"&&k==="Qsource"&&v===0)continue;
            require(Object.hasOwn(catalog[d.type].defaults,k),"旧模块含未支持参数："+d.name+"."+k);
            p[k]=v;
        }
        nodes.push({id:d.name,type:d.type,params:p,x:n.x,y:n.y});map.set(n.id,{id:d.name,ports:catalog[d.type].ports});
    }
    for(const e of g.edges){
        const a=map.get(e.from),b=map.get(e.to);require(a&&b&&e.port===1,"旧连线不兼容");
        edges.push({a:{node:a.id,port:a.ports.length===1?"p":"out"},b:{node:b.id,port:b.ports.length===1?"p":"in"}});
    }
    // Old periodic convergence settings cannot be silently mapped to a transient.
    const settings={...defaultSettings};
    for(const k of ["hr","integrator"])if(g.settings&&Object.hasOwn(g.settings,k))settings[k]=g.settings[k];
    return {version:2,nodes,edges,settings};
}
export function restoreGraph(doc,catalog){
    require(object(doc),"无效工程");
    if(doc.version===1)doc=v1(doc,catalog);
    require(doc.version===2&&Array.isArray(doc.nodes)&&Array.isArray(doc.edges)&&doc.nodes.length<=256&&doc.edges.length<=1024,"无效 v2 工程");
    require(Object.keys(doc).every(k=>["version","nodes","edges","settings"].includes(k)),"未知工程字段");
    const ids=new Set(),nodes=doc.nodes.map((n,i)=>{
        require(object(n)&&Object.keys(n).every(k=>["id","type","params","x","y"].includes(k))&&Object.hasOwn(catalog,n.type)&&validId(n.id)&&!ids.has(n.id),"无效模块");
        ids.add(n.id);const params=n.type==="Network1D"?structuredClone(n.params):{...catalog[n.type].defaults,...n.params};
        require(n.params===undefined||object(n.params),"无效参数");
        if(n.type==="Network1D"){
            require(object(params)&&Object.keys(params).length===1&&object(params.config),"无效血管树参数");portsFor({type:n.type,params},catalog);
        }else{
            require(Object.keys(params).every(k=>Object.hasOwn(catalog[n.type].defaults,k)),"未知参数");
            require(Object.entries(params).every(([k,v])=>k==="activation"?["liang_ventricle","liang_atrium"].includes(v):Number.isFinite(v)),"无效参数值");
        }
        const x=n.x??(30+i%5*170),y=n.y??(40+Math.floor(i/5)*100);
        require([x,y].every(v=>Number.isFinite(v)&&v>=0&&v<=10000),"无效坐标");
        return {id:n.id,type:n.type,params,x,y};
    });
    const by=new Map(nodes.map(n=>[n.id,n])),seen=new Set();
    const edges=doc.edges.map(e=>{
        require(object(e)&&Object.keys(e).length===2&&object(e.a)&&object(e.b)&&e.a.node!==e.b.node&&[e.a,e.b].every(p=>Object.keys(p).length===2&&by.has(p.node)&&portsFor(by.get(p.node),catalog).includes(p.port)),"无效连线");
        const key=[e.a.node+":"+e.a.port,e.b.node+":"+e.b.port].sort().join("|");require(!seen.has(key),"重复连线");seen.add(key);
        return {a:{node:e.a.node,port:e.a.port},b:{node:e.b.node,port:e.b.port}};
    });
    require(doc.settings===undefined||object(doc.settings),"无效设置");
    require(Object.keys(doc.settings||{}).every(k=>Object.hasOwn(defaultSettings,k)),"未知设置");
    const settings={...defaultSettings,...doc.settings};
    require(Object.entries(settings).every(([k,v])=>k==="integrator"?["backward_euler","rk4"].includes(v):Number.isFinite(v)),"无效设置");
    return {version:2,nodes,edges,settings};
}
