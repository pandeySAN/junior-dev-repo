
function createStore(initial) {
  let state = { ...initial };
  const listeners = new Set();

  return {
    get: () => state,

    set(patch) {
      const updates = typeof patch === 'function'
        ? patch(state)
        : patch;

      if (!updates || typeof updates !== 'object') {
        return;
      }

      // Always merge partial updates with the existing state.
      state = { ...state, ...updates };

      listeners.forEach(fn => {
        try {
          fn(state);
        } catch (error) {
          console.error('Store subscriber error:', error);
        }
      });
    },

    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}
