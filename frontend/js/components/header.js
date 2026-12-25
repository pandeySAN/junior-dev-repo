import { store } from '../store.js';
import { sendApprove, sendPause, sendResume } from '../ws.js';
import { apiFetch } from '../api.js';

export function renderHeader(state) {
  const el = document.getElementById('ws-header');
  if (!el) return;

  const { run, events, cursor, connected, playing, budget } = state;
  const curEv = cursor >= 0 ? events[cursor] : null;
  const isGate = !!(curEv?.is_gate && !state.approved);
  const isDone = run?.status === 'done';
  const isFailed = run?.status === 'failed' || run?.status === 'interrupted';
  const needsHuman = run?.status === 'needs_human';

  const tokens = run?.total_tokens || 0;
  const cost = run?.total_cost || 0;
  const iters = run?.iterations || 0;
  const maxTokens = budget?.max_tokens_per_run ?? 60000;
  const maxCost = budget?.max_cost_per_run ?? 2;
  const maxIters = budget?.max_iterations ?? 6;
  const tokenPct = Math.min(100, tokens / maxTokens * 100);
  const costPct = Math.min(100, cost / maxCost * 100);
  const iterPct = Math.min(100, iters / maxIters * 100);

  const statusText = isDone
    ? (run?.pr_url ? `Done: PR opened` : 'Done')
    : needsHuman
    ? 'Stopped: needs a human'
    : isFailed
    ? (run?.status === 'interrupted' ? 'Interrupted by server restart' : 'Failed')
    : isGate
    ? 'Needs your approval'
    : (connected && playing)
    ? 'Running'
    : 'Paused';

  const isLive = connected && playing && !isGate && !isDone && !isFailed && !needsHuman;
  const tokLabel = tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}k` : `${tokens}`;

  el.innerHTML = `
    <div>
      <h1>${_escape(run?.issue_title || `Issue #${run?.issue_number}`)}</h1>
      <div class="sub">${_escape(run?.repo_url || '')} · issue #${run?.issue_number}${run?.branch_name ? ' · branch ' + _escape(run.branch_name) : ''}</div>
    </div>
    <span class="chip ${isLive ? 'live' : ''}" id="status-chip">
      <span class="dot"></span><span>${statusText}</span>
    </span>
    <div class="meters">
      <div class="meter"><b><span>Tokens</span><span>${tokLabel} / ${(maxTokens / 1000).toFixed(0)}k</span></b><div class="bar"><i style="width:${tokenPct}%"></i></div></div>
      <div class="meter"><b><span>Cost</span><span>$${cost.toFixed(2)} / $${maxCost.toFixed(2)}</span></b><div class="bar"><i style="width:${costPct}%"></i></div></div>
      <div class="meter"><b><span>Iterations</span><span>${iters}/${maxIters}</span></b><div class="bar"><i style="width:${iterPct}%"></i></div></div>
    </div>
    <div class="ctl">
      <button id="pp-btn">${playing ? 'Pause' : 'Resume'}</button>
      <button id="ap-btn" class="pri ${isGate ? 'need' : ''}" ${!isGate ? 'disabled' : ''}>Approve plan</button>
      <button id="th-btn">Switch theme</button>
    </div>`;

  el.querySelector('#pp-btn')?.addEventListener('click', () => {
    const next = !store.get().playing;
    if (next) {
      sendResume();
      store.set(s => ({ playing: true, cursor: s.events.length ? s.events.length - 1 : -1 }));
    } else {
      sendPause();
      store.set({ playing: false });
    }
  });

  el.querySelector('#ap-btn')?.addEventListener('click', async () => {
    sendApprove();
    if (run?.id) {
      apiFetch(`/api/runs/${run.id}/approve`, { method: 'POST' }).catch(() => {});
    }
    store.set({ approved: true });
  });

  el.querySelector('#th-btn')?.addEventListener('click', () => {
    const r = document.documentElement;
    const dark = matchMedia('(prefers-color-scheme:dark)').matches;
    const now = r.dataset.theme || (dark ? 'dark' : 'light');
    r.dataset.theme = now === 'dark' ? 'light' : 'dark';
  });
}

function _escape(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
