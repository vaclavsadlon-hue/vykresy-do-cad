/* historie.js – verze čtení u projektu (historie), porovnání, obnova, sloučení a dočtení nejistých míst
 *
 * Každé dokončené čtení = samostatná verze: datum, model, režim, cena a tokeny, výsledek tak, jak ho Claude
 * přečetl, upozornění, odkaz na sken (cesta + SHA-256 srovnaného listu), pozdější ruční opravy a exporty.
 * Verze se ukládají hned do IndexedDB (vlastní databáze „vykresy-historie“, funguje offline) a do cloudu
 * přes stávající frontu zápisů (Cloud – tabulka `cteni`, RLS: každý jen svoje). Sloupce historie přidává
 * migrace supabase/migrace/20261210_03_historie_cteni.sql; bez ní se do cloudu posílá jen to, co unese
 * původní schéma (sloučené verze jako čtení s modelem „shoda“), zbytek zůstane v zařízení.
 *
 * Napojení na app.js (háčky): afterRead, afterReconstruct, afterExport, ensure, render; z panelu „Verze“
 * volá App.applyAi (obnova / sloučení) a App.readDrawing (dočtení, druhé čtení).
 */
'use strict';

const Historie = (() => {
  const DBN = 'vykresy-historie';
  const nowIso = () => new Date().toISOString();
  const newId = () => 'v' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const clone = (o) => (o == null ? o : JSON.parse(JSON.stringify(o)));
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const DEPTH = { fast: 'rychlé', check: 'důkladné', max: 'nejdetailnější', test: 'test', slouceni: 'sloučení', claude_code: 'Claude Code na PC' };
  const ZDROJ = { cteni: 'Čtení', test: 'Testovací čtení', docteni: 'Dočtení výřezů', slouceni: 'Sloučená', import: 'Původní čtení', obnova: 'Obnova', claude_code: 'Claude Code na PC' };

  /* ================================================================ místní úložiště */
  let dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise((res, rej) => {
      const r = indexedDB.open(DBN, 1);
      r.onupgradeneeded = () => { const s = r.result.createObjectStore('verze', { keyPath: 'id' }); s.createIndex('projekt', 'projekt_id'); };
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    return dbp;
  }
  async function tx(mode, fn) {
    const d = await db();
    return new Promise((res, rej) => {
      const t = d.transaction('verze', mode), o = fn(t.objectStore('verze'));
      t.oncomplete = () => res(o && 'result' in o ? o.result : undefined);
      t.onerror = () => rej(t.error);
      t.onabort = () => rej(t.error || new Error('Uložení verze se nepodařilo (málo místa?)'));
    });
  }
  const putLocal = (v) => tx('readwrite', s => s.put(v));
  const getLocal = (id) => tx('readonly', s => s.get(id));
  const listLocal = (pid) => tx('readonly', s => s.index('projekt').getAll(pid)).then(a => a || []);
  const delLocalProject = async (pid) => { for (const v of await listLocal(pid)) await tx('readwrite', s => s.delete(v.id)); };

  /* ================================================================ cloud (přes frontu Cloud) */
  const hasCloud = () => typeof Cloud !== 'undefined' && Cloud.user && Cloud.ready;
  const mine = (p) => hasCloud() && Cloud.mine(p);
  let extCols = null;          // null = nezjištěno, true/false = jsou v `cteni` sloupce historie (migrace 02)
  async function checkCols() {
    if (extCols !== null || !hasCloud()) return extCols;
    try { await Cloud._debug.be.select('cteni', { cols: 'id,zdroj,cislo,opravy,sken', limit: 1 }); extCols = true; }
    catch (e) { const c = Cloud._debug.classify(e); if (!c.net) extCols = false; }        // bez spojení: zjistit příště
    return extCols;
  }
  const LIGHT = 'id,projekt_id,model,rezim,usage,cena_usd,tokeny_vstup,tokeny_vystup,stav,zahajeno,dokonceno';
  const LIGHT_EXT = ',cislo,zdroj,opravy_pocet,upozorneni,sken,slouceno_z,shoda,exporty';
  function baseRow(v) {
    const u = v.usage || {};
    return { id: v.id, projekt_id: v.projekt_id, model: v.model || null, rezim: v.rezim || null, cfg: v.cfg || null, usage: v.usage || null,
      tokeny_vstup: u.input || 0, tokeny_vystup: u.output || 0, cena_usd: u.usd != null ? Math.round(u.usd * 10000) / 10000 : 0,
      stav: 'hotovo', vysledek: v.vysledek, zahajeno: v.kdy, upraveno: nowIso(), dokonceno: v.kdy };
  }
  function extRow(v) {
    return { id: v.id, projekt_id: v.projekt_id, cislo: v.cislo, zdroj: v.zdroj, opravy: v.opravy || null, opravy_pocet: v.opravy_pocet || 0,
      upozorneni: v.upozorneni || null, sken: v.sken || null, slouceno_z: v.slouceno_z || null, pokryti: v.pokryti || null,
      shoda: v.shoda || null, exporty: v.exporty || [] };
  }
  /** verze → fronta zápisů (idempotentní upsert podle id; novější zápis téže verze nahradí neodeslaný starší) */
  async function syncVersion(p, v, opts = {}) {
    if (!mine(p)) return false;
    const own = v.zdroj === 'slouceni' || v.zdroj === 'import' || v.zdroj === 'obnova' || v.zdroj === 'claude_code';   // u čtení zapsal řádek `cteni` už Cloud.saveRead (čtení z Claude Code ne)
    const ext = await checkCols();
    if (own || opts.base) {
      const row = baseRow(v);
      if (!own) { delete row.zahajeno; row.stav = v.stav || 'hotovo'; }
      await Cloud._debug.enqueue({ kind: 'upsert', table: 'cteni', key: 'verze0:' + v.id, row });
    }
    if (ext) await Cloud._debug.enqueue({ kind: 'upsert', table: 'cteni', key: 'verze:' + v.id, row: extRow(v) });
    v.synced = !!(own || opts.base || ext); await putLocal(v);
    return true;
  }
  /** sken, ze kterého čtení vzniklo: cesta srovnaného listu v účtu + otisk. Jiný list než u dřívější verze → kopie k verzi. */
  async function sheetRef(p, prev) {
    let sha = p.sheetSha || null;
    try {
      if (!sha && p.sheetPng && crypto.subtle) {
        const h = await crypto.subtle.digest('SHA-256', await p.sheetPng.arrayBuffer());
        sha = p.sheetSha = [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
      }
    } catch (e) { /* otisk je jen pomůcka */ }
    const sh = p.sheet || {};
    const ref = { cesta: p.cloudSheet || null, sha256: sha, w: sh.w || null, h: sh.h || null, dpi: sh.dpi || null, zdroj: sh.source || null, velikost: p.sheetPng ? p.sheetPng.size : null };
    const other = prev.find(v => v.sken && v.sken.sha256 && sha && v.sken.sha256 !== sha);
    return { ref, copy: !!other };
  }

  /* ================================================================ verze */
  async function versions(pid) {
    const loc = await listLocal(pid).catch(() => []);
    return loc.sort((a, b) => (a.cislo || 0) - (b.cislo || 0) || String(a.kdy).localeCompare(String(b.kdy)));
  }
  /** seznam verzí: místní + z cloudu (projekt otevřený na jiném zařízení); z cloudu jen lehké údaje */
  let cache = null;            // {pid, t, rows} – řádky z cloudu, aby se panel nepřekresloval dotazem při každé opravě
  async function list(p) {
    const loc = await versions(p.id);
    if (!mine(p)) return loc;
    try {
      if (!cache || cache.pid !== p.id || Date.now() - cache.t > 120000) cache = { pid: p.id, t: Date.now(), rows: null };
      const ext = await checkCols();
      const rows = cache.rows || (cache.rows = await Cloud._debug.be.select('cteni', { cols: LIGHT + (ext ? LIGHT_EXT : ''), eq: { projekt_id: p.id }, order: 'zahajeno', asc: true }));
      const byId = new Map(loc.map(v => [v.id, v]));
      for (const r of rows) {
        if (byId.has(r.id) || !['hotovo', 'neuplne'].includes(r.stav)) continue;
        byId.set(r.id, { id: r.id, projekt_id: p.id, owner: p.owner, cislo: r.cislo || null, kdy: r.dokonceno || r.zahajeno, zdroj: r.zdroj || (r.model === 'test' ? 'test' : 'cteni'),
          model: r.model, rezim: r.rezim, usage: r.usage, upozorneni: r.upozorneni || null, sken: r.sken || null, slouceno_z: r.slouceno_z || null,
          shoda: r.shoda || null, exporty: r.exporty || [], opravy_pocet: r.opravy_pocet || 0, remote: true });
      }
      const all = [...byId.values()].sort((a, b) => String(a.kdy).localeCompare(String(b.kdy)));
      let n = 0; for (const v of all) { if (v.cislo) n = Math.max(n, v.cislo); else v.cislo = ++n; }
      return all.sort((a, b) => a.cislo - b.cislo);
    } catch (e) { return loc; }
  }
  /** plná verze (výsledek, opravy) – z cloudu se stáhne a uloží do zařízení */
  async function full(p, v) {
    if (v.vysledek) return v;
    const loc = await getLocal(v.id);
    if (loc && loc.vysledek) return loc;
    const ext = await checkCols();
    const [r] = await Cloud._debug.be.select('cteni', { cols: 'vysledek,cfg' + (ext ? ',opravy,pokryti' : ''), eq: { id: v.id } });
    if (!r || !r.vysledek) throw new Error('Výsledek verze v cloudu nenalezen.');
    const f = { ...v, vysledek: r.vysledek, cfg: r.cfg || null, opravy: r.opravy || null, pokryti: r.pokryti || null, remote: false, synced: true };
    delete f.remote;
    await putLocal(f);
    return f;
  }
  const nextNo = async (p) => (await list(p)).reduce((a, v) => Math.max(a, v.cislo || 0), 0) + 1;
  const warnCount = (ai) => (ai && ai.warnings ? ai.warnings.length : 0);

  async function create(p, fields) {
    const prev = await versions(p.id);
    const sk = await sheetRef(p, prev);
    const v = {
      id: fields.id || newId(), projekt_id: p.id, owner: p.owner || null, cislo: await nextNo(p), kdy: nowIso(),
      zdroj: 'cteni', model: null, rezim: null, cfg: null, usage: null, vysledek: null, opravy: null, opravy_pocet: 0,
      upozorneni: null, sken: sk.ref, slouceno_z: null, pokryti: null, shoda: null, exporty: [], ...fields,
      id: fields.id || newId(),            // `id: undefined` z fields nesmí přepsat nové id (čtení z Claude Code, zápis 42)
    };
    if (!v.upozorneni) v.upozorneni = { cteni: warnCount(v.vysledek), nejista: (v.shoda && v.shoda.uncertain ? v.shoda.uncertain.length : Shoda.uncertainOf(v.vysledek || {}).length), rekonstrukce: null };
    const old = await getLocal(v.id);
    if (old) { v.cislo = old.cislo; v.exporty = old.exporty || []; v.kdy = old.kdy; }
    await putLocal(v);
    if (sk.copy && mine(p) && p.sheetPng) {                // jiný list než dřív → uložit i ten, ze kterého verze vznikla
      const path = `${Cloud.user.id}/${p.id}/verze/${v.id}_list.png`;
      v.sken.cesta = path;
      Cloud._debug.enqueue({ kind: 'upload', path, blob: p.sheetPng, label: 'list verze', table: 'skeny',
        row: { id: `${v.id}_list`, projekt_id: p.id, druh: 'list', cesta: path, mime: 'image/png', velikost: p.sheetPng.size, sirka: v.sken.w, vyska: v.sken.h, dpi: v.sken.dpi, meta: { verze: v.id } } });
      await putLocal(v);
    }
    await syncVersion(p, v);
    return v;
  }

  /** aktivní verze projektu */
  const activeId = (p) => p.verze || p.cteniId || (p.read && p.read.id) || null;
  function setActive(p, v) { p.verze = v.id; p.cteniId = v.id; }

  /**
   * [háček] čtení doběhlo (app.readDrawing, po uložení výsledku). Uloží verzi; u dočtení / druhého čtení
   * (cfg.focus) navíc sloučí s výchozími verzemi a sloučený výsledek nastaví jako project.ai.
   */
  async function afterRead(p, r, info = {}) {
    try {
      const cfg = info.cfg || (p.read && p.read.cfg) || {};
      const focus = info.zdroj ? null : cfg.focus || null;
      const u = r.usage || {};
      // id verze = id řádku `cteni`, který zapsal Cloud.saveRead (u testu nové id, pokud řádek nevznikl)
      // [zápis 42] čtení z Claude Code na PC: vlastní verze (nový id), ne řádek rozpracovaného čtení přes API
      let id = info.test || info.zdroj ? null : (p.read && p.read.id) || null;
      if (info.test && mine(p) && p.cteniId && !(await getLocal(p.cteniId))) id = p.cteniId;
      const v = await create(p, {
        id: id || undefined,
        zdroj: info.zdroj || (info.test ? 'test' : focus ? (focus.tiles ? 'docteni' : 'cteni') : 'cteni'),
        model: info.test ? 'test' : info.zdroj ? (u.model || info.zdroj) : (cfg.model || u.model || null), rezim: info.test ? 'test' : info.zdroj ? (info.rezim || info.zdroj) : (cfg.depth || null),
        cfg: info.test || info.zdroj ? null : clone({ ...cfg, apiKey: undefined }), usage: clone(u), vysledek: clone(r.result),
        pokryti: focus && focus.tiles ? focus.cover : null, stav: r.failedKeys && r.failedKeys.length ? 'neuplne' : 'hotovo',
      });
      setActive(p, v);
      if (focus && focus.base && focus.base.length) {
        const m = await mergeIds(p, focus.base.concat(v.id), { auto: true });
        p.ai = m.ai; setActive(p, m.v);
        return { merged: m.v, version: v };
      }
      return { version: v };
    } catch (e) { if (typeof ErrLog !== 'undefined') ErrLog.add('historie – uložení verze', e); return null; }
  }

  /** sloučení verzí (ids) → nová verze „Sloučená“ */
  async function mergeIds(p, ids, opts = {}) {
    const all = await list(p);
    const vs = [];
    for (const id of ids) { const v = all.find(x => x.id === id) || await getLocal(id); if (v) vs.push(await full(p, v)); }
    if (vs.length < 2) throw new Error('Ke sloučení jsou potřeba aspoň 2 verze se výsledkem.');
    const reads = vs.map(v => ({ id: v.id, data: v.vysledek, cover: v.pokryti || null }));
    const W = p.sheet.w, H = p.sheet.h;
    const m = Shoda.merge(reads, W, H);
    const st = m.stats;
    const cost = vs.reduce((a, v) => a + ((v.usage && v.usage.usd) || 0), 0);
    const v = await create(p, {
      zdroj: 'slouceni', model: 'shoda', rezim: 'slouceni', vysledek: m.result, slouceno_z: vs.map(x => x.id),
      usage: { usd: 0, input: 0, output: 0, requests: 0, zdroje_usd: Math.round(cost * 10000) / 10000 },
      shoda: { N: st.N, agree: st.agree, majority: st.majority, conflict: st.conflict, single: st.single, kinds: st.kinds, uncertain: st.uncertain.slice(0, 300) },
    });
    v.upozorneni = { cteni: warnCount(m.result), nejista: st.uncertain.length, rekonstrukce: null };
    await putLocal(v); await syncVersion(p, v);
    op('slouceni_verzi', `sloučeny verze ${vs.map(x => '#' + x.cislo).join(' + ')}: shoda ${st.agree}, spor ${st.conflict}, jen v části ${st.single}`, { verze: v.id, z: v.slouceno_z, auto: !!opts.auto }, p.id);
    return { v, ai: clone(m.result), stats: st };
  }

  /** [háček] po přepočtu: ruční opravy aktivní verze a počet upozornění rekonstrukce */
  async function afterReconstruct(p) {
    try {
      const id = activeId(p);
      if (!id || !p.ai) return;
      let v = await getLocal(id);
      if (!v) { await ensure(p); v = await getLocal(activeId(p)); if (!v) return; }
      const now = JSON.stringify(p.ai), orig = JSON.stringify(v.vysledek);
      const opravy = now === orig ? null : clone(p.ai);
      const rek = p.result ? p.result.warnings.length : null;
      if (JSON.stringify(opravy) === JSON.stringify(v.opravy || null) && v.upozorneni && v.upozorneni.rekonstrukce === rek) return;
      v.opravy = opravy;
      v.opravy_pocet = opravy && p.sheet ? Shoda.changes(v.vysledek, p.ai, p.sheet.w, p.sheet.h) : 0;
      v.upozorneni = { ...(v.upozorneni || {}), rekonstrukce: rek };
      await putLocal(v); await syncVersion(p, v);
    } catch (e) { if (typeof ErrLog !== 'undefined') ErrLog.add('historie – opravy', e); }
  }
  /** [háček] export: záznam k aktivní verzi */
  async function afterExport(p, ex) {
    try {
      const v = await getLocal(activeId(p));
      if (!v || !ex) return;
      v.exporty = (v.exporty || []).concat([{ kdy: nowIso(), soubory: [ex.dxf, ex.png, ex.txt].filter(Boolean).map(f => ({ name: f.name, size: f.size })),
        entit: ex.report ? ex.report.entities : null, chyb: ex.report ? ex.report.errors : null, opravy_pocet: v.opravy_pocet || 0 }]).slice(-50);
      await putLocal(v); await syncVersion(p, v);
    } catch (e) { if (typeof ErrLog !== 'undefined') ErrLog.add('historie – export', e); }
  }
  /** [háček] otevření projektu: projekty přečtené před zavedením historie dostanou verzi z uloženého čtení */
  async function ensure(p) {
    try {
      if (!p || !p.ai) return;
      const loc = await versions(p.id);
      if (mine(p)) for (const v of loc) if (!v.synced) await syncVersion(p, v, { base: true });     // projekt mezitím nahraný do účtu
      const rid = p.read && p.read.finished && p.read.id;
      if (rid && !loc.some(v => v.id === rid)) {
        const parts = p.read.parts ? Object.keys(p.read.parts).length : 0;
        await create(p, { id: rid, zdroj: 'cteni', model: p.read.cfg && p.read.cfg.model, rezim: p.read.cfg && p.read.cfg.depth, cfg: clone(p.read.cfg),
          usage: clone(p.read.usage || p.usage), vysledek: clone(p.ai), poznamka: `doplněno z uloženého čtení (${parts} částí)` });
      } else if (!loc.length && !(mine(p) && (await list(p)).length)) {
        const v = await create(p, { zdroj: 'import', model: p.usage && p.usage.model, rezim: null, usage: clone(p.usage), vysledek: clone(p.ai) });
        if (!p.verze) setActive(p, v);
      }
    } catch (e) { if (typeof ErrLog !== 'undefined') ErrLog.add('historie – doplnění verze', e); }
  }

  const op = (typ, popis, par, pid) => { try { if (typeof Cloud !== 'undefined' && Cloud.user) Cloud.op(typ, popis, par, pid); } catch (e) { /* nic */ } };

  /** obnova (použití) verze: její opravený nebo původní výsledek se stane aktuálními daty projektu */
  async function restore(p, id, which) {
    const v = await full(p, (await list(p)).find(x => x.id === id) || await getLocal(id));
    const ai = which === 'puvodni' || !v.opravy ? v.vysledek : v.opravy;
    setActive(p, v);
    op('obnova_verze', `použita verze #${v.cislo} (${ZDROJ[v.zdroj] || v.zdroj}${which === 'puvodni' ? ', bez ručních oprav' : ''})`, { verze: v.id }, p.id);
    await App.applyAi(clone(ai), `Použita verze #${v.cislo}.`);
    return v;
  }

  /** nejistá místa aktivní verze a výřezy, které je pokrývají */
  async function uncertainPlan(p) {
    const v = await getLocal(activeId(p));
    if (!v) return null;
    const pts = v.shoda && v.shoda.uncertain ? v.shoda.uncertain : Shoda.uncertainOf(v.vysledek || p.ai || {});
    const s = App.settings;
    const t = Shoda.tilesFor(pts, p.sheet, s.tiles || 'auto');
    const base = v.zdroj === 'slouceni' && v.slouceno_z ? v.slouceno_z : [v.id];
    return { v, pts, ...t, base };
  }
  /** dočtení jen výřezů s nejistými místy (rychlé čtení bez přehledu) a sloučení s výchozími čteními */
  async function focusRead(p) {
    const pl = await uncertainPlan(p);
    if (!pl || !pl.focus.length) return App.toast('Aktivní verze nemá nejistá místa k dočtení.');
    const same = (await versions(p.id)).find(v => v.zdroj === 'docteni' && v.cfg && v.cfg.focus &&
      JSON.stringify(v.cfg.focus.tiles) === JSON.stringify(pl.focus) && JSON.stringify(v.cfg.focus.base) === JSON.stringify(pl.base));
    if (same && confirm(`Tyto výřezy už byly dočtené (verze #${same.cislo}). Jen je znovu sloučit (nic se neplatí)?\n\nZrušit = dočíst znovu (zaplatí se).`)) {
      const m = await mergeIds(p, pl.base.concat(same.id));
      setActive(p, m.v);
      return App.applyAi(m.ai, `Sloučeno znovu: verze #${m.v.cislo}.`);
    }
    const skip = pl.tiles.map((_, i) => i).filter(i => !pl.focus.includes(i));
    const cover = pl.focus.map(i => pl.tiles[i].core);
    return App.readDrawing('new', { cfg: { depth: 'fast', overview: false, skip, focus: { base: pl.base, tiles: pl.focus, cover } },
      label: `Dočtení nejistých míst: ${pl.pts.length} míst ve ${pl.focus.length} z ${pl.tiles.length} výřezů (verze #${pl.v.cislo}). Výsledek se sloučí s předchozím čtením.` });
  }
  /** druhé celé čtení, které se po dokončení sloučí s aktivní verzí */
  async function secondRead(p) {
    const v = await getLocal(activeId(p));
    if (!v) return App.toast('Nejdřív výkres přečtěte.');
    const base = v.zdroj === 'slouceni' && v.slouceno_z ? v.slouceno_z.filter(Boolean) : [v.id];
    return App.readDrawing('new', { cfg: { focus: { base, tiles: null, cover: null } },
      label: `Druhé nezávislé čtení celého listu. Po dokončení se sloučí s verzí #${v.cislo}: shoda zvýší jistotu, rozdíly se označí ke kontrole.` });
  }

  /* ================================================================ panel „Verze“ */
  let paneReady = false, sel = new Set(), diffHtml = '', renderSeq = 0;
  function ensurePane() {
    if (paneReady) return !!document.getElementById('verzeBox');
    const tabs = document.getElementById('revTabs');
    if (!tabs) return false;
    paneReady = true;
    const b = document.createElement('button');
    b.dataset.tab = 'verze'; b.innerHTML = 'Verze <span id="cntVer" class="badge"></span>';
    tabs.appendChild(b);
    const pane = document.createElement('div');
    pane.className = 'tabpane'; pane.dataset.pane = 'verze';
    pane.innerHTML = '<div id="verzeBox" class="verze"></div>';
    const panes = tabs.parentElement.querySelectorAll('.tabpane');
    (panes.length ? panes[panes.length - 1] : tabs).after(pane);
    b.addEventListener('click', () => {
      for (const x of tabs.querySelectorAll('button')) x.classList.toggle('on', x === b);
      for (const x of tabs.parentElement.querySelectorAll('.tabpane')) x.classList.toggle('on', x === pane);
    });
    return true;
  }
  const money = (u) => (u == null ? '' : `$${Number(u).toFixed(u < 1 ? 3 : 2)}`);
  function vLine(v) {
    const u = v.usage || {};
    const parts = [new Date(v.kdy).toLocaleString('cs-CZ')];
    if (v.zdroj === 'slouceni') parts.push(`z ${(v.slouceno_z || []).length} čtení, zdarma`);
    else if (v.model) parts.push(`${String(v.model).replace('claude-', '').replace(/-(\d)-(\d)$/, ' $1.$2')}${v.rezim ? ', ' + (DEPTH[v.rezim] || v.rezim) : ''}`);
    if (u.usd) parts.push(money(u.usd));
    if (u.input || u.output) parts.push(`${Math.round(((u.input || 0) + (u.output || 0)) / 1000)} tis. tokenů`);
    return parts.join(' · ');
  }
  function vTags(v, act) {
    const t = [];
    if (act) t.push('<span class="tag ok" data-icon="check">aktivní</span>');
    const up = v.upozorneni || {};
    if (up.nejista) t.push(`<span class="tag" title="Místa ke kontrole (nízká jistota, spor, nečitelné)">${up.nejista} nejistých</span>`);
    if (up.rekonstrukce != null) t.push(`<span class="tag" title="Upozornění po výpočtu modelu">${up.rekonstrukce} upozornění</span>`);
    if (v.shoda) t.push(`<span class="tag" title="Shoda / spor / jen v části čtení">shoda ${v.shoda.agree} · spor ${v.shoda.conflict} · jen v části ${v.shoda.single}</span>`);
    if (v.opravy_pocet) t.push(`<span class="tag" title="Ruční opravy proti přečtenému">opraveno ${v.opravy_pocet}×</span>`);
    if ((v.exporty || []).length) t.push(`<span class="tag" data-icon="download" title="Exporty z této verze">export ${v.exporty.length}×</span>`);
    if (v.remote) t.push('<span class="tag cloud" data-icon="cloud" title="Jen v cloudu – při použití se stáhne">v cloudu</span>');
    else if (v.synced) t.push('<span class="tag ok" data-icon="cloud-check" title="Uloženo v účtu">v účtu</span>');
    return t.join(' ');
  }
  async function render(p) {
    if (!ensurePane()) return;
    const box = document.getElementById('verzeBox'), cnt = document.getElementById('cntVer');
    const my = ++renderSeq;
    if (!p) { box.innerHTML = '<p class="muted">Žádný projekt.</p>'; cnt.textContent = ''; return; }
    let vs = [];
    try { vs = await list(p); } catch (e) { vs = await versions(p.id); }
    if (my !== renderSeq) return;
    cnt.textContent = vs.length || '';
    for (const id of [...sel]) if (!vs.some(v => v.id === id)) sel.delete(id);
    const act = activeId(p);
    const pl = p.ai ? await uncertainPlan(p).catch(() => null) : null;
    if (my !== renderSeq) return;
    let est = null;
    if (pl && pl.focus.length) {
      try { est = AI.estimate(p.sheet, { ...App.readCfg(), depth: 'fast', overview: false, skip: pl.tiles.map((_, i) => i).filter(i => !pl.focus.includes(i)) }); } catch (e) { est = null; }
    }
    let full1 = null;
    try { full1 = AI.estimate(p.sheet, App.readCfg()); } catch (e) { full1 = null; }
    const h = [];
    h.push('<div class="verze-akce">');
    h.push(`<button class="btn small" data-act="focus" data-icon="target" ${pl && pl.focus.length ? '' : 'disabled'} title="Znovu přečte jen výřezy s nejistými místy a výsledek sloučí">Dočíst nejistá místa${pl && pl.focus.length ? ` (${pl.focus.length} výřezů${est ? ', ≈ ' + money(est.usd) : ''})` : ''}</button>`);
    h.push(`<button class="btn small" data-act="second" data-icon="search" ${p.ai ? '' : 'disabled'} title="Druhé nezávislé čtení celého listu, po dokončení se sloučí">Přečíst podruhé a sloučit${full1 ? ` (≈ ${money(full1.usd)})` : ''}</button>`);
    h.push(`<button class="btn small" data-act="cmp" data-icon="layers" ${sel.size === 2 ? '' : 'disabled'}>Porovnat vybrané</button>`);
    h.push(`<button class="btn small" data-act="merge" data-icon="copy" ${sel.size >= 2 ? '' : 'disabled'}>Sloučit vybrané${sel.size >= 2 ? ` (${sel.size})` : ''}</button>`);
    h.push('</div>');
    if (pl && pl.pts.length) h.push(`<p class="muted small">Aktivní verze má ${pl.pts.length} nejistých míst (nízká jistota, spor mezi čteními, nečitelné) ve ${pl.focus.length} z ${pl.tiles.length} výřezů.</p>`);
    if (!vs.length) h.push(`<p class="muted">${p.ai ? 'Verze se doplňují…' : 'Po přečtení výkresu se tu uloží každé čtení jako verze (i s cenou, opravami a exporty).'}</p>`);
    h.push('<div class="list">');
    for (const v of vs.slice().reverse()) {
      const a = v.id === act;
      const src = v.zdroj === 'slouceni' && v.slouceno_z ? ` (${v.slouceno_z.map(id => { const x = vs.find(y => y.id === id); return x ? '#' + x.cislo : '?'; }).join(' + ')})` : '';
      h.push(`<div class="item verze-v${a ? ' on' : ''}" data-id="${esc(v.id)}">
        <input type="checkbox" class="sel" aria-label="Vybrat verzi #${v.cislo}" ${sel.has(v.id) ? 'checked' : ''}>
        <div class="meta"><b>#${v.cislo} ${esc(ZDROJ[v.zdroj] || v.zdroj)}${esc(src)}</b><span class="muted small">${esc(vLine(v))}</span><span class="small">${vTags(v, a)}</span></div>
        ${a ? '' : '<button class="btn small" data-act="use" data-icon="resume">Použít</button>'}
        ${v.opravy_pocet ? '<button class="btn small" data-act="orig" title="Použít výsledek čtení bez ručních oprav">Bez oprav</button>' : ''}
      </div>`);
    }
    h.push('</div>');
    h.push(`<div id="verzeDiff">${diffHtml}</div>`);
    box.innerHTML = h.join('');
    box.querySelectorAll('.verze-v .sel').forEach(ch => ch.addEventListener('change', () => {
      const id = ch.closest('.verze-v').dataset.id; if (ch.checked) sel.add(id); else sel.delete(id); render(App.project);
    }));
    box.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => action(b.dataset.act, b.closest('.verze-v') && b.closest('.verze-v').dataset.id)));
  }

  async function action(act, id) {
    const p = App.project;
    if (!p) return;
    try {
      if (act === 'use' || act === 'orig') {
        if (!confirm('Použít tuto verzi? Ruční opravy aktuální verze zůstanou uložené v ní a dá se k nim kdykoli vrátit.')) return;
        await restore(p, id, act === 'orig' ? 'puvodni' : 'opravy');
      } else if (act === 'cmp') {
        const [a, b] = await Promise.all([...sel].map(async x => full(p, (await list(p)).find(v => v.id === x))));
        const [A, B] = (a.cislo || 0) <= (b.cislo || 0) ? [a, b] : [b, a];
        diffHtml = diffView(A, B, Shoda.diff(A.opravy || A.vysledek, B.opravy || B.vysledek, p.sheet.w, p.sheet.h));
      } else if (act === 'merge') {
        const ids = (await list(p)).filter(v => sel.has(v.id)).map(v => v.id);
        App.busy('Slučuji verze…');
        const m = await mergeIds(p, ids);
        sel.clear();
        App.idle();
        setActive(p, m.v);
        await App.applyAi(m.ai, `Sloučeno do verze #${m.v.cislo}: shoda ${m.stats.agree}, spor ${m.stats.conflict}, jen v části ${m.stats.single}.`);
      } else if (act === 'focus') await focusRead(p);
      else if (act === 'second') await secondRead(p);
    } catch (e) { App.error(e, 'historie'); }
    render(App.project);
  }

  function diffView(A, B, d) {
    const li = (s) => `<li>${s}</li>`;
    const h = [`<h4>Porovnání #${A.cislo} → #${B.cislo}</h4>`,
      `<p class="small">Stejné: ${d.total.same} · změněné: ${d.total.changed} · jen v #${A.cislo}: ${d.total.onlyA} · jen v #${B.cislo}: ${d.total.onlyB}${A.opravy || B.opravy ? ' (porovnávají se verze včetně ručních oprav)' : ''}</p>`];
    for (const k of Shoda.VALUE_KEYS) {
      const x = d.kinds[k];
      if (!x.changed.length && !x.onlyA.length && !x.onlyB.length) continue;
      h.push(`<details open><summary><b>${esc(x.name)}</b>: změněno ${x.changed.length}, jen v #${A.cislo} ${x.onlyA.length}, jen v #${B.cislo} ${x.onlyB.length}, stejné ${x.same}</summary><ul class="small">` +
        x.changed.slice(0, 60).map(c => li(`<a href="#" data-zoom="${c.x},${c.y}">„${esc(c.a)}“ → „${esc(c.b)}“</a>`)).join('') +
        x.onlyA.slice(0, 40).map(c => li(`<a href="#" data-zoom="${c.x},${c.y}">jen v #${A.cislo}: „${esc(c.a)}“</a>`)).join('') +
        x.onlyB.slice(0, 40).map(c => li(`<a href="#" data-zoom="${c.x},${c.y}">jen v #${B.cislo}: „${esc(c.b)}“</a>`)).join('') + '</ul></details>');
    }
    const names = { walls: 'zdi', hatch_regions: 'šrafy', insulation: 'izolace', axes: 'osy', stairs: 'schodiště', symbols: 'značky', notes: 'poznámky', unreadable: 'nečitelná místa', warnings: 'upozornění' };
    const cn = Object.entries(d.counts).filter(([, c]) => c[0] !== c[1]).map(([k, c]) => `${names[k] || k} ${c[0]} → ${c[1]}`);
    if (cn.length) h.push(`<p class="small">Ostatní prvky: ${esc(cn.join(', '))}</p>`);
    if (d.header.length) h.push(`<p class="small">Hlavička a razítko: ${d.header.map(r => `${esc(r[0])}: „${esc(r[1] ?? '')}“ → „${esc(r[2] ?? '')}“`).join('; ')}</p>`);
    if (!d.total.changed && !d.total.onlyA && !d.total.onlyB && !cn.length) h.push('<p class="small ok">Verze se v kótách, textech ani prvcích neliší.</p>');
    return h.join('');
  }
  document.addEventListener('click', (e) => {            // odkaz v porovnání → přiblížit místo na výkrese
    const a = e.target.closest && e.target.closest('#verzeDiff [data-zoom]');
    if (!a) return;
    e.preventDefault();
    const [x, y] = a.dataset.zoom.split(',').map(Number);
    if (typeof Review !== 'undefined') Review.zoomTo(x, y, 30);
  });

  /* ================================================================ testy (nastroje/test_historie.html) */
  async function _test(ok, ctx) {
    const { truth, sheet, simRead, clone: cl } = ctx;
    const applied = [];
    const AppStub = { settings: { tiles: 'auto', model: 'claude-opus-5-5', effort: 'high', depth: 'check' }, readCfg: () => ({ model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'check', maxImage: 2400 }),
      toast() {}, busy() {}, idle() {}, error(e) { throw e; }, project: null, applyAi: async (ai, msg) => { applied.push(msg); AppStub.project.ai = ai; }, readDrawing: async (mode, o) => { applied.push(o); } };
    const realApp = window.App; window.App = AppStub;
    try {
      const p = { id: 'test-hist-' + Date.now().toString(36), name: 'Test', sheet: { ...sheet, source: 'pdf', paper_mm: [420, 297] }, owner: null,
        sheetPng: new Blob([new Uint8Array([1, 2, 3, 4])], { type: 'image/png' }), ai: null };
      AppStub.project = p;
      const A = simRead(101), B = simRead(102);
      // 1) první čtení
      p.read = { id: 'r1-' + p.id, cfg: { model: 'claude-opus-5-5', depth: 'check', tiles: 'auto' }, finished: true };
      p.ai = cl(A);
      const r1 = await afterRead(p, { result: A, usage: { input: 300000, output: 120000, usd: 5.1, requests: 25, model: 'claude-opus-5-5' } }, { cfg: p.read.cfg });
      ok('historie: čtení uloženo jako verze #1 (model, režim, cena, tokeny, výsledek, sken s otiskem SHA-256)', r1 && r1.version.cislo === 1 && r1.version.model === 'claude-opus-5-5' &&
        r1.version.rezim === 'check' && r1.version.usage.usd === 5.1 && r1.version.vysledek.dimensions.length === A.dimensions.length && /^[0-9a-f]{64}$/.test(r1.version.sken.sha256), r1 && r1.version.sken.sha256);
      // 2) ruční oprava + přepočet + export
      p.ai.dimensions[0].value_text = 'OPRAVENO'; p.result = { warnings: [{}, {}, {}] };
      await afterReconstruct(p);
      await afterExport(p, { dxf: { name: 'a.dxf', size: 10 }, png: { name: 'a.png', size: 20 }, txt: { name: 'a.txt', size: 5 }, report: { entities: 123, errors: 0 } });
      const v1 = await getLocal(r1.version.id);
      ok('historie: ruční oprava a export zapsány k aktivní verzi', v1.opravy && v1.opravy.dimensions[0].value_text === 'OPRAVENO' && v1.opravy_pocet === 1 &&
        v1.vysledek.dimensions[0].value_text !== 'OPRAVENO' && v1.exporty.length === 1 && v1.exporty[0].entit === 123 && v1.upozorneni.rekonstrukce === 3, `opravy ${v1.opravy_pocet}, exporty ${v1.exporty.length}`);
      // 3) druhé čtení se sloučením (cfg.focus bez výřezů)
      p.read = { id: 'r2-' + p.id, cfg: { model: 'claude-opus-5-5', depth: 'check', tiles: 'auto', focus: { base: [r1.version.id], tiles: null, cover: null } }, finished: true };
      const r2 = await afterRead(p, { result: B, usage: { usd: 5.0 } }, { cfg: p.read.cfg });
      const vs = await versions(p.id);
      ok('historie: druhé čtení = verze #2, sloučení = verze #3 (aktivní, zdroje #1 + #2, zdarma)', r2 && r2.merged && vs.length === 3 && r2.merged.cislo === 3 &&
        JSON.stringify(r2.merged.slouceno_z) === JSON.stringify([r1.version.id, r2.version.id]) && p.verze === r2.merged.id && r2.merged.usage.usd === 0 && r2.merged.usage.zdroje_usd === 10.1,
        `${vs.length} verzí, shoda ${r2.merged && r2.merged.shoda.agree}, spor ${r2.merged && r2.merged.shoda.conflict}, jen v části ${r2.merged && r2.merged.shoda.single}`);
      // 4) dočtení nejistých: plán výřezů a volání čtení
      const pl = await uncertainPlan(p);
      await focusRead(p);
      const call = applied[applied.length - 1];
      ok('historie: dočtení nejistých → čtení jen vybraných výřezů (rychlé, bez přehledu), základ = obě čtení', pl.focus.length > 0 && pl.focus.length < pl.tiles.length && call && call.cfg &&
        call.cfg.overview === false && call.cfg.depth === 'fast' && call.cfg.skip.length === pl.tiles.length - pl.focus.length && call.cfg.focus.base.length === 2,
        `${pl.pts.length} míst → ${pl.focus.length} z ${pl.tiles.length} výřezů`);
      // dokončení dočtení (simulace: nové čtení jen pokrytých výřezů)
      const C = simRead(103);
      const part = cl(C);
      const inC = (x, y) => call.cfg.focus.cover.some(c => x >= c.x0 && x < c.x1 && y >= c.y0 && y < c.y1);
      for (const k of Shoda.VALUE_KEYS) part[k] = part[k].filter(it => { const q = Shoda.KINDS[k].pos(it); return inC(q[0], q[1]); });
      p.read = { id: 'r3-' + p.id, cfg: { model: 'claude-opus-5-5', depth: 'fast', tiles: 'auto', overview: false, skip: call.cfg.skip, focus: call.cfg.focus }, finished: true };
      const r3 = await afterRead(p, { result: part, usage: { usd: 0.8 } }, { cfg: p.read.cfg });
      ok('historie: dočtení = verze #4 (pokrytí jen výřezů) + sloučení #5 se 3 zdroji; nejistých míst ubylo', r3 && r3.version.zdroj === 'docteni' && r3.version.pokryti.length === pl.focus.length &&
        r3.merged && r3.merged.slouceno_z.length === 3 && r3.merged.upozorneni.nejista < r2.merged.upozorneni.nejista,
        `nejistých ${r2.merged.upozorneni.nejista} → ${r3.merged && r3.merged.upozorneni.nejista}`);
      // 5) stejné dočtení znovu → nabídka jen sloučit (nic se neplatí)
      const oldConfirm = window.confirm; let asked = '';
      window.confirm = (m) => { asked = m; return true; };
      p.verze = r2.merged.id;                       // zpět na sloučení #3 → stejný plán výřezů
      const n0 = applied.length;
      await focusRead(p);
      window.confirm = oldConfirm;
      ok('historie: opakované dočtení stejných výřezů → jen znovu sloučit, bez placení', /už byly dočtené/.test(asked) && applied.length === n0 + 1 && typeof applied[n0] === 'string', applied[n0]);
      // 6) obnova verze #1 s opravami i bez nich
      await restore(p, r1.version.id, 'opravy');
      const okOpr = p.ai.dimensions[0].value_text === 'OPRAVENO' && p.verze === r1.version.id;
      await restore(p, r1.version.id, 'puvodni');
      ok('historie: obnova verze #1 – s ručními opravami i původní čtení', okOpr && p.ai.dimensions[0].value_text !== 'OPRAVENO');
      // 7) porovnání #1 a #2
      const d = Shoda.diff(A, B, sheet.w, sheet.h);
      ok('historie: porovnání dvou čtení vrací změny kót / textů a počty prvků', d.total.same > 20 && d.counts.walls.length === 2, JSON.stringify(d.total));
      // 8) doplnění verze u projektu přečteného před historií
      const q = { ...p, id: p.id + '-stary', verze: null, cteniId: null, read: null, ai: cl(A), usage: { usd: 4 } };
      await ensure(q);
      const qv = await versions(q.id);
      ok('historie: starý projekt bez historie dostane verzi „Původní čtení“', qv.length === 1 && qv[0].zdroj === 'import' && q.verze === qv[0].id);
      // 9) panel verzí v DOM (bez app – jen vykreslení)
      const fake = document.createElement('div');
      fake.innerHTML = '<div class="tabs" id="revTabs"><button data-tab="warn" class="on">Upozornění</button></div><div class="tabpane on" data-pane="warn"></div>';
      document.body.appendChild(fake);
      paneReady = false;
      await render(p);
      const items = document.querySelectorAll('#verzeBox .verze-v');
      ok('historie: panel „Verze“ – záložka, 6 verzí (i znovu sloučená #6), aktivní označená, tlačítka dočtení a druhého čtení', document.querySelector('#revTabs [data-tab="verze"]') && items.length === 6 &&
        document.querySelectorAll('#verzeBox .verze-v.on').length === 1 && !!document.querySelector('[data-act="focus"]') && !!document.querySelector('[data-act="second"]'), `${items.length} verzí`);
      fake.remove(); paneReady = false;
      await delLocalProject(p.id); await delLocalProject(q.id);
    } finally { window.App = realApp; }
  }

  return { afterRead, afterReconstruct, afterExport, ensure, render, list, versions, full, restore, mergeIds, focusRead, secondRead, uncertainPlan, activeId,
    deleteProject: delLocalProject, _test, _debug: { getLocal, putLocal, checkCols, syncVersion, get extCols() { return extCols; }, set extCols(v) { extCols = v; } } };
})();
