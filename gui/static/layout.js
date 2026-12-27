import {mechanical} from './channels.js';

// Coordinates use the upper-left corner of a 156 x 76 card. Keep half-grid
// offsets at bifurcations to let both paths share a single port.
function place(node, column, row) {
  node.x = Math.round(218 * column);
  node.y = Math.round(148 * row);
}

// Each row has [start column, names, optional stride] groups. Match the
// complete name set so extra or renamed modules are never dropped.
const leftHeart = [[0,'LA MV LV AV']];
const rightHeart = [[1,'RA TV RV']];
const systemic = [[1,'SV SA AO']];
const pulmonary = [[0,'PV PAT PA PValve']];
const templates = [
  // Coronary layers share penetrating vessels. Keep the coronary branch
  // inside the systemic and pulmonary loop in transmural order.
  [
    [[0,'LV AV AO S1 SA S2 SV']],
    [[3,'Epi']],
    [[-.5,'MV'],[1,'Zpa PenA Middle PenV Zpv'],[6.5,'TV']],
    [[3,'Endo']],
    [[0,'PV P2 PD P1 PA RVOT RV']]
  ],
  // Pair left/right chambers across the central mechanical (non-flow) node.
  [
    [[0,'pulmonary PV pulmonary_return']],
    [[0,'PA'],[2,'LA MV LV AV']],
    [[3,'Heart'],[5,'SA']],
    [[0,'PValve'],[2,'RV TV RA systemic']],
    [[4,'return SV']]
  ],
  [leftHeart, systemic, rightHeart, pulmonary],
  [[[1,'Left']], leftHeart, systemic, rightHeart, [[2,'Right']], pulmonary],
  [leftHeart, [[1,'bed SA aorta']], rightHeart, [[0,'pulmonary_return PV lung PValve']]],
  [
    [[0,'LA MV LV AV',4/3]],
    [[1,'return bed SA aorta']],
    [[1,'RA TV RV',1.5]],
    [[0,'pulmonary_return PV lung PValve',4/3]]
  ],
  // Liang biventricular. AO fans out downwards. Both caval paths meet at RA.
  [
    [[0,'LA MV LV AV AO']],
    [[0,'Q_PV'],[1.5,'Q_ART_U ART_U Q_AO_U Q_AO_L ART_L Q_ART_L']],
    [[0,'PV'],[1.5,'CAP_U Q_VEN_U SVC IVC Q_VEN_L CAP_L']],
    [[0,'Q_PC'],[1.5,'Q_CAP_U VEN_U Q_SVC Q_IVC VEN_L Q_CAP_L']],
    [[0,'PC'],[4,'RA']],
    [[0,'Q_PA PA PValve RV TV']]
  ],
  // Liang Fontan. Keep the lower-body tunnel separate until it reaches PA.
  [
    [[0,'MV LV AV'],[3.5,'AO']],
    [[0,'LA Q_ART_U ART_U Q_AO_U Q_AO_L ART_L Q_ART_L CAP_L']],
    [[0,'Q_PV CAP_U Q_VEN_U SVC'],[5,'Q_IVC IVC Q_CAP_L']],
    [[0,'PV Q_CAP_U VEN_U Q_SVC Q_TUN TUN Q_VEN_L VEN_L']],
    [[0,'Q_PC PC Q_PA'],[3.5,'PA']]
  ]
].map(rows => {
  const positions = new Map();
  rows.forEach((groups,y) => {
    for (const [x,names,step = 1] of groups)
      names.split(' ').forEach((name,i) => positions.set(name,[x+i*step,y]));
  });
  return positions;
});

// For user models, visit branches in flow order. Prefer an open inlet, or
// start a closed loop at a chamber. Keep the input array in solver order.
function traversal({nodes, edges}) {
  const byId = new Map(nodes.map(n => [n.id,n]));
  const next = new Map(nodes.map(n => [n.id,[]]));
  const incoming = new Set();
  for (const {from,to} of edges) {
    if (!byId.has(from) || !byId.has(to)) continue;
    next.get(from).push(byId.get(to));
    incoming.add(to);
  }
  const priority = n => mechanical(n.data.type) ? 3 :
    !incoming.has(n.id) ? 0 : n.data.type === 'Chamber' ? 1 : 2;
  const order = [], seen = new Set();
  for (const start of [...nodes].sort((a,b) => priority(a)-priority(b))) {
    const stack = [start];
    while (stack.length) {
      const n = stack.pop();
      if (seen.has(n.id)) continue;
      seen.add(n.id);
      order.push(n);
      stack.push(...next.get(n.id).sort((a,b) => priority(b)-priority(a)));
    }
  }
  return order;
}

export function layout(graph) {
  const names = new Set(graph.nodes.map(n => n.data.name));
  const positions = templates.find(p => p.size === graph.nodes.length &&
    p.size === names.size && graph.nodes.every(n => p.has(n.data.name)));
  if (positions) {
    for (const n of graph.nodes) place(n,...positions.get(n.data.name));
    return;
  }

  const ordered = traversal(graph), count = ordered.length;
  if (!count) return;
  const loop = count >= 4 && graph.edges.some(e =>
    e.from === ordered[count-1].id && e.to === ordered[0].id);
  // Use an even number of rows for a loop. The empty left margin on the
  // middle rows leaves a clear path back to the first node.
  const rows = loop ? 2*Math.max(1,Math.round(Math.sqrt(count)/2)) :
    Math.ceil(count/Math.max(4,Math.ceil(Math.sqrt(count))));
  const slots = count + (loop ? rows-2 : 0);
  let index = 0;
  for (let y = 0; y < rows; ++y) {
    const inset = loop && y > 0 && y < rows-1 ? 1 : 0;
    const width = Math.floor(slots/rows) + (y < slots%rows ? 1 : 0);
    for (let i = inset; i < width; ++i)
      place(ordered[index++], y%2 ? width-1-i+inset : i, y);
  }
}
