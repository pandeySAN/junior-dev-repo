export function renderTerminal(events, cursor) {
  const el = document.getElementById('term');
  if (!el) return;

  const visible = events.slice(0, cursor + 1);
  let html = '';
  visible.forEach(ev => {
    (ev.term_lines || []).forEach(([cls, text]) => {
      html += `<span class="${cls}">${_escape(text)}</span>\n`;
    });
  });

  el.innerHTML = html || '<span class="d">sandbox idle</span>';
  el.scrollTop = 1e6;
}

function _escape(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
