import { NODE_LABELS } from '../store.js';

const NODE_ORDER = ['analyze','localize','plan','gate','code','verify','debug','review','publish'];

export function renderTimeline(events, cursor, steerMessages) {
  events = Array.isArray(events) ? events : [];
  steerMessages = Array.isArray(steerMessages) ? steerMessages : [];
  const el = document.getElementById('tl');
  const cnt = document.getElementById('cnt');
  if (!el) return;

  if (!events.length) {
    el.innerHTML = '<p class="empty">Waiting for the first event.</p>';
    if (cnt) cnt.textContent = '';
    return;
  }

  const visible = events.slice(0, cursor + 1);
  let html = '';
  visible.forEach((ev, k) => {
    const label = NODE_LABELS[ev.node] || ev.node;
    html += `<div class="ev ${ev.kind}${k === cursor ? ' new' : ''}">
      <i></i>
      <div>
        <small>${label}</small>
        <p>${_escape(ev.text)}</p>
      </div>
    </div>`;
  });

  steerMessages.filter(m => m.at <= cursor).forEach(m => {
    html += `<div class="ev human"><i></i><div><small>You</small><p>${_escape(m.text)}</p></div></div>`;
  });

  el.innerHTML = html;
  el.scrollTop = 1e6;
  if (cnt) cnt.textContent = visible.length + ' events';
}

function _escape(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
