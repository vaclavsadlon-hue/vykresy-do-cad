/* store.js – projekty v IndexedDB (zůstávají v telefonu i bez internetu) + fronta zápisů do cloudu */
'use strict';

const Store = (() => {
  /* zápis 47: ?cloud=fake&zarizeni=B → vlastní místní úložiště „jiného zařízení“ (test dvou zařízení v jednom prohlížeči;
     falešný cloud zůstává společný). Mimo testovací cloud se parametr ignoruje. */
  const ZAR = /[?&]cloud=fake\b/.test(location.search) ? ((/[?&]zarizeni=([\w-]+)/.exec(location.search) || [])[1] || '') : '';
  const DBNAME = 'vykresy' + (ZAR ? '-zarizeni-' + ZAR : '');
  let dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise((res, rej) => {
      const r = indexedDB.open(DBNAME, 2);
      r.onupgradeneeded = (ev) => {
        const d = r.result;
        if (ev.oldVersion < 1) d.createObjectStore('projects', { keyPath: 'id' });
        if (ev.oldVersion < 2) d.createObjectStore('queue', { keyPath: 'seq', autoIncrement: true });   // fronta pro cloud
      };
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    return dbp;
  }
  async function tx(mode, fn, store = 'projects') {
    const d = await db();
    return new Promise((res, rej) => {
      const t = d.transaction(store, mode);
      const st = t.objectStore(store);
      const out = fn(st);
      t.oncomplete = () => res(out && 'result' in out ? out.result : undefined);
      t.onerror = () => rej(t.error);
      t.onabort = () => rej(t.error || new Error('Uložení se nepodařilo (málo místa?)'));
    });
  }
  const put = (p) => tx('readwrite', st => st.put(p));
  const get = (id) => tx('readonly', st => st.get(id));
  const del = (id) => tx('readwrite', st => st.delete(id));
  const summary = (p) => ({ id: p.id, name: p.name, updated: p.updated, thumb: p.thumb, source: p.source, owner: p.owner || null,
    hasAi: !!p.ai, reading: !!(p.read && p.read.parts && Object.keys(p.read.parts).length && !p.read.finished && !p.ai), warnings: p.result ? p.result.warnings.length : null });
  async function list() {
    const all = await tx('readonly', st => st.getAll());
    return (all || []).map(summary).sort((a, b) => b.updated - a.updated);
  }
  async function persist() {
    try { if (navigator.storage && navigator.storage.persist) return await navigator.storage.persist(); } catch (e) { /* nic */ }
    return false;
  }
  /* fronta: {seq, user, kind, key, ...} – zpracovává ji cloud.js v pořadí seq */
  const queue = {
    add: (item) => tx('readwrite', st => st.add(item), 'queue'),
    put: (item) => tx('readwrite', st => st.put(item), 'queue'),
    del: (seq) => tx('readwrite', st => st.delete(seq), 'queue'),
    all: () => tx('readonly', st => st.getAll(), 'queue').then(a => a || []),
  };
  return { put, get, del, list, summary, persist, queue, zarizeni: ZAR };
})();
