import { store } from '../store.js';
import { connect } from '../ws.js';
import { apiFetch, errorText, loadCsrfToken } from '../api.js';

let _polling = null;

async function loadBudget() {
  try {
    const resp = await apiFetch('/api/budget');
    if (resp.ok) {
      store.set({ budget: await resp.json() });
    }
  } catch (_) {}
}

export function renderHome(root, state) {
  if (root.dataset.view !== 'home') {
    root.dataset.view = 'home';
    root.innerHTML = `
      <div class="home">
        <div class="home-card">
          <h1>Junior Dev Agent</h1>
          <p>Give it a GitHub issue and it will analyze, plan, code, test and open a PR — automatically.</p>
          <form id="run-form">
            <div class="form-group">
              <label>GitHub Repository URL</label>
              <input id="repo-url" type="text" placeholder="https://github.com/owner/repo" required pattern="(https://)?github\\.com/[A-Za-z0-9_.\\-]+/[A-Za-z0-9_.\\-]+/?">
            </div>
            <div class="form-group">
              <label>Issue Number</label>
              <input id="issue-num" type="number" placeholder="214" min="1" required>
            </div>
            <button class="btn-primary" type="submit" id="start-btn">Start Agent Run</button>
            <div class="error-msg" id="form-error"></div>
          </form>
        </div>
        <div class="runs-list" id="runs-list">
          <h2>Recent Runs</h2>
          <div id="runs-items"></div>
        </div>
      </div>`;

    loadCsrfToken();
    loadBudget();

    document.getElementById('run-form').onsubmit = async e => {
      e.preventDefault();
      const btn = document.getElementById('start-btn');
      const err = document.getElementById('form-error');
      btn.disabled = true;
      btn.textContent = 'Starting…';
      err.textContent = '';
      try {
        const resp = await apiFetch('/api/runs', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            repo_url: document.getElementById('repo-url').value.trim(),
            issue_number: parseInt(document.getElementById('issue-num').value, 10),
          }),
        });
        if (!resp.ok) throw new Error(await errorText(resp));
        const run = await resp.json();
        store.set({
          view: 'workspace',
          runId: run.id,
          run,
          events: [],
          hunks: [],
          hunkDecisions: {},
          selectedNode: null,
          cursor: -1,
          playing: true,
          approved: false,
          steerMessages: [],
        });
        connect(run.id);
      } catch (ex) {
        err.textContent = ex.message;
        btn.disabled = false;
        btn.textContent = 'Start Agent Run';
      }
    };

    _startPolling();
  }

  _renderRuns(state.runs);
}

function _renderRuns(runs) {
  const el = document.getElementById('runs-items');
  if (!el) return;
  if (!runs.length) { el.innerHTML = '<p class="empty" style="font-size:12px">No runs yet.</p>'; return; }
  el.innerHTML = runs.map(r => `
    <div class="run-item" data-id="${_escape(r.id)}">
      <span class="run-status ${_escape(r.status)}">${_escape(r.status.replace("_", " "))}</span>
      <div class="run-meta">
        <strong>${_escape(r.issue_title || `Issue #${r.issue_number}`)}</strong>
        <span>${_escape(r.repo_url.replace('https://github.com/', ''))} · #${r.issue_number}</span>
      </div>
    </div>`).join('');

  el.querySelectorAll('.run-item').forEach(item => {
    item.onclick = async () => {
      const id = item.dataset.id;
      const run = runs.find(r => r.id === id);
      const evResp = await apiFetch(`/api/runs/${id}/events`);
      const events = await evResp.json();
      const hunks = events.filter(e => e.hunk).map(e => e.hunk);
      const approved = events.some(e => e.node === 'gate' && e.text === 'Approved the plan.');
      store.set({
        view: 'workspace',
        runId: id,
        run,
        events,
        hunks,
        hunkDecisions: {},
        selectedNode: null,
        cursor: events.length - 1,
        playing: run.status === 'running',
        approved,
        steerMessages: [],
      });
      if (run.status === 'running') connect(id);
    };
  });
}

async function _startPolling() {
  if (_polling) return;
  _polling = setInterval(async () => {
    if (store.get().view !== 'home') { clearInterval(_polling); _polling = null; return; }
    try {
      const resp = await apiFetch('/api/runs');
      if (!resp.ok) return;
      const runs = await resp.json();
      store.set({ runs });
    } catch (_) {}
  }, 3000);
  try {
    const resp = await apiFetch('/api/runs');
    if (resp.ok) store.set({ runs: await resp.json() });
  } catch (_) {}
}

function _escape(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
