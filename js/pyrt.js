/* pyrt.js – most mezi UI a Python jádrem ve Web Workeru
 *
 * Pád workeru (nedostatek paměti, fatální chyba Pyodide) nesmí nechat aplikaci viset:
 * čekající volání se zamítnou s chybou (e.crashed = true), worker se ukončí a při dalším
 * volání se jádro spustí znovu (PY.generation se zvýší → aplikace ví, že musí list nahrát znovu).
 */
'use strict';

const PY = (() => {
  let worker = null, ready = null, seq = 0, generation = 0, startRec = null;
  const START_KEY = 'vykresy.jadro.starty';     // posledních 10 startů jádra (Diagnostika)
  const SLOW_WARM_MS = 20000;                   // teplý start delší než toto → záznam do protokolu chyb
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

  /* ---------- měření startu jádra ---------- */
  function startHistory() { try { const a = JSON.parse(localStorage.getItem(START_KEY) || '[]'); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function saveStart(rec) {
    try { const a = startHistory().filter(r => r.id !== rec.id); a.push(rec); localStorage.setItem(START_KEY, JSON.stringify(a.slice(-10))); } catch (e) { /* nic */ }
  }
  /** časy z workeru (ms od jeho vytvoření) → záznam s délkami fází */
  function applyTiming(t) {
    if (!startRec || !t) return;
    const d = (a, b) => (t[a] != null && t[b] != null ? t[b] - t[a] : null);
    Object.assign(startRec, {
      warm: t.warm, worker_ms: t.init,                  // vytvoření workeru → začátek init (stažení + spuštění worker.js)
      pyodide_ms: d('init', 'pyodide'), packages_ms: d('pyodide', 'packages'), files_ms: d('packages', 'files'),
      import_ms: d('files', 'ready'), ping_ms: d('ready', 'info'), ezdxf_ms: d('info', 'ezdxf'), ezdxf_total_ms: t.ezdxf != null ? t.ezdxf : null,
      ezdxf_error: t.ezdxf_error || undefined, mode: t.mode || undefined,
    });
    saveStart(startRec);
  }
  function startText(r) {
    if (!r) return '';
    const s = (v) => (v == null ? '–' : (v / 1000).toFixed(1) + ' s');
    return `${r.warm ? 'teplý' : r.warm === false ? 'studený' : '?'} start ${s(r.ready_ms)} (Pyodide ${s(r.pyodide_ms)}, numpy+OpenCV ${s(r.packages_ms)}, ` +
      `soubory ${s(r.files_ms)}, import ${s(r.import_ms)}), ezdxf +${s(r.ezdxf_ms)}${r.ezdxf_error ? ' – CHYBA: ' + r.ezdxf_error : ''}`;
  }
  function reportStart(final) {
    const r = startRec; if (!r) return;
    try { if (typeof Diag !== 'undefined') Diag.event('core_start', { ...r, final: !!final }); } catch (e) { /* nic */ }
    if (!final || typeof ErrLog === 'undefined') return;
    // do protokolu: studený start (první spuštění / po vyčištění cache), pomalý teplý start, chyba ezdxf
    if (r.warm === false || r.ezdxf_error || (r.ready_ms || 0) > SLOW_WARM_MS) ErrLog.note('výpočetní jádro', 'start jádra: ' + startText(r), { start: r });
  }

  function start() {
    if (ready) return ready;
    generation++;
    const t0 = performance.now();
    startRec = { id: Date.now(), t: new Date().toISOString(), gen: generation, online: navigator.onLine };
    worker = new Worker('js/worker.js?v=20');
    worker.onmessage = (ev) => {
      const m = ev.data;
      if (m.type === 'progress') { listeners.forEach(fn => fn(m)); return; }
      if (m.type === 'timing') { applyTiming(m.timing); reportStart(true); return; }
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
    ready.then((info) => {
      if (!startRec) return;
      startRec.ready_ms = Math.round(performance.now() - t0);             // vytvoření workeru → jádro připravené (hlavní vlákno)
      startRec.since_load_ms = Math.round(performance.now());             // od začátku načítání stránky
      applyTiming(info && info.timing);
      saveStart(startRec); reportStart(false);
    }, (e) => { if (startRec) { startRec.error = String(e && e.message || e).slice(0, 300); saveStart(startRec); } });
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

  return { start, call, onProgress, memory, restart, startHistory, startText, get lastStart() { return startRec; }, isMemoryError: (e) => !!(e && (e.memory || MEM_RE.test(String(e.message) + ' ' + String(e.detail || '')))),
    get isReady() { return !!ready; }, get generation() { return generation; } };
})();

// Jádro začne startovat hned při načtení tohoto skriptu (dřív, než se stáhne a spustí zbytek appky);
// App.init (startCore) ho jen převezme. Vypnout: window.__bezPrestartuJadra = true před načtením skriptu.
if (!window.__bezPrestartuJadra) { try { PY.start(); } catch (e) { /* App.init to zkusí znovu */ } }
