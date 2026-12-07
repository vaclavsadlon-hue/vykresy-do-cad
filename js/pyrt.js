/* pyrt.js – most mezi UI a Python jádrem ve Web Workeru */
'use strict';

const PY = (() => {
  let worker = null, ready = null, seq = 0;
  const pending = new Map();
  const listeners = new Set();

  function onProgress(fn) { listeners.add(fn); return () => listeners.delete(fn); }

  function start() {
    if (ready) return ready;
    worker = new Worker('js/worker.js');
    worker.onmessage = (ev) => {
      const m = ev.data;
      if (m.type === 'progress') { listeners.forEach(fn => fn(m)); return; }
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (m.ok) p.resolve({ ...m.result, _bin: m.bin || null });
      else { const e = new Error(m.error); e.detail = m.detail; p.reject(e); }
    };
    worker.onerror = (e) => { console.error('worker', e); };
    const base = location.href.replace(/[^/]*([?#].*)?$/, '');
    ready = send('__init', { base });
    ready.catch(() => { ready = null; });
    return ready;
  }

  function send(cmd, args, buf) {
    return new Promise((resolve, reject) => {
      const id = ++seq;
      pending.set(id, { resolve, reject });
      const transfer = buf && buf.buffer && buf.byteLength === buf.buffer.byteLength ? [buf.buffer] : [];
      worker.postMessage({ id, cmd, args, buf }, transfer);
    });
  }

  /** Zavolá příkaz z py/vykresy/api.py. buf (Uint8Array) se předá do workeru (přenesením). */
  async function call(cmd, args = {}, buf = null) {
    await start();
    return send(cmd, args, buf);
  }

  return { start, call, onProgress, get isReady() { return !!ready; } };
})();
