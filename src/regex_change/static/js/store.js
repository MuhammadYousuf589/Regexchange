// One small plain-object store. Nothing here is ever persisted.
// Listeners may name the state keys they care about; they then run only when one of those
// keys really changed (by identity), so unrelated updates never rebuild their views.

export function createStore(initial) {
  const state = { ...initial };
  const listeners = [];
  return {
    state,
    set(patch) {
      const changed = new Set();
      for (const [key, value] of Object.entries(patch)) {
        if (!Object.is(state[key], value)) changed.add(key);
      }
      Object.assign(state, patch);
      for (const { keys, fn } of listeners) {
        if (keys === null || keys.some((key) => changed.has(key))) fn(state, changed);
      }
    },
    subscribe(fn, keys) {
      listeners.push({ keys: keys || null, fn });
    },
  };
}
