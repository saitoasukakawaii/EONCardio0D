import {boundaryKinds,parseSamples} from './periodic_boundaries.js';

const channels = {
  pressure:['规定压力','mmHg','应用后使用波形压力，移除波形后恢复常量 P。','P'],
  flow:['节点供流','mL/s','应用后替代常量 Qsource。正值供流，负值抽取。','Qsource'],
  injection:['储腔注入','mL/s','正值直接增加储量，负值从储腔抽取。'],
  transfer:['支路流量','mL/s','正值沿连线方向输运，负值反向。两端同属闭环时，总血量保持不变。'],
  reference:['参考压力','mmHg','叠加至外压 Pext，不向模型供血。']
};
const short = x => Number(x.toPrecision(6));
const format = points => points.map(p=>p.join(', ')).join('\n');

function preview(box,points,unit) {
  let lo=Infinity, hi=-Infinity;
  for (const [,x] of points) {lo=Math.min(lo,x); hi=Math.max(hi,x);}
  const T=points.at(-1)[0], scale=Math.max(Math.abs(lo),Math.abs(hi)) || 1;
  const span=hi/scale-lo/scale;
  const y=x=>span ? 54-48*(x/scale-lo/scale)/span : 30;
  const path=points.map(([t,x])=>(3+234*(t/T)).toFixed(3)+','+y(x).toFixed(3)).join(' ');
  // Numeric input only. Module labels and errors are set with textContent.
  box.innerHTML='<div class="in-legend"><strong>'+short(lo)+' – '+short(hi)+' '+unit+
    '</strong><span>'+points.length+' 点</span></div>'+
    '<svg viewBox="0 0 240 72" role="img" aria-label="一拍分段线性边界波形">'+
    '<path stroke="#dae5f2" stroke-dasharray="3 3" d="M3 6H237M3 30H237M3 54H237M120 6V54"/>'+
    (lo<0 && hi>0 ? '<path stroke="#8e9eb4" d="M3 '+y(0)+'H237"/>' : '')+
    '<polyline stroke="#146c75" stroke-width="1.8" stroke-linejoin="round" fill="none" points="'+path+'"/>'+
    '<text x="3" y="69">0</text><text x="237" y="69" text-anchor="end">'+short(T)+' s</text></svg>';
}

function openEditor(graph,node,kind,apply) {
  const [title,unit,hint,key]=channels[kind];
  const current=graph.boundaries?.find(w=>w.id===node.id && w.kind===kind);
  const period=60/graph.settings.hr, base=node.data[key]??0;
  const modal=document.createElement('dialog');
  modal.className='boundary-dialog';
  modal.setAttribute('aria-labelledby','boundary-title');
  modal.innerHTML='<h2 id="boundary-title"></h2><p class="wave-help"></p>'+
    '<label for="wave-data">时间 (s)，数值 ('+unit+')</label>'+
    '<p>每行一组，可粘贴逗号或空白分隔的两列数据。从 0 到 '+short(period)+' s，首尾数值相同。</p>'+
    '<textarea id="wave-data" spellcheck="false" rows="6" aria-describedby="wave-error"></textarea>'+
    '<div class="wave-tools"><button type="button" id="wave-scale">按当前周期缩放时间</button></div>'+
    '<div class="in-preview"></div><div id="wave-error" role="alert"></div>'+
    '<footer><button type="button" id="wave-remove">移除波形</button>'+
    '<button type="button" id="wave-cancel">取消</button>'+
    '<button type="button" id="wave-apply" class="primary">应用波形</button></footer>';
  const get=s=>modal.querySelector(s);
  const input=get('textarea'), box=get('.in-preview'), error=get('#wave-error');
  get('h2').textContent=node.data.name+' · '+title;
  get('.wave-help').textContent=hint;
  input.value=format(current?.samples ?? [[0,base],[period/2,base],[period,base]]);
  const update=()=>{
    try {
      const points=parseSamples(input.value,period);
      error.textContent='';
      preview(box,points,unit);
      box.hidden=false;
      get('#wave-apply').disabled=false;
      return points;
    } catch(e) {
      error.textContent=e.message;
      get('#wave-apply').disabled=true;
      box.hidden=true;
    }
  };
  input.oninput=update;
  get('#wave-scale').onclick=()=>{
    try {
      const points=parseSamples(input.value), end=points.at(-1)[0];
      input.value=format(points.map(([t,x])=>[t/end*period,x]));
      update();
    } catch (e) {error.textContent=e.message;}
  };
  get('#wave-remove').hidden=!current;
  get('#wave-remove').onclick=()=>{modal.close();apply(kind,null);};
  get('#wave-cancel').onclick=()=>modal.close();
  get('#wave-apply').onclick=()=>{
    const points=update();
    if (points) {modal.close();apply(kind,points);}
  };
  modal.addEventListener('close',()=>modal.remove(),{once:true});
  document.body.append(modal);
  update();
  modal.showModal();
  input.focus();
}

export function renderBoundaries(el,graph,node,apply) {
  const kinds=boundaryKinds(node.data.type);
  if (!kinds.length) return;
  const area=document.createElement('div');
  area.className='in-section wave-section';
  area.innerHTML='<h3 class="in-heading">周期边界</h3>';
  for (const kind of kinds) {
    const [title,unit,,key]=channels[kind];
    const wave=graph.boundaries?.find(w=>w.id===node.id && w.kind===kind);
    const button=document.createElement('button');
    button.type='button';
    button.dataset.boundary=kind;
    button.className='wave-button';
    button.innerHTML='<strong>'+title+'</strong><span>'+(wave?'编辑波形':'添加波形')+'</span>';
    button.onclick=()=>openEditor(graph,node,kind,apply);
    area.append(button);
    if (wave) {
      const box=document.createElement('div');
      box.className='in-preview';
      preview(box,wave.samples,unit);
      area.append(box);
      if (key) {
        const input=el.querySelector('input[name="'+key+'"]');
        input.disabled=true;
        input.closest('label').querySelector('span').textContent='常量（停用）';
        input.closest('label').title='使用下方的周期波形。移除后恢复此常量。';
      }
    }
  }
  el.querySelector('.in-panel').append(area);
}
