/* store.js – projekty v IndexedDB (zůstávají v telefonu i bez internetu) */
'use strict';

const Store = (() => {
  let dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise((res, rej) => {
      const r = indexedDB.open('vykresy', 1);
      r.onupgradeneeded = () => r.result.createObjectStore('projects', { keyPath: 'id' });
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    return dbp;
  }
  async function tx(mode, fn) {
    const d = await db();
    return new Promise((res, rej) => {
      const t = d.transaction('projects', mode);
      const st = t.objectStore('projects');
      const out = fn(st);
      t.oncomplete = () => res(out && 'result' in out ? out.result : undefined);
      t.onerror = () => rej(t.error);
      t.onabort = () => rej(t.error || new Error('Uložení se nepodařilo (málo místa?)'));
    });
  }
  const put = (p) => tx('readwrite', st => st.put(p));
  const get = (id) => tx('readonly', st => st.get(id));
  const del = (id) => tx('readwrite', st => st.delete(id));
  async function list() {
    const all = await tx('readonly', st => st.getAll());
    return (all || []).map(p => ({ id: p.id, name: p.name, updated: p.updated, thumb: p.thumb, source: p.source,
      hasAi: !!p.ai, reading: !!(p.read && p.read.parts && Object.keys(p.read.parts).length && !p.read.finished && !p.ai), warnings: p.result ? p.result.warnings.length : null }))
      .sort((a, b) => b.updated - a.updated);
  }
  async function persist() {
    try { if (navigator.storage && navigator.storage.persist) return await navigator.storage.persist(); } catch (e) { /* nic */ }
    return false;
  }
  return { put, get, del, list, persist };
})();
