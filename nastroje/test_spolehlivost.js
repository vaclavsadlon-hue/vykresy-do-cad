/* Test spolehlivosti čtení v aplikaci (skutečné Pyodide, IndexedDB, Web Locks, testovací cloud) – BEZ API Claude.
   Ověřuje: předběžnou kontrolu před placením, plné úložiště (zastavení + záchrana + navázání), souběh dvou karet,
   pád při skládání (složení zdarma), pád rekonstrukce, pád workeru uprostřed čtení, uspání appky (iOS), výpadek cloudu
   a vypršení přihlášení, dávku (zavření appky a navázání), přerušení appky (afterCrash) a export DXF s auditem.
   Spuštění v aplikaci otevřené s ?cloud=fake (konzole):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_spolehlivost.js?' + Date.now() }))
   Výsledek: window.TEST_SPOL = { pass, rows }. Používá syntetickou fotku tests/data/foto.jpg. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 120000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await fn()) return true; await wait(100); } return false; };
  const $ = (id) => document.getElementById(id);
  const dlgOpen = () => !$('errDlg').hidden;
  const dlgTitle = () => $('errTitle').textContent;
  const closeDlg = () => { if (dlgOpen()) $('errClose').click(); };
  window.TEST_SPOL = { running: true, rows };
  const origConfirm = window.confirm, origAnalyze = AI.analyze, origCall = PY.call, origMem = PY.memory, origEst = navigator.storage && navigator.storage.estimate;
  const setBackup = { ...App.settings };
  const okClient = { models: { retrieve: async () => ({ id: 'sim' }) } };
  const apiErr = (status, type) => Object.assign(new Error(`${status} ${type}`), { status, error: { error: { type } }, headers: { get: () => null } });
  try {
    window.confirm = () => true;
    window.__testPreflight = { client: okClient };
    Object.assign(App.settings, { apiKey: 'sk-ant-test-spolehlivost', testMode: false, depth: 'check', tiles: 'auto', vector: 'off', saving: 'safe', batch: '0' });
    const errStart = new Date(Date.now() - 1000).toISOString();     // protokol drží jen 50 záznamů → podle času, ne podle pořadí
    const logSince = () => ErrLog.entries.filter(e => e.t >= errStart);

    /* ---------- 0. testovací účet (falešný cloud) ---------- */
    const fake = Cloud.status().fake;
    const acct = 'spol' + Math.random().toString(36).slice(2, 7);
    if (fake) { if (Cloud.user) await Cloud.logout(); await Cloud.register(acct, 'heslo123'); await Cloud._debug.odemknout(); }   // zápis 43: nový účet je do zaplacení zamčený
    ok('0 testovací účet (falešný cloud)', !fake || (Cloud.user && Cloud.user.jmeno === acct), fake ? acct : 'cloud=fake není zapnutý – část cloudu se přeskočí');

    /* ---------- 1. syntetická fotka → projekt ---------- */
    await PY.start();
    const blob = await (await fetch('tests/data/foto.jpg')).blob();
    const bm = await Img.fileToBitmap(new File([blob], 'foto.jpg', { type: 'image/jpeg' }));
    const g = Img.toGray(bm, 0);
    const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
    const sc = Img.srcSize(bm)[0] / g.w;
    const info = await PY.call('rectify', { quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), paper: 'A3', role: 'sheet' });
    await App._debug.onSheet(info, 'spolehlivost.jpg');
    const pid = App.project.id;
    ok('1 projekt ze syntetické fotky', !!pid, `${info.w}×${info.h} px, ${Math.round(info.dpi)} DPI`);

    /* ---------- simulace Claude: vzorový výstup oříznutý na jádra výřezů ---------- */
    const d = await (await fetch('nastroje/test_ai_300dpi.json', { cache: 'no-store' })).json();
    const k = info.dpi / (d._test ? d._test.dpi : 300); delete d._test;
    const truth = AI.transform(AI.toResult(d), k);
    const rep = (o) => o.x1 != null ? [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2] : o.text_x != null ? [o.text_x, o.text_y] : o.label_x != null ? [o.label_x, o.label_y]
      : o.x != null ? [o.x, o.y] : o.x0 != null ? [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2] : o.polygon ? o.polygon[0] : o.polyline ? o.polyline[0] : (o.lines && o.lines[0]) ? [o.lines[0].x1, o.lines[0].y1] : null;
    const LISTS = Object.keys(truth).filter(x => Array.isArray(truth[x]) && x !== 'warnings');
    let calls = [], onCall = null, extra = () => ({});
    const simCall = async (job, tile) => {
      const key = AI.jobKey(job);
      calls.push(key);
      if (onCall) { const f = await onCall(job, calls.length); if (f) throw f; }
      await wait(15);
      const res = {};
      if (job.pass === 'overview') Object.assign(res, { drawing: truth.drawing, title_block: truth.title_block, rooms: truth.rooms, warnings: truth.warnings });
      else if (job.pass !== 'check') {
        const c = job.tile.core;
        for (const key2 of LISTS) res[key2] = truth[key2].filter(o => { const p = rep(o); return p && p[0] >= c.x0 && p[0] < c.x1 && p[1] >= c.y0 && p[1] < c.y1; });
      }
      return { data: AI.transform(res, tile.scale, -tile.x * tile.scale, -tile.y * tile.scale), usage: { input_tokens: 4000, output_tokens: 2000 }, model: 'simulace' };
    };
    AI.analyze = (sheet, cfg, prog, signal, hooks) => origAnalyze(sheet, cfg, prog, signal, { ...hooks, call: simCall, ignoreVisibility: true, sleep: async (ms, s) => { await wait(1); if (s && s.aborted) throw new DOMException('Zrušeno', 'AbortError'); }, ...extra(hooks) });
    const stored = () => Store.get(pid);
    const nParts = (p) => Object.keys((p && p.read && p.read.parts) || {}).length;

    /* ---------- 2. předběžná kontrola: nic se nezaplatí ---------- */
    const pre = async (name, setup, undo, titleRe) => {
      calls = []; closeDlg(); setup();
      try { await App._debug.readDrawing('new'); } finally { undo(); }
      ok('2 ' + name, calls.length === 0 && dlgOpen() && titleRe.test(dlgTitle()) && /Nic se nezaplatilo/.test($('errHint').textContent), `${dlgTitle()} | volání ${calls.length}`);
      closeDlg(); App.show('review');
    };
    await pre('klíč ve špatném tvaru → stop', () => { App.settings.apiKey = 'abc'; }, () => { App.settings.apiKey = 'sk-ant-test-spolehlivost'; }, /API klíč/);
    await pre('neplatný klíč (401 zdarma u seznamu modelů) → stop', () => { window.__testPreflight = { client: { models: { retrieve: async () => { throw apiErr(401, 'authentication_error'); } } } }; },
      () => { window.__testPreflight = { client: okClient }; }, /API klíč nefunguje/);
    await pre('offline → stop', () => { Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => false }); }, () => { delete navigator.onLine; }, /Bez spojení/);
    await pre('málo místa v úložišti → stop', () => { navigator.storage.estimate = async () => ({ quota: 100e6, usage: 90e6 }); }, () => { navigator.storage.estimate = origEst; }, /málo místa/);
    await pre('projekt nejde uložit (zkušební zápis) → stop', () => { window.__testStorePut = async () => { throw Object.assign(new Error('QuotaExceededError'), { name: 'QuotaExceededError' }); }; },
      () => { delete window.__testStorePut; }, /nejde uložit/);
    await pre('výpočetní jádro nejde spustit → stop', () => { PY.call = async (c, a, b) => { if (c === 'set_sheet') throw Object.assign(new Error('Výpočetní jádro spadlo'), { crashed: true }); return origCall(c, a, b); }; PY.restart(); },
      () => { PY.call = origCall; }, /jádro/);

    /* ---------- 3. plné úložiště uprostřed čtení + výpadek cloudu ---------- */
    if (fake) Cloud._debug.be.F.offline = true;                      // cloud nedostupný po celé čtení – čtení to nesmí ovlivnit
    calls = []; closeDlg();
    const rescueKey = 'vykresy.zachrana';
    window.__testStorePut = async (p) => { if (p.read && Object.keys(p.read.parts || {}).length > 6) throw Object.assign(new Error('QuotaExceededError: The quota has been exceeded.'), { name: 'QuotaExceededError' }); };
    await App._debug.readDrawing('new');
    await wait(300);
    const memParts = nParts(App.project), s3 = await stored();
    const rescue = JSON.parse(localStorage.getItem(rescueKey) || '{}')[pid];
    ok('3 plné úložiště → čtení zastaveno, trvalý dialog', dlgOpen() && /Úložiště je plné/.test(dlgTitle()), dlgTitle());
    ok('3 další části se po chybě neposílají (jen rozběhnuté)', calls.length <= 7 + 3 && calls.length === memParts, `volání ${calls.length}, v paměti ${memParts}, v IndexedDB ${nParts(s3)}`);
    ok('3 všechny zaplacené části zachráněné v localStorage', rescue && Object.keys(rescue.parts).length === memParts, rescue ? Object.keys(rescue.parts).length : 'žádná záchrana');
    ok('3 chyba v protokolu (QuotaExceededError)', logSince().some(e => e.step === 'ukládání projektu' && /quota/i.test(e.message)));
    delete window.__testStorePut; closeDlg();
    // jako znovuotevření po restartu appky: záchrana se vrátí do projektu
    await App._debug.openProject(pid);
    const s3b = await stored();
    ok('3 znovuotevření: zachráněné části vráceny do projektu v IndexedDB, záchrana smazána', nParts(s3b) === memParts && !JSON.parse(localStorage.getItem(rescueKey) || '{}')[pid], `v IndexedDB ${nParts(s3b)}`);

    /* ---------- 4. dvě karty ---------- */
    let release;
    const held = new Promise(r => { release = r; });
    const lockP = navigator.locks.request('vykresy-cteni-' + pid, () => held);    // „jiná karta“ právě čte
    await wait(50);
    calls = []; closeDlg();
    const lr = await App._debug.readDrawing('resume');
    ok('4 stejný výkres se čte v jiné kartě → odmítnuto, nic se neposílá', lr === 'locked' && calls.length === 0 && dlgOpen() && /čte jinde/.test(dlgTitle()), `${lr}, ${dlgTitle()}`);
    release(); await lockP; closeDlg();
    // jiná karta uložila další část téhož čtení → zápis z této karty ji nesmí přepsat
    if (!App.project || !App.project.read) throw new Error('po znovuotevření projektu není načtený projekt ani čtení – jádro (Pyodide) nejspíš nenaběhlo, viz konzole (importScripts / sítě)');
    const cfgR = App.project.read.cfg;
    const allKeys = AI.plan(App.project.sheet, cfgR).jobs.map(AI.jobKey);
    const missing = allKeys.filter(x => !App.project.read.parts[x]);
    const other = await stored();
    const kOther = missing[0];
    other.read.parts[kOther] = { data: JSON.parse(JSON.stringify(Object.values(App.project.read.parts)[0].data)), usage: { input_tokens: 1, output_tokens: 1 }, model: 'jiná karta' };
    await Store.put(other);
    App.project.name = App.project.name + ' (přejmenováno)';
    await App._debug.saveProject();
    const s4 = await stored();
    ok('4 uložení z druhé karty nepřepíše část uloženou jinou kartou', !!s4.read.parts[kOther] && !!App.project.read.parts[kOther], kOther);

    /* ---------- 5. dokončení → pád při skládání → složení zdarma; pád rekonstrukce ---------- */
    const done5 = nParts(App.project);
    calls = [];
    let crashAssemble = true;
    extra = () => ({});
    const wrapA = AI.analyze;
    AI.analyze = async (...a) => { const r = await wrapA(...a); if (crashAssemble) { crashAssemble = false; throw new Error('Simulovaný pád při skládání výsledku (test)'); } return r; };
    await App._debug.readDrawing('resume');
    const again5 = calls.filter(x => allKeys.indexOf(x) >= 0 && (s4.read.parts[x]));
    const s5 = await stored();
    ok('5 dokončení: posílají se jen chybějící části (žádná zaplacená znovu)', calls.length === allKeys.length - done5 && again5.length === 0, `celkem ${allKeys.length}, hotovo ${done5}, voláno ${calls.length}, znovu ${again5.length}`);
    ok('5 pád při skládání: všechny části uložené, výsledek ne, nabídka složení zdarma', nParts(s5) === allKeys.length && !s5.ai && dlgOpen() && /složit/.test(dlgTitle()) && App._debug.readState().assemble && /složit/.test($('btnRead').textContent),
      `${dlgTitle()} | ${$('btnRead').textContent}`);
    closeDlg();
    calls = [];
    let failRec = 1;
    PY.call = async (cmd, args, buf) => { if (cmd === 'reconstruct' && failRec-- > 0) throw new Error('Simulovaný pád rekonstrukce (test)'); return origCall(cmd, args, buf); };
    await App._debug.readDrawing('resume');
    const s5b = await stored();
    ok('5 složení: 0 volání API, výsledek čtení uložen', calls.length === 0 && !!s5b.ai, `volání ${calls.length}, kót ${s5b.ai ? s5b.ai.dimensions.length : '-'}`);
    ok('5 pád rekonstrukce nesmazal přečtená data, dialog s Přepočítat', !!s5b.ai && dlgOpen() && /výpočet modelu selhal/.test(dlgTitle()), dlgTitle());
    PY.call = origCall; AI.analyze = wrapA; closeDlg();
    await App._debug.recalc();
    ok('5 Přepočítat → model, bez volání API', !!App.project.result && calls.length === 0);

    /* ---------- 6. cloud: výpadek během čtení a vypršení přihlášení ---------- */
    if (fake) {
      ok('6 výpadek cloudu: čtení proběhlo, zápisy čekají ve frontě', Cloud.status().pending > 0, `čeká ${Cloud.status().pending}`);
      Cloud._debug.be.F.offline = false;
      Cloud._debug.be._zneplatnit();                                 // přihlášení vypršelo (token nejde obnovit)
      Cloud.kick(0);
      await until(() => Cloud.status().authExpired, 20000);
      const pend = Cloud.status().pending;
      ok('6 vypršení přihlášení → zápisy se NEzahazují, uživatel to vidí', Cloud.status().authExpired && pend > 0 && !logSince().some(e => /zápis zahozen/.test(e.step)) && /přihlásit znovu/.test($('cloudChip').textContent),
        `čeká ${pend}, štítek „${$('cloudChip').textContent}“`);
      await Cloud.login(acct, 'heslo123');
      const flushed = await until(() => Cloud.status().pending === 0, 60000);
      ok('6 po novém přihlášení se vše odešle', flushed && !Cloud.status().authExpired, `čeká ${Cloud.status().pending}`);
      const rows6 = await Cloud.history(pid, 500);
      ok('6 historie operací má čtení i jeho části', rows6.some(r => r.typ === 'cteni_hotovo') && rows6.filter(r => r.typ === 'cteni_cast').length >= allKeys.length - 6, `${rows6.length} operací`);
    }

    /* ---------- 7. nové čtení: paměť jádra vysoká (restart před čtením), pád workeru uprostřed, uspání appky ---------- */
    calls = []; closeDlg();
    const gen0 = PY.generation;
    PY.memory = async () => 950;
    let vis = 'visible', hiddenCalls = -1, restarted = false;
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => vis });
    extra = (h) => ({ ignoreVisibility: false, onPart: async (key, rec) => {
      await h.onPart(key, rec);
      const n = Object.keys(App.project.read.parts).length;
      if (n >= 3 && !restarted) { restarted = true; PY.memory = origMem; PY.restart(); }        // Web Worker spadl (OOM) uprostřed čtení
      if (n >= 6 && hiddenCalls < 0) { vis = 'hidden'; document.dispatchEvent(new Event('visibilitychange')); hiddenCalls = calls.length;
        setTimeout(() => { hiddenCalls = calls.length - hiddenCalls; vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); }, 600); }
    } });
    await App._debug.readDrawing('new');
    delete document.visibilityState;
    var s7 = await stored();
    ok('7 vysoká paměť jádra → restart jádra před placeným čtením', logSince().some(e => /restart jádra před čtením/.test(e.message)) && PY.generation > gen0, `generace ${gen0} → ${PY.generation}`);
    ok('7 pád workeru uprostřed čtení nevadí (obrázky připravené předem)', restarted && s7.ai && s7.read.finished && !Object.keys(s7.read.failed || {}).length, `částí ${nParts(s7)}, selhalo ${Object.keys(s7.read.failed || {}).length}`);
    ok('7 appka na pozadí (iOS): nic se neposílá, po návratu dokončeno', hiddenCalls >= 0 && hiddenCalls <= 3 && logSince().some(e => /na pozadí/.test(e.message)), `během pozadí rozběhnuto ${hiddenCalls} (jen dříve rozběhnuté)`);
    closeDlg();

    /* ---------- 8. dávka v aplikaci: zavření appky během čekání → navázání jen vyzvedne ---------- */
    const created = [];
    const store8 = new Map();
    const bc = {
      create: async ({ requests }) => { const id = 'msgbatch_app' + (created.length + 1); created.push({ id, n: requests.length }); store8.set(id, { requests, polls: 0 }); return { id }; },
      list: async () => ({ data: [] }),
      retrieve: async (id) => { const b = store8.get(id); b.polls++; const end = b.polls > 2; return { id, processing_status: end ? 'ended' : 'in_progress', request_counts: { processing: end ? 0 : b.requests.length, succeeded: end ? b.requests.length : 0 } }; },
      results: async (id) => { const b = store8.get(id); return (async function* () { for (const rq of b.requests) yield { custom_id: rq.custom_id, result: { type: 'succeeded', message: { model: 'sim', stop_reason: 'end_turn', usage: { input_tokens: 10, output_tokens: 10 }, content: [{ type: 'text', text: '{"texts":[]}' }] } } }; })(); },
    };
    App.settings.batch = '1';
    let abortOnPoll = true;
    extra = () => ({ call: undefined, batchClient: bc, pollMs: 1, sleep: async (ms, s) => { if (abortOnPoll) { abortOnPoll = false; $('busyCancel').click(); } await wait(1); if (s && s.aborted) throw new DOMException('Zrušeno', 'AbortError'); } });
    await App._debug.readDrawing('new');
    const s8 = await stored();
    ok('8 dávka: zavření během čekání → číslo dávky uložené v projektu', s8.read.batch && s8.read.batch[1] && s8.read.batch[1].id === 'msgbatch_app1' && created.length === 1, JSON.stringify(s8.read.batch));
    await App._debug.readDrawing('resume');
    const s8b = await stored();
    ok('8 dávka: navázání vyzvedne uloženou dávku (fáze 1 se neodesílá znovu)', created.length === 2 && created[0].n + created[1].n === allKeys.length && !!s8b.ai && s8b.read.finished, created.map(b => b.n).join(' + '));
    App.settings.batch = '0'; extra = () => ({}); closeDlg();

    /* ---------- 9. aplikace ukončena během čtení (iPhone) → při dalším spuštění nabídka dokončení ---------- */
    ErrLog.begin('čtení', { project: pid });
    await App._debug.afterCrash();
    ok('9 ukončení appky během čtení → dialog s nabídkou', dlgOpen() && /Čtení bylo přerušeno/.test(dlgTitle()), dlgTitle());
    closeDlg();

    /* ---------- 10. export DXF + audit ---------- */
    App.project.ai = s7.ai;                                        // dávka v testu vrací prázdná data → model z čtení v kroku 7
    await App._debug.reconstruct(true);
    const ex = await App._debug.buildExport();
    const chk = await PY.call('check_dxf', {}, new Uint8Array(await ex.dxf.arrayBuffer()));
    ok('10 DXF po všech pádech: audit ezdxf bez chyb', chk.errors === 0 && ex.report.errors === 0, `${(ex.dxf.size / 1e3).toFixed(0)} kB, ${Object.values(chk.entities).reduce((a, b) => a + b, 0)} entit, chyb ${chk.errors}, oprav ${chk.fixes}`);
    const txt = ErrLog.text();
    ok('10 protokol chyb neobsahuje klíč', !/sk-ant-test-spolehlivost/.test(txt) && !/sk-ant-test-spolehlivost/.test(localStorage.getItem('vykresy.zachrana') || ''));

    /* ---------- 11. zrušení: části rozjeté před zrušením doběhnou až po něm → uloží se a počty v UI sedí ---------- */
    calls = []; let fired = false; closeDlg();
    onCall = async (job, n) => { if (n === 3 && !fired) { fired = true; setTimeout(() => $('busyCancel').click(), 50); } await wait(600); };
    await App._debug.readDrawing('new');
    await wait(2000); onCall = null;
    const rs11 = App._debug.readState(), p11 = await stored();
    ok('11 zrušení: doběhlé zaplacené části uložené, tlačítko i toast ukazují skutečný počet',
      rs11 && calls.length >= 3 && rs11.done === calls.length && nParts(p11) === calls.length && $('btnRead').textContent.includes(String(rs11.left)) && $('toast').textContent.includes(`${rs11.done} z ${rs11.total}`),
      `volání ${calls.length}, uloženo ${nParts(p11)}, tlačítko „${$('btnRead').textContent.trim()}“, toast „${$('toast').textContent}“`);
    window.TEST_SPOL.projectId = pid;
  } catch (e) {
    ok('test doběhl bez výjimky', false, e.stack || e.message);
  } finally {
    window.confirm = origConfirm; AI.analyze = origAnalyze; PY.call = origCall; PY.memory = origMem;
    if (origEst) navigator.storage.estimate = origEst;
    delete window.__testStorePut; delete window.__testPreflight;
    try { delete navigator.onLine; delete document.visibilityState; } catch (e) { /* nic */ }
    try { if (Cloud._debug.be && Cloud._debug.be.F) Cloud._debug.be.F.offline = false; } catch (e) { /* nic */ }
    Object.assign(App.settings, setBackup); App.saveSettings();
    window.TEST_SPOL = { ...window.TEST_SPOL, running: false, pass: rows.every(r => r[1]), rows };
    console.log('TEST SPOLEHLIVOSTI:', window.TEST_SPOL.pass ? 'VŠE PROŠLO' : 'SELHALO', `${rows.filter(r => r[1]).length}/${rows.length}`);
  }
})();
