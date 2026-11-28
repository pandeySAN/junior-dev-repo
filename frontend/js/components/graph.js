import { store, NODE_LABELS } from '../store.js';

const NODES = [
  ['analyze',  'Analyze',    20,  20],
  ['localize', 'Localize',  150,  20],
  ['plan',     'Plan',      280,  20],
  ['gate',     'Human gate',410,  20],
  ['code',     'Code',      540,  20],
  ['verify',   'Verify',    540, 110],
  ['debug',    'Debug',     410, 110],
  ['review',   'Review',    280, 110],
  ['publish',  'Open PR',   150, 110],
];

const EDGES = [
  [0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,5],[5,7],[7,8]
];

export function renderGraph() {
  const g = document.getElementById('g');
  if (!g) return;

  let svg = `<defs><marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M0 0L8 4L0 8z" fill="var(--mut)"/></marker></defs>`;

  EDGES.forEach(([a, b], i) => {
    const A = NODES[a], B = NODES[b];
    const loop = a === 6 && b === 5;
    let x1 = A[2]+55, y1 = A[3]+18, x2 = B[2]+55, y2 = B[3]+18;
    if (A[3] === B[3]) { x1 = A[2]+(B[2]>A[2]?110:0); x2 = B[2]+(B[2]>A[2]?0:110); }
    else { y1 = A[3]+(B[3]>A[3]?36:0); y2 = B[3]+(B[3]>A[3]?0:36); }
    let d;
    if (loop) { x1=A[2]+80; y1=A[3]; x2=B[2]+30; y2=B[3]+36; d=`M${x1} ${y1} L${x2+50} ${y2}`; }
    else if (a===5&&b===6) { d=`M${A[2]+30} ${A[3]} L${B[2]+80} ${B[3]+36}`; }
    else { d=`M${x1} ${y1} L${x2} ${y2}`; }
    svg += `<path class="edge" id="e${i}" data-target="${NODES[b][0]}" d="${d}" marker-end="url(#ar)"/>`;
  });

  NODES.forEach((n, i) => {
    svg += `<g class="n" id="n${i}" data-node="${n[0]}" tabindex="0" role="button" aria-label="${n[1]}" style="cursor:pointer">
      <rect x="${n[2]}" y="${n[3]}" width="110" height="36" rx="8"/>
      <text x="${n[2]+55}" y="${n[3]+23}" text-anchor="middle">${n[1]}</text>
    </g>`;
  });

  g.innerHTML = svg;

  NODES.forEach((n, i) => {
    const el = document.getElementById('n'+i);
    const select = () => {
      store.set({ selectedNode: n[0] });
    };
    el?.addEventListener('click', select);
    el?.addEventListener('keydown', e => { if (e.key==='Enter'||e.key===' ') { e.preventDefault(); select(); } });
  });
}

export function updateGraphInfo(selectedNode, events, cursor) {
  const ni = document.getElementById('ni');
  if (!ni) return;
  if (!selectedNode || cursor < 0) {
    ni.textContent = 'Select a node to see its latest output.';
    return;
  }
  let last = null;
  for (let i = 0; i <= cursor && i < events.length; i++) {
    if (events[i].node === selectedNode) last = events[i];
  }
  const label = NODE_LABELS[selectedNode] || selectedNode;
  ni.textContent = last ? `${label}: ${last.text}` : `${label}: not reached yet.`;
}
