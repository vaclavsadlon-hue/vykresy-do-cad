/* Test celého toku v aplikaci se skutečným Pyodide (bez API Claude):
   fotka → srovnání → čtení (simulované odpovědi, 429 na začátku, přerušení) → projekt v IndexedDB →
   znovuotevření a dokončení čtení (počítají se volání) → pád rekonstrukce (data čtení zůstanou) →
   „↻ Přepočítat“ → nedostatek paměti (úsporný režim) → restart jádra → DXF + kontrola ezdxf.
   Spuštění v otevřené aplikaci (konzole):  TEST_TOK_FOTO = 'testovaci-vykresy/IMG_3255.jpeg';
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_tok.js' }))
   Výsledek: window.TEST_TOK = { pass, rows, mereni }. Fotka je mimo git (testovaci-vykresy/). */
'use strict';
(async () => {
  const rows = [], mereni = {};
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 120000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await fn()) return true; await wait(200); } return false; };
  const $ = (id) => document.getElementById(id);
  const dlgOpen = () => !$('errDlg').hidden;
  const dlgTitle = () => $('errTitle').textContent;
  const T = () => performance.now();
  window.TEST_TOK = { running: true, rows, mereni };
  const origConfirm = window.confirm, origAnalyze = AI.analyze, origCall = PY.call;
  const setBackup = { ...App.settings };
  let projectId = null;
  try {
    window.confirm = () => true;
    window.__testPreflight = { client: { models: { retrieve: async () => ({ id: 'sim' }) } } };     // kontrola klíče před čtením bez API
    Object.assign(App.settings, { apiKey: 'sk-ant-test-neplatny', testMode: false, depth: 'check', tiles: 'auto', vector: 'auto' });
    const errStart = new Date(Date.now() - 1000).toISOString();     // protokol drží jen 50 záznamů → podle času, ne podle pořadí

    /* ---------- 1. fotka → list ---------- */
    let t = T();
    await PY.start();
    mereni.jadro_start_ms = Math.round(T() - t);
    const blob = await (await fetch(window.TEST_TOK_FOTO || 'testovaci-vykresy/IMG_3255.jpeg')).blob();
    const bm = await Img.fileToBitmap(new File([blob], 'IMG_3255.jpeg', { type: 'image/jpeg' }));
    const g = Img.toGray(bm, 0);
    const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
    const sc = Img.srcSize(bm)[0] / g.w;
    const info = await PY.call('rectify', { quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), paper: 'A3', role: 'sheet' });
    await App._debug.onSheet(info, 'IMG_3255.jpeg');
    projectId = App.project.id;
    mereni.list = `${info.w}×${info.h} px, ${Math.round(info.dpi)} DPI`;
    ok('1 fotka srovnána a uložena jako projekt', !!projectId && det.found, mereni.list);

    /* ---------- simulace Claude: data vzorového výstupu oříznutá na jádra výřezů ---------- */
    const d = await (await fetch('nastroje/test_ai_300dpi.json', { cache: 'no-store' })).json();
    const k = info.dpi / (d._test ? d._test.dpi : 300); delete d._test;
    const truth = AI.transform(AI.toResult(d), k);
    const rep = (o) => o.x1 != null ? [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2] : o.text_x != null ? [o.text_x, o.text_y] : o.label_x != null ? [o.label_x, o.label_y]
      : o.x != null ? [o.x, o.y] : o.x0 != null ? [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2] : o.polygon ? o.polygon[0] : o.polyline ? o.polyline[0] : (o.lines && o.lines[0]) ? [o.lines[0].x1, o.lines[0].y1] : null;
    const LISTS = Object.keys(truth).filter(x => Array.isArray(truth[x]) && x !== 'warnings');
    let calls = [], fail429 = 0, onCall = null;
    const simCall = async (job, tile) => {
      const key = AI.jobKey(job);
      calls.push(key);
      if (onCall) { const f = onCall(job, calls.length); if (f) throw f; }
      await wait(30);
      const res = {};
      if (job.pass === 'overview') Object.assign(res, { drawing: truth.drawing, title_block: truth.title_block, rooms: truth.rooms, warnings: truth.warnings });
      else if (job.pass !== 'check') {
        const c = job.tile.core;
        for (const key2 of LISTS) res[key2] = truth[key2].filter(o => { const p = rep(o); return p && p[0] >= c.x0 && p[0] < c.x1 && p[1] >= c.y0 && p[1] < c.y1; });
      }
      return { data: AI.transform(res, tile.scale, -tile.x * tile.scale, -tile.y * tile.scale), usage: { input_tokens: 4000, output_tokens: 2000 }, model: 'simulace' };
    };
    let extraHooks = {};
    AI.analyze = (sheet, cfg, prog, signal, hooks) => origAnalyze(sheet, cfg, prog, signal, { ...hooks, call: simCall, ignoreVisibility: true, ...extraHooks(hooks) });
    extraHooks = () => ({});

    /* ---------- 2. čtení: 2× 429 (retry-after 1 s), přerušení po 8 částech ---------- */
    onCall = (job, n) => (n <= 2 ? Object.assign(new Error('429 rate_limit_error'), { status: 429, requestID: 'req_sim_429', error: { error: { type: 'rate_limit_error' } }, headers: { get: (h) => h === 'retry-after' ? '1' : h === 'request-id' ? 'req_sim_429' : null } }) : null);
    extraHooks = (h) => ({ onPart: async (key, rec) => { await h.onPart(key, rec); if (Object.keys(App.project.read.parts).length >= 8) $('busyCancel').click(); } });
    t = T();
    await App._debug.readDrawing();
    const stored1 = await Store.get(projectId);
    await wait(500);
    const stored1b = await Store.get(projectId);
    const n1 = Object.keys(stored1b.read.parts).length;
    ok('2 dvakrát 429 → čekání a opakování (v protokolu s request id)', ErrLog.entries.filter(e => e.t >= errStart).filter(e => /limit API \(429\)/.test(e.message) && e.request_id === 'req_sim_429').length === 2,
      ErrLog.entries.filter(e => e.t >= errStart).filter(e => /429/.test(e.message)).map(e => e.message).join(' | '));
    ok('2 přerušení: hotové části jsou v IndexedDB, project.ai zatím není', n1 >= 8 && !stored1b.ai && stored1.read && stored1b.read.finished === false, `uloženo ${n1} částí, volání ${calls.length}`);
    ok('2 tlačítko nabízí dokončení', /Dokončit čtení/.test($('btnRead').textContent), $('btnRead').textContent);
    const total = AI.plan(App.project.sheet, stored1b.read.cfg).jobs.length;

    /* ---------- 3. znovuotevření (jako po pádu / zavření appky) a dokončení; rekonstrukce jednou spadne ---------- */
    onCall = null; extraHooks = () => ({});
    const savedKeys = new Set(Object.keys(stored1b.read.parts));
    calls = [];
    let failRec = 1;
    PY.call = async (cmd, args, buf) => {
      if (cmd === 'reconstruct' && failRec > 0) { failRec--; throw new Error('Simulovaný pád rekonstrukce (test)'); }
      return origCall(cmd, args, buf);
    };
    await App._debug.openProject(projectId);
    t = T();
    await App._debug.readDrawing('resume');
    const again = calls.filter(x => savedKeys.has(x));
    ok('3 dokončení: posílají se jen chybějící části', calls.length === total - savedKeys.size && again.length === 0, `celkem ${total}, uloženo ${savedKeys.size}, voláno ${calls.length}, z toho znovu ${again.length}`);
    const stored2 = await Store.get(projectId);
    ok('3 pád rekonstrukce: project.ai je uložené v IndexedDB, výsledek ne', !!stored2.ai && !stored2.result && stored2.read.finished === true, `kót ${stored2.ai ? stored2.ai.dimensions.length : '-'}`);
    ok('3 chyba je v dialogu, který nezmizel sám', dlgOpen() && /Čtení je uložené/.test(dlgTitle()), dlgTitle());
    await wait(8000);
    ok('3 dialog je vidět i po 8 s (zavírá jen uživatel)', dlgOpen());
    ok('3 chyba rekonstrukce v protokolu chyb', ErrLog.entries.filter(e => e.t >= errStart).some(e => e.step === 'rekonstrukce' && /Simulovaný pád/.test(e.message)));

    /* ---------- 4. „↻ Přepočítat“ z dialogu – bez nového čtení ---------- */
    calls = [];
    t = T();
    [...$('errActions').querySelectorAll('button')].find(b => /Přepočítat/.test(b.textContent)).click();
    await until(() => App.project.result && $('busy').hidden, 180000);
    mereni.prepocet_ms = Math.round(T() - t);
    ok('4 Přepočítat: model spočten, Claude se nevolal', !!App.project.result && calls.length === 0, `${mereni.prepocet_ms} ms, zdí ${App.project.result.stats.walls}, vektorových entit ${App.project.result.stats.vector_entities}`);
    mereni.pamet_jadra_mb = await PY.memory();
    const stored3 = await Store.get(projectId);
    ok('4 výsledek uložen v projektu', !!stored3.result);

    /* ---------- 5. nedostatek paměti při vektorizaci → úsporný režim ---------- */
    PY.call = async (cmd, args, buf) => {
      if (cmd === 'reconstruct' && args && args.options && args.options.vectorize) { const e = new Error('MemoryError'); e.detail = 'Traceback…\nMemoryError'; throw e; }
      return origCall(cmd, args, buf);
    };
    await App._debug.recalc();
    ok('5 MemoryError → přepočet bez vektorizace, upozornění v kontrole', App.project.lowMem === true && App.project.result.warnings[0].text.startsWith('Úsporný režim'), App.project.result.warnings[0].text.slice(0, 70));
    PY.call = origCall;
    App.project.lowMem = false;

    /* ---------- 6. restart jádra (jako po pádu Web Workeru) → list se nahraje znovu, export DXF ---------- */
    PY.restart();
    t = T();
    const ex = await App._debug.buildExport();
    mereni.export_po_restartu_ms = Math.round(T() - t);
    const chk = await PY.call('check_dxf', {}, new Uint8Array(await ex.dxf.arrayBuffer()));
    mereni.dxf = `${(ex.dxf.size / 1e6).toFixed(1)} MB, ${Object.values(chk.entities).reduce((a, b) => a + b, 0)} entit, audit: chyb ${chk.errors}, oprav ${chk.fixes}`;
    ok('6 po restartu jádra: rekonstrukce + DXF, audit ezdxf bez chyb', chk.errors === 0 && ex.report.errors === 0, mereni.dxf);
    mereni.pamet_jadra_po_restartu_mb = await PY.memory();

    /* ---------- 7. protokol chyb: export textu ---------- */
    const txt = ErrLog.text();
    ok('7 protokol chyb obsahuje zařízení, kroky, HTTP status a request id', /Zařízení:/.test(txt) && /HTTP 429/.test(txt) && /req_sim_429/.test(txt) && !/sk-ant-test/.test(txt), `${ErrLog.entries.length} záznamů, ${txt.length} znaků`);
    $('errClose').click();
    ok('7 dialog se zavře tlačítkem', !dlgOpen());
  } catch (e) {
    ok('test doběhl bez výjimky', false, e.stack || e.message);
  } finally {
    window.confirm = origConfirm; AI.analyze = origAnalyze; PY.call = origCall; delete window.__testPreflight;
    Object.assign(App.settings, setBackup); App.saveSettings();
    window.TEST_TOK = { running: false, pass: rows.every(r => r[1]), rows, mereni, projectId };
    console.log('TEST TOKU:', window.TEST_TOK.pass ? 'VŠE PROŠLO' : 'SELHALO', JSON.stringify(mereni));
  }
})();
