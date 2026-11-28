import { store } from '../store.js';
import { sendSteer } from '../ws.js';

export function renderChanges(hunks, events, cursor, decisions = {}) {
  const el = document.getElementById('df');
  const dsum = document.getElementById('dsum');
  if (!el) return;

  const visible = events.slice(0, cursor + 1);
  const hunksSoFar = [];
  visible.forEach(ev => { if (ev.hunk) hunksSoFar.push(ev.hunk); });

  if (!hunksSoFar.length) {
    el.innerHTML = '<p class="empty">No edits yet. Changes appear here as the agent writes them.</p>';
    if (dsum) dsum.textContent = '';
    return;
  }

  let html = '';
  hunksSoFar.forEach((h, k) => {
    const diffHtml = (h.lines || []).map(([cls, text]) =>
      `<div class="${cls}">${_escape(text)}</div>`
    ).join('');

    const decision = decisions[k];
    const actionsHtml = decision
      ? `<span class="sub">${decision === 'Asked' ? 'Question sent to the agent' : decision + ' by you'}</span>`
      : `<button data-a="Accepted" data-k="${k}">Accept</button><button data-a="Rejected" data-k="${k}">Reject</button><button data-a="Asked" data-k="${k}" data-file="${_escape(h.file)}">Ask why</button>`;

    html += `<div class="hunk">
      <header><code>${_escape(h.file)}</code><span class="sub">hunk ${k+1}</span></header>
      <div class="diff">${diffHtml}</div>
      ${h.description ? `<div class="note">Agent: ${_escape(h.description)}</div>` : ''}
      <div class="hk">${actionsHtml}</div>
    </div>`;
  });

  el.innerHTML = html;
  if (dsum) dsum.textContent = hunksSoFar.length + ' hunks';

  el.querySelectorAll('.hk button').forEach(btn => {
    btn.onclick = () => {
      const k = btn.dataset.k;
      const action = btn.dataset.a;
      if (action === 'Asked') {
        const msg = `Explain the change in ${btn.dataset.file}`;
        sendSteer(msg);
      }
      store.set(s => ({
        hunkDecisions: { ...s.hunkDecisions, [k]: action },
      }));
    };
  });
}

function _escape(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
