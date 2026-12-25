const NODE_LABELS = {
  analyze: 'Analyze', localize: 'Localize', plan: 'Plan',
  gate: 'Human gate', code: 'Code', verify: 'Verify',
  debug: 'Debug', review: 'Review', publish: 'Open PR',
};

function createStore(initial) {
  let state = { ...initial };
  const listeners = new Set();
  return {
    get: () => state,
    set(patch) {
      state = typeof patch === 'function' ? patch(state) : { ...state, ...patch };
      listeners.forEach(fn => fn(state));
    },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
}

export const store = createStore({
  view: 'home',
  runs: [],
  runId: null,
  run: null,
  events: [],
  hunks: [],
  hunkDecisions: {},
  selectedNode: null,
  connected: false,
  playing: true,
  cursor: -1,
  approved: false,
  steerMessages: [],
  theme: null,
  budget: null,
});

export { NODE_LABELS };
