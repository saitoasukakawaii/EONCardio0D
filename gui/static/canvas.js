import {card, color} from './icons.js';
import {portCount, connectionError} from './model.js';
import {channelError,mechanical,periodOverlay,slotName,slots,sourcePort} from './channels.js';
import {feedbackNodes,visualNodes,isController,portsFor} from './feedback.js';

export const W = 156, H = 76;
const nodeEl = id => document.getElementById('node-'+id);
const edgeOf = e => ({from:+e.output_id, to:+e.input_id, port:Number(e.input_class.slice(6))});
const clamp = z => Math.min(2, Math.max(.12, z));

// Drawflow handles dragging, hit-testing and connection gestures. The graph
// remains the source of truth, including when loading an untrusted project.
export function createCanvas(el, actions) {
  const df = new Drawflow(el);
  df.force_first_input = true;
  df.start();
  df.precanvas.style.transformOrigin = '0 0';
  let graph, loading = false, frame, pending=null, gesture=null;
  el.addEventListener('contextmenu', e => {
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
  el.addEventListener('keydown', e => e.stopImmediatePropagation(), true);
  // Keep keyboard shortcuts even when the canvas itself has focus.
  el.addEventListener('mousedown', e => {
    if (e.button !== 0) return e.stopImmediatePropagation();
    if (df.node_selected && e.target.closest('.drawflow-node') === df.node_selected &&
        !e.target.closest('.output,.input')) actions.select(+df.node_selected.id.slice(5));
  }, true);
  window.addEventListener('mouseup', e => {
    if (!el.contains(e.target) && (df.drag || df.connection || df.editor_selected))
      df.dragEnd(e);
  });
  const portLabels={pressure:"P",measure:"测",command:"控",effector:"执"};
  const readPort=el=>({id:Number(el.dataset.node),role:el.dataset.role});
  const same=(a,b)=>a?.id===b?.id&&a?.role===b?.role;
  function clearControl(){pending=null;el.querySelectorAll(".ctrl-port.armed").forEach(p=>p.classList.remove("armed"));}
  function chooseControl(p){
    const v=readPort(p);
    if(pending&&!same(pending,v)){const from=pending;clearControl();actions.control(from,v);return;}
    clearControl();pending=v;p.classList.add("armed");
  }
  // Separate gestures from Drawflow's blood and mechanics ports.
  el.addEventListener("pointerdown",e=>{
    const p=e.target.closest(".ctrl-port");
    if(!p){clearControl();return;}
    if(e.button!==0)return;
    e.preventDefault();e.stopImmediatePropagation();gesture=readPort(p);
  },true);
  el.addEventListener("mousedown",e=>{if(e.target.closest(".ctrl-port"))e.stopImmediatePropagation();},true);
  window.addEventListener("pointerup",e=>{
    if(!gesture)return;
    const from=gesture;gesture=null;
    const target=document.elementFromPoint(e.clientX,e.clientY)?.closest(".ctrl-port");
    if(!target||!el.contains(target)){clearControl();return;}
    const to=readPort(target);
    if(!same(from,to)){clearControl();actions.control(from,to);}
    else chooseControl(target);
  },true);
  window.addEventListener("pointercancel",()=>{gesture=null;clearControl();});
  el.addEventListener("click",e=>{
    const p=e.target.closest(".ctrl-port");
    if(p){e.stopImmediatePropagation();if(e.detail===0)chooseControl(p);}
  },true);
  function addPorts(node,n){
    for(const role of portsFor(n)){
      const p=document.createElement("button");p.type="button";p.className="ctrl-port ctrl-"+role;
      p.dataset.node=n.id;p.dataset.role=role;p.textContent=portLabels[role];
      p.title={pressure:"压力测量输出",measure:"压力测量输入",command:"控制指令输出",effector:"参数执行输入"}[role];
      p.setAttribute("aria-label",n.data.name+" · "+p.title);node.append(p);
    }
  }
  df.on('nodeSelected', id => actions.select(+id));
  df.on('nodeUnselected', () => actions.select(null));
  df.on('connectionSelected', e => actions.select(null,edgeOf(e)));
  df.on('connectionUnselected', () => actions.select(null));
  df.on('nodeMoved', id => {
    const {left,top} = nodeEl(id).style;
    actions.move(+id, parseFloat(left), parseFloat(top));
    controlOverlay();
  });
  df.on('connectionStart', e => {
    // Never guess a coupling slot from a drop on its body.
    const coupling = e.output_class === 'output_2';
    df.force_first_input = !coupling;
    if (coupling) df.connection_ele.setAttribute('data-mechanical','');
  });
  df.on('connectionCreated', e => {
    if (loading) return;
    const edge = edgeOf(e);
    const target = graph.nodes.find(n => n.id === edge.to)?.data.type;
    const reason = channelError(e.output_class,target) ||
      connectionError(graph,edge.from,edge.to,edge.port);
    queueMicrotask(() => {
      if (reason) {
        draw(graph,null);
        actions.error(reason);
      } else actions.connect(edge);
    });
  });

  function draw(model, selected) {
    graph = model;
    clearControl();gesture=null;
    loading = true;
    df.clear();
    df.node_selected = df.connection_selected = null;
    df.drag = df.connection = df.editor_selected = false;
    const types = new Map(graph.nodes.map(n => [n.id,n.data.type]));
    const hasCoupling = graph.nodes.some(n=>mechanical(n.data.type));
    for (const n of visualNodes(graph)) {
      const {id,data,x,y}=n;
      df.nodeId = id;
      const control=isController(n);
      const outputs = control||mechanical(data.type) ? 0 : (hasCoupling && data.type==='Chamber' ? 2 : 1);
      df.addNode(data.type, control?0:portCount(data.type), outputs,
        x, y, color(data.type), {}, card(data,n.displayName));
      const node = nodeEl(id);
      if(feedbackNodes(graph).length)addPorts(node,n);
      node.querySelectorAll('.input').forEach((p,i) => {
        if (mechanical(data.type)) {
          p.classList.add('coupling-slot');
          p.textContent = data.type==='MynardHeart' ? slots(data.type)[i].toUpperCase() : ['房','室'][i];
          p.title = '力学耦合 · 接'+slotName(i+1,data.type)+'的菱形端口';
        } else p.title = '血流入口';
      });
      const output = node.querySelector('.output');
      if (output) output.title = '血流出口 · 拖向下一模块的空心圆';
      const socket = node.querySelector('.output_2');
      if (socket) socket.title = '力学耦合 · 拖到与本心腔对应的力学方口';
      if (id === selected) {
        df.node_selected = node;
        node.classList.add('selected');
      }
    }
    for (const {from,to,port} of graph.edges)
      df.addConnection(from, to, types.get(from)==='Chamber' ? sourcePort(types.get(to)) : 'output_1', 'input_'+port);
    loading = false;
    route();
  }

  function route() {
    const boxes = new Map(graph.nodes.map(({id,data}) => {
      const node = nodeEl(id);
      return [id,{node, data, x:parseFloat(node.style.left), y:parseFloat(node.style.top)}];
    }));
    const wires = new Map();
    for (const svg of df.precanvas.querySelectorAll('.connection.output_1,.connection.output_2')) {
      const c = svg.classList;
      wires.set([+c[2].slice(14),+c[1].slice(13),+c[4].slice(6)].join(),svg);
    }
    const from = new Map(), to = new Map();
    for (const e of graph.edges) {
      const a = boxes.get(e.from), b = boxes.get(e.to);
      if (mechanical(b.data.type)) a.mate = b;
      else if (!from.has(a)) from.set(a,b);
      if (!to.has(b)) to.set(b,a);
    }
    for (const a of boxes.values()) {
      if (a.data.type==='MynardHeart') {
        // Left pair above, right pair below. The lower row of the loop
        // carries blood right-to-left, so RA and RV use mirrored offsets.
        a.ins = [[-1,-.27],[-1,.27],[1,.27],[1,-.27]].map(([side,offset],i)=>
          dock(a,'input_'+(i+1),[0,side],offset));
      } else if (mechanical(a.data.type)) {
        const side = to.get(a)?.y > a.y ? 1 : -1;
        a.ins = [dock(a,'input_1',[0,side],-.23),dock(a,'input_2',[0,side],.23)];
      } else {
        let out = direction(a,from.get(a)), input = direction(a,to.get(a));
        if (!out) out = input ? input.map(k => -k) : [1,0];
        if (!input) input = out.map(k => -k);
        const same = String(input) === String(out);
        a.ins = [dock(a,'input_1',input,same ? -.21 : 0)];
        a.out = dock(a,'output_1',out,same ? .21 : 0);
        if (a.node.querySelector('.output_2')) {
          const side = a.mate && a.mate.y > a.y ? 1 : -1;
          a.coupler = dock(a,'output_2',[0,side],side===1?-.25:.25);
        }
      }
    }
    for (const e of graph.edges) {
      const svg = wires.get([e.from,e.to,e.port].join());
      if (!svg) continue;
      const a = boxes.get(e.from), b = boxes.get(e.to);
      const coupling = mechanical(b.data.type);
      svg.classList.toggle('mechanical',coupling);
      // Invalid draft endpoints remain inspectable. They cannot reach the solver.
      const start = coupling ? (a.coupler || a.out) : a.out;
      link(svg,start,b.ins[e.port-1],coupling);
    }
    periodOverlay(df.precanvas,boxes,W,H);
    controlOverlay();
  }
  function controlOverlay(){
    df.precanvas.querySelector(".control-overlay")?.remove();
    if(!feedbackNodes(graph).length)return;
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
    svg.setAttribute("class","control-overlay");svg.setAttribute("aria-hidden","true");
    const point=(id,role)=>{
      const n=nodeEl(id),p=n?.querySelector(".ctrl-"+role);
      if(!p)return null;
      return [parseFloat(n.style.left)+parseFloat(getComputedStyle(p).left),
        parseFloat(n.style.top)+parseFloat(getComputedStyle(p).top)];
    };
    const line=(a,b)=>{
      if(!a||!b)return;
      const path=document.createElementNS(ns,"path");
      const d=Math.max(22,Math.min(85,Math.abs(a[0]-b[0])*.3+Math.abs(a[1]-b[1])*.2));
      path.setAttribute("d",`M${a[0]} ${a[1]} C${a[0]} ${a[1]+d},${b[0]} ${b[1]+d},${b[0]} ${b[1]}`);
      svg.append(path);
      const mid=path.getPointAtLength(path.getTotalLength()/2),after=path.getPointAtLength(path.getTotalLength()/2+1);
      const arrow=document.createElementNS(ns,"path");arrow.setAttribute("class","control-arrow");
      arrow.setAttribute("d","M-4 -4 L4 0 -4 4 Z");
      arrow.setAttribute("transform",`translate(${mid.x} ${mid.y}) rotate(${Math.atan2(after.y-mid.y,after.x-mid.x)*180/Math.PI})`);
      svg.append(arrow);
    };
    // Insert before querying SVG geometry; actual coordinates follow dragged nodes.
    df.precanvas.prepend(svg);
    for(const n of feedbackNodes(graph)){
      line(point(n.sensorId,"pressure"),point(n.id,"measure"));
      if(n.data.kind!=="heart_rate")line(point(n.id,"command"),point(n.targetId,"effector"));
    }
  }
  df.updateConnectionNodes = () => {
    if (!loading && !frame) frame = requestAnimationFrame(() => {frame = null; route();});
  };

  function grid(x,y) {
    el.style.backgroundPosition = x+'px '+y+'px';
    el.style.backgroundSize = Math.max(12,20*df.zoom)+'px '+Math.max(12,20*df.zoom)+'px';
    actions.zoom(Math.round(df.zoom*100));
  }
  df.on('translate', ({x,y}) => grid(x,y));
  function view(x,y,z) {
    df.canvas_x = x;
    df.canvas_y = y;
    df.zoom = df.zoom_last_value = z;
    df.precanvas.style.transform = `translate(${x}px,${y}px) scale(${z})`;
    grid(x,y);
  }
  function fit() {
    if (!graph||!visualNodes(graph).length) return view(0,0,1);
    const xs = visualNodes(graph).map(n => n.x), ys = visualNodes(graph).map(n => n.y);
    const left = Math.min(...xs), top = Math.min(...ys);
    const width = Math.max(...xs)+W-left, height = Math.max(...ys)+H-top;
    const {clientWidth:w, clientHeight:h} = el;
    if (!w || !h) return;
    const z = clamp(Math.min((w-68)/width, (h-104)/height, 1.2));
    view((w-width*z)/2-left*z,(h-height*z)/2-top*z-12,z);
  }
  function zoom(factor,x=el.clientWidth/2,y=el.clientHeight/2) {
    const z = factor ? clamp(df.zoom*factor) : 1;
    view(x-(x-df.canvas_x)*z/df.zoom, y-(y-df.canvas_y)*z/df.zoom, z);
  }
  el.addEventListener('wheel', e => {
    e.preventDefault();
    e.stopImmediatePropagation();
    const box = el.getBoundingClientRect();
    zoom(e.deltaY > 0 ? 1/1.12 : 1.12,e.clientX-box.left,e.clientY-box.top);
  },{capture:true,passive:false});
  function point(x=el.clientWidth/2,y=el.clientHeight/2) {
    return {x:Math.round((x-df.canvas_x)/df.zoom-W/2),y:Math.round((y-df.canvas_y)/df.zoom-H/2)};
  }
  el.addEventListener('dragover', e => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });
  el.addEventListener('drop', e => {
    e.preventDefault();
    const box = el.getBoundingClientRect();
    actions.add(e.dataTransfer.getData('application/x-eon'),point(e.clientX-box.left,e.clientY-box.top));
  });
  function syncControlPorts(id){
    if(!feedbackNodes(graph).length)return;
    const n=visualNodes(graph).find(x=>x.id===id),node=nodeEl(id);
    if(!n||!node)return;
    clearControl();node.querySelectorAll(".ctrl-port").forEach(p=>p.remove());addPorts(node,n);controlOverlay();
  }
  function show(channel,visible) {
    el.classList.toggle('hide-'+channel,!visible);
    if (!visible && channel==='mechanical' && df.connection_selected?.closest('.mechanical')) {
      df.connection_selected.classList.remove('selected');
      df.connection_selected = null;
      actions.select(null);
    }
  }
  return {draw, fit, zoom, point, show,syncControlPorts};
}

function direction(a,b) {
  if (!b) return null;
  const x = b.x-a.x, y = b.y-a.y;
  // Direct the shared vessel port into the fan of parallel myocardial
  // layers rather than routing all layers via the first one's upper port.
  if ((a.data.type==='CoronaryLayer' || b.data.type==='CoronaryLayer') &&
      Math.abs(x)>W && Math.abs(x)>=Math.abs(y)) return [Math.sign(x),0];
  return Math.abs(x)/W > Math.abs(y)/H ? [Math.sign(x),0] : [0,Math.sign(y)||1];
}
function dock(a,selector,[dx,dy],offset=0) {
  const x = W*((1+dx)/2+offset*Math.abs(dy)), y = H*((1+dy)/2+offset*Math.abs(dx));
  const p = a.node.querySelector('.'+selector);
  p.style.left = x+'px';
  p.style.top = y+'px';
  return {x:a.x+x, y:a.y+y, dx,dy};
}
function link(svg,a,b,coupling) {
  const path = svg.querySelector('.main-path');
  // Opposing sockets on neighbouring rows should not cause an S-shaped overshoot.
  const limit = coupling && a.dy===-b.dy ? Math.max(16,Math.abs(a.y-b.y)*.8) : 98;
  const d = Math.min(98,limit,Math.hypot(a.x-b.x,a.y-b.y)*.42);
  path.setAttribute('d',`M${a.x},${a.y} C${a.x+d*a.dx},${a.y+d*a.dy} ${b.x+d*b.dx},${b.y+d*b.dy} ${b.x},${b.y}`);
  if (coupling) {
    // A wider transparent hit area keeps gaps in the dashes selectable.
    let dash = svg.querySelector('.coupling-dash');
    if (!dash) {
      dash = document.createElementNS('http://www.w3.org/2000/svg','path');
      dash.setAttribute('class','coupling-dash');
      svg.append(dash);
    }
    dash.setAttribute('d',path.getAttribute('d'));
  }
  let arrow = svg.querySelector('.arrow');
  if (!arrow) {
    arrow = document.createElementNS('http://www.w3.org/2000/svg','path');
    arrow.setAttribute('class','arrow');
    arrow.setAttribute('d',coupling ?
      'M-10 0 -2 -5 -2 5 Z M10 0 2 -5 2 5 Z' : 'M-4,-5 L5,0 -4,5 Z');
    svg.append(arrow);
  }
  const mid = path.getTotalLength()/2;
  const p = path.getPointAtLength(mid), q = path.getPointAtLength(mid+1);
  arrow.setAttribute('transform',`translate(${p.x},${p.y}) rotate(${Math.atan2(q.y-p.y,q.x-p.x)*180/Math.PI})`);
}
