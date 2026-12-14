// Pure helpers for topology and native coupled-result visualization.
export function endpointKey(p){return p.node+":"+p.port;}

export function connectionKey(e){return [endpointKey(e.a),endpointKey(e.b)].sort().join("|");}

export function mixedGroups(graph,catalog){
    const nodes=new Map(graph.nodes.map(n=>[n.id,n])), parent=new Map(), endpoints=new Map();
    const find=k=>{while(parent.get(k)!==k){parent.set(k,parent.get(parent.get(k)));k=parent.get(k);}return k;};
    for(const e of graph.edges){
        const a=endpointKey(e.a),b=endpointKey(e.b);
        for(const p of [e.a,e.b]){const k=endpointKey(p);if(!parent.has(k)){parent.set(k,k);endpoints.set(k,p);}}
        const x=find(a),y=find(b);if(x!==y)parent.set(x<y?y:x,x<y?x:y);
    }
    const groups=new Map();
    for(const [k,p] of endpoints){const root=find(k);if(!groups.has(root))groups.set(root,{key:root,endpoints:[],edges:[],dimensions:new Set()});const g=groups.get(root);g.endpoints.push(p);g.dimensions.add(catalog[nodes.get(p.node)?.type]?.dimension);}
    for(const e of graph.edges)groups.get(find(endpointKey(e.a))).edges.push(connectionKey(e));
    return [...groups.values()].filter(g=>g.dimensions.has("0d")&&g.dimensions.has("1d")).map(({dimensions,...g})=>({...g,endpoints:g.endpoints.sort((a,b)=>endpointKey(a).localeCompare(endpointKey(b))),edges:g.edges.sort()})).sort((a,b)=>a.key.localeCompare(b.key));
}

export function nativeGroupMapping(graph,catalog,manifest,groups=mixedGroups(graph,catalog)){
    const check=(ok,msg)=>{if(!ok)throw Error(msg);};
    const nodes=new Map(graph.nodes.map(n=>[n.id,n]));
    const signature=a=>JSON.stringify([...a].sort());
    const nativeKey=(v,end)=>JSON.stringify([v,end]);
    const expected=new Map();
    for(const g of groups){
        const terminals=[];
        for(const p of g.endpoints){
            const n=nodes.get(p.node);
            if(catalog[n.type].dimension!=="1d")continue;
            if(n.type==="Network1D"){
                const j=Number(p.port.slice(1)),hits=[];
                for(const v of n.params.config.network){if(v.sn===j)hits.push(nativeKey(n.id+"__"+v.label,"in"));if(v.tn===j)hits.push(nativeKey(n.id+"__"+v.label,"out"));}
                check(hits.length===1,"封装血管端口不能唯一映射");terminals.push(hits[0]);
            }else{check(p.port==="in"||p.port==="out","未知 1D 端点");terminals.push(nativeKey(n.id,p.port));}
        }
        const sig=signature(terminals);check(terminals.length&&!expected.has(sig)&&new Set(terminals).size===terminals.length,"画布接口不能唯一映射");expected.set(sig,g.key);
    }
    const map=new Map(),nativeNames=new Set();
    check(Array.isArray(manifest?.domains)&&Array.isArray(manifest?.junctions),"无效原生 manifest");
    for(const j of manifest.junctions){
        const terminals=[],dimensions=new Set();
        check(typeof j.name==="string"&&j.name!==""&&!nativeNames.has(j.name)&&Array.isArray(j.ports),"无效原生接口");nativeNames.add(j.name);
        for(const p of j.ports){
            const d=manifest.domains[p.model];check(d&&Number.isInteger(p.port)&&p.port>=0&&p.port<d.ports.length,"无效原生接口端口");
            dimensions.add(d.dimension);
            if(d.dimension!=="1d")continue;
            const id=d.ports[p.port],hits=[];
            for(const v of d.config.network){if(v.sn===id&&v.inlet==="external")hits.push(nativeKey(v.label,"in"));if(v.tn===id&&v.outletType==="external")hits.push(nativeKey(v.label,"out"));}
            check(hits.length===1,"原生外部端点不能唯一映射");terminals.push(hits[0]);
        }
        check(dimensions.has("1d")&&(dimensions.has("0d")||dimensions.has("storage")),"非混合原生接口");
        const k=expected.get(signature(terminals));check(k!==undefined&&!map.has(k),"原生接口与画布端点不一致");map.set(k,j.name);
    }
    check(map.size===groups.length,"原生接口映射不完整");return map;
}

export function exchangeSeries(rows,junction,portKeys){
    const check=(ok,msg)=>{if(!ok)throw Error(msg);};
    const selected=new Set(portKeys);check(selected.size>0&&selected.size<=4,"请选择 1–4 个端口");
    const series=new Map([...selected].map(k=>[k,[]]));
    const num=(r,k)=>{const v=r[k];check(typeof v==="string"&&v.trim()!==""&&Number.isFinite(Number(v)),"无效交换量 "+k);return Number(v);};
    for(const r of rows){
        if(r.junction!==junction)continue;
        const k=JSON.stringify([r.domain,r.port]);if(!selected.has(k))continue;
        const t0=num(r,"t0_s"),t1=num(r,"t1_s"),v=num(r,"inward_volume_m3"),q=v/(t1-t0)*1e6;
        check(t1>t0&&Number.isFinite(q),"无效宏步平均流量");series.get(k).push({t0,t1,q,v});
    }
    return [...series].map(([key,rs])=>{
        rs.sort((a,b)=>a.t0-b.t0);check(rs.length>0,"端口无原生记录");
        let previous=rs[0].t0;const points=[];
        for(const r of rs){check(r.t0===previous,"端口宏步重复、缺失或不连续");previous=r.t1;points.push({time_s:r.t0,flow_ml_s:r.q},{time_s:r.t1,flow_ml_s:r.q});}
        return {name:"域 "+JSON.parse(key)[0]+" / 端口 "+JSON.parse(key)[1],rows:points};
    });
}

export function vesselKey(r){return JSON.stringify([String(r.domain),r.vessel]);}

export function vesselProfile(rows,key,time){
    const numeric=v=>typeof v==="string"&&v.trim()!==""&&Number.isFinite(Number(v))?Number(v):typeof v==="number"&&Number.isFinite(v)?v:null;
    const t=numeric(time);if(t===null)return [];
    const result=rows.filter(r=>vesselKey(r)===key&&numeric(r.time_s)===t).map(r=>{
        const x=numeric(r.x_m),p=numeric(r.pressure_pa),q=numeric(r.flow_m3_s);
        return {x_m:x,pressure_mmhg:p===null||!Number.isFinite(p)?null:p/133.322387415,flow_ml_s:q===null||!Number.isFinite(q)?null:q*1e6};
    }).filter(r=>Number.isFinite(r.x_m)).sort((a,b)=>a.x_m-b.x_m);
    return result;
}
