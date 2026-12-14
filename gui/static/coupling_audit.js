// Independent reconstruction of native accepted-step coupling records.
export function auditCoupling(interfaces, ledger, exchanges, receipt) {
    const check=(ok,msg)=>{if(!ok)throw Error(msg);};
    const n=(r,k)=>{check(typeof r[k]==="string"&&r[k].trim()!==""&&Number.isFinite(Number(r[k])),"无效数值 "+k);return Number(r[k]);};
    const index=(r,k)=>{const v=n(r,k);check(Number.isSafeInteger(v)&&v>=0,"无效索引 "+k);return v;};
    const get=(m,k,f)=>{if(!m.has(k))m.set(k,f());return m.get(k);};
    const key=(...args)=>JSON.stringify(args);
    const acc=()=>({sum:0,c:0});
    const add=(a,x)=>{const t=a.sum+x;a.c+=Math.abs(a.sum)>=Math.abs(x)?(a.sum-t)+x:(x-t)+a.sum;a.sum=t;};
    const val=a=>a.sum+a.c;
    check(receipt?.status==="completed"&&Number.isSafeInteger(receipt.accepted_steps)&&receipt.accepted_steps>0,"无有效完成收据");
    check(interfaces.length&&ledger.length&&exchanges.length,"缺少耦合记录");
    const steps=new Map(),ports=new Map(),junctions=new Map(),domains=new Map();
    function step(r,interval) {
        const t1=n(r,interval?"t1_s":"time_s");
        const s=get(steps,t1,()=>({t1,t0:null,ports:new Map(),j:new Map(),d:new Map(),i:new Map(),l:new Map()}));
        if(interval){const t0=n(r,"t0_s");check(t1>t0&&(s.t0===null||s.t0===t0),"宏步时间不一致");s.t0=t0;}
        return s;
    }
    for(const r of exchanges){
        const s=step(r,true),j=r.junction,d=index(r,"domain"),p=index(r,"port"),v=n(r,"inward_volume_m3"),k=key(d,p);
        check(typeof j==="string"&&j.trim()!==""&&!s.ports.has(k),"无效或重复端口记录");
        s.ports.set(k,j);add(get(s.j,j,acc),v);add(get(s.d,d,acc),v);
        const a=get(ports,k,()=>({junction:j,domain:d,port:p,total:acc(),max_abs_flow:0,last_mean_flow:0,last_time:-Infinity}));
        check(a.junction===j,"端口所属接口改变");add(a.total,v);
        const q=v/(s.t1-s.t0);check(Number.isFinite(q),"非有限平均流量");
        a.max_abs_flow=Math.max(a.max_abs_flow,Math.abs(q));
        if(s.t1>a.last_time){a.last_time=s.t1;a.last_mean_flow=q;}
    }
    for(const r of interfaces){
        const s=step(r,false),j=r.junction;
        check(typeof j==="string"&&j.trim()!==""&&!s.i.has(j),"无效或重复接口记录");
        s.i.set(j,{reported:n(r,"residual_m3"),iterations:index(r,"iterations"),rejected:index(r,"rejected_steps")});
    }
    for(const r of ledger){
        const s=step(r,true),d=index(r,"domain");
        check(!s.l.has(d),"重复子域收支");
        s.l.set(d,{dv:n(r,"delta_storage_m3"),q:n(r,"port_inward_m3"),other:n(r,"other_inward_m3"),reported:n(r,"residual_m3")});
    }
    const sorted=[...steps.values()].sort((a,b)=>a.t1-b.t1);
    check(sorted.length===receipt.accepted_steps,"宏步数量与收据不一致");
    const signature=s=>JSON.stringify([[...s.ports].sort(),[...s.i.keys()].sort(),[...s.l.keys()].sort()]);
    const expected=signature(sorted[0]),global=acc(),net=acc();
    let previous=sorted[0].t0,maxMismatch=0,rejected=0,maxIterations=0;
    for(const s of sorted){
        check(s.t0!==null&&s.t0===previous&&s.t1>s.t0,"宏步存在缺口或重叠");previous=s.t1;
        check(signature(s)===expected,"跨宏步拓扑记录不一致");
        check(s.j.size===s.i.size&&[...s.j.keys()].every(j=>s.i.has(j))&&[...s.d.keys()].every(d=>s.l.has(d)),"接口或子域记录不匹配");
        let iter=null,retry=null;
        for(const [j,r] of s.i){
            const v=val(s.j.get(j)),q=v/(s.t1-s.t0);
            const a=get(junctions,j,()=>({junction:j,total:acc(),max_abs_residual:0,max_abs_flow_residual:0}));
            add(a.total,v);add(net,v);a.max_abs_residual=Math.max(a.max_abs_residual,Math.abs(v));a.max_abs_flow_residual=Math.max(a.max_abs_flow_residual,Math.abs(q));
            maxMismatch=Math.max(maxMismatch,Math.abs(v-r.reported));
            check(iter===null||(iter===r.iterations&&retry===r.rejected),"同一宏步迭代或拒绝步数不一致");
            iter=r.iterations;retry=r.rejected;
        }
        rejected+=retry??0;maxIterations=Math.max(maxIterations,iter??0);
        for(const [d,r] of s.l){
            const q=s.d.has(d)?val(s.d.get(d)):0,res=r.dv-q-r.other;
            const a=get(domains,d,()=>({domain:d,storage:acc(),ports:acc(),external:acc(),residual:acc(),max_abs_residual:0}));
            add(a.storage,r.dv);add(a.ports,q);add(a.external,r.other);add(a.residual,res);add(global,r.dv-r.other);
            a.max_abs_residual=Math.max(a.max_abs_residual,Math.abs(res));
            maxMismatch=Math.max(maxMismatch,Math.abs(q-r.q),Math.abs(res-r.reported));
        }
    }
    const jrows=[...junctions.values()].map(({total,...a})=>({...a,cumulative_residual:val(total)})).sort((a,b)=>a.junction.localeCompare(b.junction));
    const drows=[...domains.values()].map(({storage,ports,external,residual,...a})=>({...a,storage_change:val(storage),port_inward:val(ports),external_inward:val(external),cumulative_residual:val(residual)})).sort((a,b)=>a.domain-b.domain);
    const prows=[...ports.values()].map(({total,last_time,...a})=>({...a,cumulative_inward:val(total)})).sort((a,b)=>a.domain-b.domain||a.port-b.port);
    const report={schema_version:1,mode:"transient",units:{volume:"m3",flow:"m3/s",time:"s"},accepted_steps:sorted.length,rejected_steps:rejected,max_newton_iterations:maxIterations,t0_s:sorted[0].t0,t1_s:previous,global_storage_minus_external_m3:val(global),sum_junction_residual_m3:val(net),max_reported_discrepancy_m3:maxMismatch,junctions:jrows,domains:drows,ports:prows};
    const verify=o=>{if(typeof o==="number")check(Number.isFinite(o),"非有限汇总结果");else if(o&&typeof o==="object")Object.values(o).forEach(verify);};verify(report);
    return report;
}

export function createCouplingAudit(){
    const $=id=>document.getElementById(id),panel=$("coupling-audit"),summary=$("coupling-audit-summary"),save=$("coupling-audit-export");
    let report=null;
    const clear=()=>{report=null;panel.hidden=true;save.disabled=true;summary.textContent="";for(const id of ["audit-junctions","audit-domains","audit-ports"])$(id).replaceChildren();};
    const rows=(id,data,columns)=>{const target=$(id);target.replaceChildren();for(const r of data){const tr=document.createElement("tr");for(const [k,scale] of columns){const td=document.createElement("td"),v=r[k];td.textContent=scale===undefined?String(v):(v*scale).toExponential(5);tr.append(td);}target.append(tr);}};
    save.onclick=()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="coupling-audit.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
    return {clear,unavailable(msg){clear();panel.hidden=false;summary.textContent=msg;},render(r){clear();report=r;panel.hidden=false;save.disabled=false;summary.textContent=r.accepted_steps+" 个已接受宏步 · "+r.rejected_steps+" 次拒绝 · 最大 Newton 迭代 "+r.max_newton_iterations+" · 全域储量变化减外部净入 "+(r.global_storage_minus_external_m3*1e6).toExponential(5)+" mL · 接口累计净入 "+(r.sum_junction_residual_m3*1e6).toExponential(5)+" mL · 与原生记录最大差异 "+(r.max_reported_discrepancy_m3*1e6).toExponential(5)+" mL";
        rows("audit-junctions",r.junctions,[["junction"],["max_abs_residual",1e6],["max_abs_flow_residual",1e6],["cumulative_residual",1e6]]);
        rows("audit-domains",r.domains,[["domain"],["storage_change",1e6],["port_inward",1e6],["external_inward",1e6],["max_abs_residual",1e6],["cumulative_residual",1e6]]);
        rows("audit-ports",r.ports,[["junction"],["domain"],["port"],["cumulative_inward",1e6],["last_mean_flow",1e6],["max_abs_flow",1e6]]);
    }};
}
