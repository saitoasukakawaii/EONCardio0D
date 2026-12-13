// The model stores a reference to a chamber in each diaphragm slot. Derive
// the physical channel from the *target* to keep older .eon projects valid.
// Ordered YAML references also define the numbered mechanical ports.
const roles = new Map([
  ['Diaphragm', ['atrium','ventricle']],
  ['MynardHeart', ['la','lv','ra','rv']]
]);
export const mechanical = type => roles.has(type);
export const slots = type => roles.get(type) || [];
export const sourcePort = type => mechanical(type) ? 'output_2' : 'output_1';
export const slotName = (port,type) => type === 'MynardHeart' ?
  ['左心房','左心室','右心房','右心室'][port-1] : port === 1 ? '心房' : '心室';

export function channelError(output, target) {
  if (output === sourcePort(target)) return '';
  return mechanical(target) ? '请从心腔的菱形端口拖到对应的力学方口' :
    '菱形力学端口仅连接房室耦合模块。连接血流请使用实心圆。';
}

export function layerInfo(graph) {
  const mechanicalNodes = graph.nodes.filter(n=>mechanical(n.data.type));
  const ports = new Map(mechanicalNodes.map(n=>[n.id, new Set()]));
  const complete = type => mechanicalNodes.filter(n=>n.data.type===type &&
    ports.get(n.id).size===slots(type).length).length;
  const links = graph.edges.filter(e=>ports.has(e.to));
  for (const e of links) ports.get(e.to).add(e.port);
  return {
    blood:graph.edges.length-links.length, links:links.length, mechanisms:ports.size,
    pairs:complete('Diaphragm'), groups:complete('MynardHeart'),
    chambers:graph.nodes.filter(n=>n.data.type==='Chamber').length
  };
}

const NS = 'http://www.w3.org/2000/svg';
function shape(name,attrs) {
  const node = document.createElementNS(NS,name);
  for (const [key,val] of Object.entries(attrs)) node.setAttribute(key,val);
  return node;
}

// The same period T = 60/hr drives all chambers. This is a read-only overlay,
// not an extra Drawflow edge, a pressure link, or a shared activation phase.
// Route one shelf per row and prefer an unobstructed common vertical rail.
export function periodOverlay(precanvas,boxes,W,H) {
  const chambers = [...boxes.values()].filter(a=>a.data.type==='Chamber');
  precanvas.querySelector('.period-overlay')?.remove();
  if (chambers.length < 2) return;
  const rows = new Map(), pins = [];
  for (const a of chambers) {
    const y = Math.round(a.y);
    if (!rows.has(y)) rows.set(y,[]);
    rows.get(y).push(a);
  }
  const shelves = [], components = [...boxes.values()];
  const yTop = Math.min(...rows.keys());
  for (const [y,row] of rows) {
    // Keep the clock away from a row's diaphragm. Closely spaced chamber
    // rows (the heart preset) can share the very same shelf.
    let side = y===yTop || !rows.has(y-148) ? 1 : -1;
    const paired = row.find(a=>a.mate);
    if (paired) side = paired.mate.y < y ? 1 : -1;
    const vertical = a => a.ins[0].dy===side || a.out.dy===side;
    const gap = row.some(vertical) ? 24 : 36;
    const trackY = y+(side===1? H+gap : -gap);
    const xs = [];
    for (const a of row) {
      // Offset from the centre line, which may already carry blood.
      const left = side===-1 || (vertical(a) && a.x===Math.max(...row.map(c=>c.x)));
      const x = a.x+W*(left ? .25 : .75);
      const pinY = a.y+(side===1?H:0);
      xs.push(x);
      pins.push({x,pinY,trackY});
    }
    shelves.push({y:trackY,lo:Math.min(...xs),hi:Math.max(...xs)});
  }
  const low = Math.min(...shelves.map(t=>t.y)), high = Math.max(...shelves.map(t=>t.y));
  const obstacles = components.filter(a=>a.y+H>low-8 && a.y<high+8);
  const preferred = Math.min(...shelves.map(t=>t.lo));
  const candidates = [preferred,...obstacles.flatMap(a=>[a.x-20,a.x+W+20])]
    .sort((a,b)=>Math.abs(a-preferred)-Math.abs(b-preferred));
  const rail = candidates.find(x=>obstacles.every(a=>x<a.x-8 || x>a.x+W+8)) ?? preferred;

  const drawing = shape('svg',{class:'period-overlay','aria-hidden':'true'});
  let path = low===high ? '' : `M${rail} ${low}V${high}`;
  for (const t of shelves) path += `M${Math.min(rail,t.lo)} ${t.y}H${Math.max(rail,t.hi)}`;
  for (const {x,pinY,trackY} of pins) path += `M${x} ${pinY}V${trackY}`;
  drawing.append(shape('path',{d:path}));
  for (const {x,pinY,trackY} of pins) {
    // Clock faces sit just outside the node so the card never masks them.
    const cy = pinY+(trackY>pinY?7:-7);
    const clock = shape('g',{class:'period-pin',transform:`translate(${x},${cy})`});
    clock.append(shape('circle',{r:6}),shape('path',{d:'M0 -3V0L2 1.5'}));
    drawing.append(clock);
  }
  precanvas.prepend(drawing);
}
