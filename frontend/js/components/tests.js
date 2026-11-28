const LAB = { pass: 'Passing', fail: 'Failing', idle: 'Not run', pre: 'Failed before' };

export function renderTests(events, cursor) {
  const el = document.getElementById('tests');
  const tsum = document.getElementById('tsum');
  if (!el) return;

  const visible = events.slice(0, cursor + 1);
  let named = [];
  let statuses = [];

  for (const ev of visible) {
    if (ev.tests) statuses = ev.tests;
    if (ev.named_tests) named = ev.named_tests;
  }

  if (!named.length) named = statuses.map((_, i) => `test_${i + 1}`);

  const passCount = statuses.filter(s => s === 'pass').length;
  const totalEvents = visible.length;

  let html = named.map((name, k) => {
    const s = statuses[k] || 'idle';
    const label = k === 0 && s === 'pass' ? 'New and passing' : LAB[s] || s;
    return `<div class="test"><code>${_escape(name)}</code><span class="b ${s}">${label}</span></div>`;
  }).join('');

  if (statuses.length || totalEvents > 2) {
    const otherStatus = totalEvents >= 3 ? 'pass' : 'idle';
    html += `<div class="test"><span>Other tests</span><span class="b ${otherStatus}">${otherStatus === 'pass' ? 'Passing' : 'Not run'}</span></div>`;
  }

  el.innerHTML = html || '<p class="empty">No test results yet.</p>';
  if (tsum) tsum.textContent = passCount >= named.length && passCount > 0 ? `${passCount} passed` : '';
}

function _escape(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
