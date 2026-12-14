// Strict research subset of the MEDIMG network-bundle v1 contract.
// Retain every radius sample as a native straight/tapered segment; do not
// invent wall thickness, terminal loads or calibrated RCR parameters.
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const exact=(x,keys)=>obj(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const positive=x=>finite(x)&&x>0;
const hash=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
const near=(a,b)=>Math.abs(a-b)<=1e-8*Math.max(Math.abs(a),Math.abs(b),1e-12);
const name=x=>typeof x==="string"&&/^b[0-9]{4}$/.test(x);
const MMHG=133.322387415;
export const NETWORK_BYTES=16*1024*1024;
export async function verifyNetworkFiles(entries,{digest,decode}){
    require(Array.isArray(entries)&&entries.length>=2&&entries.length<=3,"请选择完整的 MEDIMG 网络目录");
    const files=new Map();
    let total=0;
    for(const e of entries){
        require(["manifest.json","network.si.json","cardio0d.json"].includes(e.path)&&!files.has(e.path)&&e.bytes instanceof Uint8Array&&e.bytes.length>0,"未知、重复或空网络文件");
        total+=e.bytes.length;require(total<=NETWORK_BYTES,"网络目录超过16 MiB");files.set(e.path,e.bytes);
    }
    require(files.has("manifest.json")&&files.has("network.si.json"),"缺少原始 manifest 或 network.si.json");
    const m=decode(files.get("manifest.json"));
    require(m?.schema==="eonmedimage.network-bundle"&&m.version===1&&m.native_1d_qualified===false&&obj(m.files),"不支持的 MEDIMG 网络包");
    require(Object.keys(m.files).length===files.size-1&&!Object.hasOwn(m.files,"manifest.json"),"网络文件清单不一致");
    for(const [path,raw] of files)if(path!=="manifest.json")require(hash(m.files[path])&&await digest(raw)===m.files[path],"网络原始文件摘要不一致："+path);
    const network=decode(files.get("network.si.json"));
    require(network?.schema==="eonmedimage.cardio-network"&&network.version===1&&network.units==="SI"&&network.coordinate_system==="LPS"&&network.eoncardio1d_native_import_qualified===false,"不支持的中性网络格式");
    return {network,manifest_sha256:await digest(files.get("manifest.json")),network_sha256:m.files["network.si.json"],native_0d_present:files.has("cardio0d.json")};
}
export function buildMedicalGraph(network,options){
    require(network?.schema==="eonmedimage.cardio-network"&&network.version===1&&network.units==="SI"&&network.coordinate_system==="LPS"&&positive(network.density_kg_m3)&&positive(network.viscosity_pa_s),"无效中性 SI 网络");
    require(exact(options,["inlet_pressure_pa","inlet_R_pa_s_m3","terminal_loads","reference_pressure_pa","target_cell_length_m","settings"]),"明确提供入口、各出口、参考压力、目标单元长度及求解设置");
    require(finite(options.inlet_pressure_pa)&&positive(options.inlet_R_pa_s_m3)&&finite(options.reference_pressure_pa)&&positive(options.target_cell_length_m)&&obj(options.terminal_loads),"无效显式边界条件");
    const settings=options.settings,keys=["hr","duration_s","macro_dt_s","max_0d_dt_s","cfl","initial_pressure_pa","field_stride"];
    require(exact(settings,keys)&&keys.filter(k=>k!=="initial_pressure_pa").every(k=>positive(settings[k]))&&finite(settings.initial_pressure_pa)&&Number.isInteger(settings.field_stride)&&settings.cfl<=1&&settings.max_0d_dt_s<=settings.macro_dt_s&&settings.macro_dt_s<=settings.duration_s&&settings.duration_s/settings.macro_dt_s<=100000,"无效显式瞬态设置或宏步预算");
    const branches=network.branches;
    require(Array.isArray(branches)&&branches.length>=1&&branches.length<=64,"支持1–64条明确树分支");
    const map=new Map(),children=new Map(),leaves=new Set();
    for(const b of branches){
        require(obj(b)&&name(b.id)&&!map.has(b.id)&&(b.parent===null||name(b.parent))&&b.from_node===(b.parent===null?"inlet":b.parent+"_end")&&b.to_node===b.id+"_end","无效分支身份");
        require(["user_assumption","image_derived_estimate"].includes(b.wall_source)&&positive(b.young_pa)&&positive(b.length_m),"缺少明确壁参数来源");
        const s=b.s_m,r=b.radius_m,h=b.wall_thickness_m,points=b.points_m,area=b.area_m2;
        require(Array.isArray(s)&&s.length>=2&&s.length<=257&&[r,h,points,area].every(v=>Array.isArray(v)&&v.length===s.length)&&s[0]===0&&near(s.at(-1),b.length_m),"原始采样数量或长度不一致");
        require(s.every((x,i)=>finite(x)&&(!i||x>s[i-1]))&&r.every(positive)&&h.every(positive)&&area.every((x,i)=>positive(x)&&near(x,Math.PI*r[i]*r[i]))&&points.every(p=>Array.isArray(p)&&p.length===3&&p.every(finite)),"无效半径、截面积、壁厚或中心线");
        require(h.every(v=>near(v,h[0])),"当前原生分段仅支持分支内常壁厚；请显式审核外部降阶，不自动平均");
        for(let i=1;i<s.length;i++)require(near(s[i]-s[i-1],Math.hypot(...points[i].map((v,j)=>v-points[i-1][j]))),"弧长与中心线坐标不一致");
        map.set(b.id,b);children.set(b.id,[]);
        if(b.outlet_tag!==null){
            const tag=b.outlet_tag;require(Number.isInteger(tag)&&(tag===2||tag>=100&&tag<=2147483647)&&!leaves.has(String(tag)),"无效或重复出口标签");
            leaves.add(String(tag));
        }
    }
    const roots=branches.filter(b=>b.parent===null);
    require(roots.length===1&&roots[0].id===network.root,"原始根分支不一致");
    for(const b of branches)if(b.parent!==null){
        require(map.has(b.parent)&&b.parent!==b.id,"缺失父分支");
        const p=map.get(b.parent);
        require(b.points_m[0].every((x,i)=>near(x,p.points_m.at(-1)[i])),"父子分支端点不一致");
        children.get(b.parent).push(b.id);
    }
    for(const b of branches){
        const c=children.get(b.id);
        require(c.length<=2&&(c.length===0)===(b.outlet_tag!==null),"仅支持明确出口的二叉树；不自动重构分叉");
    }
    const seen=new Set();
    function visit(id){require(!seen.has(id),"网络存在循环");seen.add(id);for(const child of children.get(id))visit(child);}
    visit(network.root);require(seen.size===branches.length,"网络不连通");
    require(Object.keys(options.terminal_loads).length===leaves.size&&[...leaves].every(k=>{
        const l=options.terminal_loads[k];return exact(l,["R_pa_s_m3","distal_pressure_pa"])&&positive(l.R_pa_s_m3)&&finite(l.distal_pressure_pa);
    }),"每个原始出口需要明确终端阻力和远端压力");
    const nodes=[],edges=[],segments=[],ends=new Map();
    let totalCells=0;
    function add(id,type,params){const i=nodes.length;require(i<256,"原生模块容量超限；请在外部显式降阶");nodes.push({id,type,params,x:30+i%8*195,y:30+Math.floor(i/8)*110});}
    function link(a,pa,b,pb){edges.push({a:{node:a,port:pa},b:{node:b,port:pb}});}
    function resistance(R){const v=R*1e-6/MMHG;require(positive(v),"阻力单位换算溢出");return v;}
    add("med_inlet","Pressure",{P:options.inlet_pressure_pa/MMHG});
    add("med_inlet_R","R",{R:resistance(options.inlet_R_pa_s_m3)});
    link("med_inlet","p","med_inlet_R","in");
    for(const b of branches){
        const ids=[];
        for(let i=1;i<b.s_m.length;i++){
            const L=b.s_m[i]-b.s_m[i-1],M=Math.max(2,Math.ceil(L/options.target_cell_length_m)),Rp=b.radius_m[i-1],Rd=b.radius_m[i],id=b.id+"_s"+i;
            require(Number.isInteger(M)&&M<=4000,"单段原生单元数超限");
            totalCells+=M;require(totalCells<=20000,"总原生单元预算超限");
            const params={L,M,E:b.young_pa,h0:b.wall_thickness_m[i-1],Pd:options.reference_pressure_pa};
            if(Rp===Rd)add(id,"Vessel1D",{...params,R0:Rp});
            else add(id,"TaperedVessel1D",{...params,Rp,Rd});
            segments.push({branch_id:b.id,native_id:id,s0_m:b.s_m[i-1],s1_m:b.s_m[i],radius_start_m:Rp,radius_end_m:Rd,wall_thickness_m:params.h0,wall_source:b.wall_source,cells:M});
            if(ids.length)link(ids.at(-1),"out",id,"in");
            ids.push(id);
        }
        ends.set(b.id,{first:ids[0],last:ids.at(-1)});
    }
    link("med_inlet_R","out",ends.get(network.root).first,"in");
    for(const b of branches){
        const end=ends.get(b.id).last,c=children.get(b.id);
        if(c.length===1)link(end,"out",ends.get(c[0]).first,"in");
        else if(c.length===2){
            const fork=b.id+"_fork";add(fork,"Junction",{P_pa:settings.initial_pressure_pa});link(end,"out",fork,"p");
            for(const child of c)link(fork,"p",ends.get(child).first,"in");
        }else{
            const l=options.terminal_loads[String(b.outlet_tag)],rid=b.id+"_terminal",pid=b.id+"_distal";
            add(rid,"R",{R:resistance(l.R_pa_s_m3)});add(pid,"Pressure",{P:l.distal_pressure_pa/MMHG});
            link(end,"out",rid,"in");link(rid,"out",pid,"p");
        }
    }
    require(totalCells*Math.ceil(settings.duration_s/settings.macro_dt_s/settings.field_stride)<=2000000,"原生场输出预算超限");
    const graph={version:2,settings:{...settings,rho:network.density_kg_m3,mu:network.viscosity_pa_s,integrator:"backward_euler"},nodes,edges};
    return {graph,segments,total_cells:totalCells,scope:"reviewed native candidate: piecewise straight/tapered arterial segments, constant wall thickness per branch, explicit R/pressure boundaries; no RCR inference or patient validation"};
}
