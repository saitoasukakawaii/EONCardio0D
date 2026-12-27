import {beginRun,logEvent} from "./run_logs.js";
import {takeProject} from "./home_router.js";
import {groups,labels,badge,icon,esc,card,nameOf} from './icons.js';
import {fromConfig,toConfig,issues,updateNode} from './model.js';
import {layout} from './layout.js';
import {addModule,byId,clone,empty,restore,serialize} from './project.js';
import {createCanvas} from './canvas.js';
import {layerInfo,mechanical,slotName} from './channels.js';
import {renderInspector} from './inspector.js';
import {renderBoundaries} from './boundary_editor.js';
import {editBinding} from './periodic_boundaries.js';
import {renderResults} from './results.js';
import {feedbackNodes,visualNodes,visualById,isController,addFeedback,removeFeedbackRefs,feedbackIssues,bindingsFor,connectControl,setFeedbackData,inspectFeedback,placeFeedbackBelow} from './feedback.js';

const $ = id => document.getElementById(id);
const exampleNames = {
  periodic_rcr:'脉动边界 · 三元 Windkessel', uniform_vessel:'几何参数 · 等径血管',
  flow_transfer:'流量源 · 双储腔回路',
  cabg_75:'冠脉三层 · 75% 缩径（条件重建）',
  sharma:'Sharma · 四腔心闭环', sharma_sinus_fit:'Sharma · 窦压校准对照', mixed:'混合血管闭环', mixed_r:'混合血管闭环 · R',
  mynard:'Mynard · 四腔耦合',
  shi_hose_2009:'Shi & Hose · Physiome',
  regazzoni:'Regazzoni · svZeroDSolver',
  cvsim6:'CVSim · 六分室静息', joint_sharma:'Sharma · 联合拟合（探索）',
  ks_simple:'KS · 简化模型', ks_full:'KS · 房室耦合',
  ph4:'Lechuga · #4 Pre-cap', ph11:'Lechuga · #11 Ipc-PH',
  ph20:'Lechuga · #20 Cpc-PH', ph23:'Lechuga · #23 No PH',
  liang_biv:'Liang · 双心室', liang_fontan:'Liang · Fontan'
};
const titles = new Map();
const cache = 'eon-cardio0d-project-v1';
const past = [], future = [];
let graph = empty(), selected = null, edge = null, settings = false;
let timer, problems = [], result = null, cleanup, running = false, version = 0;
const fields = $('fields');
for (const el of document.querySelectorAll('[data-icon]'))
  el.innerHTML = icon(el.dataset.icon, el.parentNode.id==='brand'?26:16);

function toast(message) {
  clearTimeout(timer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  timer = setTimeout(() => $('toast').hidden = true,4300);
}
async function api(path,payload) {
  const res = await fetch('/api/'+path,payload ? {
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)
  } : {});
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || '本机服务请求失败');
  return body;
}

const canvas = createCanvas($('canvas'),{
  select,add,error:toast,
  zoom:p => $('percent').textContent = p+'%',
  move(id,x,y) {
    const n = visualById(graph,id);
    if (!n || (n.x===x && n.y===y)) return;
    checkpoint();
    Object.assign(n,{x,y});
    status();
  },
  connect(e) {
    checkpoint();
    graph.edges.push(e);
    refresh(null);
  },
  control(a,b) {
    const draft=clone(graph);
    try {connectControl(draft,a,b);checkpoint();graph=draft;refresh(null);}
    catch(error){toast(error.message);}
  }
});

function palette() {
  const filter = document.querySelector('#search input').value.toLowerCase().trim();
  $('palette').replaceChildren();
  for (const [group,...types] of groups) {
    const list = document.createElement('details');
    list.open = true;
    list.innerHTML = `<summary>${icon('down',13)}${group}</summary>`;
    for (const type of types) {
      if (!(type+group+labels[type]).toLowerCase().includes(filter)) continue;
      const button = document.createElement('button');
      button.className = 'item';
      button.dataset.type = type;
      button.draggable = true;
      button.title = `${labels[type]} · ${type}，拖放或点击添加`;
      const short = ['R','C','RL','RC','RCL','RCR'].includes(type);
      button.innerHTML = `${badge(type)}${labels[type]}<span class="spacer"></span>${short?'<small>'+type+'</small>':''}${icon('grip',14)}`;
      button.ondragstart = e => {
        e.dataTransfer.setData('application/x-eon',type);
        e.dataTransfer.effectAllowed = 'copy';
      };
      button.onclick = () => add(type);
      list.append(button);
    }
    if (list.childElementCount>1) $('palette').append(list);
  }
  if (!$('palette').childElementCount) $('palette').innerHTML = '<p class="hint">未找到模块</p>';
}
document.querySelector('#search input').oninput = palette;
palette();

function setLayer(channel,on) {
  $('show-'+channel).setAttribute('aria-pressed',String(on));
  canvas.show(channel,on);
}
for (const channel of ['mechanical','period']) {
  const button = $('show-'+channel);
  button.onclick = () => setLayer(channel,button.getAttribute('aria-pressed')!=='true');
}

function status() {
  $('undo').disabled = !past.length;
  $('redo').disabled = !future.length;
  $('title').textContent = titles.get(graph.settings.title) || graph.settings.title || '未命名模型';
  $('examples').title = graph.settings.title || '切换内置算例';
  const {blood,links,pairs,groups,mechanisms,chambers} = layerInfo(graph);
  const feedback=feedbackNodes(graph);
  document.querySelector('#guide .control-legend').hidden=!feedback.length;
  const driven=new Map();
  for (const wave of graph.boundaries??[]) {
    const title={flow:'供流',pressure:'压力',injection:'注入',reference:'参考压',transfer:'输运'}[wave.kind];
    driven.set(wave.id,[...(driven.get(wave.id)??[]),title]);
  }
  for (const n of graph.nodes) {
    const item=$('node-'+n.id);
    if (item && driven.has(n.id)) item.dataset.drive=driven.get(n.id).join(' + ')+'波形';
    else if (item) delete item.dataset.drive;
  }
  $('counts').textContent = `${graph.nodes.length} 个模块　${blood} 条血流线`+(links?` · ${links} 条力学线`:'')+(feedback.length?` · ${feedback.length} 个反馈`:'');
  $('show-mechanical').disabled = !mechanisms;
  $('show-mechanical').title = mechanisms ? '点击显隐力学线和菱形端口。双向虚线不输送血液。' :
    '添加房室耦合或四腔耦合模块，即可连接心腔的力学端口。';
  $('pair-count').textContent = (pairs ? ` · ${pairs} 对` : '') + (groups ? ` · ${groups} 组` : '');
  const hr = graph.settings.hr;
  $('show-period').disabled = chambers<2;
  $('show-period').title = chambers<2 ? '两个或更多心腔可显示共用周期' :
    `${chambers} 个心腔共用心率，激活相位可不同。点击显隐周期线。`;
  $('period-label').textContent = chambers>=2 && hr>0 && Number.isFinite(60/hr) ?
    ` · ${Number((60/hr).toPrecision(4))} s` : '';
  $('empty').hidden = !!visualNodes(graph).length;
  problems = [...issues(graph),...feedbackIssues(graph)];
  if (graph.boundaries?.length && feedback.length) problems.push('反馈瞬态求解器尚不支持周期边界。请移除反馈或波形。');
  $('status').classList.toggle('warning',!!problems.length);
  $('status').innerHTML = problems.length ?
    icon('warn',14)+problems.length+' 项待检查' : icon('check',14)+'模型检查通过';
  $('warnings').innerHTML = problems.length ?
    '<strong>模型检查</strong>'+problems.map(p => '<p>'+esc(p)+'</p>').join('') :
    '<p>模块参数、端口与网络连通性检查通过。运行仿真后可查看周期收敛情况。</p>';
  try {localStorage.setItem(cache,serialize(graph));}
  catch {toast('浏览器暂存不可用，请保存 .eon 工程');}
}

function inspect(reset=true) {
  const active = selected && visualById(graph,selected);
  $('params').classList.toggle('active',!settings);
  $('settings').classList.toggle('active',settings);
  $('actions').hidden = settings || (!active && !edge);
  $('copy').hidden = !active;
  $('delete').querySelector('span').textContent = edge?'删除连线':'删除';
  const scroll = reset ? 0 : fields.scrollTop;
  if (!settings&&isController(active)) {
    inspectFeedback(fields,graph,active,next=>{
      checkpoint();setFeedbackData(graph,active.id,next);refresh(active.id);
    },key=>{checkpoint();active[key]=null;refresh(active.id);});
  } else if (settings || active) {
    const editSettings = settings;
    renderInspector(fields,graph,editSettings?null:selected,(next,structureChanged) => {
      const before = editSettings ? graph.settings : active.data;
      if (JSON.stringify(before)===JSON.stringify(next)) return;
      checkpoint();
      if (editSettings) graph.settings = next;
      else updateNode(graph,active,next);
      invalidate();
      status();
      // Preserve the clicked node and the next field's focus during blur.
      if (!editSettings) {
        const tile = $('node-'+active.id).querySelector('.drawflow_content_node');
        tile.innerHTML = card(next,active.displayName);
        canvas.syncControlPorts(active.id);
      }
      // Keep input elements stable across ordinary scalar changes, even on
      // blur. Restore focus to the selector that changed the control set.
      if (structureChanged) {
        inspect(false);
        fields.querySelector('[name="'+structureChanged+'"]')?.focus({preventScroll:true});
      }
    });
    if(!editSettings){
      renderBoundaries(fields,graph,active,(kind,samples)=>{
        checkpoint();
        editBinding(graph,active.id,kind,samples);
        invalidate();
        status();
        inspect(false);
        fields.querySelector('[data-boundary="'+kind+'"]')?.focus({preventScroll:true});
      });
      const label=document.createElement('label'), input=document.createElement('input');
      label.className='display-alias';
      label.textContent='显示名称';
      input.maxLength=80;input.id='display-name';input.value=active.displayName||'';
      input.placeholder=nameOf(active.data);
      label.title='可输入中文。留空恢复默认名称。只保存到 .eon 工程，不影响求解标识或连线。';
      label.append(input);
      fields.querySelector('.in-heading-row').after(label);
      input.onchange=event=>{
        event.stopPropagation();
        const value=input.value.trim();
        if(value===(active.displayName||''))return;
        checkpoint();
        if(value)active.displayName=value;else delete active.displayName;
        fields.querySelector('.in-heading-row strong').textContent=value||nameOf(active.data);
        $('node-'+active.id).querySelector('.drawflow_content_node').innerHTML=card(active.data,value);
        status();
      };
    }
  } else {
    const target = edge && byId(graph,edge.to).data;
    const coupling = edge && mechanical(target.type);
    const msg = edge ? `${byId(graph,edge.from).data.name} ${coupling?'⇄':'→'} ${target.name}` :
      '在画布上选择模块，即可查看和修改参数。';
    fields.innerHTML = '<div class="hint">'+esc(msg)+(coupling ?
      `<p>力学耦合 · ${slotName(edge.port,target.type)}端</p>双向虚线表示心腔相互作用，血流仍经瓣膜。` : '')+'</div>';
  }
  fields.scrollTop = scroll;
}
function select(id,wire=null) {
  selected = id;
  edge = wire;
  settings = false;
  inspect();
}
function checkpoint() {
  $('toast').hidden = true;
  past.push({graph:clone(graph),selected});
  if (past.length>70) past.shift();
  future.length = 0;
}
function restoreHistory(stack,other) {
  if (!stack.length) return;
  other.push({graph:clone(graph),selected});
  const state = stack.pop();
  graph = state.graph;
  refresh(state.selected,true);
}
function refresh(id,fit=false,changed=true) {
  if (changed) invalidate();
  canvas.draw(graph,id);
  select(id);
  if (!visualNodes(graph).length) {settings=true;inspect();}
  $('warnings').hidden = true;
  status();
  if (fit) canvas.fit();
}
function replace(g,remember=true) {
  if (remember) checkpoint();
  graph = g;
  const chambers = g.nodes.filter(n=>n.data.type==='Chamber');
  const focus = g.nodes.find(n=>n.data.type==='Stenosis') ||
    chambers.find(n=>n.data.name==='LV') || chambers.find(n=>n.data.name==='RV') ||
    g.nodes.find(n=>n.data.type==='FlowSource');
  refresh((focus || visualNodes(g)[0])?.id ?? null,true);
}
function add(type,point,original=null) {
  if (!Object.prototype.hasOwnProperty.call(labels,type)) return;
  const copy = clone(graph);
  try {
    const pos = point || canvas.point();
    const id = type==='Feedback'?addFeedback(copy,pos,original):addModule(copy,type,pos,original);
    if (original) for (const w of graph.boundaries??[])
      if (w.id===selected) editBinding(copy,id,w.kind,w.samples);
    checkpoint();
    graph = copy;
    if (mechanical(type)) setLayer('mechanical',true);
    refresh(id,!point || type==='Heart' || visualById(graph,id).y!==pos.y);
  } catch(error) {toast(error.message);}
}
function remove() {
  if (edge) {
    checkpoint();
    graph.edges = graph.edges.filter(e => e.from!==edge.from || e.to!==edge.to || e.port!==edge.port);
  } else if (selected) {
    checkpoint();
    removeFeedbackRefs(graph,selected);
    if (graph.boundaries) {
      graph.boundaries=graph.boundaries.filter(w=>w.id!==selected);
      if (!graph.boundaries.length) delete graph.boundaries;
    }
    graph.nodes = graph.nodes.filter(n=>n.id!==selected);
    graph.edges = graph.edges.filter(e=>e.from!==selected && e.to!==selected);
  } else return;
  refresh(null);
}
function duplicate() {
  const node = visualById(graph,selected);
  if (node) add(node.data.type,undefined,node.data);
}
$('params').onclick = () => {settings=false;inspect();};
$('settings').onclick = () => {settings=true;inspect();};
$('delete').onclick = remove;
$('copy').onclick = duplicate;
$('undo').onclick = () => restoreHistory(past,future);
$('redo').onclick = () => restoreHistory(future,past);
$('layout').onclick = () => {checkpoint();layout(graph);placeFeedbackBelow(graph);refresh(selected,true,false);};
$('fit').onclick = canvas.fit;
$('in').onclick = () => canvas.zoom(1.15);
$('out').onclick = () => canvas.zoom(1/1.15);
$('percent').onclick = () => canvas.zoom(0);
$('status').onclick = () => $('warnings').hidden = !$('warnings').hidden;
$('help').onclick = () => $('manual').showModal();
document.querySelector('#manual button').onclick = () => $('manual').close();
window.addEventListener('resize',canvas.fit);

function menu(id,target) {
  function position() {
    if (!$(target).hidden)
      $(target).style.setProperty('--menu-top',Math.ceil($(id).getBoundingClientRect().bottom+8)+'px');
  }
  const toggle = open => {
    $(target).hidden = !open;
    if (open) position();
    $(id).setAttribute('aria-expanded',String(open));
  };
  window.addEventListener('resize',position);
  $(id).onclick = () => toggle($(target).hidden);
  document.addEventListener('click',e => {if (!$(id).contains(e.target)) toggle(false);});
  window.addEventListener('keydown',e => {if (e.key==='Escape') toggle(false);});
}
menu('examples','presets');
menu('more','save-options');
document.addEventListener('click',e => {
  if (!e.target.closest('#status,#warnings,#save,#run')) $('warnings').hidden = true;
});

async function example(stem,remember=true) {
  const {config} = await api('examples/'+encodeURIComponent(stem));
  const g = fromConfig(config);
  titles.set(config.title,exampleNames[stem]);
  layout(g);
  replace(g,remember);
}
$('new').onclick = () => replace(empty());
$('open').onclick = () => $('file').click();
$('file').onchange = async e => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  try {
    if (file.size>2*1024*1024) throw new Error('文件超过 2 MiB');
    const text = await file.text();
    if (/\.eon$/i.test(file.name)) return replace(restore(text));
    const {config} = await api('parse',{text});
    const g = fromConfig(config);
    layout(g);
    replace(g);
  } catch(error) {toast(error.message);}
};
function download(text,ext) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
  link.download = 'eon-model.'+ext;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
function ready() {
  if (!problems.length) return true;
  $('warnings').hidden = false;
  return false;
}
$('project').onclick = () => download(serialize(graph),'eon');
$('multiscale-transfer').onclick = () => {
  try {
    if (graph.boundaries?.length || graph.nodes.some(n=>['UniformVessel','FlowSource'].includes(n.data.type)))
      throw new Error('混合工作台尚不支持此周期波形、流量源或等径血管，请在 0D 画布运行');
    if (graph.settings.rk4_substeps>1 || graph.nodes.some(n=>['Stenosis','CoronaryLayer'].includes(n.data.type)))
      throw new Error('混合工作台尚不支持 RK4 细分、局部狭窄或冠脉层，请在 0D 画布运行');
    if (feedbackNodes(graph).length) throw new Error('当前画布含生理反馈模块，混合工作台尚不支持该反馈协议');
    sessionStorage.setItem('eon-multiscale-handoff-v1',serialize(graph));
    location.assign('/multiscale.html');
  } catch(error) {toast(error.message);}
};
$('transient').onclick = () => {
  try {
    if (graph.boundaries?.length) throw new Error('实验瞬态工作台尚不支持周期波形，请在 0D 画布运行');
    if (graph.settings.rk4_substeps>1 || graph.nodes.some(n=>n.data.type==='CoronaryLayer' && 'ventricle' in n.data))
      throw new Error('实验瞬态工作台尚不支持 RK4 细分或由独立心室驱动的冠脉层，请在 0D 画布运行');
    // Store a snapshot, not an editable pointer to the live graph.
    sessionStorage.removeItem('eon-transient-draft-v1');
    sessionStorage.removeItem('eon-transient-draft-warning');
    sessionStorage.removeItem('eon-transient-feedback-v1');
    if(feedbackNodes(graph).length&&!ready()){toast('请先完成反馈连接与模型检查');return;}
    if (graph.nodes.length && !problems.length) {
      sessionStorage.setItem('eon-transient-draft-v1',JSON.stringify(toConfig(graph)));
      if(feedbackNodes(graph).length)sessionStorage.setItem('eon-transient-feedback-v1',JSON.stringify(bindingsFor(graph)));
    } else if (graph.nodes.length) {
      sessionStorage.setItem('eon-transient-draft-warning','当前画布未通过模型检查，未导入；可修复原网络或载入独立示例。');
    }
    location.assign('/transient.html');
  } catch(error) {toast(error.message);}
};
$('save').onclick = async () => {
  if(feedbackNodes(graph).length){toast('反馈模型请保存 .eon 工程，或在瞬态工作台导出 JSON；周期 YAML 不支持反馈');return;}
  if (!ready()) return;
  try {
    const {text} = await api('yaml',{config:toConfig(graph)});
    download(text,'yaml');
  } catch(error) {toast(error.message);}
};

function showResults(open,full=false) {
  const resize = $('plot').hidden === open || $('results').classList.contains('full') !== (open && full);
  $('results').classList.toggle('full',open && full);
  $('plot').hidden = !open;
  if (resize) canvas.fit();
  $('expand').hidden = !open;
  $('expand').innerHTML = icon(full?'close':'expand');
  $('collapse').innerHTML = icon(open?'down':'up');
  if (open && !result) $('plot').innerHTML = '<div class="hint">运行仿真后，在这里查看末拍波形、压力容积环和收敛状态。</div>';
}
function invalidate() {
  ++version;
  if (!result) {
    if (!$('plot').hidden) showResults(false);
    return;
  }
  cleanup?.();
  cleanup = null;
  result = null;
  $('plot').replaceChildren();
  showResults(false);
  $('result-info').textContent = '模型已更改，请重新运行';
}
$('toggle').onclick = $('collapse').onclick = () => showResults($('plot').hidden,innerWidth<680);
$('expand').onclick = () => showResults(true,!$('results').classList.contains('full'));
$('run').onclick = async () => {
  if(running)return;
  if(!ready()){logEvent("0D 检查",problems.join("\n"),"error");return;}
  if(feedbackNodes(graph).length){$('transient').click();return;}
  invalidate();
  const stamp = version;
  const trace=beginRun("0D 周期","开始计算 · "+graph.nodes.length+" 个模块");
  running = $('run').disabled = true;
  $('run').querySelector('span').textContent = '计算中…';
  $('result-info').textContent = 'C++ 求解中…';
  try {
    const data = await api('run',{config:toConfig(graph)});
    for(const line of data.native_log||[])trace.info(line);
    if(data.warning)trace.warn(data.warning);
    if (stamp!==version) {
      trace.warn("工程已变化，未应用旧结果");
      $('result-info').textContent = '模型已更改，请重新运行';
      return;
    }
    result = data;
    const s = result.summary;
    const streak = Number.isInteger(s.stable_cycles) && Number.isInteger(s.required_stable_cycles)
      ? ` · 连续达标 ${s.stable_cycles} 拍（需 ${s.required_stable_cycles} 拍）` : '';
    $('result-info').textContent = `第 ${s.cycles} 拍 · ${s.converged?'已收敛':'未收敛'}` + streak;
    trace.finish($('result-info').textContent+' · 容积漂移 '+s.volume_max_drift_ml+' mL',!s.converged);
    showResults(true,innerWidth<680);
    cleanup = renderResults($('plot'),result,graph,(storage,volume)=>{
      if (stamp!==version || running) return;
      checkpoint();
      storage.data.Vinit=volume;
      refresh(storage.id);
      $('run').click();
    });
    if (!s.converged) toast('达到最大心搏数，尚未收敛。显示最后一拍结果。');
  } catch(error) {
    trace.error(error);
    $('result-info').textContent = '运行失败';
    toast(error.message);
  } finally {
    running = $('run').disabled = false;
    $('run').querySelector('span').textContent = '运行仿真';
  }
};

window.addEventListener('keydown',e => {
  if (document.querySelector('dialog[open]') || e.target.closest('#onboarding-layer')) return;
  if (e.key==='Escape') {
    $('warnings').hidden = true;
    showResults(false);
  }
  if (e.target.matches('input,select,textarea')) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='s') {
      e.preventDefault();
      e.target.blur();
      $('project').click();
    } else if (e.key==='Enter') e.target.blur();
    return;
  }
  const mod = e.ctrlKey || e.metaKey, key = e.key.toLowerCase();
  if (mod && key==='s') $('project').click();
  else if (mod && key==='d') duplicate();
  else if (mod && key==='z') $(e.shiftKey?'redo':'undo').click();
  else if (mod && key==='y') $('redo').click();
  else if (!mod && key==='delete') remove();
  else if (!mod && key==='f') canvas.fit();
  else return;
  e.preventDefault();
},true);

async function start() {
  const {examples,solver} = await api('examples');
  $('solver').textContent = solver?'C++ 就绪':'未找到求解器';
  $('solver').classList.toggle('ok',solver);
  const verified = ['shi_hose_2009','regazzoni','cvsim6'].filter(k=>examples.includes(k));
  $('presets').innerHTML = '';
  const order = [...verified, ...examples.filter(k=>!verified.includes(k))];
  for (const [index,stem] of order.entries()) {
    if (index===0 || index===verified.length) {
      const group=document.createElement('strong');
      group.textContent = verified.includes(stem) ? '已验证 · 公开模型复现' : '其他内置模型';
      $('presets').append(group);
    }
    const button = document.createElement('button');
    button.textContent = exampleNames[stem] || stem;
    button.dataset.example = stem;
    button.onclick = () => example(stem).catch(e=>toast(e.message));
    $('presets').append(button);
  }
  let incoming=null,importError=null;
  try{
    const doc=takeProject(sessionStorage,"zero");
    if(doc)incoming=restore(JSON.stringify(doc));
  }catch(e){importError=e.message;}
  try {
    const saved = localStorage.getItem(cache);
    if (saved) {
      const restored = restore(saved);
      if (restored.settings.title?.startsWith('Sharma et al. (2026) - supplementary equations,'))
        titles.set(restored.settings.title,exampleNames.sharma);
      replace(restored,false);
      if(incoming){replace(incoming);toast("已打开首页工程；撤销可恢复原暂存模型。");}
      else if(importError)toast("首页工程未载入："+importError);
      return;
    }
  } catch {toast('暂存工程无法读取，已加载示例');}
  if(incoming){replace(incoming,false);toast('已打开首页工程。');return;}
  if (examples.includes('sharma')) await example('sharma',false);
  else replace(empty(),false);
  if(importError)toast('首页工程未载入：'+importError);
}
start().catch(error => {
  toast(error.message);
  replace(empty(),false);
});
