/* Test dvou zařízení jednoho účtu (zápis 47) – BEZ API Claude a bez ostrého Supabase (?cloud=fake).
   Zařízení A = tato stránka (telefon), zařízení B = rámeček index.html?cloud=fake&zarizeni=B (počítač: vlastní IndexedDB
   s projekty i frontou, společný falešný cloud a přihlášení). Ověřuje:
     1 A naskenuje bez připojení → stav „čeká na připojení“, nic se neztratí, upozornění při zavírání
     2 A se připojí, ale nahrání listu se utrhne (appka zavřena / uspána) → v cloudu je projekt BEZ list_cesta,
       B ho vidí jako „nahrává se z jiného zařízení“ a otevření vysvětlí, že list ještě není (žádný chybový dialog)
     3 A se vrátí do appky → fronta se hned dopíše (bez čekání na opakování), stav „nahráno“
     4 B projekt otevře se stejným listem, stáhne i originální fotku, přečte (testovací režim) a exportuje DXF (audit)
     5 list v cloudu chybí (dřívější verze appky / zahozený zápis) → A ho při zobrazení seznamu nahraje znovu
   Spuštění v aplikaci otevřené s ?cloud=fake (konzole):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_dve_zarizeni.js?' + Date.now() }))
   Výsledek: window.TEST_DVE_ZARIZENI = { running, pass, rows }. Používá syntetickou fotku tests/data/foto.jpg. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const $ = (id) => document.getElementById(id);
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 20000) => { const t0 = Date.now(); for (;;) { let v; try { v = await fn(); } catch (e) { v = null; } if (v) return v; if (Date.now() - t0 > ms) return null; await wait(150); } };
  window.TEST_DVE_ZARIZENI = { running: true, rows };
  const be = Cloud._debug.be;
  const origUpload = be.upload;
  let frame = null;
  try {
    if (!Cloud.status().fake) throw new Error('Test potřebuje ?cloud=fake');
    Object.assign(App.settings, { apiKey: '', testMode: false, depth: 'check', tiles: 'auto', vector: 'off', saving: 'safe', batch: '0' });
    if (Cloud.user) await Cloud.logout();
    await Cloud.register('dvezar' + Math.random().toString(36).slice(2, 7), 'heslo123');
    await Cloud._debug.odemknout();                       // zápis 43: nový účet je do zaplacení zamčený
    const me = Cloud.user.id;

    /* ---------- 1. A: sken bez připojení ---------- */
    await PY.start();
    const fotoBlob = await (await fetch('tests/data/foto.jpg')).blob();
    const foto = new File([fotoBlob], 'foto.jpg', { type: 'image/jpeg' });
    be.F.offline = true; window.dispatchEvent(new Event('offline'));
    App.addOriginal(foto, 'original');
    const bm = await Img.fileToBitmap(foto);
    const g = Img.toGray(bm, 0);
    const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
    const sc = Img.srcSize(bm)[0] / g.w;
    const info = await PY.call('rectify', { quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), paper: 'A3', role: 'sheet' });
    await App._debug.onSheet(info, 'dve-zarizeni.jpg');
    const pid = App.project.id, listA = App.project.sheetPng.size;
    await wait(600);
    const q1 = (await Store.queue.all()).filter(q => q.user === me);
    const kinds = q1.map(q => q.kind + (q.table ? ':' + q.table : '') + (q.then ? '+' + q.then.table : ''));
    const iProj = kinds.indexOf('upsert:projekty'), iList = q1.findIndex(q => q.kind === 'upload' && /\/list\.png$/.test(q.path));
    ok('1 sken offline: ve frontě řádek projektu → list (pak list_cesta) → originál; řádek projektu bez list_cesta',
      iProj >= 0 && iList > iProj && q1[iList].then && q1[iList].then.row.list_cesta === q1[iList].path && !('list_cesta' in q1[iProj].row) &&
      q1.some(q => q.kind === 'upload' && /\/orig\/01_original_foto\.jpg$/.test(q.path)), kinds.join(', '));
    App.show('home'); await App._debug.renderProjects(); await wait(300);
    const chip1 = $('cloudChip').textContent, item1 = (document.querySelector('#projList .proj') || {}).innerText || '';
    ok('1 stav offline: čip i projekt „čeká na připojení“ (data čekají v zařízení, zavření bez upozornění)', /čeká na připojení/.test(chip1) && /čeká na připojení/.test(item1) && Cloud.unsentWarning() === false,
      `čip „${chip1}“, projekt „${item1.replace(/\s+/g, ' ').trim()}“ (offline se data neztratí → bez upozornění)`);

    /* ---------- 2. A online, ale nahrání listu se utrhne ---------- */
    be.upload = async () => { throw new Error('Failed to fetch (appka zavřena během nahrávání)'); };
    be.F.offline = false; window.dispatchEvent(new Event('online'));
    await until(async () => ((await be._tables()).projekty || []).some(p => p.id === pid));
    await wait(500);
    const t2 = await be._tables(), row2 = (t2.projekty || []).find(p => p.id === pid);
    const ev = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(ev);
    ok('2 projekt v cloudu dřív než list: bez list_cesta, stav „nahrává se“, zavření appky upozorní', row2 && !row2.list_cesta && /nahrává se/.test($('cloudChip').textContent) && Cloud.unsentWarning() && ev.defaultPrevented,
      `list_cesta ${row2 && row2.list_cesta}, čip „${$('cloudChip').textContent}“`);

    // zařízení B (počítač): vlastní místní úložiště, stejný účet
    frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;right:0;bottom:0;width:390px;height:760px;border:2px solid #36c;background:#fff;z-index:99999';
    const fakedb = (/[?&]fakedb=([\w-]+)/.exec(location.search) || [])[1];
    const zar = 'B' + Math.random().toString(36).slice(2, 7);             // pokaždé čisté úložiště „počítače“
    frame.src = `index.html?cloud=fake&zarizeni=${zar}` + (fakedb ? '&fakedb=' + fakedb : '');
    document.body.appendChild(frame);
    await new Promise(r => { frame.onload = r; });
    const W = frame.contentWindow, E = (s) => W.eval(s);
    await until(() => { const C = E('Cloud'); return C.status().inited && C.user; }, 60000);
    const CB = E('Cloud'), SB = E('Store'), AB = E('App');
    Object.assign(AB.settings, { apiKey: '', testMode: false, depth: 'check', tiles: 'auto', vector: 'off', saving: 'safe', batch: '0' });
    const errB = () => (W.document.getElementById('errDlg').hidden ? '' : W.document.getElementById('errDlg').innerText.replace(/\s+/g, ' ').slice(0, 200));
    ok('2 B: jiné místní úložiště, stejný účet, projekt tu není', SB.zarizeni === zar && CB.user.id === me && !(await SB.list()).length, `úložiště ${SB.zarizeni}`);
    AB.show('home'); await AB._debug.renderProjects(); await wait(300);
    const itB2 = (W.document.querySelector('#projList .proj') || {}).innerText || '';
    await AB._debug.openCloudProject(pid); await wait(300);
    const toastB = (W.document.getElementById('toast') || {}).textContent || '';
    ok('2 B: projekt vidí jako „nahrává se z jiného zařízení“, otevření vysvětlí proč (bez chybového dialogu)',
      /nahrává se z jiného zařízení/.test(itB2) && !errB() && /ještě nahrává/.test(toastB) && !(await SB.get(pid)),
      `„${itB2.replace(/\s+/g, ' ').trim()}“; hláška „${toastB.slice(0, 90)}“ ${errB()}`);

    /* ---------- 3. A: návrat do appky → dopíše se hned ---------- */
    be.upload = origUpload;
    const waitBefore = (await Store.queue.all()).filter(q => q.user === me && q.next > Date.now() + 1000).length;
    const t3 = Date.now();
    document.dispatchEvent(new Event('visibilitychange'));
    const flushed = await Cloud.flush(30000);
    const dt3 = Date.now() - t3;
    const t3t = await be._tables(), row3 = (t3t.projekty || []).find(p => p.id === pid), files = await be._files();
    ok('3 návrat do appky: fronta se dopíše hned (bez čekání na opakování), list_cesta až po nahrání listu',
      flushed && dt3 < 8000 && waitBefore > 0 && row3 && row3.list_cesta === `${me}/${pid}/list.png` && files.includes(`file:${me}/${pid}/list.png`) &&
      (t3t.skeny || []).some(s => s.id === pid + '_list'), `čekalo ${waitBefore}, hotovo za ${(dt3 / 1000).toFixed(1)} s`);
    await App._debug.renderProjects(); await wait(300);
    const item3 = (document.querySelector('#projList .proj') || {}).innerText || '';
    ok('3 stav „nahráno“ (čip i projekt), zavření appky už neupozorní', /nahráno/.test($('cloudChip').textContent) && /nahráno/.test(item3) && !Cloud.unsentWarning(),
      `čip „${$('cloudChip').textContent}“, projekt „${item3.replace(/\s+/g, ' ').trim()}“`);

    /* ---------- 4. B: otevřít, originály, číst, exportovat ---------- */
    await AB._debug.renderProjects(); await wait(300);
    const itB4 = (W.document.querySelector('#projList .proj') || {}).innerText || '';
    ok('4 B: projekt „v cloudu“ připravený k otevření', /v cloudu/.test(itB4) && !/nahrává/.test(itB4), itB4.replace(/\s+/g, ' ').trim());
    await AB._debug.openCloudProject(pid);
    await until(() => AB.project && AB.project.id === pid && W.document.querySelector('#scr-review.active'), 60000);
    const pB = AB.project, locB = await SB.get(pid);
    ok('4 B: projekt otevřený na Kontrole, list stažený celý (stejná velikost), uložený v zařízení B', pB && pB.sheetPng.size === listA && locB && locB.sheetPng.size === listA && !errB(),
      `${pB && pB.sheetPng.size} B (A ${listA} B), ${pB && pB.sheet.w}×${pB && pB.sheet.h} px`);
    const orig = await CB.originals(pid);
    const ob = orig[0] ? await CB.downloadFile(orig[0].cesta) : null;
    ok('4 B: originální fotka je v cloudu a jde stáhnout', orig.length === 1 && orig[0].druh === 'original' && ob && ob.size === foto.size, `${orig.length} originál, ${ob && ob.size} B`);
    AB.settings.testMode = true;
    try { await AB._debug.readDrawing('new'); } finally { AB.settings.testMode = false; }
    await until(() => AB.project.ai && AB.project.result, 120000);
    ok('4 B: čtení (testovací režim) nad staženým listem', !!(AB.project.ai && AB.project.result) && !errB(),
      AB.project.ai ? `${AB.project.ai.dimensions.length} kót, ${AB.project.ai.walls.length} zdí, upozornění ${AB.project.result.warnings.length}` : errB());
    const ex = await AB._debug.buildExport();
    const PYB = E('PY');
    const chk = await PYB.call('check_dxf', {}, new Uint8Array(await ex.dxf.arrayBuffer()));
    ok('4 B: export DXF, audit ezdxf bez chyb', chk.errors === 0 && ex.report.errors === 0, `${(ex.dxf.size / 1e3).toFixed(0)} kB, ${Object.values(chk.entities).reduce((a, b) => a + b, 0)} entit`);
    await CB.flush(30000);
    const t4 = await be._tables(), row4 = (t4.projekty || []).find(p => p.id === pid);
    ok('4 B: čtení i export z B uložené do cloudu, list_cesta zůstala', row4 && row4.ai && row4.list_cesta === `${me}/${pid}/list.png` && (t4.vysledky || []).some(v => v.projekt_id === pid && v.druh === 'dxf'),
      `ai ${!!(row4 && row4.ai)}, exporty ${(t4.vysledky || []).filter(v => v.projekt_id === pid && v.cesta).length}`);

    /* ---------- 5. list v cloudu chybí → A ho nahraje znovu ---------- */
    await be.removeFiles([`${me}/${pid}/list.png`]);
    await be._upravTabulky((t) => { t.skeny = (t.skeny || []).filter(s => s.id !== pid + '_list'); });
    const rowsLost = await Cloud.listProjects();
    App.show('home'); await App._debug.renderProjects();
    await wait(800);
    const fl5 = await Cloud.flush(30000);
    const t5 = await be._tables(), files5 = await be._files();
    ok('5 chybějící list: seznam ho pozná (list_ok = false) a A ho nahraje znovu',
      rowsLost.find(r => r.id === pid).list_ok === false && fl5 && files5.includes(`file:${me}/${pid}/list.png`) && (t5.skeny || []).some(s => s.id === pid + '_list'),
      `list_ok ${rowsLost.find(r => r.id === pid).list_ok} → soubor ${files5.includes(`file:${me}/${pid}/list.png`)}`);
  } catch (e) {
    ok('test doběhl bez výjimky', false, (e && e.stack) || e);
  } finally {
    be.upload = origUpload;
    be.F.offline = false;
    window.TEST_DVE_ZARIZENI = { running: false, pass: rows.length > 0 && rows.every(r => r[1]), rows };
    console.log('TEST_DVE_ZARIZENI', rows.filter(r => r[1]).length + '/' + rows.length);
  }
})();
