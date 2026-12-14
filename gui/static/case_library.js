// Curated, read-only template metadata. A model is never promoted to a
// literature reproduction merely because it compiles or passes conservation.
const revision="be54ad768ef8e9fbf027c253bf4fe74c5f212427";
const root="https://github.com/saitoasukakawaii/EONCardioCoupling/blob/"+revision+"/";
const fixture=(id,native,title,description,tags,mode,nodes,edges)=>({
    id,native,kind:"synthetic",title,description,tags,mode,nodes,edges,
    file:"multiscale-"+id+".json",source:root+"examples/multiscale/"+native+".eon",
    protocol:root+"docs/"+(mode==="periodic"?"multiscale-periodic.md":"multiscale-gui.md"),
    provenance:"固定原生源码 "+revision.slice(0,8)+"；回归模板，不是文献复现。"
});
export const caseLibrary=Object.freeze([
    fixture("example","artery","单段弹性动脉","两端显式 0D 阻力与 1D 动脉；检查端口交换、时间推进及 P/Q/A。",["开环","动脉","接口守恒"],"transient",5,4),
    fixture("bifurcation","bifurcation","分叉血管与 RCR","渐缩与分叉血管、末端集总阻抗；用于混合拓扑和收支检查。",["分叉","RCR","渐缩"],"transient",10,9),
    fixture("closed_loop","closed_loop","四腔心闭环 · 短瞬态","四腔心、动脉及静脉的短窗口测试，不代表心动周期收敛。",["闭环","四腔心","静脉"],"transient",24,24),
    fixture("direct_storage","direct_storage","直接储血–动脉耦合","顺应性储血节点直接向 1D 血管提供压力约束，不插入虚构阻力。",["储血","直接耦合"],"transient",4,3),
    fixture("imported_tree","imported_tree","封装 1D 血管树","原生串联血管树及明确外部端点；用于参数编辑、展开与映射回归。",["血管树","封装"],"transient",5,4),
    fixture("two_beat_closed_loop","two_beat_closed_loop","四腔心闭环 · 两完整心搏","固定 1.6 s 的两拍数值检查；完成并不等于达到周期稳态。",["闭环","两拍","库存"],"transient",24,24),
    fixture("periodic_closed_loop","periodic_closed_loop","四腔心 · 周期收敛","同相位全状态比较，最终是否收敛以本次原生计算收据为准。",["闭环","周期收敛"],"periodic",24,24),
    {
        id:"boileau2015",kind:"literature_pending",title:"Boileau 等（2015）· 1D 基准",
        description:"原作者公开基准数据是候选验证来源；需取得原始几何、材料、边界和波形后，确认当前混合接口能表达该算例。尚无可加载的 EON 混合复现。",
        tags:["文献候选","1D","待原始数据"],mode:null,
        source:"https://doi.org/10.1002/cnm.2732",dataset:"https://doi.org/10.6084/m9.figshare.1586944",
        protocol:root+"docs/literature-validation.md",provenance:"原生仓库文献验证协议已记录 DOI；缺少已验收的可运行混合模型与原始波形证据。"
    }
]);
export function filterCases(query="",kind="all"){
    const terms=String(query).trim().toLowerCase().split(/\s+/).filter(Boolean);
    return caseLibrary.filter(c=>(kind==="all"||c.kind===kind)&&terms.every(t=>[c.id,c.title,c.description,...c.tags].join(" ").toLowerCase().includes(t)));
}
export function caseById(id){return caseLibrary.find(c=>c.id===id)??null;}
export function createCaseLibrary({load,isLocked}){
    const $=id=>document.getElementById(id),dialog=$("case-library"),list=$("case-list");
    let loading=false;
    const make=(tag,s)=>{const e=document.createElement(tag);if(s!==undefined)e.textContent=s;return e;};
    const link=(href,label)=>{const a=make("a",label);a.href=href;a.target="_blank";a.rel="noopener noreferrer";return a;};
    function render(){
        list.replaceChildren();
        const entries=filterCases($("case-search").value,$("case-kind").value);
        $("case-count").textContent=entries.length+" 个算例 / 候选";
        if(!entries.length)list.append(make("p","没有符合筛选条件的算例。"));
        for(const c of entries){
            const row=make("article");row.className="case-entry";row.dataset.caseId=c.id;
            const head=make("div");head.className="case-head";head.append(make("strong",c.title),make("span",c.kind==="synthetic"?"数值回归模板":"文献候选 · 未复现"));row.append(head);
            row.append(make("p",c.description));
            const meta=make("p",c.tags.join(" · ")+(c.file?" · "+c.nodes+" 模块 / "+c.edges+" 连线 · "+(c.mode==="periodic"?"周期":"瞬态"):""));meta.className="case-meta";row.append(meta);
            row.append(make("p",c.provenance));
            const actions=make("div");actions.className="case-actions";
            actions.append(link(c.source,c.kind==="synthetic"?"原生算例":"论文 DOI"),link(c.protocol,"验证范围"));
            if(c.dataset)actions.append(link(c.dataset,"数据集 DOI"));
            const b=make("button",c.file?"载入模板":"待原始数据，暂不可载入");b.type="button";b.disabled=loading||isLocked()||!c.file;b.dataset.loadCase=c.id;
            b.onclick=async()=>{
                if(loading||isLocked()||!c.file)return;
                loading=true;render();$("case-status").textContent="正在读取本地模板…";
                try{await load(c);dialog.close();}
                catch(e){$("case-status").textContent=e.message;}
                finally{loading=false;render();}
            };
            actions.append(b);row.append(actions);list.append(row);
        }
    }
    $("case-library-open").onclick=()=>{
        if(isLocked()||loading)return;
        $("case-status").textContent="";render();dialog.showModal();
    };
    $("case-library-close").onclick=()=>{if(!loading)dialog.close();};
    dialog.addEventListener("cancel",e=>{if(loading)e.preventDefault();});
    $("case-search").oninput=render;$("case-kind").onchange=render;
    return {render};
}
