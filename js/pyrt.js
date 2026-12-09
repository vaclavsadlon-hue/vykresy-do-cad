/* pyrt.js – most mezi UI a Python jádrem ve Web Workeru
 *
 * Pád workeru (nedostatek paměti, fatální chyba Pyodide) nesmí nechat aplikaci viset:
 * čekající volání se zamítnou s chybou (e.crashed = true), worker se ukončí a při dalším
 * volání se jádro spustí znovu (PY.generation se zvýší → aplikace ví, že musí list nahrát znovu).
 */
'use strict';

const PY = (() => {
  let worker = null, ready = null, seq = 0, generation = 0;
  const pending = new Map();
  const listeners = new Set();
  const MEM_RE = /MemoryError|out of memory|Cannot enlarge memory|Array buffer allocation failed|Aborted\(OOM\)|memory access out of bounds|RangeError: (Maximum|Invalid array)/i;

  function onProgress(fn) { listeners.add(fn); return () => listeners.delete(fn); }

  /** ukončí worker a zamítne všechna čekající volání */
  function crash(message, detail) {
    const e = new Error(message);
    e.detail = detail || ''; e.crashed = true;
    e.memory = MEM_RE.test(message + ' ' + (detail || ''));
    try { if (worker) worker.terminate(); } catch (x) { /* nic */ }
    worker = null; ready = null;
    const all = [...pending.values()]; pending.clear();
    for (const p of all) p.reject(e);
    if (typeof ErrLog !== 'undefined') ErrLog.add('výpočetní jádro', e);
    return e;
  }

  function start() {
    if (ready) return ready;
    generation++;
    worker = new Worker('js/worker.js?v=11');
    worker.onmessage = (ev) => {
      const m = ev.data;
      if (m.type === 'progress') { listeners.forEach(fn => fn(m)); return; }
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (m.ok) p.resolve({ ...m.result, _bin: m.bin || null });
      else {
        const e = new Error(m.error);
        e.detail = m.detail; e.wasm_mb = m.wasm_mb; e.memory = MEM_RE.test((m.error || '') + ' ' + (m.detail || ''));
        if (m.fatal) {                                                   // Pyodide po fatální chybě nejde dál použít
          e.crashed = true;
          p.reject(e);
          crash('Výpočetní jádro spadlo: ' + m.error, m.detail);
          return;
        }
        p.reject(e);
      }
    };
    worker.onerror = (ev) => {
      console.error('worker', ev);
      try { ev.preventDefault(); } catch (x) { /* nic */ }
      crash('Výpočetní jádro spadlo' + (ev && ev.message ? ': ' + ev.message : ' (pravděpodobně nedostatek paměti)'), ev && ev.filename ? `${ev.filename}:${ev.lineno}` : '');
    };
    worker.onmessageerror = () => crash('Výpočetní jádro neposlalo platnou odpověď (nedostatek paměti?)');
    const base = location.href.replace(/[^/]*([?#].*)?$/, '');
    ready = send('__init', { base });
    ready.catch(() => { ready = null; });
    return ready;
  }

  function send(cmd, args, buf) {
    return new Promise((resolve, reject) => {
      if (!worker) { reject(Object.assign(new Error('Výpočetní jádro neběží.'), { crashed: true })); return; }
      const id = ++seq;
      pending.set(id, { resolve, reject, cmd });
      const transfer = buf && buf.buffer && buf.byteLength === buf.buffer.byteLength ? [buf.buffer] : [];
      try { worker.postMessage({ id, cmd, args, buf }, transfer); }
      catch (e) { pending.delete(id); reject(e); }
    });
  }

  /** Zavolá příkaz z py/vykresy/api.py. buf (Uint8Array) se předá do workeru (přenesením). */
  async function call(cmd, args = {}, buf = null) {
    await start();
    return send(cmd, args, buf);
  }

  /** paměť jádra v MB (WebAssembly – roste a neklesá, je to tedy špička od spuštění jádra) */
  async function memory() { try { return ready ? (await send('__mem')).wasm_mb : null; } catch (e) { return null; } }
  /** úmyslný restart (uvolní paměť jádra) */
  function restart() { if (worker) { try { worker.terminate(); } catch (e) { /* nic */ } } worker = null; ready = null; const all = [...pending.values()]; pending.clear(); for (const p of all) p.reject(Object.assign(new Error('Jádro restartováno.'), { crashed: true })); }

  return { start, call, onProgress, memory, restart, isMemoryError: (e) => !!(e && (e.memory || MEM_RE.test(String(e.message) + ' ' + String(e.detail || '')))),
    get isReady() { return !!ready; }, get generation() { return generation; } };
})();
