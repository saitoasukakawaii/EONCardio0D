import {validateJob,parseStrictJSON,validateModel} from "./phase_inverse_job.js";

export const REPORT_LIMIT=4*1024*1024;
const units={pressure:"mmHg",volume:"mL",flow:"mL/s",transport:"mL"};
const require=(ok,message)=>{if(!ok)throw Error(message);};
const num=x=>typeof x==="number"&&Number.isFinite(x);
const close=(a,b)=>num(a)&&num(b)&&Math.abs(a-b)<=2e-9*(1+Math.max(Math.abs(a),Math.abs(b)));
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function checkRank(rank,n,m){
    if(rank==null)return null;
    require(Number.isInteger(rank.rank)&&rank.rank>=0&&rank.rank<=n&&rank.nullity===n-rank.rank&&
        Array.isArray(rank.singular_values)&&rank.singular_values.length===Math.min(n,m)&&rank.singular_values.every(x=>num(x)&&x>=0)&&
        num(rank.cutoff)&&rank.cutoff>=0&&rank.singular_values.filter(x=>x>rank.cutoff).length===rank.rank,
        "无效原生秩诊断");
    require(rank.full_column_condition===null||(num(rank.full_column_condition)&&rank.full_column_condition>=1),
        "无效原生条件数");
    return {rank:rank.rank,nullity:rank.nullity,singular_values:rank.singular_values.slice(),
        cutoff:rank.cutoff,full_column_condition:rank.full_column_condition};
}
function checkSpread(job,report,coordinates){
    const u=report.local_uncertainty,n=coordinates.length;
    if(u===undefined)return null;
    require(u&&num(u.sigma)&&u.sigma>0&&report.backend!=="eonopt_matrix_free_trust","不支持的局部不确定性报告");
    if(!report.converged){
        require(u.status==="not_converged"&&u.sd_z===null,"未收敛时不得报告标准差");
        return {status:u.status};
    }
    const count=job.observations.filter(o=>o.role==="training").length;
    const data=checkRank(u.data_rank,n,count),augmented=checkRank(u.augmented_rank,n,n);
    require(data&&augmented&&count<=64&&equal(u.penalties,job.variables.map(v=>v.penalty)),"局部秩或惩罚系数不匹配");
    const status=coordinates.some(c=>c.at_bound)?"active_bound":augmented.rank<n?"rank_deficient":"local_gaussian";
    require(u.status===status&&(status==="local_gaussian"?
        Array.isArray(u.sd_z)&&u.sd_z.length===n&&u.sd_z.every(x=>num(x)&&x>0):u.sd_z===null),
        "局部标准差与拟合状态不一致");
    return {status,sigma:u.sigma,data,augmented,sd:u.sd_z};
}
// Pearson r of paired bootstrap coordinates, independent of marginal sorting.
// Scale before centering to keep the sums finite even for very wide bounds.
export function bootstrapCorrelation(samples){
    const columns=samples[0].map((_,j)=>{
        const values=samples.map(row=>row[j]);
        const scale=Math.max(...values.map(Math.abs));
        if(!scale||values.every(v=>v===values[0]))return null;
        const offsets=values.map(v=>v/scale-values[0]/scale);
        const mean=offsets.reduce((s,x)=>s+x,0)/offsets.length;
        const centered=offsets.map(x=>x-mean);
        const norm=Math.hypot(...centered);
        return norm?centered.map(x=>x/norm):null;
    });
    return columns.map((a,i)=>columns.map((b,j)=>{
        if(!a||!b)return null;
        if(i===j)return 1;
        return Math.min(1,Math.max(-1,a.reduce((s,x,k)=>s+x*b[k],0)));
    }));
}
function checkBootstrap(report,spread,coords){
    const b=report.bootstrap;
    if(b===undefined)return null;
    require(b&&spread&&b.method==="parametric_percentile_z"&&coords.length<=16&&
        Number.isInteger(b.requested)&&b.requested>=100&&b.requested<=2000&&
        Number.isInteger(b.seed)&&b.seed>=0&&b.seed<=4294967295&&
        b.sigma===report.local_uncertainty.sigma&&Array.isArray(b.samples)&&b.samples.length<=b.requested,
        "重采样配置无效");
    for(const sample of b.samples){
        require(Array.isArray(sample)&&sample.length===coords.length&&sample.every((x,j)=>
            num(x)&&x>=coords[j].lower&&x<=coords[j].upper),"重采样坐标维数错误或超界");
    }
    const completed=b.samples.length;
    const status=spread.status!=="local_gaussian"?"baseline_unavailable":
        completed===b.requested?"complete":"refit_failed";
    require(status===b.status&&(status!=="baseline_unavailable"||!completed),"重采样状态不一致");
    const info={status,completed,requested:b.requested,seed:b.seed,sigma:b.sigma};
    if(status!=="complete"){
        require(b.intervals===null,"未完成的重采样不能报告区间");
        return info;
    }
    require(Array.isArray(b.intervals)&&b.intervals.length===coords.length,"区间数量不匹配");
    const intervals=coords.map((c,j)=>{
        const col=b.samples.map(row=>row[j]).sort((x,y)=>x-y);
        const quantile=p=>{
            const a=p*(completed-1),i=Math.floor(a),t=a-i;
            return (1-t)*col[i]+t*col[i+1];
        };
        const lower=quantile(.025),median=quantile(.5),upper=quantile(.975);
        const hits=col.filter(x=>x===c.lower||x===c.upper).length,entry=b.intervals[j];
        require(entry&&close(entry.lower,lower)&&close(entry.median,median)&&
            close(entry.upper,upper)&&entry.bound_hits===hits,"区间与重采样坐标不一致："+c.name);
        return {lower,median,upper,bound_hits:hits};
    });
    return {...info,intervals,correlation:bootstrapCorrelation(b.samples)};
}
function fittedModel(job,report){
    const m=report.fitted_model;
    validateModel(m);
    require(m.scheme===job.scheme&&m.inventory_ml===job.inventory_ml&&equal(m.nodes,job.nodes)&&
        m.branches.length===job.branches.length&&m.phases.length===job.phases.length,"拟合模型结构不匹配");
    const transformed=(base,kind,name,phase)=>{
        const i=job.variables.findIndex(v=>v.kind===kind&&v.name===name&&(v.phase==="*"||v.phase===phase));
        if(i<0)return base;
        const delta=job.variables[i].scale*report.coordinates[i];
        return kind==="reference_volume"?base+delta:base*Math.exp(delta);
    };
    for(const b of job.branches){
        const f=m.branches.find(x=>x.name===b.name);
        require(f&&f.from===b.from&&f.to===b.to&&f.forward_only===b.forward_only&&
            close(f.resistance,transformed(b.resistance,"resistance",b.name,"*")),"拟合支路与任务不匹配："+b.name);
    }
    for(const [i,p] of job.phases.entries()){
        const f=m.phases[i];
        require(f.name===p.name&&f.steps===p.steps&&f.duration_s===p.duration_s&&
            equal([...f.open_branches].sort(),[...p.open_branches].sort()),"拟合相位与任务不匹配："+p.name);
        for(const s of p.storage){
            const a=f.storage.find(x=>x.node===s.node);
            require(a&&close(a.compliance,transformed(s.compliance,"compliance",s.node,p.name))&&
                close(a.reference_volume,transformed(s.reference_volume,"reference_volume",s.node,p.name)),
                "拟合储容与任务不匹配："+p.name+"/"+s.node);
        }
    }
}
export function inspectResult(job,report){
    validateJob(job);
    const n=job.variables.length,backend=job.backend??"native_adjoint";
    require(report&&report.schema_version===1&&report.backend===backend,"报告版本或后端不匹配");
    require(typeof report.status==="string"&&typeof report.converged==="boolean"&&
        typeof report.stationary==="boolean"&&report.converged===(report.status==="converged")&&
        (!report.converged||report.stationary),"原生状态不一致");
    require(Array.isArray(report.coordinates)&&report.coordinates.length===n&&
        Array.isArray(report.gradient)&&report.gradient.length===n&&report.gradient.every(num),"坐标或梯度维数不匹配");
    require(num(report.gradient_tolerance)&&report.gradient_tolerance>0&&
        num(report.projected_gradient_inf)&&report.projected_gradient_inf>=0&&
        report.stationary===(report.projected_gradient_inf<=report.gradient_tolerance),"原生驻点状态不一致");
    const coordinates=job.variables.map((v,i)=>{
        const z=report.coordinates[i],g=report.gradient[i];
        require(num(z)&&z>=v.lower&&z<=v.upper,"拟合坐标超界："+v.name);
        const projected=z-Math.max(v.lower,Math.min(v.upper,z-g));
        return {kind:v.kind,name:v.name,phase:v.phase,z,gradient:g,projected,
            lower:v.lower,upper:v.upper,at_bound:z===v.lower||z===v.upper};
    });
    require(close(Math.max(...coordinates.map(c=>Math.abs(c.projected))),report.projected_gradient_inf),
        "独立投影梯度与报告不一致");
    require(Number.isSafeInteger(report.evaluations)&&report.evaluations>0,"无效评估次数");
    require(Array.isArray(report.observations)&&report.observations.length===job.observations.length,"观测数量不匹配");
    const offsets=new Map();let elapsed=0;
    for(const p of job.phases){offsets.set(p.name,{start:elapsed,p});elapsed+=p.duration_s;}
    let loss=0;const groups=new Map();
    const rows=job.observations.map((o,i)=>{
        const a=report.observations[i];
        require(a&&a.id===o.id&&a.role===o.role&&a.target===o.target&&a.weight===o.weight&&
            num(a.predicted)&&close(a.residual,a.predicted-a.target),"观测身份或残差不匹配："+o.id);
        const residual=a.predicted-a.target,weighted=.5*(o.weight*residual)*residual;
        require(num(weighted),"观测误差溢出："+o.id);
        if(o.role==="training")loss+=weighted;
        const key=JSON.stringify([o.role,o.kind,o.name]);
        if(!groups.has(key))groups.set(key,{role:o.role,kind:o.kind,name:o.name,unit:units[o.kind],count:0,bias:0,mae:0,rmse:0,max_abs:0,weighted_half_loss:0});
        const g=groups.get(key);g.count++;g.bias+=residual;g.mae+=Math.abs(residual);g.rmse+=residual*residual;
        g.max_abs=Math.max(g.max_abs,Math.abs(residual));g.weighted_half_loss+=weighted;
        const {start,p}=offsets.get(o.phase);
        return {...o,predicted:a.predicted,residual,unit:units[o.kind],time_s:start+p.duration_s*o.step/p.steps};
    });
    let regularization=0;
    for(const [i,v] of job.variables.entries())if(v.penalty>0){const delta=report.coordinates[i]-v.prior;regularization+=.5*v.penalty*delta*delta;}
    require(close(loss,report.data_loss)&&close(regularization,report.regularization_loss),"独立损失重算不一致");
    for(const g of groups.values()){
        g.bias/=g.count;g.mae/=g.count;g.rmse=Math.sqrt(g.rmse/g.count);
        require([g.bias,g.mae,g.rmse,g.max_abs,g.weighted_half_loss].every(num),"分组指标溢出");
    }
    fittedModel(job,report);
    const rank=checkRank(report.optimizer?.training_data_rank,n,job.observations.filter(o=>o.role==="training").length);
    require(backend!=="eonopt_matrix_free_trust"||rank===null,"矩阵自由报告不得虚构秩");
    const spread=checkSpread(job,report,coordinates);
    return {spread,bootstrap:checkBootstrap(report,spread,coordinates),status:report.status,converged:report.converged,stationary:report.stationary,
        backend,evaluations:report.evaluations,projected_gradient_inf:report.projected_gradient_inf,
        data_loss:loss,regularization_loss:regularization,coordinates,rank,rows,groups:[...groups.values()]};
}
export function parseReport(text){
    return parseStrictJSON(text,REPORT_LIMIT);
}
