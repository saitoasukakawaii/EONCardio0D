import {card, color} from './icons.js';
import {portCount, connectionError} from './model.js';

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
  let graph, loading = false, frame;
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
  df.on('nodeSelected', id => actions.select(+id));
  df.on('nodeUnselected', () => actions.select(null));
  df.on('connectionSelected', e => actions.select(null,edgeOf(e)));
  df.on('connectionUnselected', () => actions.select(null));
  df.on('nodeMoved', id => {
    const {left,top} = nodeEl(id).style;
    actions.move(+id, parseFloat(left), parseFloat(top));
  });
  df.on('connectionCreated', e => {
    if (loading) return;
    const edge = edgeOf(e);
    const reason = connectionError(graph,edge.from,edge.to,edge.port);
    queueMicrotask(() => {
      if (reason) {
        draw(graph,null);
        actions.error(reason);
      } else actions.connect(edge);
    });
  });

  function draw(model, selected) {
    graph = model;
    loading = true;
    df.clear();
    df.node_selected = df.connection_selected = null;
    df.drag = df.connection = df.editor_selected = false;
    for (const {id,data,x,y} of graph.nodes) {
      df.nodeId = id;
      df.addNode(data.type, portCount(data.type), +(data.type !== 'Diaphragm'),
        x, y, color(data.type), {}, card(data));
      const node = nodeEl(id);
      node.querySelectorAll('.input').forEach((p,i) => {
        p.title = data.type === 'Diaphragm' ? ['心房','心室'][i] : '入口';
      });
      const output = node.querySelector('.output');
      if (output) output.title = '从此处拖到下一模块';
      if (id === selected) {
        df.node_selected = node;
        node.classList.add('selected');
      }
    }
    for (const {from,to,port} of graph.edges)
      df.addConnection(from, to, 'output_1', 'input_'+port);
    loading = false;
    route();
  }

  function route() {
    const boxes = new Map(graph.nodes.map(({id,data}) => {
      const node = nodeEl(id);
      return [id,{node, data, x:parseFloat(node.style.left), y:parseFloat(node.style.top)}];
    }));
    const wires = new Map();
    for (const svg of df.precanvas.querySelectorAll('.connection.output_1')) {
      const c = svg.classList;
      wires.set([+c[2].slice(14),+c[1].slice(13),+c[4].slice(6)].join(),svg);
    }
    const from = new Map(), to = new Map();
    for (const e of graph.edges) {
      const a = boxes.get(e.from), b = boxes.get(e.to);
      if (!from.has(a) || from.get(a).data.type === 'Diaphragm') from.set(a,b);
      if (!to.has(b)) to.set(b,a);
    }
    for (const a of boxes.values()) {
      if (a.data.type === 'Diaphragm') {
        const side = to.get(a)?.y > a.y ? 1 : -1;
        a.ins = [dock(a,'input_1',[0,side],-.23),dock(a,'input_2',[0,side],.23)];
      } else {
        let out = direction(a,from.get(a)), input = direction(a,to.get(a));
        if (!out) out = input ? input.map(k => -k) : [1,0];
        if (!input) input = out.map(k => -k);
        const same = String(input) === String(out);
        a.ins = [dock(a,'input_1',input,same ? -.21 : 0)];
        a.out = dock(a,'output_1',out,same ? .21 : 0);
      }
    }
    for (const e of graph.edges) {
      const svg = wires.get([e.from,e.to,e.port].join());
      if (!svg) continue;
      const b = boxes.get(e.to);
      svg.classList.toggle('mechanical',b.data.type === 'Diaphragm');
      const start = boxes.get(e.from).out;
      const end = b.ins[e.port-1];
      // Mechanical constraints leave the blood path without following a valve.
      link(svg,b.data.type === 'Diaphragm' ? {...start,dx:0,dy:-end.dy} : start,end);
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
    if (!graph?.nodes.length) return view(0,0,1);
    const xs = graph.nodes.map(n => n.x), ys = graph.nodes.map(n => n.y);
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
  return {draw, fit, zoom, point};
}

function direction(a,b) {
  if (!b) return null;
  const x = b.x-a.x, y = b.y-a.y;
  return Math.abs(x)/W > Math.abs(y)/H ? [Math.sign(x),0] : [0,Math.sign(y)||1];
}
function dock(a,selector,[dx,dy],offset=0) {
  const x = W*((1+dx)/2+offset*Math.abs(dy)), y = H*((1+dy)/2+offset*Math.abs(dx));
  const p = a.node.querySelector('.'+selector);
  p.style.left = x+'px';
  p.style.top = y+'px';
  return {x:a.x+x, y:a.y+y, dx,dy};
}
function link(svg,a,b) {
  const path = svg.querySelector('.main-path');
  const d = Math.min(98,Math.hypot(a.x-b.x,a.y-b.y)*.42);
  path.setAttribute('d',`M${a.x},${a.y} C${a.x+d*a.dx},${a.y+d*a.dy} ${b.x+d*b.dx},${b.y+d*b.dy} ${b.x},${b.y}`);
  let arrow = svg.querySelector('.arrow');
  if (!arrow) {
    arrow = document.createElementNS('http://www.w3.org/2000/svg','path');
    arrow.setAttribute('class','arrow');
    arrow.setAttribute('d','M-4,-5 L5,0 -4,5 Z');
    svg.append(arrow);
  }
  const mid = path.getTotalLength()/2;
  const p = path.getPointAtLength(mid), q = path.getPointAtLength(mid+1);
  arrow.setAttribute('transform',`translate(${p.x},${p.y}) rotate(${Math.atan2(q.y-p.y,q.x-p.x)*180/Math.PI})`);
}
