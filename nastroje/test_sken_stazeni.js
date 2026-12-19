/* Test stažení skenu hned po naskenování, BEZ čtení (zápis 46) – skutečné Pyodide, IndexedDB, falešný cloud (?cloud=fake).
   Ověřuje: tlačítka „Stáhnout sken“ (Kontrola i Export) hned po skenu, PDF ve skutečné velikosti listu (MediaBox v mm,
   obrázek = rozměr listu, DPI = DPI skenu), PNG s DPI (pHYs), PDF jde znovu otevřít přes pdf.js a odpovídá vyčištěnému listu,
   sdílení přes Web Share API se souborem (a stažení, když sdílet nejde), žádný síťový požadavek při přípravě (offline)
   a velký list 7000×9900 px (PNG nad 14 MB → JPEG s DPI, PDF do 7 MB).
   Spuštění v aplikaci otevřené s ?cloud=fake (konzole):
     document.body.appendChild(Object.assign(document.createElement('script'), { src: 'nastroje/test_sken_stazeni.js?' + Date.now() }))
   Výsledek: window.TEST_SKEN = { running, pass, rows }. Používá syntetickou fotku tests/data/foto.jpg. */
'use strict';
(async () => {
  const rows = [];
  const ok = (name, cond, detail = '') => { rows.push([name, !!cond, String(detail)]); console.log((cond ? 'OK   ' : 'CHYBA ') + name + (detail ? ' – ' + detail : '')); };
  const $ = (id) => document.getElementById(id);
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  window.TEST_SKEN = { running: true, rows };
  const origDownload = Img.download, origShare = navigator.share, origCanShare = navigator.canShare;
  let downloads = [], shares = [];
  const PT = 72 / 25.4;
  const lat = (u8) => { let s = ''; for (let i = 0; i < u8.length; i += 8192) s += String.fromCharCode.apply(null, u8.subarray(i, i + 8192)); return s; };

  /** PDF skenu: jedna strana, MediaBox v mm, obrázek (rozměr, filtr) */
  async function pdfInfo(file) {
    const u8 = new Uint8Array(await file.arrayBuffer());
    const head = lat(u8.subarray(0, Math.min(u8.length, 4096)));
    const s = lat(u8);
    const mb = (s.match(/\/MediaBox \[([^\]]+)\]/) || [])[1];
    const im = s.match(/\/Subtype \/Image \/Width (\d+) \/Height (\d+) \/ColorSpace \/DeviceGray \/BitsPerComponent 8 \/Filter (\/\w+)/);
    const v = mb ? mb.trim().split(/\s+/).map(Number) : [0, 0, 0, 0];
    return { pdf: head.startsWith('%PDF-1.4') && s.trimEnd().endsWith('%%EOF'), pages: (s.match(/\/Type \/Page /g) || []).length,
      mm: [(v[2] - v[0]) / PT, (v[3] - v[1]) / PT], w: im ? +im[1] : 0, h: im ? +im[2] : 0, filter: im ? im[3] : '' };
  }
  /** PNG: IHDR rozměr a pHYs (DPI) */
  async function pngInfo(file) {
    const u8 = new Uint8Array(await file.arrayBuffer()), dv = new DataView(u8.buffer);
    const sig = u8[0] === 0x89 && u8[1] === 0x50 && u8[2] === 0x4e && u8[3] === 0x47;
    let p = 8, w = 0, h = 0, dpi = null;
    while (p + 8 <= u8.length) {
      const n = dv.getUint32(p), t = String.fromCharCode(...u8.subarray(p + 4, p + 8));
      if (t === 'IHDR') { w = dv.getUint32(p + 8); h = dv.getUint32(p + 12); }
      if (t === 'pHYs' && u8[p + 16] === 1) dpi = [dv.getUint32(p + 8) * 0.0254, dv.getUint32(p + 12) * 0.0254];
      if (t === 'IDAT') break;
      p += 12 + n;
    }
    return { sig, w, h, dpi };
  }
  function jfifDpi(u8) { return u8[2] === 0xff && u8[3] === 0xe0 && u8[13] === 1 ? [(u8[14] << 8) | u8[15], (u8[16] << 8) | u8[17]] : null; }
  async function waitDl(n, ms = 120000) { const t = Date.now(); while (downloads.length < n && Date.now() - t < ms) await wait(100); return downloads[n - 1]; }

  try {
    Img.download = (f, name) => { downloads.push({ f, name }); };

    /* ---------- 0. testovací účet (falešný cloud, od zápisu 43 je nový účet do zaplacení zamčený) ---------- */
    const skip = [...document.querySelectorAll('button')].find(b => /Přeskočit průvodce/.test(b.textContent)); if (skip) skip.click();
    if (Cloud.status().fake) { if (Cloud.user) await Cloud.logout(); await Cloud.register('sken' + Math.random().toString(36).slice(2, 7), 'heslo123'); await Cloud._debug.odemknout(); }

    /* ---------- 1. syntetická fotka → projekt, nic přečteno ---------- */
    await PY.start();
    const blob = await (await fetch('tests/data/foto.jpg')).blob();
    const bm = await Img.fileToBitmap(new File([blob], 'foto.jpg', { type: 'image/jpeg' }));
    const g = Img.toGray(bm, 0);
    const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
    const sc = Img.srcSize(bm)[0] / g.w;
    const info = await PY.call('rectify', { quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), paper: 'A3', role: 'sheet' });
    await App._debug.onSheet(info, 'sken-test.jpg');
    const P = App.project, W = P.sheet.w, H = P.sheet.h, dpi = P.sheet.dpi, mm = P.sheet.paper_mm;
    ok('1 po skenu bez čtení: „Stáhnout sken“ na Kontrole vidět', !P.ai && !P.result && $('scr-review').classList.contains('active') && !$('btnSkenRev').hidden && !$('btnSkenRev').disabled,
      `${W}×${H} px, ${dpi.toFixed(1)} DPI, ${mm.map(v => Math.round(v)).join('×')} mm`);

    /* ---------- 2. stažení PDF přímo z Kontroly (bez sítě) ---------- */
    const net0 = performance.getEntriesByType('resource').length;
    const t0 = Date.now();
    $('btnSkenRev').click();
    const d1 = await waitDl(1);
    const ms = Date.now() - t0;
    const net = performance.getEntriesByType('resource').slice(net0).filter(e => !/^(blob|data):/.test(e.name));
    ok('2 Kontrola → Stáhnout sken: PDF', d1 && /_sken\.pdf$/.test(d1.name) && d1.f.type === 'application/pdf' && d1.f.size > 10000, d1 ? `${d1.name}, ${(d1.f.size / 1e6).toFixed(2)} MB, ${ms} ms` : 'nic');
    ok('2 příprava bez síťového požadavku (funguje offline)', net.length === 0, net.map(e => e.name).join(', ') || 'žádný požadavek');
    const pi = await pdfInfo(d1.f);
    ok('2 PDF: jedna strana ve skutečné velikosti listu (mm)', pi.pdf && pi.pages === 1 && Math.abs(pi.mm[0] - mm[0]) < 0.05 && Math.abs(pi.mm[1] - mm[1]) < 0.05,
      `${pi.mm.map(v => v.toFixed(2)).join('×')} mm, stran ${pi.pages}`);
    const pdfDpi = pi.w / (pi.mm[0] / 25.4), pdfDpiY = pi.h / (pi.mm[1] / 25.4);
    ok('2 PDF: obrázek = rozměr listu, DPI = DPI skenu', pi.w === W && pi.h === H && Math.abs(pdfDpi - dpi) < 0.5 && Math.abs(pdfDpiY - dpi) < 0.5,
      `${pi.w}×${pi.h} px, ${pdfDpi.toFixed(2)}/${pdfDpiY.toFixed(2)} DPI (sken ${dpi.toFixed(2)}), ${pi.filter}`);

    /* ---------- 3. Export: karta Sken nahoře, DXF bez čtení zakázané ---------- */
    App.show('export');
    await wait(300);
    ok('3 Export: karta „Sken listu“ vidět, tlačítka povolená', !$('expSken').hidden && !$('btnSkenPdf').disabled && !$('btnSkenPng').disabled && !$('btnSkenShare').disabled,
      $('expSkenInfo').textContent);
    ok('3 Export: DXF bez čtení dál zakázané (sken ano)', $('btnDlDxf').disabled && $('btnShare').disabled, $('expSummary').textContent);

    $('btnSkenPdf').click();
    const d2 = await waitDl(2);
    ok('3 Stáhnout sken – PDF 1:1 (z připraveného, stejné bajty)', d2 && d2.name === d1.name && d2.f.size === d1.f.size, d2 ? `${d2.name} ${(d2.f.size / 1e6).toFixed(2)} MB` : 'nic');

    $('btnSkenPng').click();
    const d3 = await waitDl(3);
    const ni = d3 ? await pngInfo(d3.f) : {};
    ok('3 Stáhnout sken – PNG: plné rozlišení', d3 && /_sken\.png$/.test(d3.name) && d3.f.type === 'image/png' && ni.sig && ni.w === W && ni.h === H,
      d3 ? `${d3.name}, ${(d3.f.size / 1e6).toFixed(2)} MB, ${ni.w}×${ni.h} px` : 'nic');
    ok('3 PNG: DPI v souboru (pHYs) = DPI skenu', ni.dpi && Math.abs(ni.dpi[0] - dpi) < 0.1 && Math.abs(ni.dpi[1] - dpi) < 0.1, ni.dpi ? ni.dpi.map(v => v.toFixed(2)).join('/') : 'bez pHYs');
    const bmp = await createImageBitmap(d3.f);
    ok('3 PNG jde v prohlížeči dekódovat', bmp.width === W && bmp.height === H, `${bmp.width}×${bmp.height}`);

    /* ---------- 4. PDF znovu otevřít (pdf.js) a porovnat s vyčištěným listem ---------- */
    const back = await Img.pdfToGray(d1.f, dpi);
    const ref = await PY.call('sheet_preview', { max_side: 20000, clean: true });
    const rg = new Uint8Array(ref._bin);
    let diff = 0, n = 0, dark = 0;
    if (back.w === ref.w && back.h === ref.h) {
      for (let i = 0; i < rg.length; i += 7) { diff += Math.abs(back.gray[i] - rg[i]); n++; if (back.gray[i] < 128) dark++; }
    }
    const mad = n ? diff / n : 999;
    ok('4 PDF přes pdf.js: strana v mm a obsah = vyčištěný list', back.pages === 1 && Math.abs(back.paper_mm[0] - mm[0]) < 0.05 && Math.abs(back.paper_mm[1] - mm[1]) < 0.05 && mad < 6 && dark > n * 0.005,
      `${back.w}×${back.h} px (list ${ref.w}×${ref.h}), průměrná odchylka ${mad.toFixed(2)} úrovní šedi, tmavých ${(dark / Math.max(1, n) * 100).toFixed(1)} %`);

    /* ---------- 5. sdílení (Web Share API se souborem) a záloha stažením ---------- */
    Object.defineProperty(navigator, 'canShare', { configurable: true, value: (d) => !!(d && d.files && d.files.every(f => f.type === 'application/pdf')) });
    Object.defineProperty(navigator, 'share', { configurable: true, value: async (d) => { shares.push(d); } });
    $('btnSkenShare').click();
    { const t = Date.now(); while (!shares.length && Date.now() - t < 10000) await wait(50); }
    const sf = shares[0] && shares[0].files && shares[0].files[0];
    ok('5 Sdílet sken: navigator.share se souborem PDF (bez textu)', sf && sf.name === d1.name && sf.type === 'application/pdf' && sf.size === d1.f.size && !shares[0].text && !shares[0].title,
      sf ? `${sf.name} ${(sf.size / 1e6).toFixed(2)} MB` : 'nesdíleno');
    Object.defineProperty(navigator, 'canShare', { configurable: true, value: () => false });
    const nd = downloads.length;
    $('btnSkenShare').click();
    const d4 = await waitDl(nd + 1, 10000);
    ok('5 když sdílet nejde → PDF se stáhne', d4 && d4.name === d1.name && shares.length === 1, d4 ? d4.name : 'nic');

    /* ---------- 6. přejmenování projektu → nové jméno souboru, bez nového výpočtu ---------- */
    const cache0 = App._debug.skenCache;
    App.project.name = 'Přízemí – sken';
    const d5 = await App._debug.skenDl('pdf');
    ok('6 po přejmenování: nové jméno souboru, stejný připravený sken', d5 && d5.name === 'Prizemi_sken_sken.pdf' && App._debug.skenCache === cache0, d5 ? d5.name : 'nic');

    /* ---------- 7. velký list 7000×9900 px (A1 300 DPI) – limity velikosti a paměť ---------- */
    const BW = 7000, BH = 9900, big = new Uint8Array(BW * BH);
    let seed = 7;
    for (let i = 0; i < big.length; i++) { seed = (Math.imul(seed, 1103515245) + 12345) >>> 0; big[i] = 236 + (seed >>> 29); }   // zrnitý papír (±4 úrovně) → PNG velké
    for (let y = 600; y < BH - 600; y += 900) big.fill(20, y * BW + 500, y * BW + BW - 500);
    for (let x = 500; x < BW - 500; x += 700) for (let y = 600; y < BH - 600; y++) { big[y * BW + x] = 20; big[y * BW + x + 1] = 20; }
    const binfo = await PY.call('set_sheet', { w: BW, h: BH, dpi: 300, paper_mm: [BW / 300 * 25.4, BH / 300 * 25.4], source: 'import' }, big);
    await App._debug.onSheet(binfo, 'velky-list.png');
    const tb = Date.now();
    const dpdf = await App._debug.skenDl('pdf');
    const tbs = (Date.now() - tb) / 1000;
    const dimg = await App._debug.skenDl('img');
    const bc = App._debug.skenCache;
    const bpi = dpdf ? await pdfInfo(dpdf) : {};
    const bmm = [BW / 300 * 25.4, BH / 300 * 25.4];
    ok('7 velký list: PDF do 7 MB, strana v mm = list', dpdf && dpdf.size <= 7e6 && bpi.pages === 1 && Math.abs(bpi.mm[0] - bmm[0]) < 0.05 && Math.abs(bpi.mm[1] - bmm[1]) < 0.05,
      dpdf ? `${(dpdf.size / 1e6).toFixed(2)} MB, ${bc.info.pdf.fmt} ${bc.info.pdf.dpi} DPI, ${bpi.w}×${bpi.h} px, zkoušeno ${bc.info.pdf.auto_tried.map(t => `${t.fmt} ${t.dpi} DPI ${(t.bytes / 1e6).toFixed(1)} MB`).join(' → ')}, ${tbs.toFixed(1)} s` : 'nic');
    const ju8 = dimg ? new Uint8Array(await dimg.slice(0, 32).arrayBuffer()) : new Uint8Array(32);
    const jd = jfifDpi(ju8);
    ok('7 velký list: obrázek nad 14 MB jako PNG → JPEG v plném rozlišení s DPI', dimg && /_sken\.jpg$/.test(dimg.name) && dimg.type === 'image/jpeg' && bc.info.img.png_bytes > 14e6 && bc.info.img.w === BW && jd && jd[0] === 300,
      dimg ? `${dimg.name} ${(dimg.size / 1e6).toFixed(2)} MB (PNG by mělo ${(bc.info.img.png_bytes / 1e6).toFixed(1)} MB), JFIF ${jd}` : 'nic');
  } catch (e) {
    ok('výjimka', false, (e && e.stack) || e);
  } finally {
    Img.download = origDownload;
    if (origShare) Object.defineProperty(navigator, 'share', { configurable: true, value: origShare }); else delete navigator.share;
    if (origCanShare) Object.defineProperty(navigator, 'canShare', { configurable: true, value: origCanShare }); else delete navigator.canShare;
    window.TEST_SKEN.pass = rows.length > 0 && rows.every(r => r[1]);
    window.TEST_SKEN.running = false;
    console.log(`TEST_SKEN: ${rows.filter(r => r[1]).length}/${rows.length}`);
  }
})();
