/* app.js – navigace, tok skenování → čtení → kontrola → export, projekty, nastavení */
'use strict';

const App = (() => {
  const $ = (id) => document.getElementById(id);
  const DEF = { apiKey: '', model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'max', paper: 'A3', testMode: false };
  let settings = { ...DEF };
  let project = null;       // {id, name, created, updated, sheet:{w,h,dpi,paper_mm,source}, ai, usage, result}
  let lastExport = null;    // {dxf, png, txt, name}
  let dirty = false;
  let abortCtl = null;
  let estimateFn = null;   // odhad čtení v Nastavení

  /* ---------------- nastavení ---------------- */
  function loadSettings() {
    try { settings = { ...DEF, ...JSON.parse(localStorage.getItem('vykresy.settings') || '{}') }; } catch (e) { settings = { ...DEF }; }
  }
  function saveSettings() { try { localStorage.setItem('vykresy.settings', JSON.stringify(settings)); } catch (e) { /* nic */ } }

  /* ---------------- UI pomocné ---------------- */
  function show(name) {
    for (const s of document.querySelectorAll('.screen')) s.classList.toggle('active', s.id === 'scr-' + name);
    for (const b of document.querySelectorAll('.tabbar button')) b.classList.toggle('on', b.dataset.go === name);
    document.body.classList.toggle('fullscreen', ['corners', 'sweep'].includes(name));
    if (name === 'corners') requestAnimationFrame(() => Corners.resize());
    if (name === 'review') requestAnimationFrame(() => Review.resize());
    if (name === 'home') renderProjects();
    if (name === 'export') { renderExport(); prepareExport(); }
    if (name === 'settings') { renderStorage(); if (estimateFn) estimateFn(); }
    window.scrollTo(0, 0);
  }
  let busyOff = null;
  function busy(text, cancelable) {
    $('busy').hidden = false; $('busyText').textContent = text; $('busyProg').hidden = true;
    $('busyCancel').hidden = !cancelable;
    if (!busyOff) busyOff = PY.onProgress((p) => {
      if (['init', 'composite'].includes(p.stage)) return;
      if (p.text) $('busyText').textContent = p.text;
    });
  }
  function progress(done, total, text) {
    const pr = $('busyProg'); pr.hidden = false; pr.value = total ? done / total : 0;
    if (text) { $('busyText').textContent = text; $('busyText').style.whiteSpace = 'pre-line'; }
  }
  function idle() { $('busy').hidden = true; if (busyOff) { busyOff(); busyOff = null; } }
  let toastT = null;
  function toast(text, ms = 3500) {
    const t = $('toast'); t.textContent = text; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, ms);
  }
  function error(e) {
    console.error(e);
    idle();
    toast('⚠ ' + (e && e.message ? e.message : String(e)), 7000);
  }
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const safeName = (s) => (String(s || 'vykres').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^\w-]+/g, '_').replace(/^_+|_+$/g, '') || 'vykres');

  /* ---------------- jádro (Pyodide) ---------------- */
  function startCore() {
    const chip = $('pyStatus');
    chip.textContent = 'jádro: načítám…'; chip.className = 'chip warn';
    const off = PY.onProgress((p) => { if (p.stage === 'init') chip.textContent = p.text.replace('…', ''); });
    PY.start().then((info) => {
      off(); chip.textContent = 'jádro připraveno'; chip.className = 'chip ok';
      chip.title = `Python ${info.python}, OpenCV ${info.opencv}`;
      setTimeout(() => { chip.classList.add('fade'); }, 4000);
    }).catch((e) => {
      off(); chip.textContent = 'jádro: chyba'; chip.className = 'chip bad'; chip.title = e.message;
      toast('Výpočetní jádro se nepodařilo načíst (potřeba internet při prvním spuštění): ' + e.message, 9000);
    });
  }
  async function ensureCore() {
    if (!PY.isReady) startCore();
    busy('Načítám výpočetní jádro (poprvé může trvat i minutu)…');
    const off = PY.onProgress((p) => { if (p.stage === 'init') $('busyText').textContent = p.text; });
    try { await PY.start(); } finally { off(); }
  }

  /* ---------------- vstupy ---------------- */
  async function fromPhotoFile(file, title) {
    try {
      await ensureCore();
      busy('Načítám fotku…');
      const bm = await Img.fileToBitmap(file);
      const g = Img.toGray(bm, 0);
      busy('Hledám okraje listu…');
      const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
      idle();
      const [bw] = Img.srcSize(bm), sc = bw / g.w;
      show('corners');
      Corners.open({
        image: bm, title: title || 'Rohy listu', found: det.found, paper: settings.paper,
        quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), scale: sc,
        onDone: async (quad, paper) => {
          settings.paper = paper; saveSettings();
          busy('Srovnávám perspektivu…');
          try { const info = await PY.call('rectify', { quad, paper, role: 'sheet' }); await onSheet(info, file.name); }
          catch (e) { error(e); }
        },
        onFlat: async (paper) => {
          busy('Načítám jako hotový sken…');
          try {
            const g2 = Img.toGray(bm, 0);
            const pm = { A4: [210, 297], A3: [297, 420], A2: [420, 594], A1: [594, 841] }[paper];
            const land = g2.w >= g2.h, pw = land ? Math.max(...pm) : Math.min(...pm);
            const ph = land ? Math.min(...pm) : Math.max(...pm);
            const info = await PY.call('set_sheet', { w: g2.w, h: g2.h, dpi: g2.w / pw * 25.4, paper_mm: [pw, ph], source: 'import' }, g2.gray);
            await onSheet(info, file.name);
          } catch (e) { error(e); }
        },
        onCancel: () => show('home'),
      });
    } catch (e) { error(e); }
  }

  async function fromPdf(file) {
    try {
      await ensureCore();
      busy('Vykresluji PDF…');
      const p = await Img.pdfToGray(file);
      if (p.pages > 1) toast(`PDF má ${p.pages} stran – zpracovává se první.`);
      const info = await PY.call('set_sheet', { w: p.w, h: p.h, dpi: p.dpi, paper_mm: p.paper_mm, source: 'pdf' }, p.gray);
      await onSheet(info, file.name);
    } catch (e) { error(e); }
  }

  async function fromBackup(file) {
    try {
      const b = JSON.parse(await file.text());
      if (!b || b.format !== 'vykresy-zaloha-1') throw new Error('Soubor není záloha projektu z této aplikace.');
      const bin = Uint8Array.from(atob(b.sheetPng), c => c.charCodeAt(0));
      const p = { ...b.project, id: b.project.id || newId(), sheetPng: new Blob([bin], { type: 'image/png' }) };
      await Store.put(p);
      toast('Záloha obnovena.');
      await openProject(p.id);
    } catch (e) { error(e); }
  }

  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

  /** nový list je v jádře (srovnaný / složený / importovaný) */
  async function onSheet(info, srcName) {
    const now = Date.now();
    const base = (srcName || '').replace(/\.[^.]+$/, '');
    project = { id: newId(), name: base && !/^(image|img|photo|foto|IMG_\d+)/i.test(base) ? base : 'Výkres ' + new Date(now).toLocaleDateString('cs-CZ'),
      created: now, updated: now, sheet: info, ai: null, usage: null, result: null };
    lastExport = null;
    await loadPreview();
    busy('Ukládám projekt…');
    const png = await PY.call('sheet_png', { clean: false });
    project.sheetPng = new Blob([png._bin], { type: 'image/png' });
    await saveProject();
    idle();
    renderReview();
    show('review');
    toast(`List ${info.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(info.dpi)} DPI. Teď „Přečíst výkres“.`, 5000);
  }

  async function loadPreview() {
    const p = await PY.call('sheet_preview', { max_side: 2400 });
    const c = Img.grayToCanvas(p._bin, p.w, p.h);
    Review.setSheet(c, p.full_w, p.full_h);
    Review.setData({ ai: project.ai, segs: null, warnings: project.result ? project.result.warnings : [] });
    const t = Img.makeCanvas(240, Math.round(240 * p.h / p.w));
    t.getContext('2d').drawImage(c, 0, 0, t.width, t.height);
    project.thumb = t.toDataURL('image/jpeg', 0.7);
  }

  async function saveProject() {
    if (!project) return;
    project.updated = Date.now();
    try { await Store.put(project); } catch (e) { toast('Projekt se nepodařilo uložit: ' + e.message); }
  }

  async function openProject(id) {
    try {
      const p = await Store.get(id);
      if (!p) throw new Error('Projekt nenalezen.');
      await ensureCore();
      busy('Otevírám projekt…');
      const buf = new Uint8Array(await p.sheetPng.arrayBuffer());
      const info = await PY.call('set_sheet', { encoded: true, dpi: p.sheet.dpi, paper_mm: p.sheet.paper_mm, source: p.sheet.source }, buf);
      project = p; project.sheet = { ...p.sheet, ...info, source: p.sheet.source };
      lastExport = null;
      await loadPreview();
      if (project.ai) await reconstruct(false);
      idle();
      renderReview();
      show('review');
    } catch (e) { error(e); }
  }

  /* ---------------- čtení a rekonstrukce ---------------- */
  async function readDrawing() {
    if (!project) return toast('Nejdřív naskenujte výkres.');
    if (!settings.testMode && !settings.apiKey) { show('settings'); return toast('Zadejte API klíč Anthropic (nebo zapněte testovací režim).', 6000); }
    const readCfg = { ...settings, maxImage: 2400 };
    if (!settings.testMode) {
      const est = AI.estimate(project.sheet, readCfg);
      if (!confirm(`Čtení výkresu Claudem – odhad:\n${AI.describeEstimate(est)}.\n\nBěhem čtení nechte aplikaci otevřenou na obrazovce. Spustit?`)) return;
    }
    abortCtl = new AbortController();
    busy(settings.testMode ? 'Testovací režim – načítám vzorový výstup…' : 'Claude čte výkres…', !settings.testMode);
    let wake = null;                                   // čtení trvá desítky minut → nezhasínat obrazovku
    try { if (!settings.testMode && navigator.wakeLock) wake = await navigator.wakeLock.request('screen'); } catch (e) { /* nic */ }
    try {
      const r = settings.testMode
        ? await AI.fake(project.sheet)
        : await AI.analyze(project.sheet, readCfg, (d, t, txt) => progress(d, t, txt), abortCtl.signal);
      project.ai = r.result; project.usage = r.usage;
      await reconstruct(true);
      idle();
      renderReview();
      const w = project.result.warnings.filter(x => x.level !== 'info').length;
      toast(w ? `Hotovo – ${w} míst ke kontrole.` : 'Hotovo – bez závažných upozornění.', 5000);
    } catch (e) {
      if (abortCtl && abortCtl.signal.aborted) { idle(); toast('Čtení zrušeno.'); } else error(e);
    } finally { abortCtl = null; if (wake) wake.release().catch(() => {}); }
  }

  async function reconstruct(save = true) {
    busy('Přichytávám na čáry a počítám z kót…');
    const res = await PY.call('reconstruct', { ai: project.ai });
    project.result = res;
    lastExport = null; dirty = false;
    let segs = null;
    try { segs = (await PY.call('linework')).segments; } catch (e) { /* jen vrstva náhledu */ }
    Review.setData({ ai: project.ai, segs, warnings: res.warnings });
    if (save) await saveProject();
  }

  async function recalc() {
    try { await reconstruct(true); idle(); renderReview(); toast('Přepočítáno.'); } catch (e) { error(e); }
  }

  /* ---------------- kontrola ---------------- */
  function markDirty() { dirty = true; $('btnRecalc').disabled = false; $('btnRecalc').classList.add('primary'); }

  function renderReview() {
    $('projName').value = project ? project.name : '';
    $('btnRead').textContent = project && project.ai ? '🔍 Přečíst znovu' : '🔍 Přečíst výkres';
    $('btnRecalc').disabled = !(project && project.ai); $('btnRecalc').classList.toggle('primary', dirty);
    const ai = project && project.ai, res = project && project.result;
    const info = [];
    if (project) info.push(`List ${project.sheet.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(project.sheet.dpi)} DPI (${{ foto: 'fotka', pruchod: 'průjezd', pdf: 'PDF', import: 'import' }[project.sheet.source] || project.sheet.source})`);
    if (res) info.push(`měřítko 1:${Math.round(res.scale_den)}, zdí ${res.stats.walls}, otvorů ${res.stats.openings}, kót ${res.stats.dims}`);
    if (project && project.usage && project.usage.requests) {
      const u = project.usage;
      info.push(`Claude: ${u.requests} částí${u.failed ? ` (${u.failed} selhalo)` : ''}, ${Math.round((u.input + u.output) / 1000)} tis. tokenů` +
        `${u.usd ? `, ≈ $${u.usd.toFixed(2)}` : ''}${u.seconds ? `, ${Math.round(u.seconds / 60)} min` : ''}`);
    }
    $('readInfo').textContent = info.join(' · ');

    // upozornění
    const lw = $('listWarn'); lw.innerHTML = '';
    const warns = res ? res.warnings : [];
    $('cntWarn').textContent = warns.length || '';
    if (!warns.length) lw.innerHTML = `<li class="muted">${ai ? 'Žádná upozornění.' : 'Po přečtení výkresu se tu objeví, co je potřeba zkontrolovat.'}</li>`;
    warns.forEach((w, i) => {
      const li = document.createElement('li');
      li.className = 'warn lvl-' + w.level + (w.x != null ? ' clickable' : '');
      li.innerHTML = `<span class="num">${i + 1}</span><span>${esc(w.text)}</span>`;
      if (w.x != null) li.addEventListener('click', () => Review.zoomTo(w.x, w.y, 40));
      lw.appendChild(li);
    });

    // kóty
    const ld = $('listDims'); ld.innerHTML = '';
    const dims = ai ? ai.dimensions : [];
    $('cntDims').textContent = dims.length || '';
    const checks = res ? res.dims : [];
    const order = dims.map((d, i) => i).sort((a, b) => rankDim(dims[b]) - rankDim(dims[a]));
    for (const i of order) {
      const d = dims[i];
      const row = document.createElement('div');
      row.className = 'item' + (rankDim(d) ? ' low' : '');
      row.innerHTML = `<button class="go" title="Ukázat na výkrese">◎</button>
        <input class="v" value="${esc(d.value_text)}" aria-label="Text kóty">
        <input class="mm" inputmode="decimal" value="${d.value_mm == null ? '' : d.value_mm}" placeholder="auto" aria-label="Hodnota v mm"><span class="unit">mm</span>
        <button class="del" title="Smazat kótu">✕</button>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(d.text_x, d.text_y, 30));
      row.querySelector('.v').addEventListener('change', (e) => { d.value_text = e.target.value.trim(); d.value_mm = null; d.confidence = 'high'; row.querySelector('.mm').value = ''; markDirty(); Review.draw(); });
      row.querySelector('.mm').addEventListener('change', (e) => { const v = parseFloat(e.target.value.replace(',', '.')); d.value_mm = isFinite(v) ? v : null; d.confidence = 'high'; markDirty(); Review.draw(); });
      row.querySelector('.del').addEventListener('click', () => { dims.splice(i, 1); markDirty(); renderReview(); Review.draw(); });
      ld.appendChild(row);
    }
    if (!dims.length) ld.innerHTML = '<p class="muted">Žádné kóty.</p>';
    else if (checks.some(c => c.check)) {
      const p = document.createElement('p'); p.className = 'muted small';
      p.textContent = 'Rozpory: ' + checks.filter(c => c.check).map(c => `${c.text} (${c.check})`).join('; ');
      ld.prepend(p);
    }

    // texty
    const lt = $('listTexts'); lt.innerHTML = '';
    const texts = ai ? ai.texts : [];
    $('cntTexts').textContent = texts.length || '';
    texts.forEach((t, i) => {
      const row = document.createElement('div');
      row.className = 'item' + (t.confidence === 'low' ? ' low' : '');
      row.innerHTML = `<button class="go" title="Ukázat na výkrese">◎</button><input class="t" value="${esc(t.text)}" aria-label="Text"><span class="cat">${esc(t.category)}</span><button class="del" title="Smazat text">✕</button>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(t.x, t.y, 30));
      row.querySelector('.t').addEventListener('change', (e) => { t.text = e.target.value; t.confidence = 'high'; markDirty(); Review.draw(); });
      row.querySelector('.del').addEventListener('click', () => { texts.splice(i, 1); markDirty(); renderReview(); Review.draw(); });
      lt.appendChild(row);
    });
    if (!texts.length) lt.innerHTML = '<p class="muted">Žádné texty.</p>';

    // místnosti
    const lr = $('listRooms'); lr.innerHTML = '';
    const rooms = ai ? ai.rooms : [];
    rooms.forEach((r) => {
      const calc = res && res.rooms.find(x => x.number === r.number && x.name === r.name);
      const row = document.createElement('div'); row.className = 'item';
      const diff = calc && calc.area_diff_pct != null ? ` <span class="${Math.abs(calc.area_diff_pct) > 3 ? 'bad' : 'ok'}">vypočteno ${calc.area_calc.toFixed(2)} m² (${calc.area_diff_pct > 0 ? '+' : ''}${calc.area_diff_pct.toFixed(1)} %)</span>` : '';
      row.innerHTML = `<button class="go">◎</button><input class="n" value="${esc(r.number)}" style="width:3.5em" aria-label="Číslo"><input class="nm" value="${esc(r.name)}" aria-label="Název"><input class="a" inputmode="decimal" value="${r.area_m2 == null ? '' : r.area_m2}" style="width:4.5em" aria-label="Plocha"><span class="unit">m²</span><div class="sub">${diff}</div>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(r.label_x, r.label_y, 60));
      row.querySelector('.n').addEventListener('change', (e) => { r.number = e.target.value; markDirty(); });
      row.querySelector('.nm').addEventListener('change', (e) => { r.name = e.target.value; markDirty(); });
      row.querySelector('.a').addEventListener('change', (e) => { const v = parseFloat(e.target.value.replace(',', '.')); r.area_m2 = isFinite(v) ? v : null; markDirty(); });
      lr.appendChild(row);
    });
    if (!rooms.length) lr.innerHTML = '<p class="muted">Žádné místnosti.</p>';
  }
  const rankDim = (d) => (d.value_mm == null && !/\d/.test(d.value_text || '')) || d.confidence === 'low' ? 1 : 0;

  /* ---------------- export ---------------- */
  async function buildExport() {
    if (!project || !project.result) throw new Error('Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).');
    if (dirty) await reconstruct(true);
    if (lastExport && lastExport.name === safeName(project.name)) return lastExport;
    const name = safeName(project.name);
    busy('Zapisuji DXF…');
    const ex = await PY.call('export', { name, image_name: name + '_sken.png' });
    busy('Připravuji vyčištěný sken…');
    const png = await PY.call('sheet_png', { clean: true });
    idle();
    lastExport = {
      name, report: ex.report,
      dxf: new File([ex._bin], name + '.dxf', { type: 'application/dxf' }),
      png: new File([png._bin], name + '_sken.png', { type: 'image/png' }),
      txt: new File([ex.protocol], name + '_protokol.txt', { type: 'text/plain' }),
      protocol: ex.protocol,
    };
    renderExport();
    return lastExport;
  }

  function renderExport() {
    const has = !!(project && project.result);
    for (const id of ['btnShare', 'btnDlDxf', 'btnDlPng', 'btnDlTxt']) $(id).disabled = !has;
    $('btnBackup').disabled = !project;
    if (!project) { $('expSummary').textContent = 'Nejdřív naskenujte a přečtěte výkres.'; return; }
    const r = project.result;
    $('expSummary').innerHTML = `<b>${esc(project.name)}</b><br>` + (r
      ? `Měřítko 1:${Math.round(r.scale_den)} · zdí ${r.stats.walls} · otvorů ${r.stats.openings} · kót ${r.stats.dims} · místností ${r.rooms.length}<br>` +
        `Ke kontrole: ${r.warnings.filter(w => w.level !== 'info').length} (v DXF hladina KONTROLA)` +
        (lastExport ? `<br>DXF: ${lastExport.report.entities} entit, kontrola souboru – chyb ${lastExport.report.errors}` : '')
      : 'Výkres ještě není přečtený – jde jen uložit záloha.');
    $('expProto').hidden = !lastExport; if (lastExport) $('expProto').textContent = lastExport.protocol;
  }

  /** soubory exportu připravit hned po otevření obrazovky Export – sdílení pak proběhne okamžitě */
  let preparing = null;
  function exportFresh() { return lastExport && !dirty && lastExport.name === safeName(project.name); }
  function prepareExport() {
    if (!project || !project.result || exportFresh() || preparing) return preparing;
    preparing = buildExport().catch(e => { error(e); return null; }).finally(() => { preparing = null; });
    return preparing;
  }

  /**
   * Sdílení (e-mail, Disk, WhatsApp…). iPhone povolí sdílení souborů jen PŘÍMO po klepnutí:
   * mezi klepnutím a navigator.share() proto nesmí být žádné dlouhé čekání (generování DXF).
   * Když soubory ještě nejsou připravené, připraví se a uživatel klepne znovu.
   */
  async function share() {
    if (!project || !project.result) { error(new Error('Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).')); return; }
    if (!exportFresh()) {
      await (prepareExport() || Promise.resolve());
      if (exportFresh()) toast('Soubory jsou připravené – klepněte znovu na „Sdílet / odeslat“.', 6000);
      return;
    }
    const ex = lastExport;
    // .dxf jako obecný soubor (typ application/dxf iPhone i Android odmítají)
    const dxfBin = new File([ex.dxf], ex.dxf.name, { type: 'application/octet-stream' });
    const dxfTxt = new File([ex.dxf], ex.dxf.name, { type: 'text/plain' });
    const sets = [[dxfBin, ex.png, ex.txt], [dxfTxt, ex.png, ex.txt], [dxfBin], [dxfTxt]];
    if (navigator.share && navigator.canShare) {
      const ok = sets.find(files => { try { return navigator.canShare({ files }); } catch { return false; } });
      if (ok) {
        try {
          await navigator.share({ files: ok });            // bez title/text – jinak Mail na iPhonu někdy vloží jen text
          if (ok.length === 1) toast('Odeslán jen DXF. Sken a protokol stáhnete tlačítky níže.', 6000);
          return;
        } catch (e) {
          if (e && e.name === 'AbortError') return;          // uživatel sdílení zavřel
          console.warn('share', e);
        }
      }
      // telefon soubor .dxf sdílet neumí (Android Chrome) → DXF stáhnout, obrázek a protokol sdílet
      Img.download(ex.dxf, ex.dxf.name);
      const rest = [ex.png, ex.txt];
      let sharedRest = false;
      try { if (navigator.canShare({ files: rest })) { await navigator.share({ files: rest }); sharedRest = true; } }
      catch (e) { if (e && e.name === 'AbortError') sharedRest = true; }
      toast(sharedRest ? 'DXF je ve Stažených souborech (telefon ho neumí sdílet). Přiložte ho do e-mailu odtud.'
                       : 'DXF je ve Stažených souborech – přiložte ho do e-mailu odtud.', 8000);
      return;
    }
    for (const f of [ex.dxf, ex.png, ex.txt]) Img.download(f, f.name);
    toast('Soubory staženy.');
  }
  async function dl(kind) { try { const ex = await buildExport(); Img.download(ex[kind], ex[kind].name); } catch (e) { error(e); } }

  async function backup() {
    try {
      busy('Připravuji zálohu…');
      const { sheetPng, ...meta } = project;
      const b64 = await Img.blobToBase64(sheetPng);
      const blob = new Blob([JSON.stringify({ format: 'vykresy-zaloha-1', saved: new Date().toISOString(), project: meta, sheetPng: b64 })], { type: 'application/json' });
      idle();
      Img.download(blob, safeName(project.name) + '_zaloha.json');
    } catch (e) { error(e); }
  }

  /* ---------------- projekty ---------------- */
  async function renderProjects() {
    const el = $('projList');
    let list = [];
    try { list = await Store.list(); } catch (e) { el.innerHTML = '<p class="muted">Úložiště není dostupné (anonymní okno?).</p>'; return; }
    if (!list.length) { el.innerHTML = '<p class="muted">Zatím žádné projekty.</p>'; return; }
    el.innerHTML = '';
    for (const p of list) {
      const d = document.createElement('div'); d.className = 'proj';
      d.innerHTML = `<img src="${p.thumb || ''}" alt=""><div class="meta"><b>${esc(p.name)}</b><span class="muted small">${new Date(p.updated).toLocaleString('cs-CZ')}${p.hasAi ? ` · ${p.warnings} upozornění` : ' · nepřečteno'}</span></div><button class="del" title="Smazat projekt">🗑</button>`;
      d.addEventListener('click', () => openProject(p.id));
      d.querySelector('.del').addEventListener('click', async (e) => {
        e.stopPropagation();
        if (!confirm(`Smazat projekt „${p.name}“? Nejde vrátit.`)) return;
        await Store.del(p.id); if (project && project.id === p.id) project = null; renderProjects();
      });
      el.appendChild(d);
    }
  }

  async function renderStorage() {
    let t = '';
    try {
      if (navigator.storage && navigator.storage.estimate) {
        const e = await navigator.storage.estimate();
        t = `Obsazeno ${(e.usage / 1e6).toFixed(0)} MB z ${(e.quota / 1e6).toFixed(0)} MB.`;
      }
      if (navigator.storage && navigator.storage.persisted) t += (await navigator.storage.persisted()) ? ' Data jsou trvale uložená.' : '';
    } catch (e) { /* nic */ }
    $('storageInfo').textContent = t + (navigator.serviceWorker && navigator.serviceWorker.controller ? ' Aplikace funguje i offline.' : '');
  }

  /* ---------------- start ---------------- */
  function bind() {
    for (const b of document.querySelectorAll('.tabbar button')) b.addEventListener('click', () => {
      if (Sweep.running) Sweep.stop();
      show(b.dataset.go);
    });
    $('inPhoto').addEventListener('change', (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) fromPhotoFile(f); });
    $('inFile').addEventListener('change', (e) => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f) return;
      if (/pdf$/i.test(f.type) || /\.pdf$/i.test(f.name)) fromPdf(f);
      else if (/json/i.test(f.type) || /\.json$/i.test(f.name)) fromBackup(f);
      else fromPhotoFile(f);
    });
    const sweep = async (sim) => {
      Sweep.prime();                       // iOS: povolení senzorů musí být přímo v klepnutí
      try {
        await ensureCore(); idle();
        show('sweep');
        await Sweep.begin({ sim, finish: async (r) => {
          toast(`Složeno ${r.used} z ${r.keyframes} detailních snímků, detail pokrývá ${Math.round(r.coverage * 100)} % listu.`, 6000);
          await onSheet(r, 'Průjezd');
        } });
      } catch (e) { show('home'); error(e); }
    };
    $('btnSweep').addEventListener('click', () => sweep(false));
    $('btnSimSweep').addEventListener('click', () => sweep(true));
    const multi = async (simulate) => {
      try {
        await ensureCore(); idle();
        await Multi.begin({ simulate, finish: async (r) => {
          toast(`Složeno ${r.used} z ${r.keyframes} detailních fotek, ${Math.round(r.dpi)} DPI, detail pokrývá ${Math.round(r.coverage * 100)} % listu.`, 6000);
          await onSheet(r, 'Detailní sken');
        } });
      } catch (e) { show('home'); error(e); }
    };
    $('btnMulti').addEventListener('click', () => multi(false));
    $('btnSimMulti').addEventListener('click', () => multi(true));
    $('btnSimPhoto').addEventListener('click', async () => {
      try { const r = await fetch('tests/data/foto.jpg'); const b = await r.blob(); fromPhotoFile(new File([b], 'foto.jpg', { type: 'image/jpeg' }), 'Testovací fotka'); }
      catch (e) { error(e); }
    });
    $('btnRead').addEventListener('click', readDrawing);
    $('btnRecalc').addEventListener('click', recalc);
    $('busyCancel').addEventListener('click', () => abortCtl && abortCtl.abort());
    $('projName').addEventListener('change', (e) => { if (project) { project.name = e.target.value.trim() || project.name; lastExport = null; saveProject(); } });
    for (const b of document.querySelectorAll('#revTabs button')) b.addEventListener('click', () => {
      for (const x of document.querySelectorAll('#revTabs button')) x.classList.toggle('on', x === b);
      for (const p of document.querySelectorAll('.tabpane')) p.classList.toggle('on', p.dataset.pane === b.dataset.tab);
    });
    $('btnShare').addEventListener('click', share);
    $('btnDlDxf').addEventListener('click', () => dl('dxf'));
    $('btnDlPng').addEventListener('click', () => dl('png'));
    $('btnDlTxt').addEventListener('click', () => dl('txt'));
    $('btnBackup').addEventListener('click', backup);

    // nastavení
    const bindSet = (id, key, prop = 'value') => {
      const el = $(id); el[prop] = settings[key];
      el.addEventListener('change', () => { settings[key] = prop === 'checked' ? el.checked : el.value.trim(); saveSettings(); });
    };
    bindSet('setKey', 'apiKey'); bindSet('setModel', 'model'); bindSet('setEffort', 'effort'); bindSet('setTiles', 'tiles'); bindSet('setDepth', 'depth'); bindSet('setTest', 'testMode', 'checked');
    estimateFn = () => {
      const sh = project ? project.sheet : { w: 4961, h: 3508, dpi: 300 };       // bez projektu: A3 při 300 DPI
      $('estInfo').textContent = `Odhad pro ${project ? 'aktuální list' : 'list A3 (300 DPI)'}: ${AI.describeEstimate(AI.estimate(sh, { ...settings, maxImage: 2400 }))}.`;
    };
    for (const id of ['setModel', 'setEffort', 'setTiles', 'setDepth']) $(id).addEventListener('change', estimateFn);
    estimateFn();
    $('btnTestKey').addEventListener('click', async () => {
      $('keyInfo').textContent = 'Ověřuji…';
      const r = await AI.testKey(settings).catch(e => ({ ok: false, text: e.message }));
      $('keyInfo').textContent = r.text; $('keyInfo').className = 'small ' + (r.ok ? 'ok' : 'bad');
    });
    $('btnUpdate').addEventListener('click', async () => {
      if (navigator.serviceWorker) { const r = await navigator.serviceWorker.getRegistration(); if (r) await r.update(); }
      location.reload();
    });
  }

  function init() {
    loadSettings();
    Corners.bind(); Sweep.bind(); Multi.bind(); Review.init();
    bind();
    show('home');
    startCore();
    Store.persist();
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
      navigator.serviceWorker.register('sw.js').catch(e => console.warn('SW', e));
    }
  }

  return {
    init, show, busy, idle, progress, toast, error, saveSettings,
    get settings() { return settings; }, get project() { return project; },
    _debug: { buildExport, readDrawing, reconstruct },
  };
})();

document.addEventListener('DOMContentLoaded', App.init);
