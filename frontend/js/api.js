// Single place for authenticated requests. The key (if the server needs one)
// lives in sessionStorage only, so it is gone when the tab closes.
const KEY = 'jda_api_key';
const CSRF_KEY = 'jda_csrf_token';
let csrfToken = null;

export function getKey() {
  try { return sessionStorage.getItem(KEY) || ''; } catch (_) { return ''; }
}

function setKey(v) {
  try { sessionStorage.setItem(KEY, v); } catch (_) {}
}

export function getCsrfToken() {
  return csrfToken;
}

export function setCsrfToken(v) {
  csrfToken = v;
  try { sessionStorage.setItem(CSRF_KEY, v); } catch (_) {}
}

export async function loadCsrfToken() {
  try {
    const stored = sessionStorage.getItem(CSRF_KEY);
    if (stored) { csrfToken = stored; return; }
    const resp = await fetch('/api/csrf-token');
    if (resp.ok) {
      const data = await resp.json();
      setCsrfToken(data.csrf_token);
    }
  } catch (_) {}
}

export async function apiFetch(url, opts = {}, retried = false) {
  const headers = { ...(opts.headers || {}) };
  const key = getKey();
  if (key) headers['X-API-Key'] = key;
  if (csrfToken && opts.method && !/^(GET|HEAD|OPTIONS)$/i.test(opts.method)) {
    headers['X-CSRF-Token'] = csrfToken;
  }
  const resp = await fetch(url, { ...opts, headers });
  if (resp.status === 403 && !retried) {
    try { sessionStorage.removeItem(CSRF_KEY); } catch (_) {}
    await loadCsrfToken();
    return apiFetch(url, opts, true);
  }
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