// Single place for authenticated requests. The key (if the server needs one)
// lives in sessionStorage only, so it is gone when the tab closes.
const KEY = 'jda_api_key';

export function getKey() {
  try { return sessionStorage.getItem(KEY) || ''; } catch (_) { return ''; }
}

function setKey(v) {
  try { sessionStorage.setItem(KEY, v); } catch (_) {}
}

export async function apiFetch(url, opts = {}, retried = false) {
  const headers = { ...(opts.headers || {}) };
  const key = getKey();
  if (key) headers['X-API-Key'] = key;
  const resp = await fetch(url, { ...opts, headers });
  if (resp.status === 401 && !retried) {
    const entered = window.prompt('This server needs an API key:');
    if (entered) { setKey(entered.trim()); return apiFetch(url, opts, true); }
  }
  return resp;
}

export async function errorText(resp) {
  try {
    const data = await resp.json();
    if (typeof data.detail === 'string') return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map(d => d.msg.replace(/^Value error, /, '')).join('; ');
  } catch (_) {}
  return `Request failed (${resp.status})`;
}
