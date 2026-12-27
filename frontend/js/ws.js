import { store } from './store.js';
import { apiFetch, getKey } from './api.js';

let socket = null;
let retryTimer = null;
let retries = 0;
let wantId = null;

const TERMINAL = new Set(['done', 'failed', 'cancelled', 'needs_human', 'interrupted']);

// After a dropped connection, reload what we missed so the timeline has no gaps.

async function resync(id) {
  try {
    const [rr, er] = await Promise.all([
      apiFetch(`/api/runs/${id}`),
      apiFetch(`/api/runs/${id}/events`)
    ]);

    if (!rr.ok || !er.ok || store.get().runId !== id) return;

    const run = await rr.json();
    const payload = await er.json();
    const events = Array.isArray(payload) ? payload : [];

    store.set(s => ({
      run,
      events,
      hunks: events.filter(e => e?.hunk).map(e => e.hunk),
      cursor: s.playing ? events.length - 1 : s.cursor,
    }));
  } catch (error) {
    console.error('Run resync failed:', error);
  }
}


export function connect(id, isRetry = false) {
  const attempts = isRetry ? retries : 0;
  disconnect();
  retries = attempts;
  wantId = id;
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const key = getKey();
  socket = new WebSocket(`${proto}//${location.host}/ws/${id}${key ? '?key=' + encodeURIComponent(key) : ''}`);

  socket.onopen = () => { store.set({ connected: true }); resync(id); retries = 0; };
  socket.onclose = () => {
    store.set({ connected: false });
    const run = store.get().run;
    if (wantId === id && run && !TERMINAL.has(run.status) && retries < 8) {
      retries += 1;
      retryTimer = setTimeout(() => connect(id, true), Math.min(1000 * 2 ** retries, 15000));
    }
  };

  socket.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === 'done') {
      store.set(s => ({
        run: s.run ? { ...s.run, status: msg.status || 'done', failure_reason: msg.reason || '' } : s.run,
      }));
      return;
    }
    if (msg.node) {
      store.set(s => {
        const events = [...s.events, msg];
        const hunks = msg.hunk ? [...s.hunks, msg.hunk] : s.hunks;
        const runPatch = s.run ? { ...s.run } : null;
        if (runPatch) {
          if (msg.total_tokens !== undefined) runPatch.total_tokens = msg.total_tokens;
          if (msg.total_cost !== undefined) runPatch.total_cost = msg.total_cost;
          if (msg.total_iterations !== undefined) runPatch.iterations = msg.total_iterations;
          if (msg.issue_title) runPatch.issue_title = msg.issue_title;
          if (msg.branch_name) runPatch.branch_name = msg.branch_name;
          if (msg.pr_url) { runPatch.pr_url = msg.pr_url; runPatch.status = 'done'; }
        }
        const cursor = s.playing ? events.length - 1 : s.cursor;
        return { events, hunks, run: runPatch, cursor };
      });
    }
  };

  socket.onerror = () => store.set({ connected: false });
}

export function disconnect() {
  wantId = null;
  retries = 0;
  clearTimeout(retryTimer);
  if (socket) { socket.onclose = null; socket.close(); socket = null; }
  store.set({ connected: false });
}

export function sendApprove() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'approve' }));
}

export function sendSteer(text) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'steer', text }));
}

export function sendPause() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'pause' }));
}

export function sendResume() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'resume' }));
}

export function sendCancel() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'cancel' }));
}
