/* Test balíku pro Claude Code (zápis 42) v aplikaci – BEZ API Claude (skutečné Pyodide, IndexedDB, testovací cloud).
   Ověřuje: stažení balíku hned po naskenování (bez čtení a klíče), že balík nese PŘESNĚ zadání appky (AI.SYSTEM, AI.SCHEMA,
   výřezy planTiles/fitSide, text úloh z jobText, obrázky = tile_jpeg), shodu Python sloučení (cteni.py = sloucit.py v balíku)
   s AI.merge, import cteni.json (verze „Claude Code na PC“, rekonstrukce, DXF s auditem) a české hlášky u chybných souborů.
   Spuštění v aplikaci otevřené s ?cloud=fake (konzole):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_balik_cc.js?' + Date.now() }))
   Výsledek: window.TEST_BALIK_CC = { running, pass, rows }. Používá syntetickou fotku tests/data/foto.jpg. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const $ = (id) => document.getElementById(id);
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  window.TEST_BALIK_CC = { running: true, rows };
  const origConfirm = window.confirm, origDownload = Img.download;
  const setBackup = { ...App.settings };
  let confirms = [], confirmAnswer = true, downloads = [];
  const closeDlg = () => { if (!$('errDlg').hidden) $('errClose').click(); };

  /* ---------- malý čtenář ZIP (uložené + deflate) ---------- */
  async function unzip(blob) {
    const buf = new Uint8Array(await blob.arrayBuffer()), dv = new DataView(buf.buffer);
    let e = buf.length - 22;
    while (e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
    if (e < 0) throw new Error('ZIP bez konce adresáře');
    const n = dv.getUint16(e + 10, true);
    let p = dv.getUint32(e + 16, true);
    const out = {}, dec = new TextDecoder();
    for (let i = 0; i < n; i++) {
      const method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true);
      const nl = dv.getUint16(p + 28, true), xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), lo = dv.getUint32(p + 42, true);
      const name = dec.decode(buf.subarray(p + 46, p + 46 + nl));
      const start = lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true);
      let data = buf.subarray(start, start + csize);
      if (method === 8) data = new Uint8Array(await new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
      out[name] = data;
      p += 46 + nl + xl + cl;
    }
    return out;
  }
  const txt = (u8) => new TextDecoder().decode(u8);
  const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
  const cleanTile = (t) => JSON.stringify({ x: t.x, y: t.y, w: t.w, h: t.h, core: t.core, label: t.label });

  try {
    window.confirm = (m) => { confirms.push(String(m)); return confirmAnswer; };
    Img.download = (f, name) => { downloads.push({ f, name }); };
    Object.assign(App.settings, { apiKey: '', testMode: false, depth: 'check', tiles: 'auto', vector: 'off', saving: 'safe', batch: '0' });

    /* ---------- 0. testovací účet (falešný cloud) ---------- */
    const fake = Cloud.status().fake;
    if (fake) { if (Cloud.user) await Cloud.logout(); await Cloud.register('balik' + Math.random().toString(36).slice(2, 7), 'heslo123'); await Cloud._debug.odemknout(); }   // zápis 43: nový účet je do zaplacení zamčený

    /* ---------- 1. syntetická fotka → projekt (nic přečteno, bez klíče) ---------- */
    await PY.start();
    const blob = await (await fetch('tests/data/foto.jpg')).blob();
    const bm = await Img.fileToBitmap(new File([blob], 'foto.jpg', { type: 'image/jpeg' }));
    const g = Img.toGray(bm, 0);
    const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
    const sc = Img.srcSize(bm)[0] / g.w;
    const info = await PY.call('rectify', { quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), paper: 'A3', role: 'sheet' });
    await App._debug.onSheet(info, 'balik-cc.jpg');
    const pid = App.project.id, W = App.project.sheet.w, H = App.project.sheet.h, dpi = App.project.sheet.dpi;
    App.show('export');
    ok('1 projekt bez čtení: tlačítko balíku vidět, import v Kontrole povolený', !App.project.ai && !$('btnBalikCC').hidden && !$('btnImportCC').disabled, `${W}×${H} px, ${Math.round(dpi)} DPI`);

    /* ---------- 2. stažení balíku ---------- */
    const t0 = Date.now();
    const res = await App._debug.balikCC();
    const zf = res && res.file;
    ok('2 balík stažen bez čtení a bez API klíče', zf && downloads.some(d => d.name === zf.name) && /_claude-code\.zip$/.test(zf.name), zf ? `${zf.name}, ${(zf.size / 1e6).toFixed(2)} MB, ${((Date.now() - t0) / 1000).toFixed(1)} s` : 'nic');
    const Z = await unzip(zf);
    const names = Object.keys(Z);
    const sinfo = JSON.parse(txt(Z['sken_info.json']));
    const ul = JSON.parse(txt(Z['zadani/ulohy.json']));
    const sid = await PY.call('sheet_id');
    ok('2 sken_info: otisk = otisk listu v jádře, rozměr, DPI, verze appky', sinfo.sken_id === sid.sken_id && sinfo.w === W && sinfo.h === H && Math.abs(sinfo.dpi - dpi) < 1e-6 && /^v\d+/.test(sinfo.verze_appky),
      `${sinfo.sken_id}, ${sinfo.verze_appky}, souborů ${names.length}`);

    /* ---------- 3. zadání = zadání appky (jediný zdroj js/ai.js) ---------- */
    ok('3 zadani/system.md = AI.SYSTEM (vč. šablony JSON)', txt(Z['zadani/system.md']) === AI.SYSTEM && AI.SYSTEM.includes(AI.TEMPLATE), `${AI.SYSTEM.length} znaků`);
    ok('3 zadani/schema.json = AI.SCHEMA', JSON.stringify(JSON.parse(txt(Z['zadani/schema.json']))) === JSON.stringify(AI.SCHEMA));
    const cfg = App.readCfg();
    const tiles = AI.planTiles(W, H, cfg.tiles, dpi);
    ok('3 výřezy = AI.planTiles + AI.fitSide (překryv, delší strana obrázku)', ul.vyrezy.length === tiles.length &&
      ul.vyrezy.every((v, i) => cleanTile(v.tile) === cleanTile(tiles[i]) && v.side === AI.fitSide(tiles[i].w, tiles[i].h, cfg.maxImage)),
      `${tiles.length} výřezů, překryv ${tiles[0].overlap_mm} mm, strana ${ul.vyrezy.map(v => v.side).join('/')}`);
    const { jobs } = AI.plan(App.project.sheet, { ...cfg, skip: sinfo.prazdne_vyrezy, output: 'full' });
    let txtOk = jobs.length === ul.ulohy.length, bad = '';
    for (let i = 0; i < ul.ulohy.length && txtOk; i++) {
      const u = ul.ulohy[i], j = jobs[i], img = u.vyrez < 0 ? ul.prehled : ul.vyrezy.find(v => v.index === u.vyrez);
      const t = txt(Z[u.zadani]);
      if (j.pass !== u.pruchod || j.ti !== u.vyrez) { txtOk = false; bad = `úloha ${i}: ${u.pruchod}/${u.vyrez} ≠ ${j.pass}/${j.ti}`; }
      else if (j.pass === 'check') { if (!t.includes('KONTROLA ÚPLNOSTI') || !t.includes(`cteni/v${String(j.ti + 1).padStart(2, '0')}_all.json`) || !t.startsWith(`Rozměr obrázku: ${img.out_w} × ${img.out_h} px.`)) { txtOk = false; bad = u.zadani; } }
      else if (t !== AI.jobText(j, { out_w: img.out_w, out_h: img.out_h, scale: img.scale })) { txtOk = false; bad = u.zadani; }
    }
    ok('3 text každé úlohy = AI.jobText (jako požadavek na API, se skutečným rozměrem obrázku)', txtOk, bad || `${ul.ulohy.length} úloh (${[...new Set(ul.ulohy.map(u => u.pruchod))].join(', ')})`);
    let imgOk = true;
    for (const v of ul.vyrezy.filter(v => !v.prazdny).slice(0, 3).concat([{ ...ul.prehled }])) {
      const r = await PY.call('tile_jpeg', { x: v.tile.x, y: v.tile.y, w: v.tile.w, h: v.tile.h, max_side: v.side, quality: 88 });
      imgOk = imgOk && same(Z[v.soubor], new Uint8Array(r._bin)) && r.out_w === v.out_w && r.out_h === v.out_h && Math.abs(r.scale - v.scale) < 1e-12;
    }
    ok('3 obrázky výřezů a přehledu = tile_jpeg při čtení přes API (stejné bajty)', imgOk, `přehled ${ul.prehled.out_w}×${ul.prehled.out_h}`);
    const lf = (s) => s.replace(/\r\n/g, '\n');                // nastroje/server.ps1 posílá texty s CRLF
    const srcPy = lf(await (await fetch('py/vykresy/cteni.py', { cache: 'no-store' })).text());
    ok('3 sloucit.py = py/vykresy/cteni.py, know-how, CTENI.md a CLAUDE.md', lf(txt(Z['sloucit.py'])) === srcPy && names.filter(n => n.startsWith('knowhow/')).length >= 10 &&
      txt(Z['CTENI.md']).includes(sinfo.sken_id) && txt(Z['CTENI.md']).includes('nakresli_dwg') && txt(Z['CLAUDE.md']).includes('CTENI.md') && !!Z['sken.png'],
      `know-how ${names.filter(n => n.startsWith('knowhow/')).length} souborů`);

    /* ---------- 4. simulované čtení v Claude Code → sloučení: Python (sloucit.py) = AI.merge ---------- */
    const d = await (await fetch('nastroje/test_ai_300dpi.json', { cache: 'no-store' })).json();
    const k = dpi / (d._test ? d._test.dpi : 300); delete d._test;
    const truth = AI.transform(AI.toResult(d), k);
    // navíc prvky přes hranice výřezů, ať se porovná i ořez a spojování šraf, izolací, os a čar
    const fx = (a) => a * W, fy = (a) => a * H;
    truth.hatch_regions.push({ polygon: [[fx(0.2), fy(0.3)], [fx(0.6), fy(0.3)], [fx(0.6), fy(0.7)], [fx(0.2), fy(0.7)]], pattern: 'concrete', angle_deg: null, spacing_px: null, note: 'test' },
      { polygon: [[fx(0.45), fy(0.1)], [fx(0.9), fy(0.15)], [fx(0.8), fy(0.6)]], pattern: 'brick', angle_deg: 45, spacing_px: 12, note: 'trojúhelník' });
    truth.insulation.push({ kind: 'waterproofing', polyline: [[fx(0.1), fy(0.8)], [fx(0.5), fy(0.8)], [fx(0.5), fy(0.4)], [fx(0.9), fy(0.4)]], thickness_px: null, label: 'IPA' });
    truth.axes.push({ label: 'A', x1: fx(0.05), y1: fy(0.5), x2: fx(0.95), y2: fy(0.5), bubble_x: fx(0.03), bubble_y: fy(0.5) },
      { label: '2', x1: fx(0.33), y1: fy(0.05), x2: fx(0.33), y2: fy(0.95), bubble_x: null, bubble_y: null });
    truth.lines.push({ kind: 'hidden', x1: fx(0.1), y1: fy(0.2), x2: fx(0.9), y2: fy(0.22) }, { kind: 'diagonal', x1: fx(0.1), y1: fy(0.1), x2: fx(0.7), y2: fy(0.9) });
    const rep = (o) => o.x2 != null ? [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2] : o.text_x != null ? [o.text_x, o.text_y] : o.label_x != null ? [o.label_x, o.label_y]
      : o.x != null ? [o.x, o.y] : o.x0 != null ? [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2] : o.polygon ? o.polygon[0] : o.polyline ? o.polyline[0] : (o.lines && o.lines[0]) ? [o.lines[0].x1, o.lines[0].y1] : null;
    const inR = (p, R) => p && p[0] >= R.x0 && p[0] < R.x1 && p[1] >= R.y0 && p[1] < R.y1;
    const G = AI._geo;
    const simTile = (R) => {
      const res = {};
      for (const key of Object.keys(truth)) {
        if (!Array.isArray(truth[key]) || key === 'warnings') continue;
        res[key] = [];
        for (const o of truth[key]) {
          if (['walls', 'lines', 'axes', 'dimensions'].includes(key)) {
            if (o._from_axes) continue;
            const c = G.clipSeg(o.x1, o.y1, o.x2, o.y2, R);
            if (!c || Math.hypot(c[2] - c[0], c[3] - c[1]) < 4) continue;
            const q = { ...o, x1: c[0], y1: c[1], x2: c[2], y2: c[3] };
            if (key === 'dimensions' && !inR([o.text_x, o.text_y], R)) Object.assign(q, { value_text: '?', value_mm: null, value_alt_mm: null, text_x: (c[0] + c[2]) / 2, text_y: (c[1] + c[3]) / 2 });
            res[key].push(q);
          } else if (key === 'hatch_regions') { const P = G.clipPoly(o.polygon, R); if (P.length >= 3) res[key].push({ ...o, polygon: P }); }
          else if (key === 'insulation') { for (const P of G.clipPolyline(o.polyline, R)) res[key].push({ ...o, polyline: P }); }
          else if (inR(rep(o), R)) res[key].push(o);
        }
      }
      return res;
    };
    const sources = [];
    for (const u of ul.ulohy) {
      const img = u.vyrez < 0 ? ul.prehled : ul.vyrezy.find(v => v.index === u.vyrez);
      const [x, y, w, h] = img.crop, s = img.scale;
      let data;
      if (u.pruchod === 'overview') data = { drawing: truth.drawing, title_block: truth.title_block, title_block_bbox: truth.title_block_bbox, rooms: truth.rooms, warnings: truth.warnings };
      else if (u.pruchod === 'check') data = {};
      else data = simTile({ x0: x, y0: y, x1: x + w, y1: y + h });
      // jako odpověď API: v px obrázku úlohy, zaokrouhleno na celé px, kontrola šablonou, zpět na px listu
      const inImg = JSON.parse(JSON.stringify(AI.transform(data, s, -x * s, -y * s)), (kk, v) => (typeof v === 'number' && /x|y|px/.test(kk) ? Math.round(v) : v));
      sources.push({ kind: u.pruchod === 'overview' ? 'overview' : u.pruchod === 'check' ? 'check' : 'tile', pass: u.pruchod, tile: img.tile, data: AI.transform(AI.toResult(inImg), 1 / s, x, y) });
    }
    const order = (srcs) => srcs.filter(s => s.kind !== 'check').concat(srcs.filter(s => s.kind === 'check'));
    const jsM = AI.merge(JSON.parse(JSON.stringify(order(sources))), W, H);
    const pyM = (await PY.call('cteni_sloucit', { sources: order(sources), W, H, schema: AI.SCHEMA })).ai;
    const keys = Object.keys(jsM).filter(kk => Array.isArray(jsM[kk]));
    const diffN = keys.filter(kk => (jsM[kk] || []).length !== (pyM[kk] || []).length);
    let maxD = 0;
    const num = (a, b) => { if (typeof a === 'number' && typeof b === 'number') maxD = Math.max(maxD, Math.abs(a - b)); else if (a && b && typeof a === 'object') for (const kk of Object.keys(a)) num(a[kk], b[kk]); };
    for (const kk of keys) num(jsM[kk], pyM[kk]);
    const strSame = JSON.stringify(jsM.dimensions.map(x => x.value_text)) === JSON.stringify(pyM.dimensions.map(x => x.value_text)) &&
      JSON.stringify(jsM.texts.map(x => x.text)) === JSON.stringify(pyM.texts.map(x => x.text)) && JSON.stringify(jsM.drawing) === JSON.stringify(pyM.drawing) &&
      JSON.stringify(jsM.warnings) === JSON.stringify(pyM.warnings);
    ok('4 sloučení v Pythonu (sloucit.py) = AI.merge v appce', !diffN.length && maxD < 1e-6 && strSame,
      `zdí ${pyM.walls.length}, kót ${pyM.dimensions.length}, textů ${pyM.texts.length}, šraf ${pyM.hatch_regions.length}, izolací ${pyM.insulation.length}, os ${pyM.axes.length}, čar ${pyM.lines.length}; max. rozdíl souřadnic ${maxD.toExponential(1)} px` + (diffN.length ? `; jiný počet: ${diffN.join(', ')}` : ''));

    /* ---------- 5. import cteni.json → verze „Claude Code na PC“ → rekonstrukce → DXF ---------- */
    const env = { format: 'vykresy-cteni', verze: 1, sken_id: sinfo.sken_id, list_px: [W, H], dpi, projekt: sinfo.projekt, zdroj: 'Claude Code na PC', ai: pyM };
    const file = (o, name = 'cteni.json') => new File([typeof o === 'string' ? o : JSON.stringify(o)], name, { type: 'application/json' });
    confirms = []; confirmAnswer = true; closeDlg();
    const imp = await App._debug.importCC(file(env));
    const p = App.project;
    const vs = typeof Historie !== 'undefined' ? await Historie.versions(pid) : [];
    const last = vs[vs.length - 1] || {};
    ok('5 import: čtení uloženo jako verze „Claude Code na PC“ a přepočítáno', imp && p.ai && p.ai.walls.length === pyM.walls.length && p.result && p.result.stats.walls > 0 &&
      last.zdroj === 'claude_code' && p.verze === last.id && confirms.length === 1 && !/Otisk|POZOR/.test(confirms[0]),
      p.result ? `verze #${last.cislo} (${last.zdroj}), měřítko 1:${Math.round(p.result.scale_den)}, zdí ${p.result.stats.walls}, kót ${p.result.stats.dims}, k potvrzení ${(p.result.uncertain || []).length}` : 'bez výsledku');
    ok('5 osy znovu i jako čáry (_from_axes) jako po AI.merge', p.ai.lines.filter(l => l._from_axes).length === p.ai.axes.length);
    const ex = await App._debug.buildExport();
    const chk = await PY.call('check_dxf', {}, new Uint8Array(await ex.dxf.arrayBuffer()));
    ok('5 export DXF z importovaného čtení: audit ezdxf bez chyb', chk.errors === 0 && ex.report.errors === 0, `${(ex.dxf.size / 1e3).toFixed(0)} kB, ${Object.values(chk.entities).reduce((a, b) => a + b, 0)} entit`);
    const st = await Store.get(pid);
    ok('5 projekt uložen (čtení i výsledek přežijí zavření appky)', st && st.ai && st.ai.walls.length === pyM.walls.length && st.result);

    /* ---------- 6. chybné soubory → česká hláška, projekt beze změny ---------- */
    const before = App.project.ai;
    const tryBad = async (f, re, name) => {
      closeDlg(); confirms = [];
      await App._debug.importCC(f);
      const open = !$('errDlg').hidden, title = $('errTitle').textContent, msg = $('errMsg') ? $('errMsg').textContent : document.querySelector('#errDlg').textContent;
      ok('6 ' + name, open && /Čtení z Claude Code nejde načíst/.test(title) && re.test(msg) && App.project.ai === before, msg.slice(0, 140));
      closeDlg();
    };
    await tryBad(file('{"walls": [', 'cteni.json'), /není platný JSON/, 'neplatný JSON');
    await tryBad(file(sinfo, 'sken_info.json'), /sken_info\.json z balíku/, 'sken_info.json místo cteni.json');
    await tryBad(file({ ...env, ai: AI.transform(pyM, 3) }), /mimo list/, 'souřadnice mimo list (px výřezu / jiný sken)');
    await tryBad(file({ ...env, ai: { walls: [], dimensions: [], texts: [] } }), /žádné zdi, kóty, texty/, 'prázdné čtení');
    await tryBad(file({ casti: [] }), /sloucit\.py/, 'jen části (nesloučeno)');
    // jiný otisk skenu → varování (ne blok); „Zrušit“ = nic se nezmění
    confirms = []; confirmAnswer = false;
    await App._debug.importCC(file({ ...env, sken_id: '0000000000000000' }));
    ok('6 jiný otisk skenu → varování s volbou, po „Zrušit“ beze změny', confirms.length === 1 && /Otisk skenu/.test(confirms[0]) && App.project.ai === before, confirms[0] ? confirms[0].split('\n')[0] : 'bez dotazu');
    confirms = []; confirmAnswer = true;
    const r2 = await App._debug.importCC(file({ ...env, sken_id: '0000000000000000' }));
    ok('6 jiný otisk skenu → po potvrzení se načte (varování, ne blok)', r2 && App.project.ai !== before && confirms.length === 2);
    confirms = []; confirmAnswer = false;
    await App._debug.importCC(file({ ...env, list_px: [W + 100, H] }));
    ok('6 jiný rozměr listu → důrazné varování', confirms.length === 1 && /POZOR/.test(confirms[0]));
    // holý objekt ai (bez obálky) se přijme
    confirms = []; confirmAnswer = true;
    const r3 = await App._debug.importCC(file(pyM, 'ai.json'));
    ok('6 holý objekt project.ai (bez obálky) se přijme', r3 && App.project.ai.walls.length === pyM.walls.length);
    window.TEST_BALIK_CC.projectId = pid;
  } catch (e) {
    ok('test doběhl bez výjimky', false, e.stack || e.message);
  } finally {
    window.confirm = origConfirm; Img.download = origDownload;
    Object.assign(App.settings, setBackup); App.saveSettings();
    window.TEST_BALIK_CC = { ...window.TEST_BALIK_CC, running: false, pass: rows.every(r => r[1]), rows };
    console.log('TEST BALÍKU PRO CLAUDE CODE:', window.TEST_BALIK_CC.pass ? 'VŠE PROŠLO' : 'SELHALO', `${rows.filter(r => r[1]).length}/${rows.length}`);
  }
})();
