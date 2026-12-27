import { store } from '../store.js';
import { disconnect, sendSteer } from '../ws.js';
import { apiFetch } from '../api.js';
import { renderHeader } from './header.js';
import { renderTimeline } from './timeline.js';
import { renderGraph, updateGraphInfo } from './graph.js';
import { renderTerminal } from './terminal.js';
import { renderTests } from './tests.js';
import { renderChanges } from './changes.js';

export function renderWorkspace(root, state) {
  if (root.dataset.view !== 'workspace') {
    root.dataset.view = 'workspace';
    root.innerHTML = `
      <header id="ws-header"></header>
      <main>
        <section>
          <h2>Agent timeline <span class="sub" id="cnt"></span></h2>
          <div class="scroll" id="tl"></div>
        </section>
        <div class="center">
          <section>
            <h2>Workflow graph <span class="sub">click a node to inspect</span></h2>
            <div style="padding:6px 8px">
              <svg viewBox="0 0 760 185" width="100%" id="g" role="img" aria-label="Agent workflow graph"></svg>
              <div class="sub" id="ni" style="padding:0 6px 4px">Select a node to see its latest output.</div>
            </div>
          </section>
          <div class="low">
            <section>
              <h2>Sandbox terminal <span class="sub" id="sbx">isolated sandbox</span></h2>
              <pre class="term" id="term"></pre>
            </section>
            <section>
              <h2>Tests <span class="sub" id="tsum"></span></h2>
              <div class="scroll" id="tests"></div>
            </section>
          </div>
        </div>
        <section>
          <h2>Changes <span class="sub" id="dsum"></span></h2>
          <div class="scroll" id="df"></div>
        </section>
      </main>
      <footer>
        <input type="text" id="steer" placeholder="Steer the agent, e.g. reuse the existing Money class" aria-label="Steer the agent">
        <button id="send">Send to agent</button>
        <input type="range" id="sc" min="0" value="0" aria-label="Replay position">
        <span class="sub" id="pos"></span>
        <button id="back-btn" style="margin-left:auto">← Runs</button>
      </footer>`;

    document.getElementById('back-btn').onclick = () => {
      disconnect();
      store.set({ view: 'home', runId: null, run: null, events: [], hunks: [], hunkDecisions: {}, selectedNode: null });
    };

    document.getElementById('sc').oninput = e => {
      store.set({ cursor: +e.target.value, playing: false });
    };

    const send = () => {
      const v = document.getElementById('steer').value.trim();
      if (!v) return;
      sendSteer(v);
      const id = store.get().runId;
      if (id) {
        apiFetch(`/api/runs/${id}/steer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: v }),
        }).catch(() => {});
      }
      store.set(s => ({ steerMessages: [...s.steerMessages, { at: Math.max(0, s.cursor), text: v }] }));
      document.getElementById('steer').value = '';
    };
    document.getElementById('send').onclick = send;
    document.getElementById('steer').onkeydown = e => { if (e.key === 'Enter') send(); };

    renderGraph();
  }

const events = Array.isArray(state.events) ? state.events : [];
const cursor = Number.isFinite(state.cursor) ? state.cursor : -1;
const steerMessages = Array.isArray(state.steerMessages) ? state.steerMessages : [];
const hunks = Array.isArray(state.hunks) ? state.hunks : [];
const hunkDecisions = state.hunkDecisions || {};
const selectedNode = state.selectedNode;

  renderHeader(state);
  renderTimeline(events, cursor, steerMessages);
  updateGraph(events, cursor);
  updateGraphInfo(selectedNode, events, cursor);
  renderTerminal(events, cursor);
  renderTests(events, cursor);
  renderChanges(hunks, events, cursor, hunkDecisions);

  const sc = document.getElementById('sc');
  if (sc) {
    sc.max = Math.max(0, events.length - 1);
    if (sc !== document.activeElement) sc.value = Math.max(0, cursor);
  }
  const pos = document.getElementById('pos');
  if (pos) pos.textContent = events.length === 0 ? 'Step 0' : `Step ${cursor + 1} of ${events.length}`;
}

function updateGraph(events, cursor) {
  const done = new Set();
  for (let k = 0; k < cursor; k++) done.add(events[k]?.node);
  const cur = cursor >= 0 ? events[cursor] : null;

  document.querySelectorAll('.n').forEach(el => {
    const node = el.dataset.node;
    let c = 'n';
    if (cur?.node === node) c += cur.kind === 'bad' ? ' act bad' : ' act';
    else if (done.has(node)) c += ' done';
    el.setAttribute('class', c);
  });

  document.querySelectorAll('.edge').forEach(el => {
    const target = el.dataset.target;
    const on = cur && cur.node === target;
    el.setAttribute('class', 'edge' + (on ? ' on' : ''));
  });
}
