
export function renderTerminal(events = [], cursor = -1) {
  const el = document.getElementById('term');
  if (!el) return;

  // Protect the renderer from missing or invalid event data.
  const safeEvents = Array.isArray(events) ? events : [];
  const safeCursor = Number.isFinite(cursor) ? cursor : -1;

  const visible = safeEvents.slice(
    0,
    Math.max(0, safeCursor + 1)
  );

  let html = '';

  visible.forEach(ev => {
    if (!Array.isArray(ev?.term_lines)) return;

    ev.term_lines.forEach(line => {
      if (!Array.isArray(line) || line.length < 2) return;

      const [cls, text] = line;

      // Only allow simple CSS class names.
      const safeClass = /^[a-zA-Z0-9_-]+$/.test(String(cls))
        ? String(cls)
        : 'd';

      html += `<span class="${safeClass}">${escapeHtml(text)}</span>\n`;
    });
  });

  el.innerHTML = html || '<span class="d">sandbox idle</span>';
  el.scrollTop = el.scrollHeight;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
