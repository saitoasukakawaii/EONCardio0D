// Offline editor contract; native solver remains authoritative.
const BACKENDS=["native_adjoint","eonopt_pattern","eonopt_trust","eonopt_matrix_free_trust"];
const OPTION_KEYS={"native_adjoint":["gradient_tolerance","max_iterations","max_evaluations","max_backtracks"],"eonopt_pattern":["gradient_tolerance","max_evaluations","initial_step","step_tolerance"],"eonopt_trust":["gradient_tolerance","max_iterations","max_evaluations","max_actions","max_cg_iterations","cg_relative_tolerance","initial_radius","min_radius","max_radius","accept_ratio"],"eonopt_matrix_free_trust":["gradient_tolerance","max_iterations","max_evaluations","max_actions","max_cg_iterations","cg_relative_tolerance","initial_radius","min_radius","max_radius","accept_ratio"]};
const LIMIT=1024*1024;
function require(ok,message){if(!ok)throw Error(message);}

function bytes(s){let n=0;for(const ch of s){const c=ch.codePointAt(0);require(c<0xd800||c>0xdfff,"无效 Unicode 字符");n+=c<128?1:c<2048?2:c<65536?3:4;}return n;}

function parseStrictJSON(text,maxBytes=LIMIT){
    require(typeof text==="string"&&bytes(text)<=maxBytes,"JSON 文件超过大小限制");
    let i=0;const ws=()=>{while(i<text.length&&" \r\n\t".includes(text[i]))i++;};
    const string=()=>{const re=/"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;re.lastIndex=i;const m=re.exec(text);require(m,"无效 JSON 字符串");i=re.lastIndex;const s=JSON.parse(m[0]);bytes(s);return s;};
    function value(depth){
        require(depth<=32,"JSON 嵌套过深");ws();const c=text[i];
        if(c==="{"){
            i++;ws();const result=Object.create(null),seen=new Set();if(text[i]==="}"){i++;return result;}
            while(true){ws();const k=string();require(!seen.has(k),"重复 JSON 键："+k);seen.add(k);ws();require(text[i++]===":","缺少冒号");result[k]=value(depth+1);ws();const sep=text[i++];if(sep==="}")return result;require(sep===",","无效对象分隔符");}
        }
        if(c==="["){
            i++;ws();const result=[];if(text[i]==="]"){i++;return result;}
            while(true){result.push(value(depth+1));ws();const sep=text[i++];if(sep==="]")return result;require(sep===",","无效数组分隔符");}
        }
        if(c==='"')return string();
        const re=/(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/y;re.lastIndex=i;const m=re.exec(text);require(m,"无效 JSON 值");i=re.lastIndex;const v=JSON.parse(m[0]);require(typeof v!=="number"||Number.isFinite(v),"非有限 JSON 数值");return v;
    }
    const out=value(0);ws();require(i===text.length,"JSON 包含尾随内容");return out;
}

function object(x){return x!==null&&typeof x==="object"&&!Array.isArray(x);}

function fields(x,required,optional,label){
    require(object(x),label+"：需要对象");
    require(required.every(k=>Object.hasOwn(x,k)),label+"：缺少必要字段");
    require(Object.keys(x).every(k=>required.includes(k)||optional.includes(k)),label+"：未知字段");
}

function sequence(x,min,max,label){require(Array.isArray(x)&&x.length>=min&&x.length<=max,label+"：数量超出限制 "+min+"–"+max);}

function labelName(x,label){require(typeof x==="string"&&x.length>0&&!x.includes("\0")&&bytes(x)<=128,label+"：无效名称");return x;}

function finite(x,label){require(typeof x==="number"&&Number.isFinite(x),label+"：需要有限数值");return x;}

function positive(x,label){finite(x,label);require(x>0&&Number.isFinite(1/x),label+"：必须为正且倒数有限");return x;}

function boundedInt(x,lo,hi,label){require(Number.isSafeInteger(x)&&x>=lo&&x<=hi,label+"：需要整数 "+lo+"–"+hi);return x;}

function unique(values,label){require(new Set(values).size===values.length,label+"：名称重复");}

function validateModel(m){
    fields(m,["inventory_ml","scheme","nodes","branches","phases"],[],"模型");
    positive(m.inventory_ml,"总容积");require(["backward_euler","trapezoidal"].includes(m.scheme),"无效积分格式");
    sequence(m.nodes,2,32,"节点");m.nodes.forEach(x=>labelName(x,"节点"));unique(m.nodes,"节点");
    const nodes=new Set(m.nodes);
    sequence(m.branches,1,256,"支路");const branches=new Set();
    for(const b of m.branches){fields(b,["name","from","to","resistance","forward_only"],[],"支路");labelName(b.name,"支路");require(!branches.has(b.name),"支路重名");branches.add(b.name);require(nodes.has(b.from)&&nodes.has(b.to)&&b.from!==b.to,"支路端点无效");positive(b.resistance,"阻力");require(typeof b.forward_only==="boolean","forward_only 必须为布尔值");}
    sequence(m.phases,1,32,"相位");const phases=new Map();let sampleCount=0,period=0;
    for(const p of m.phases){fields(p,["name","duration_s","steps","storage","open_branches"],[],"相位");labelName(p.name,"相位");require(p.name!=="*"&&!phases.has(p.name),"相位名称重复或保留");phases.set(p.name,p);period+=positive(p.duration_s,"相位时长");sampleCount+=boundedInt(p.steps,1,20000,"步数")+1;
        sequence(p.storage,nodes.size,nodes.size,"储容");const used=new Set();for(const s of p.storage){fields(s,["node","compliance","reference_volume"],[],"储容");require(nodes.has(s.node)&&!used.has(s.node),"储容节点重复或不存在");used.add(s.node);positive(s.compliance,"顺应性");finite(s.reference_volume,"参考容积");}
        sequence(p.open_branches,0,branches.size,"开放支路");unique(p.open_branches,"开放支路");require(p.open_branches.every(x=>branches.has(x)),"开放支路不存在");
    }
    require(Number.isFinite(period)&&sampleCount<=20000&&sampleCount*2*(nodes.size+branches.size)<=2000000,"相位轨迹超出工作预算");
    return {nodes,branches,phases,sampleCount};
}

function validateOptions(backend,options){
    fields(options,[],OPTION_KEYS[backend],"优化选项");
    const caps={max_iterations:1000,max_evaluations:4096,max_backtracks:64,max_actions:50000,max_cg_iterations:128};
    for(const [k,v] of Object.entries(options)){if(Object.hasOwn(caps,k))boundedInt(v,1,caps[k],k);else positive(v,k);}
    if(backend==="eonopt_pattern"){const initial=options.initial_step??.25,tolerance=options.step_tolerance??1e-8;require(tolerance<initial&&initial<=1,"模式搜索要求 0 < step_tolerance < initial_step ≤ 1");}
    if(backend.includes("trust")){const min=options.min_radius??1e-12,initial=options.initial_radius??.25,max=options.max_radius??10;require(min<=initial&&initial<=max,"信赖域半径顺序错误");require((options.cg_relative_tolerance??.1)<1&&(options.accept_ratio??.1)<.25,"信赖域相对容差或接受比率超限");}
}

function modelOf(job){return Object.fromEntries(["inventory_ml","scheme","nodes","branches","phases"].map(k=>[k,job[k]]));}

function validateJob(job){
    fields(job,["schema_version","inventory_ml","scheme","nodes","branches","phases","variables","observations"],["backend","options"],"反演任务");
    require(job.schema_version===1,"不支持的任务版本");
    const backend=Object.hasOwn(job,"backend")?job.backend:"native_adjoint";require(BACKENDS.includes(backend),"未知反演后端");
    const {nodes,branches,phases,sampleCount}=validateModel(modelOf(job));
    sequence(job.variables,1,64,"反演变量");
    const variableKeys=["kind","name","phase","scale","lower","upper","initial","prior","penalty"];
    const previous=[];
    for(const v of job.variables){fields(v,variableKeys,[],"变量");require(["resistance","compliance","reference_volume"].includes(v.kind),"未知参数类型");
        require((v.kind==="resistance"?branches:nodes).has(v.name),"变量目标不存在");
        require(v.phase==="*"||(v.kind!=="resistance"&&phases.has(v.phase)),"变量相位无效；阻力必须全局");
        positive(v.scale,"坐标尺度");for(const k of ["lower","upper","initial","prior","penalty"])finite(v[k],k);
        require(v.lower<v.upper&&v.initial>=v.lower&&v.initial<=v.upper&&v.penalty>=0,"变量边界、初值或先验惩罚无效");
        require(!previous.some(w=>w.kind===v.kind&&w.name===v.name&&(w.phase===v.phase||w.phase==="*"||v.phase==="*")),"重叠反演坐标");previous.push(v);
        const bases=v.kind==="resistance"?[job.branches.find(b=>b.name===v.name).resistance]:
            job.phases.filter(p=>v.phase==="*"||p.name===v.phase).map(p=>p.storage.find(s=>s.node===v.name)[v.kind==="compliance"?"compliance":"reference_volume"]);
        for(const z of [v.lower,v.upper]){const q=finite(v.scale*z,"坐标变换");for(const base of bases){const transformed=v.kind==="reference_volume"?base+q:base*Math.exp(q);if(v.kind==="reference_volume")finite(transformed,"变换后参考容积");else positive(transformed,"变换后物理参数");}}
    }
    sequence(job.observations,1,backend==="eonopt_matrix_free_trust"?4096:256,"观测");
    const ids=new Set();let training=0,holdout=0,positiveTraining=false;
    for(const o of job.observations){fields(o,["id","phase","step","kind","name","target","weight","role"],[],"观测");labelName(o.id,"观测 ID");require(!ids.has(o.id),"观测 ID 重复");ids.add(o.id);
        require(phases.has(o.phase),"观测相位不存在");boundedInt(o.step,0,phases.get(o.phase).steps,"观测步");
        require(["volume","pressure","flow","transport"].includes(o.kind),"未知观测类型");require((["volume","pressure"].includes(o.kind)?nodes:branches).has(o.name),"观测目标不存在");finite(o.target,"目标值");finite(o.weight,"权重");require(o.weight>=0,"权重不能为负");
        require(["training","holdout"].includes(o.role),"未知观测角色");if(o.role==="training"){training++;positiveTraining ||= o.weight>0;}else holdout++;
    }
    require(positiveTraining,"至少一条正权重训练观测；留出观测不参与拟合");if(backend==="eonopt_trust")require(training<=16,"显式信赖域最多 16 条训练观测");
    const work=(nodes.size+branches.size)*job.variables.length;
    require(sampleCount*work<=50000000,"伴随轨迹超出工作预算");
    if(backend==="eonopt_trust")require(sampleCount*work*training<=50000000,"显式观测伴随超出工作预算");
    if(backend==="eonopt_matrix_free_trust")require(training*work<=50000000,"矩阵自由观测超出工作预算");
    validateOptions(backend,Object.hasOwn(job,"options")?job.options:{});
    const serialized=JSON.stringify(job);require(bytes(serialized)+1<=LIMIT,"导出任务超过 1 MiB");
    return {backend,training,holdout,variables:job.variables.length,samples:sampleCount,bytes:bytes(serialized)};
}

function exportJob(job){validateJob(job);return JSON.stringify(job)+"\n";}

function switchBackend(job,backend,allowDrop=false){
    require(BACKENDS.includes(backend),"未知后端");const options=job.options??{};
    const dropped=Object.keys(options).filter(k=>!OPTION_KEYS[backend].includes(k));
    require(allowDrop||!dropped.length,"切换后端需要明确移除选项："+dropped.join(", "));
    return {...job,backend,options:Object.fromEntries(Object.entries(options).filter(([k])=>OPTION_KEYS[backend].includes(k)))};
}

function exampleJob(){return {schema_version:1,backend:"native_adjoint",inventory_ml:20,scheme:"trapezoidal",nodes:["a","b"],branches:[{name:"ab",from:"a",to:"b",resistance:2,forward_only:false}],phases:[{name:"rest",duration_s:1,steps:40,storage:[{node:"a",compliance:2,reference_volume:0},{node:"b",compliance:3,reference_volume:0}],open_branches:["ab"]}],variables:[{kind:"compliance",name:"a",phase:"*",scale:1,lower:-.7,upper:.7,initial:0,prior:0,penalty:0}],observations:[{id:"fit_pressure",phase:"rest",step:0,kind:"pressure",name:"a",target:20/6,weight:1,role:"training"},{id:"check_volume",phase:"rest",step:40,kind:"volume",name:"a",target:10,weight:1,role:"holdout"}],options:{}};}

function parseJob(text){const job=parseStrictJSON(text);validateJob(job);return job;}
export {BACKENDS,OPTION_KEYS,LIMIT,parseStrictJSON,validateModel,modelOf,validateJob,exportJob,switchBackend,exampleJob,parseJob};
