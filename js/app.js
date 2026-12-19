/* app.js – navigace, tok skenování → čtení → kontrola → export, projekty, nastavení */
'use strict';

const App = (() => {
  const $ = (id) => document.getElementById(id);
  // výchozí čtení: 1 průchod + kontrola úplnosti (A3 = 25 částí); nejdetailnější (49 částí) trvá na telefonu desítky minut
  // saving: safe = prázdné výřezy se neposílají (výchozí) | off = posílat vše | eco = + úsporný výstup; batch: dávkové čtení (−50 %, do 24 h)
  const DEF = { apiKey: '', model: 'claude-opus-5-5', effort: 'high', tiles: 'auto', depth: 'check', saving: 'safe', batch: '0', paper: 'A3', testMode: false, vector: 'off', notify: true, settingsVer: 3 };
  /** nastavení čtení → cfg pro AI (úsporný výstup, dávka) */
  const readCfg = (s) => ({ ...s, maxImage: 2400, output: s.saving === 'eco' ? 'compact' : 'full', batch: s.batch === '1' });
  let settings = { ...DEF };
  let project = null;       // {id, name, created, updated, sheet:{w,h,dpi,paper_mm,source}, ai, usage, result}
  let lastExport = null;    // {name, sig, dxf, png, txt, zip, share, parts, part, link, meta}
  let dirty = false;
  let abortCtl = null;
  let estimateFn = null;   // odhad čtení v Nastavení
  let pendingOrig = [];    // originální fotky / PDF skenu, který právě vzniká → po vytvoření projektu do cloudu
  let lastRectify = null;  // poslední srovnání (rohy, papír) → operace „srovnání“

  /* ---------------- cloud (účet) ---------------- */
  const op = (typ, popis, par, pid) => { try { if (typeof Cloud !== 'undefined') Cloud.op(typ, popis, par, pid === undefined ? (project ? project.id : null) : pid); } catch (e) { /* nic */ } };
  const cloud = (fn) => { try { if (typeof Cloud !== 'undefined' && Cloud.user) fn(Cloud); } catch (e) { ErrLog.add('cloud', e); } };
  const hist = typeof Historie !== 'undefined' ? Historie : null;      // historie verzí čtení (js/historie.js)
  function resetOriginals() { pendingOrig = []; lastRectify = null; }
  /** originál skenu (fotka, PDF, přehled, část) – nahraje se k projektu, který z něj vznikne */
  function addOriginal(file, druh, meta) {
    if (!file || typeof Cloud === 'undefined' || !Cloud.user) return;
    if (druh === 'prehled' || druh === 'original' || druh === 'pdf') pendingOrig = pendingOrig.filter(o => o.druh === 'cast' && druh === 'prehled' ? true : o.druh !== druh);
    if (druh === 'cast' && meta) pendingOrig = pendingOrig.filter(o => !(o.druh === 'cast' && o.meta && o.meta.n === meta.n));   // část vyfocená znovu
    pendingOrig.push({ file, druh, meta: meta || {} });
  }

  /* ---------------- nastavení ---------------- */
  function loadSettings() {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem('vykresy.settings') || '{}') || {}; } catch (e) { saved = {}; }
    settings = { ...DEF, ...saved };
    if (!saved.settingsVer) {                 // dřívější výchozí „nejdetailnější“ (49 částí) → nový výchozí režim
      if (saved.depth === 'max') { settings.depth = DEF.depth; settingsMigrated = true; }
      settings.settingsVer = DEF.settingsVer;
      saveSettings();
    }
    if ((saved.settingsVer || 0) < 3) {        // zápis 25: obtažená kresba je jen podklad → výchozí bez vektorizace
      settings.vector = 'off'; settings.settingsVer = DEF.settingsVer; saveSettings();
    }
  }
  let settingsMigrated = false;
  function saveSettings() { try { localStorage.setItem('vykresy.settings', JSON.stringify(settings)); } catch (e) { /* nic */ } }

  /* [první použití] vývojářský režim: Testování a Diagnostika skenování jsou v produkci schované.
     Zapne je ?dev=1 (pamatuje se v zařízení), vypne ?dev=0; testy v nastroje/ mohou volat App.setDev(true).
     Zapnutý testovací režim nebo diagnostika se ukážou vždy – aby nezůstaly zapnuté potají. */
  const DEV_KEY = 'vykresy.dev';
  let dev = false;
  function loadDev() {
    const m = /[?&]dev=([01])\b/.exec(location.search);
    try {
      if (m) { if (m[1] === '1') localStorage.setItem(DEV_KEY, '1'); else localStorage.removeItem(DEV_KEY); }
      dev = localStorage.getItem(DEV_KEY) === '1';
    } catch (e) { dev = !!(m && m[1] === '1'); }
  }
  function renderDev() {
    document.body.classList.toggle('dev', dev);
    $('devTest').hidden = !(dev || settings.testMode);
    $('devDiag').hidden = !(dev || $('setDiag').checked);
  }
  function setDev(on) {
    dev = !!on;
    try { if (dev) localStorage.setItem(DEV_KEY, '1'); else localStorage.removeItem(DEV_KEY); } catch (e) { /* nic */ }
    renderDev();
    return dev;
  }

  /* [první použití] cena v Kč místo tokenů. Ceny musí sedět s PRICES v js/ai.js ($ za 1 M tokenů: vstup, výstup, čtení z cache). */
  const CENY = { 'claude-opus-5-5': [4, 20, 0.2], 'claude-sonnet-5-5': [2, 10, 0.1], 'claude-fable-5-2': [8, 40, 0.2] };
  const KC_ZA_USD = 23;                    // orientační kurz – stejný jako v odhadu (js/ai.js)
  /** $ za jednu odpověď (usage z ai.js: input_tokens, output_tokens, cache_read, cache_write, batch) */
  function usdOf(u, model) {
    if (!u) return 0;
    const p = CENY[model] || CENY['claude-opus-5-5'];
    return ((u.input_tokens || 0) * p[0] + (u.cache_write || 0) * p[0] * 1.25 + (u.output_tokens || 0) * p[1] + (u.cache_read || 0) * p[2]) / 1e6 * (u.batch ? 0.5 : 1);
  }
  const kc = (usd) => { const v = (usd || 0) * KC_ZA_USD; return (v < 10 ? v.toLocaleString('cs-CZ', { minimumFractionDigits: v ? 1 : 0, maximumFractionDigits: 1 }) : Math.round(v).toLocaleString('cs-CZ')) + ' Kč'; };
  const minut = (m) => (m < 1 ? 'méně než minuta' : m < 1.5 ? 'asi minuta' : m < 4.5 ? `asi ${Math.round(m)} minuty` : m < 90 ? `asi ${Math.round(m)} minut` : `asi ${(m / 60).toLocaleString('cs-CZ', { maximumFractionDigits: 1 })} h`);
  /** odhad čtení srozumitelně (bez tokenů): počet částí, čas a cena */
  function popisOdhadu(e) {
    const t = e.batch ? 'výsledek obvykle do hodiny (nejvýš 24 h)' : e.minutes < 1.5 ? 'potrvá 1–2 minuty' : `potrvá ${Math.max(1, Math.round(e.minutes * 0.7))}–${Math.round(e.minutes * 1.3)} minut`;
    return `${e.requests} ${e.requests === 1 ? 'část' : e.requests < 5 ? 'části' : 'částí'}, ${t}, cena asi ${kc(e.usd)}${e.batch ? ' (poloviční cena)' : ''}`;
  }

  /* ---------------- UI pomocné ---------------- */
  function show(name) {
    for (const s of document.querySelectorAll('.screen')) s.classList.toggle('active', s.id === 'scr-' + name);
    for (const b of document.querySelectorAll('.tabbar button')) b.classList.toggle('on', b.dataset.go === name);
    document.body.classList.toggle('fullscreen', ['corners', 'sweep'].includes(name));
    if (name === 'corners') requestAnimationFrame(() => Corners.resize());
    if (name === 'review') requestAnimationFrame(() => Review.resize());
    if (name === 'home') renderProjects();
    if (name === 'account') renderAccount();
    if (name === 'export') { renderExport(); prepareExport(); prepareSken(); }
    if (name === 'settings') { renderStorage(); renderDev(); renderNotify(); if (estimateFn) estimateFn(); if (typeof Diag !== 'undefined') Diag.updateInfo(); }
    window.scrollTo(0, 0);
  }
  let busyOff = null;
  function busy(text, cancelable) {
    $('busy').hidden = false; $('busyText').textContent = text; $('busyProg').hidden = true; $('readProg').hidden = true;
    $('busyCancel').hidden = !cancelable; $('busyText').style.whiteSpace = '';
    if (!busyOff) busyOff = PY.onProgress((p) => {
      if (['init', 'composite'].includes(p.stage)) return;
      if (p.text) $('busyText').textContent = p.text;
    });
  }
  function progress(done, total, text) {
    const pr = $('busyProg'); pr.hidden = false; pr.value = total ? done / total : 0;
    if (text) { $('busyText').textContent = text; $('busyText').style.whiteSpace = 'pre-line'; }
  }
  function idle() { $('busy').hidden = true; $('readProg').hidden = true; if (busyOff) { busyOff(); busyOff = null; } }

  /* [první použití] stav čtení: aktuální krok, hotové a zbývající části, odhad zbývajícího času, dosavadní cena v Kč.
     ai.js hlásí (hotovo, celkem, text) – první řádek textu je krok, cena se počítá z uložených odpovědí čtení. */
  const readUi = {
    st: null, model: null, t0: 0, d0: -1, estMin: 0, batch: false,
    start(st, cfg, est) {
      Object.assign(this, { st, model: (cfg && cfg.model) || settings.model, t0: Date.now(), d0: -1, estMin: est ? est.minutes : 0, batch: !!(cfg && cfg.batch) });
      $('readProg').hidden = false; $('busyProg').hidden = false; $('busyProg').value = 0;
      $('busyText').textContent = 'Claude čte výkres'; $('busyText').style.whiteSpace = '';
      $('rpStep').textContent = 'Připravuji…'; $('rpDone').textContent = '0'; $('rpLeft').textContent = '–'; $('rpTime').textContent = '–';
      $('rpCost').textContent = kc(this.cost()); $('rpWait').hidden = true;
    },
    /** zaplaceno do teď: hotové části + zaplacené odpovědi, které se ještě zpracovávají */
    cost() {
      const st = this.st; if (!st) return 0;
      let usd = 0;
      for (const r of Object.values(st.parts || {})) usd += usdOf(r && r.usage, (r && r.model) || this.model);
      for (const [k, r] of Object.entries(st.raw || {})) if (!(st.parts && st.parts[k])) usd += usdOf(r && r.usage, (r && r.model) || this.model);
      return usd;
    },
    update(done, total, txt) {
      if ($('readProg').hidden) return;
      const lines = String(txt || '').split('\n');
      const step = lines[0].replace(/…$/, '').replace(/ – zatím se nic neplatí$/, ' (zatím se nic neplatí)');
      $('rpStep').textContent = step || 'Čtu…';
      const pr = $('busyProg'); pr.hidden = false; pr.value = total ? done / total : 0;
      $('rpDone').textContent = total ? `${done} z ${total}` : String(done);
      $('rpLeft').textContent = total ? `${total - done} ${total - done === 1 ? 'část' : total - done > 1 && total - done < 5 ? 'části' : 'částí'}` : '–';
      // zbývající čas: z tempa hotových částí (po 2 nových), jinak z odhadu
      if (this.d0 < 0 && total) { this.d0 = done; this.t0 = Date.now(); }
      const fresh = done - Math.max(0, this.d0), left = total - done;
      let t;
      if (this.batch) t = left ? 'do hodiny' : '–';
      else if (!left) t = 'skládám';
      else if (fresh >= 2) t = minut((Date.now() - this.t0) / 60000 / fresh * left).replace(/^asi /, '');
      else { const m = /zbývá asi ([^·\n]+)/.exec(txt || ''); t = m ? m[1].trim().replace(/^méně než minuta$/, 'pod minutu') : this.estMin ? minut(this.estMin / Math.max(1, total) * left).replace(/^asi /, '') : '–'; }
      $('rpTime').textContent = t;
      $('rpCost').textContent = kc(this.cost());
      const wait = lines.slice(1).find(l => !/^Hotovo \d+ z \d+/.test(l)) || '';
      $('rpWait').hidden = !wait; $('rpWait').textContent = wait.replace(/^📵\s*/, '');
    },
    stop() { this.st = null; $('readProg').hidden = true; },
  };

  /* [první použití] po dokončení čtení: upozornění (Notification API, jen se svolením), jinak zvuk a vibrace */
  const signal = {
    ac: null,
    /** zvuk smí hrát jen po klepnutí → AudioContext odemknout při spuštění čtení */
    unlock() { try { const A = window.AudioContext || window.webkitAudioContext; if (A && !this.ac) this.ac = new A(); if (this.ac && this.ac.state === 'suspended') this.ac.resume(); } catch (e) { /* bez zvuku */ } },
    beep(ok) {
      try {
        const ac = this.ac; if (!ac) return;
        const notes = ok ? [660, 880] : [440, 330];
        notes.forEach((f, i) => {
          const o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime + i * 0.22;
          o.frequency.value = f; o.type = 'sine'; o.connect(g); g.connect(ac.destination);
          g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
          o.start(t); o.stop(t + 0.22);
        });
      } catch (e) { /* bez zvuku */ }
    },
    can() { return typeof Notification !== 'undefined' && Notification.permission === 'granted'; },
    async notify(title, body) {
      if (!this.can()) return false;
      const opts = { body, icon: 'ikony/ikona-192.png', badge: 'ikony/ikona-192.png', tag: 'vykresy-cteni', lang: 'cs' };
      try { const n = new Notification(title, opts); n.onclick = () => { window.focus(); n.close(); }; return true; }
      catch (e) {             // Android Chrome: jen přes service worker
        try { const r = navigator.serviceWorker && await navigator.serviceWorker.getRegistration(); if (r) { await r.showNotification(title, opts); return true; } } catch (x) { /* nic */ }
      }
      return false;
    },
    /** čtení skončilo: na pozadí upozornění (se svolením), jinak / navíc zvuk a vibrace */
    async done(ok, title, body, longRun) {
      if (!settings.notify) return;
      const hidden = document.visibilityState === 'hidden';
      if (!hidden && !longRun) return;               // krátké čtení s appkou před očima – nerušit
      const shown = hidden ? await this.notify(title, body) : false;
      if (!shown) { this.beep(ok); try { if (navigator.vibrate) navigator.vibrate(ok ? [180, 90, 180] : [400]); } catch (e) { /* nic */ } }
    },
  };
  function renderNotify() {
    const el = $('notifyInfo'); if (!el) return;
    $('setNotify').checked = !!settings.notify;
    const N = typeof Notification !== 'undefined' ? Notification.permission : 'none';
    el.textContent = !settings.notify ? 'Vypnuto – appka po dočtení nic neohlásí.'
      : N === 'granted' ? 'Na pozadí přijde upozornění, s appkou na obrazovce zazní zvuk a telefon zavibruje.'
      : N === 'denied' ? 'Upozornění jsou v prohlížeči zakázaná – po dočtení zazní jen zvuk a telefon zavibruje (když je appka na obrazovce).'
      : N === 'none' ? 'Tento prohlížeč upozornění neumí – po dočtení zazní zvuk a telefon zavibruje.'
      : 'Po zaškrtnutí se prohlížeč zeptá na svolení k upozorněním. Bez něj zazní jen zvuk a vibrace.';
  }
  async function askNotify() {
    if (typeof Notification === 'undefined' || Notification.permission !== 'default') return renderNotify();
    try { await Notification.requestPermission(); } catch (e) { /* starší Safari: callback */ }
    renderNotify();
  }
  let toastT = null;
  function toast(text, ms = 3500) {
    const t = $('toast'); t.textContent = text; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, ms);
  }
  /** chyba: dialog, který zavře uživatel (Kopírovat / Sdílet), a záznam do protokolu chyb */
  function error(e, step, title) {
    console.error(e);
    idle();
    const mem = PY.isMemoryError(e) || (e && e.crashed);
    ErrLog.report(step || 'aplikace', e, { title: title || 'Něco se nepovedlo',
      hint: mem ? 'Výpočetní jádro spadlo – nejspíš došla paměť telefonu. Zavřete ostatní aplikace a panely prohlížeče a zkuste to znovu.' : '' });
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
    resetOriginals(); addOriginal(file, 'original');
    try {
      await ensureCore();
      busy('Načítám fotku…');
      const bm = await Img.fileToBitmap(file);
      const g = Img.toGray(bm, 0);
      busy('Hledám okraje listu…');
      const det = await PY.call('load_photo', { w: g.w, h: g.h, paper: settings.paper }, g.gray);
      idle();
      const [bw] = Img.srcSize(bm), sc = bw / g.w;
      show('corners');
      Corners.open({
        image: bm, title: title || 'Rohy listu', found: det.found, paper: settings.paper,
        quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), scale: sc,
        quality: det.quality, onRetake: () => { show('home'); $('inPhoto').click(); },
        onDone: async (quad, paper) => {
          settings.paper = paper; saveSettings();
          lastRectify = { mode: 'perspektiva', quad: quad.map(q => q.map(v => Math.round(v))), paper };
          busy('Srovnávám perspektivu…');
          try { const info = await PY.call('rectify', { quad, paper, role: 'sheet' }); await onSheet(info, file.name); }
          catch (e) { error(e); }
        },
        onFlat: async (paper) => {
          busy('Načítám jako hotový sken…');
          lastRectify = { mode: 'bez perspektivy', paper };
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
    resetOriginals(); addOriginal(file, 'pdf');
    try {
      if (!PY.isReady) startCore();                       // jádro se načítá souběžně s výběrem strany
      busy('Otevírám PDF…');
      const page = await Img.pdfChoosePage(file, { beforeShow: idle });
      if (!page) { idle(); return; }
      await ensureCore();
      busy('Vykresluji PDF…');
      const p = await Img.pdfToGray(file, 300, { page });
      const info = await PY.call('set_sheet', { w: p.w, h: p.h, dpi: p.dpi, paper_mm: p.paper_mm, source: 'pdf' }, p.gray);
      await onSheet(info, file.name);
    } catch (e) { error(e); }
  }

  async function fromBackup(file) {
    try {
      const b = JSON.parse(await file.text());
      if (!b || b.format !== 'vykresy-zaloha-1') throw new Error('Soubor není záloha projektu z této aplikace.');
      const bin = Uint8Array.from(atob(b.sheetPng), c => c.charCodeAt(0));
      const p = { ...b.project, id: b.project.id || newId(), sheetPng: new Blob([bin], { type: 'image/png' }), cloudSheet: null, owner: null };
      if (typeof Cloud !== 'undefined' && Cloud.user) { Cloud.adopt(p); op('obnova_zalohy', 'projekt obnoven ze zálohy', { soubor: file.name, velikost: file.size }, p.id); }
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
      created: now, updated: now, sheet: info, ai: null, usage: null, result: null, read: null,
      owner: typeof Cloud !== 'undefined' && Cloud.user ? Cloud.user.id : null };
    sheetGen = PY.generation;
    lastExport = null;
    await loadPreview();
    busy('Ukládám projekt…');
    const png = await PY.call('sheet_png', { clean: false });
    project.sheetPng = new Blob([png._bin], { type: 'image/png' });
    await saveProject();
    const sh = info;
    op('sken', `nový list ${sh.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(sh.dpi)} DPI`, { source: sh.source, w: sh.w, h: sh.h, dpi: sh.dpi, paper_mm: sh.paper_mm,
      used: info.used, keyframes: info.keyframes, coverage: info.coverage, originaly: pendingOrig.map(o => ({ druh: o.druh, name: o.file.name || '', size: o.file.size })) });
    if (lastRectify) op('srovnani', lastRectify.mode, lastRectify);
    cloud(C => C.saveOriginals(project, pendingOrig));
    resetOriginals();
    idle();
    renderReview();
    show('review');
    toast(`List ${info.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(info.dpi)} DPI. Teď „Přečíst výkres“ – sken jde hned stáhnout tlačítkem „Stáhnout sken“.` +
      (project.owner ? ' List se hned nahrává do účtu – nechte appku chvíli otevřenou (stav ukazuje čip nahoře).' : ''), 6000);   // [zápis 47]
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

  let saveChain = Promise.resolve();
  const isQuota = (e) => !!e && (e.name === 'QuotaExceededError' || /quota|málo místa|disk.*full|storage.*full/i.test(String(e.message || e)));
  /** chyba uložení → srozumitelná chyba (plné úložiště, anonymní okno…) */
  function storageError(e) {
    const q = isQuota(e);
    return Object.assign(new Error(q ? 'Úložiště telefonu je plné – projekt se nepodařilo uložit.' : 'Projekt se nepodařilo uložit do telefonu: ' + ((e && e.message) || e)),
      { storage: true, quota: q, cause: e });
  }

  /* [spolehlivost] záchrana čtení: když IndexedDB odmítne zápis (plné úložiště), uloží se části čtení aspoň do
     localStorage (malé, jen text) a při dalším otevření projektu se vrátí do projektu. */
  const RESCUE_KEY = 'vykresy.zachrana';
  const rescueAll = () => { try { return JSON.parse(localStorage.getItem(RESCUE_KEY) || '{}') || {}; } catch (e) { return {}; } };
  function writeRescue(p) {
    if (!p || !p.read || !p.read.id) return false;
    try {
      const all = rescueAll();
      all[p.id] = { readId: p.read.id, t: Date.now(), parts: p.read.parts || {}, raw: p.read.raw || {}, batch: p.read.batch || null };
      localStorage.setItem(RESCUE_KEY, JSON.stringify(all));
      return true;
    } catch (e) { ErrLog.add('záchrana čtení', e, { project: p.id }); return false; }
  }
  function clearRescue(p) {
    try { const all = rescueAll(); if (p && all[p.id]) { delete all[p.id]; localStorage.setItem(RESCUE_KEY, JSON.stringify(all)); } } catch (e) { /* nic */ }
  }
  /** části z jiného zdroje (záchrana, jiná karta) doplnit do čtení projektu – nikdy nic nepřepíše */
  function mergeRead(p, src) {
    if (!p.read || !src || src.readId !== p.read.id) return 0;
    let n = 0;
    p.read.parts = p.read.parts || {};
    for (const [k, v] of Object.entries(src.parts || {})) if (!p.read.parts[k] && v && v.data) { p.read.parts[k] = v; n++; }
    p.read.raw = p.read.raw || {};
    for (const [k, v] of Object.entries(src.raw || {})) if (!p.read.parts[k] && !p.read.raw[k]) { p.read.raw[k] = v; n++; }
    if (src.batch) for (const [ph, b] of Object.entries(src.batch)) { p.read.batch = p.read.batch || {}; if (!p.read.batch[ph]) { p.read.batch[ph] = b; n++; } }
    for (const k of Object.keys(p.read.parts)) if (p.read.failed) delete p.read.failed[k];
    return n;
  }
  function applyRescue(p) {
    const r = rescueAll()[p.id];
    if (!r) return 0;
    if (!p.read || p.read.id !== r.readId) { clearRescue(p); return 0; }
    const n = mergeRead(p, r);
    if (n) ErrLog.note('záchrana čtení', `do projektu vráceno ${n} zachráněných částí čtení`, { project: p.id });
    return n;
  }
  /** jiná karta mohla mezitím uložit další části téhož čtení → doplnit (zápis by je jinak přepsal) */
  async function mergeStored(p) {
    if (!p.read || !p.read.id) return;
    let cur = null;
    try { cur = await Store.get(p.id); } catch (e) { return; }
    if (!cur || !cur.read || cur.read.id !== p.read.id) return;
    mergeRead(p, { readId: cur.read.id, parts: cur.read.parts, raw: cur.read.raw, batch: cur.read.batch });
    if (!p.ai && cur.ai) { p.ai = cur.ai; p.usage = cur.usage; p.result = cur.result; p.read.finished = cur.read.finished; }
  }

  /**
   * Uloží projekt (zápisy jdou po sobě – průběžné ukládání částí čtení běží souběžně).
   * opts.strict: chyba uložení se vyhodí (čtení se zastaví – nesmí platit za části, které nejde uložit);
   * jinak se jen zapíše do protokolu a ukáže. Při chybě se části čtení zkusí zachránit do localStorage.
   */
  function saveProject(opts = {}) {
    if (!project) return Promise.resolve();
    const p = project;
    const job = saveChain.then(async () => {
      p.updated = Date.now();
      await mergeStored(p);
      cloud(C => C.saveProject(p));          // nastaví p.cloudSheet před uložením
      if (window.__testStorePut) await window.__testStorePut(p);      // testy: simulace plného úložiště
      await Store.put(p);
      clearRescue(p);
    });
    saveChain = job.catch(() => {});
    return job.catch((e) => {
      const err = storageError(e);
      const rescued = writeRescue(p);
      ErrLog.add('ukládání projektu', e, { project: p.id, quota: err.quota, zachrana: rescued ? 'localStorage' : 'ne' });
      err.rescued = rescued;
      if (opts.strict) throw err;
      toast(err.message + (rescued ? ' Části čtení jsou zatím zachráněné jinde.' : ''), 7000);
    });
  }

  async function openProject(id) {
    try {
      const p = await Store.get(id);
      if (!p) throw new Error('Projekt nenalezen.');
      const storedSig = p.resultSig || null;
      if (applyRescue(p)) { try { await Store.put(p); clearRescue(p); } catch (e) { ErrLog.add('záchrana čtení', e, { project: p.id }); } }
      await ensureCore();
      busy('Otevírám projekt…');
      const buf = new Uint8Array(await p.sheetPng.arrayBuffer());
      const info = await PY.call('set_sheet', { encoded: true, dpi: p.sheet.dpi, paper_mm: p.sheet.paper_mm, source: p.sheet.source }, buf);
      project = p; project.sheet = { ...p.sheet, ...info, source: p.sheet.source };
      op('otevreni', `otevřen projekt „${p.name}“`, {}, p.id);
      if (hist) await hist.ensure(project);
      sheetGen = PY.generation;
      lastExport = null;
      await loadPreview();
      show('review');
      // [první použití] výsledek uložený k přesně těmto datům čtení → bez přepočtu (model se spočítá až pro export)
      if (project.ai && project.result && project.resultSig && project.resultSig === resultSig(project)) {
        dirty = false; modelFor = null;
        Review.setData({ ai: project.ai, segs: null, warnings: project.result.warnings });
        const c = document.querySelector('#revLayers input[data-layer="cary"]');
        if (c && c.checked) setTimeout(() => c.dispatchEvent(new Event('change')), 0);
      } else if (project.ai) {
        try { await reconstruct(false); }
        catch (e) { renderReview(); error(e, 'rekonstrukce', 'Výpočet modelu selhal – přečtená data zůstala, zkuste „Přepočítat“'); return; }
        // otisk výsledku uložit jen do zařízení (bez změny času úprav a bez cloudu) – příští otevření už bez přepočtu
        if (storedSig !== project.resultSig) { const cur = project; saveChain = saveChain.then(() => Store.put(cur)).catch(e => ErrLog.add('ukládání projektu', e, { project: cur.id })); }
      }
      idle();
      renderReview();
      return true;
    } catch (e) { error(e, 'otevření projektu'); }
  }

  /* ---------------- čtení a rekonstrukce ----------------
     Každá přečtená část se hned uloží do projektu (IndexedDB, project.read.parts). Po pádu, zavření appky
     nebo chybě jde čtení dokončit – pošlou se jen chybějící části. project.ai se uloží PŘED rekonstrukcí. */
  const READ_KEYS = ['model', 'effort', 'tiles', 'depth', 'output', 'batch', 'skip', 'overview', 'focus'];   // overview/focus: dočtení výřezů (historie)
  function readState() {
    const st = project && project.read;
    if (!st || !st.cfg) return null;
    let jobs = [];
    try { jobs = AI.plan(project.sheet, st.cfg).jobs; } catch (e) { return null; }
    const keys = jobs.map(AI.jobKey);
    const done = keys.filter(k => st.parts && st.parts[k]).length;
    const sigOk = st.sig === AI.planSig(project.sheet, st.cfg);
    // [spolehlivost] vše přečtené, ale výsledek chybí (pád při skládání / ukládání) → „dokončit“ jen složí uložené části, nic se neplatí
    const assemble = sigOk && done === keys.length && keys.length > 0 && !project.ai;
    return { st, total: keys.length, done, left: keys.length - done, assemble, resumable: sigOk && (keys.length - done > 0 || assemble) };
  }

  /* [spolehlivost] předběžná kontrola před placeným čtením: vše, co jde ověřit ZDARMA, se ověří dřív,
     než se zaplatí první požadavek (list, klíč, jádro, list v jádře, paměť, úložiště, připojení a klíč u Anthropicu). */
  const MIN_FREE_MB = 25;
  async function preflight(cfg) {
    const stop = (title, message, hint, extra = {}) => {
      idle();
      ErrLog.report('kontrola před čtením', Object.assign(new Error(message), { name: 'Kontrola' }), { title, hint: (hint ? hint + ' ' : '') + 'Nic se nezaplatilo.', extra });
      return false;
    };
    // 1) list
    if (!project.sheet || !project.sheetPng || !project.sheetPng.size) return stop('Chybí list výkresu', 'Projekt nemá uložený list.', 'Naskenujte výkres znovu.');
    // 2) klíč – tvar (bez sítě)
    if (!cfg.apiKey || !/^sk-ant-[\w-]{10,}$/.test(String(cfg.apiKey).trim())) { show('settings'); return stop('Chybí API klíč', 'API klíč chybí nebo nemá správný tvar (začíná „sk-ant-“).', 'Zadejte ho v Nastavení → API klíč.'); }
    // 3) jádro a list v jádře (obrázky výřezů dělá Python), 4) paměť jádra
    try {
      busy('Kontrola před čtením: výpočetní jádro…');
      await ensureCore();
      const mb = await PY.memory();
      const dm = navigator.deviceMemory || 0;
      if (mb && (mb > 900 || (dm && dm <= 2 && mb > 450))) {          // jádro po rekonstrukci drží hodně paměti → restart (uvolní ji)
        ErrLog.note('kontrola před čtením', `paměť jádra ${mb} MB – restart jádra před čtením`, { wasm_mb: mb, deviceMemory: dm || null });
        PY.restart(); sheetGen = -1;
        await ensureCore();
      }
      await ensureSheet();
    } catch (e) {
      return stop('Výpočetní jádro není připravené', 'Jádro se nepodařilo spustit nebo do něj nahrát list: ' + (e.message || e),
        PY.isMemoryError(e) || e.crashed ? 'Nejspíš došla paměť – zavřete ostatní aplikace a panely a zkuste to znovu.' : 'Při prvním spuštění je potřeba internet.', { crashed: !!e.crashed });
    }
    // 5) úložiště: volné místo + zkušební zápis projektu
    try {
      busy('Kontrola před čtením: úložiště…');
      if (navigator.storage && navigator.storage.estimate) {
        const e = await navigator.storage.estimate();
        const free = (e.quota - e.usage) / 1e6;
        if (e.quota && free < MIN_FREE_MB) return stop('V telefonu je málo místa', `Volné úložiště pro aplikaci: ${free.toFixed(0)} MB (potřeba aspoň ${MIN_FREE_MB} MB).`, 'Smažte staré projekty nebo uvolněte místo v telefonu.', { free_mb: Math.round(free) });
      }
      await saveProject({ strict: true });
    } catch (e) {
      return stop('Projekt nejde uložit', e.message, 'Přečtené části by nešlo průběžně ukládat. Uvolněte místo (staré projekty) a zkuste to znovu.', { quota: !!e.quota });
    }
    // 6) připojení a klíč u Anthropicu (seznam modelů – zdarma)
    busy('Kontrola před čtením: API klíč a připojení…');
    const k = await AI.preflightKey(cfg, window.__testPreflight || {});
    if (!k.ok) {
      if (k.kind === 'key') show('settings');
      return stop(k.kind === 'net' ? 'Bez spojení se serverem Claude' : k.kind === 'key' ? 'API klíč nefunguje' : 'Kontrola klíče selhala', k.text, k.kind === 'net' ? 'Připojte se k internetu a zkuste to znovu.' : '');
    }
    if (k.warn) ErrLog.note('kontrola před čtením', k.warn);
    idle();
    return true;
  }

  let readSeq = 0;
  /** souběh dvou karet / oken: jedno čtení téhož výkresu najednou (Web Locks); ve stejné kartě jen jedno čtení */
  /** opts (historie): {cfg: přepíše nastavení čtení (skip, depth, overview, focus), label: text do potvrzení} */
  async function readDrawing(mode, opts = {}) {
    if (abortCtl) return toast('Čtení už běží.');
    signal.unlock();                      // zvuk po dočtení smí hrát jen, když se odemkne v klepnutí
    if (!project || settings.testMode || !navigator.locks) return readDrawingLocked(mode, opts);
    const pid = project.id;
    const r = await navigator.locks.request('vykresy-cteni-' + pid, { ifAvailable: true }, async (lock) => (lock ? readDrawingLocked(mode, opts) : 'locked'));
    if (r === 'locked') {
      ErrLog.note('čtení', 'čtení odmítnuto – stejný výkres se už čte v jiné kartě / okně', { project: pid });
      ErrLog.dialog({ title: 'Výkres se už čte jinde', message: 'Tento výkres se právě čte v jiné kartě nebo okně aplikace.',
        hint: 'Aby se nic neplatilo dvakrát, čte se jen na jednom místě. Počkejte, až čtení tam doběhne, nebo ho tam zrušte – hotové části se uloží a tady pak jde čtení dokončit.' });
    }
    return r;
  }

  async function readDrawingLocked(mode, opts = {}) {
    if (!project) return toast('Nejdřív naskenujte výkres.');
    if (!settings.testMode && !settings.apiKey) {
      if (typeof Pruvodce !== 'undefined') { Pruvodce.open('klic'); return toast('Ke čtení výkresu chybí klíč Anthropic – průvodce ukáže, jak ho získat.', 6000); }
      show('settings'); return toast('Zadejte API klíč Anthropic v Nastavení.', 6000);
    }
    if (!settings.testMode) {           // jiná karta mohla mezitím uložit části (nebo výsledek) → načíst aktuální stav
      try { const cur = await Store.get(project.id); if (cur && cur.read && (!project.read || cur.read.id === project.read.id)) { if (!project.read) project.read = cur.read; else await mergeStored(project); } } catch (e) { /* nic */ }
      applyRescue(project);
    }
    const rs = settings.testMode ? null : readState();
    let resume = false;
    if (rs && rs.resumable && mode !== 'new') {
      if (mode === 'resume') resume = true;
      else if (rs.assemble ? confirm(`Všech ${rs.total} částí čtení je uložených, chybí jen složení výsledku.\n\nOK = SLOŽIT (nic se neplatí)\nZrušit = další možnosti`)
        : confirm(`Rozpracované čtení: hotovo ${rs.done} z ${rs.total} částí, zbývá ${rs.left}.\n\nOK = DOKONČIT (zaplatí se jen chybějící části)\nZrušit = další možnosti`)) resume = true;
      else if (!confirm('Přečíst celý výkres ZNOVU od začátku? Uložené části se zahodí a zaplatí se znovu všechny.')) return;
    } else if (project.ai && mode !== 'new' && !settings.testMode && !confirm('Výkres už je přečtený. Přečíst ho celý znovu (znovu se zaplatí)? Dosavadní čtení zůstane v záložce Verze.')) return;
    const cfg = resume ? { ...settings, ...rs.st.cfg, apiKey: settings.apiKey }
      : { ...readCfg(settings), ...(opts.cfg || {}) };
    // předběžná kontrola (zdarma) – i při navázání (klíč, jádro, úložiště, připojení); jen složení uložených částí ji nepotřebuje
    if (!settings.testMode && !(resume && rs.assemble) && !(await preflight(cfg))) return;
    if (!settings.testMode && !resume) {
      // [úspora] výřezy bez kresby se Claudovi neposílají (Python jádro: linework.tile_content)
      if (opts.cfg && opts.cfg.skip) { /* dočtení: výřezy vybrala historie */ }
      else if (settings.saving !== 'off') {
        cfg.skip = [];
        try {
          await ensureSheet();
          busy('Hledám výřezy bez kresby (ty se Claudovi neposílají)…');
          cfg.skip = await AI.emptyTiles(project.sheet, cfg);
        } catch (e) { ErrLog.add('prázdné výřezy', e); cfg.skip = []; }
        idle();
      } else cfg.skip = [];
      const est = AI.estimate(project.sheet, cfg);
      const how = cfg.batch
        ? 'Dávkové čtení: části se pošlou najednou a Anthropic je zpracuje obvykle do hodiny (nejvýš 24 h) za poloviční cenu. Appku můžete mezitím zavřít – po návratu dejte „Dokončit čtení“ (nic se neplatí znovu).'
        : 'Během čtení nechte aplikaci otevřenou se zapnutou obrazovkou. Každá hotová část se hned ukládá – když se čtení přeruší, dá se dokončit bez placení znovu.';
      if (!confirm(`${opts.label ? opts.label + '\n\n' : ''}Čtení výkresu Claudem – odhad:\n${popisOdhadu(est)}.\n\n${how} Spustit?`)) return;
    }
    if (!settings.testMode && !resume) {
      const c = {}; for (const k of READ_KEYS) c[k] = cfg[k]; c.maxImage = cfg.maxImage;
      project.read = { id: newId(), sig: AI.planSig(project.sheet, c), cfg: c, started: Date.now(), updated: Date.now(), parts: {}, raw: {}, failed: {}, finished: false };
      try { await saveProject({ strict: true }); }
      catch (e) { project.read = null; return error(e, 'čtení', 'Čtení nejde začít – projekt nejde uložit (nic se nezaplatilo)'); }
    }
    const st = project.read;
    if (st && !st.id) st.id = newId();       // čtení rozpracované ve starší verzi
    if (st && !st.raw) st.raw = {};
    const my = ++readSeq;
    op('cteni', settings.testMode ? 'čtení – testovací režim' : resume ? 'navázání rozpracovaného čtení' : 'čtení výkresu Claudem',
      settings.testMode ? { test: true } : { resume, model: cfg.model, effort: cfg.effort, tiles: cfg.tiles, depth: cfg.depth, cteni_id: st && st.id });
    abortCtl = new AbortController(); const myCtl = abortCtl;
    busy(settings.testMode ? 'Testovací režim – načítám vzorový výstup…' : resume ? (rs.assemble ? 'Skládám uložené části…' : 'Navazuji na rozpracované čtení…') : 'Claude čte výkres…', !settings.testMode);
    $('busyNote').hidden = settings.testMode;
    const tRead = Date.now();
    if (!settings.testMode && st) { let est = null; try { est = AI.estimate(project.sheet, cfg); } catch (e) { /* jen odhad času */ } readUi.start(st, cfg, est); }
    let wake = null, wentHidden = false;
    const lock = async () => { try { if (!settings.testMode && navigator.wakeLock && document.visibilityState === 'visible') wake = await navigator.wakeLock.request('screen'); } catch (e) { /* jen pomoc */ } };
    const onVis = () => {
      if (my !== readSeq || !abortCtl) return;
      if (document.visibilityState === 'hidden') { wentHidden = true; ErrLog.note('čtení', 'aplikace přešla na pozadí / zhasla obrazovka během čtení'); }
      else {
        lock();
        if (wentHidden) toast('Vítejte zpět – čtení pokračuje. Části přerušené na pozadí se pošlou znovu. Nechte appku otevřenou.', 7000);
      }
    };
    const onNet = () => { if (my === readSeq && abortCtl) ErrLog.note('čtení', navigator.onLine ? 'připojení k internetu obnoveno – čtení pokračuje' : 'telefon ztratil připojení – čtení čeká (nic se neplatí)'); };
    // zavření karty / okna během čtení: varování (rozběhnuté části by se zahodily); hotové části zůstanou uložené
    const onUnload = (ev) => { if (my === readSeq && abortCtl && !(st && st.cfg && st.cfg.batch)) { ev.preventDefault(); ev.returnValue = ''; } };
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('online', onNet); window.addEventListener('offline', onNet);
    window.addEventListener('beforeunload', onUnload);
    await lock();
    ErrLog.begin('čtení', { project: project.id });
    let r = null;
    try {
      r = settings.testMode
        ? await AI.fake(project.sheet)
        : await AI.analyze(project.sheet, cfg, (d, t, txt) => readUi.update(d, t, txt), abortCtl.signal, {
          saved: st.parts,
          savedRaw: st.raw,
          batch: st.batch,
          // každá zaplacená odpověď se uloží HNED (ještě před zpracováním); selže-li uložení, čtení se zastaví
          onRaw: async (k, rec) => { st.raw[k] = rec; st.updated = Date.now(); await saveProject({ strict: true }); },
          onBatch: async (phase, info) => { st.batch = st.batch || {}; if (info) st.batch[phase] = info; else delete st.batch[phase]; st.updated = Date.now(); await saveProject({ strict: true }); },
          onPart: async (k, rec) => { st.parts[k] = rec; delete st.raw[k]; delete st.failed[k]; st.updated = Date.now(); await saveProject({ strict: true }); op('cteni_cast', 'hotová část ' + k, { part: k, cteni_id: st.id, ...(rec.truncated ? { useknuta: rec.truncated, prvku: rec.items } : {}) });
            // [spolehlivost] část rozjetá před zrušením doběhla až po něm – je zaplacená a uložená, počty v UI se musí srovnat
            if (abortCtl !== myCtl && project && project.read === st) { renderReview(); const r = readState(); if (r) toast(`Doběhla ještě část rozjetá před zrušením – uložena. Hotovo ${r.done} z ${r.total}.`, 5000); } },
          onFail: (k, e, info) => { st.failed[k] = info.message; ErrLog.add('čtení – část ' + k, e, { part: k, attempts: info.attempts, refusal: e && e.refusal ? true : undefined, truncated: e && e.truncated ? true : undefined }); },
          onEvent: (type, info) => {
            if (type === 'rate_limit') ErrLog.note('čtení', `limit API (${info.status || '?'}) u části ${info.key}: čekám ${info.wait_s} s, souběh ${info.was} → ${info.limit}`, { status: info.status, request_id: ErrLog.describe(info.error).request_id });
            else if (type === 'retry') ErrLog.note('čtení', `dočasná chyba u části ${info.key} (${ErrLog.describe(info.error).message}) – opakuji za ${info.wait_s} s`, { status: info.status });
            else if (type === 'save_failed') ErrLog.add('ukládání části', { message: info.message }, { part: info.key });
            else if (type === 'salvaged') ErrLog.note('čtení', `část ${info.key} se nedočetla – použito ${info.items} hotových prvků z přerušené odpovědi`, { part: info.key });
            else if (type === 'batch_adopted') ErrLog.note('čtení', `dávka ${info.id} už na serveru vznikla – převzata (neposílá se znovu)`);
            else if (type === 'offline') ErrLog.note('čtení', `bez internetu – část ${info.key} čeká na připojení`, { part: info.key });
          },
        });
    } catch (e) {
      ErrLog.end();
      idle(); renderReview();
      const rs2 = readState();
      const kept = rs2 && rs2.done ? `Hotové části (${rs2.done} z ${rs2.total}) jsou uložené v telefonu. ` : '';
      cloud(C => C.saveReadState(project, abortCtl && abortCtl.signal.aborted ? 'zruseno' : 'chyba'));
      const resumeAct = rs2 && rs2.resumable && (rs2.done || rs2.assemble) ? [{ label: rs2.assemble ? 'Složit výsledek (zdarma)' : 'Dokončit čtení', icon: 'resume', primary: true, run: () => readDrawing('resume') }] : [];
      if (!(abortCtl && abortCtl.signal.aborted) && !settings.testMode) signal.done(false, 'Čtení výkresu se nedokončilo', `${project.name}: ${kept || 'nic se nepřečetlo. '}Otevřete appku.`, Date.now() - tRead > 20000);
      if (abortCtl && abortCtl.signal.aborted) {
        ErrLog.note('čtení', 'čtení zrušeno uživatelem');
        toast(`Čtení přerušeno. ${kept}${kept ? 'Dokončíte ho tlačítkem „Dokončit čtení“.' : ''}`, 7000);
      } else if (e && e.storage) {
        const n = st ? Object.keys(st.parts || {}).length : 0;
        ErrLog.report('čtení – úložiště', e, {
          title: 'Úložiště je plné – čtení zastaveno',
          message: e.message,
          hint: `Další části se neposílají (neplatí se za nic, co nejde uložit). Přečtených částí: ${n}` + (e.cause && e.cause.rescued ? ' – jsou zachráněné mimo projekt a vrátí se při dalším otevření.' : ' – jsou zatím jen v paměti: neodcházejte z aplikace a stáhněte si zálohu.') +
            ' Uvolněte místo (smažte staré projekty) a dejte „Zkusit uložit znovu“ a pak „Dokončit čtení“.',
          actions: [{ label: 'Zkusit uložit znovu', icon: 'refresh', primary: true, run: async () => { try { await saveProject({ strict: true }); toast('Uloženo. Teď můžete čtení dokončit.', 6000); renderReview(); } catch (x) { error(x, 'ukládání projektu', 'Stále nejde uložit – uvolněte místo'); } } },
            { label: 'Stáhnout zálohu', icon: 'download', run: backup }],
        });
      } else if (e && e.preflight) {
        ErrLog.report('čtení – příprava', e, { title: 'Čtení nezačalo', hint: (PY.isMemoryError(e) || e.crashed ? 'Výpočetní jádro spadlo – nejspíš došla paměť. Zavřete ostatní aplikace a zkuste to znovu. ' : '') + 'Nic se nezaplatilo.', actions: resumeAct });
      } else {
        ErrLog.report('čtení', e, {
          title: rs2 && rs2.assemble ? 'Části jsou přečtené, ale výsledek se nepodařilo složit' : 'Čtení se nedokončilo',
          hint: rs2 && rs2.assemble ? 'Všechny části jsou uložené. Složení zkuste znovu – nic se neplatí.' : kept ? kept + 'Tlačítkem „Dokončit čtení“ navážete – zaplatí se jen chybějící části.' : 'Nic se nepřečetlo. Zkontrolujte internet a API klíč a zkuste to znovu.',
          actions: resumeAct,
        });
      }
      return;
    } finally {
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('online', onNet); window.removeEventListener('offline', onNet);
      window.removeEventListener('beforeunload', onUnload);
      $('busyNote').hidden = true; readUi.stop();
      abortCtl = null; if (wake) wake.release().catch(() => {});
    }
    // 1) výsledek čtení uložit hned – rekonstrukce může spadnout, zaplacené čtení zůstane
    let hv = null;
    try {
      project.ai = r.result; project.usage = r.usage;
      if (st && !settings.testMode) { st.finished = !(r.failedKeys && r.failedKeys.length); st.usage = r.usage; st.updated = Date.now(); AI.recordUsage(st.parts, st.cfg); }
      project.result = null; project.uncAck = false;
      cloud(C => C.saveRead(project, r, { test: settings.testMode }));
      // historie: čtení jako nová verze; dočtení / druhé čtení se rovnou sloučí (project.ai = sloučený výsledek)
      hv = hist ? await hist.afterRead(project, r, { test: settings.testMode, cfg: settings.testMode ? cfg : (st && st.cfg) || cfg }) : null;
      op('cteni_hotovo', settings.testMode ? 'testovací výstup načten' : 'čtení dokončeno', { usage: r.usage, chybi: r.failedKeys ? r.failedKeys.length : 0, useknute: r.truncatedKeys ? r.truncatedKeys.length : 0, cteni_id: project.cteniId || null });
      await saveProject({ strict: !settings.testMode });
    } catch (e) {
      // výsledek je v paměti, části v projektu (nebo v záchraně) → složení jde zopakovat zdarma
      ErrLog.end(); idle(); renderReview();
      ErrLog.report('čtení – uložení výsledku', e, { title: 'Výkres je přečtený, ale výsledek nejde uložit',
        hint: 'Přečtené části jsou uložené – výsledek se dá kdykoli složit znovu zdarma. Uvolněte místo a dejte „Zkusit uložit znovu“.',
        actions: [{ label: 'Zkusit uložit znovu', icon: 'refresh', primary: true, run: async () => { try { await saveProject({ strict: true }); toast('Uloženo.'); } catch (x) { error(x, 'ukládání projektu'); } } }, { label: 'Stáhnout zálohu', icon: 'download', run: backup }] });
    }
    ErrLog.end();
    // 2) rekonstrukce zvlášť – její pád nesmí sáhnout na přečtená data
    try { await reconstruct(true); }
    catch (e) {
      idle(); renderReview();
      ErrLog.report('rekonstrukce', e, {
        title: 'Čtení je uložené, ale výpočet modelu selhal',
        hint: 'Přečtená data zůstala v projektu. Zkuste „Přepočítat“ – Claude se znovu neplatí.' + (PY.isMemoryError(e) || e.crashed ? ' Příčinou byl nejspíš nedostatek paměti – přepočet poběží v úsporném režimu.' : ''),
        actions: [{ label: 'Přepočítat', icon: 'refresh', primary: true, run: recalc }],
      });
      return;
    }
    idle();
    renderReview();
    const w = project.result.warnings.filter(x => x.level !== 'info').length;
    const miss = r.failedKeys && r.failedKeys.length;
    if (!settings.testMode) signal.done(!miss, miss ? 'Výkres je přečtený – některé části chybí' : 'Výkres je přečtený',
      `${project.name}: ${miss ? `${miss} částí chybí, ` : ''}${w ? `${w} míst ke kontrole` : 'bez závažných upozornění'}${r.usage && r.usage.usd ? `, cena ${kc(r.usage.usd)}` : ''}.`, Date.now() - tRead > 20000);
    if (miss) ErrLog.dialog({ title: 'Čtení doběhlo, ale některé části chybí', message: `${miss} z ${r.usage.requests} částí se nepodařilo přečíst (${Object.values(st.failed)[0] || ''}).`,
      hint: 'Chybějící oblasti jsou v upozorněních. Tlačítkem „Dočíst“ se pošlou jen ony.', actions: [{ label: 'Dočíst chybějící části', icon: 'resume', primary: true, run: () => readDrawing('resume') }] });
    else if (r.truncatedKeys && r.truncatedKeys.length) ErrLog.dialog({ title: 'Čtení doběhlo – některé části byly useknuté', message: `${r.truncatedKeys.length} ${r.truncatedKeys.length === 1 ? 'část měla' : 'části měly'} příliš dlouhou odpověď nebo se přerušilo spojení. Použilo se vše, co Claude stihl napsat (nic zaplaceného se nezahodilo).`,
      hint: 'Ty oblasti zkontrolujte – jsou v upozorněních. Při dalším čtení podobného výkresu zvolte v Nastavení víc výřezů.' });
    else if (hv && hv.merged) toast(`Sloučeno s předchozím čtením (verze #${hv.merged.cislo}): shoda ${hv.merged.shoda.agree}, liší se ${hv.merged.shoda.conflict}, jen v části čtení ${hv.merged.shoda.single}. Nejistá místa jsou v upozorněních.`, 8000);
    else toast(w ? `Hotovo – ${w} míst ke kontrole.` : 'Hotovo – bez závažných upozornění.', 5000);
  }

  /** list v jádře: po restartu jádra (pád, nedostatek paměti) ho nahrát znovu z projektu */
  let sheetGen = -1;
  async function ensureSheet() {
    await PY.start();
    if (sheetGen === PY.generation) return;
    busy('Nahrávám list do výpočetního jádra…');
    const buf = new Uint8Array(await project.sheetPng.arrayBuffer());
    await PY.call('set_sheet', { encoded: true, dpi: project.sheet.dpi, paper_mm: project.sheet.paper_mm, source: project.sheet.source }, buf);
    sheetGen = PY.generation;
  }

  /* [první použití] otisk dat, ze kterých vznikl uložený výsledek (project.result). Shoduje-li se při otevření,
     přepočet se přeskočí. Potvrzení nejistých míst (ai.confirmed) se do otisku nepočítá – mění výsledek na místě. */
  const RESULT_VER = 1;                     // zvýšit, když se změní výpočet modelu tak, že staré výsledky neplatí
  let modelFor = null;                      // {gen, pid}: pro který projekt a běh jádra je model v jádře spočítaný
  let segsFor = null;                       // 'pid:gen' – pro který projekt jsou v náhledu čáry ze skenu
  function resultSig(p) {
    if (!p || !p.ai || !p.sheet) return '';
    const s = JSON.stringify(p.ai, (k, v) => (k === 'confirmed' ? undefined : v)) +
      `|${settings.vector}|${p.lowMem ? 1 : 0}|${p.sheet.w}x${p.sheet.h}@${Math.round(p.sheet.dpi * 100)}|${RESULT_VER}`;
    let h1 = 0x811c9dc5, h2 = 0x01000193;     // dva 32bitové FNV-1a s jiným startem → 64 bitů
    for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); h1 = Math.imul(h1 ^ c, 16777619); h2 = Math.imul(h2 ^ c, 2246822519); }
    return (h1 >>> 0).toString(36) + (h2 >>> 0).toString(36) + ':' + s.length;
  }
  const modelReady = () => !!(modelFor && project && modelFor.pid === project.id && modelFor.gen === PY.generation && PY.isReady && sheetGen === PY.generation);

  const LOWMEM_WARN = 'Úsporný režim: obtažení celé kresby do podkladu se kvůli paměti telefonu vynechalo. Čistý výkres (zdi, otvory, kóty, osy, texty, šrafy) je úplný, v hladině PODKLAD jsou jen čáry ze skenu.';
  async function reconstruct(save = true) {
    await ensureSheet();
    busy('Přichytávám na čáry a počítám z kót…');
    const full = settings.vector !== 'off' && !project.lowMem;
    ErrLog.begin('rekonstrukce', { project: project.id, extra: { vectorize: full, px: project.sheet.w * project.sheet.h } });
    let res;
    try {
      try { res = await PY.call('reconstruct', { ai: project.ai, options: { vectorize: full } }); }
      catch (e) {
        if (!full || !(e.crashed || PY.isMemoryError(e))) throw e;
        // nedostatek paměti / pád jádra při vektorizaci → znovu bez vektorizace celé kresby
        ErrLog.add('rekonstrukce', e, { vectorize: true, fallback: 'bez vektorizace' });
        project.lowMem = true;
        await ensureSheet();
        busy('Málo paměti – počítám znovu v úsporném režimu…');
        res = await PY.call('reconstruct', { ai: project.ai, options: { vectorize: false } });
      }
    } finally { ErrLog.end(); }
    if (project.lowMem && settings.vector !== 'off') res.warnings.unshift({ level: 'info', text: LOWMEM_WARN });
    project.result = res;
    project.resultSig = resultSig(project);
    modelFor = { gen: PY.generation, pid: project.id };
    if (save) {
      cloud(C => C.saveResult(project, res));
      if (hist) hist.afterReconstruct(project);
      op('rekonstrukce', `měřítko 1:${Math.round(res.scale_den)}, upozornění ${res.warnings.length}`, { scale_den: res.scale_den, stats: res.stats, upozorneni: res.warnings.length, vektorizace: full && !project.lowMem });
    }
    lastExport = null; dirty = false;
    let segs = null;
    try { segs = (await PY.call('linework')).segments; segsFor = project.id + ':' + PY.generation; } catch (e) { /* jen vrstva náhledu */ }
    Review.setData({ ai: project.ai, segs, warnings: res.warnings });
    if (save) await saveProject();
  }

  /** historie: použít jiná data výkresu (obnova verze, sloučení) – přepočet a uložení */
  async function applyAi(ai, msg) {
    if (!project) return;
    project.ai = ai; project.result = null; project.uncAck = false; lastExport = null;
    await saveProject();
    try { await reconstruct(true); idle(); renderReview(); if (msg) toast(msg, 6000); }
    catch (e) { idle(); renderReview(); error(e, 'rekonstrukce', 'Data verze jsou uložená, ale výpočet modelu selhal – zkuste „Přepočítat“'); }
  }

  async function recalc() {
    op('prepocet', 'ruční přepočet po opravách', {});
    try { await reconstruct(true); idle(); renderReview(); toast('Přepočítáno.'); }
    catch (e) { error(e, 'rekonstrukce', 'Přepočet selhal'); renderReview(); }
  }

  /* ---------------- kontrola ---------------- */
  function markDirty() { dirty = true; $('btnRecalc').disabled = false; $('btnRecalc').classList.add('primary'); }

  function renderReview() {
    $('projName').value = project ? project.name : '';
    const rs = project ? readState() : null;
    $('btnRead').textContent = rs && rs.resumable ? (rs.assemble ? 'Dokončit čtení (složit, zdarma)' : rs.st.finished === false && project.ai ? `Dočíst chybějící části (${rs.left})` : `Dokončit čtení (zbývá ${rs.left} z ${rs.total})`)
      : project && project.ai ? 'Přečíst znovu' : 'Přečíst výkres';
    $('btnRead').dataset.icon = rs && rs.resumable ? 'resume' : 'search';
    $('btnRecalc').disabled = !(project && project.ai); $('btnRecalc').classList.toggle('primary', dirty);
    $('btnImportCC').disabled = !project;
    $('btnSkenRev').hidden = !project;
    const ai = project && project.ai, res = project && project.result;
    const info = [];
    if (project) info.push(`List ${project.sheet.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(project.sheet.dpi)} DPI (${{ foto: 'fotka', pruchod: 'průjezd', pdf: 'PDF', import: 'import' }[project.sheet.source] || project.sheet.source})`);
    if (res) info.push(`měřítko 1:${Math.round(res.scale_den)}, zdí ${res.stats.walls}, otvorů ${res.stats.openings}, kót ${res.stats.dims}`);
    if (project && project.usage && project.usage.requests) {
      const u = project.usage;
      info.push(`Claude: ${u.requests} částí${u.failed ? ` (${u.failed} selhalo)` : ''}` +
        `${u.usd ? `, cena ≈ ${kc(u.usd)}` : ''}${u.seconds ? `, ${Math.round(u.seconds / 60)} min` : ''}`);
    }
    $('readInfo').textContent = info.join(' · ');
    if (hist) hist.render(project);

    // nejistá místa k potvrzení (zápis 25) – nehádá se, uživatel potvrdí nebo opraví před exportem
    const lu = $('listUnc'); lu.innerHTML = '';
    const unc = res && res.uncertain ? res.uncertain : [];
    const left = unc.filter(u => !u.confirmed).length;
    $('cntUnc').textContent = left || '';
    if (!unc.length) lu.innerHTML = `<li class="muted">${res ? 'Nic nejistého – výkres je podle kót jednoznačný.' : 'Po přečtení výkresu se tu objeví místa, která nejdou určit jistě.'}</li>`;
    unc.forEach((u) => {
      const li = document.createElement('li');
      li.className = 'warn unc lvl-' + (u.confirmed ? 'ok' : u.level) + (u.x != null ? ' clickable' : '');
      li.innerHTML = `<span class="num">${u.confirmed ? '✓' : '?'}</span><span class="t">${esc(u.text)}</span>` +
        (u.confirmed ? '<span class="small muted">potvrzeno</span>' : '<button class="btn small ok">Potvrdit</button>');
      if (u.x != null) li.querySelector('.t').addEventListener('click', () => Review.zoomTo(u.x, u.y, 40));
      const b = li.querySelector('button.ok');
      if (b) b.addEventListener('click', (e) => { e.stopPropagation(); confirmUnc(u); });
      lu.appendChild(li);
    });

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
      row.innerHTML = `<button class="go" data-icon="target" title="Ukázat na výkrese" aria-label="Ukázat na výkrese"></button>
        <input class="v" value="${esc(d.value_text)}" aria-label="Text kóty">
        <input class="mm" inputmode="decimal" value="${d.value_mm == null ? '' : d.value_mm}" placeholder="auto" aria-label="Hodnota v mm"><span class="unit">mm</span>
        <button class="del" data-icon="x" title="Smazat kótu" aria-label="Smazat kótu"></button>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(d.text_x, d.text_y, 30));
      row.querySelector('.v').addEventListener('change', (e) => { op('oprava_koty', `kóta „${d.value_text}“ → „${e.target.value.trim()}“`, { index: i, puvodni: d.value_text, nove: e.target.value.trim(), x: d.text_x, y: d.text_y }); d.value_text = e.target.value.trim(); d.value_mm = null; d.confidence = 'high'; row.querySelector('.mm').value = ''; markDirty(); Review.draw(); });
      row.querySelector('.mm').addEventListener('change', (e) => { const v = parseFloat(e.target.value.replace(',', '.')); op('oprava_koty', `kóta „${d.value_text}“: hodnota ${isFinite(v) ? v + ' mm' : 'auto'}`, { index: i, text: d.value_text, puvodni_mm: d.value_mm, nove_mm: isFinite(v) ? v : null }); d.value_mm = isFinite(v) ? v : null; d.confidence = 'high'; markDirty(); Review.draw(); });
      row.querySelector('.del').addEventListener('click', () => { op('smazani_koty', `smazána kóta „${d.value_text}“`, { index: i, kota: d }); dims.splice(i, 1); markDirty(); renderReview(); Review.draw(); });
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
      row.innerHTML = `<button class="go" data-icon="target" title="Ukázat na výkrese" aria-label="Ukázat na výkrese"></button><input class="t" value="${esc(t.text)}" aria-label="Text"><span class="cat">${esc(t.category)}</span><button class="del" data-icon="x" title="Smazat text" aria-label="Smazat text"></button>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(t.x, t.y, 30));
      row.querySelector('.t').addEventListener('change', (e) => { op('oprava_textu', `text „${t.text}“ → „${e.target.value}“`, { index: i, puvodni: t.text, nove: e.target.value, kategorie: t.category }); t.text = e.target.value; t.confidence = 'high'; markDirty(); Review.draw(); });
      row.querySelector('.del').addEventListener('click', () => { op('smazani_textu', `smazán text „${t.text}“`, { index: i, text: t }); texts.splice(i, 1); markDirty(); renderReview(); Review.draw(); });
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
      row.innerHTML = `<button class="go" data-icon="target" title="Ukázat na výkrese" aria-label="Ukázat na výkrese"></button><input class="n" value="${esc(r.number)}" style="width:3.5em" aria-label="Číslo"><input class="nm" value="${esc(r.name)}" aria-label="Název"><input class="a" inputmode="decimal" value="${r.area_m2 == null ? '' : r.area_m2}" style="width:4.5em" aria-label="Plocha"><span class="unit">m²</span><div class="sub">${diff}</div>`;
      row.querySelector('.go').addEventListener('click', () => Review.zoomTo(r.label_x, r.label_y, 60));
      const opRoom = (co, pred, po) => op('oprava_mistnosti', `místnost ${r.number} ${r.name}: ${co} ${pred ?? ''} → ${po ?? ''}`, { cislo: r.number, nazev: r.name, pole: co, puvodni: pred, nove: po });
      row.querySelector('.n').addEventListener('change', (e) => { opRoom('číslo', r.number, e.target.value); r.number = e.target.value; markDirty(); });
      row.querySelector('.nm').addEventListener('change', (e) => { opRoom('název', r.name, e.target.value); r.name = e.target.value; markDirty(); });
      row.querySelector('.a').addEventListener('change', (e) => { const v = parseFloat(e.target.value.replace(',', '.')); opRoom('plocha', r.area_m2, isFinite(v) ? v : null); r.area_m2 = isFinite(v) ? v : null; markDirty(); });
      lr.appendChild(row);
    });
    if (!rooms.length) lr.innerHTML = '<p class="muted">Žádné místnosti.</p>';
  }
  /** potvrzení nejistého místa: klíč se uloží do dat čtení (ai.confirmed), přepočet ho zachová */
  function confirmUnc(u) {
    if (!project || !project.ai) return;
    const c = project.ai.confirmed || (project.ai.confirmed = []);
    if (!c.includes(u.key)) c.push(u.key);
    u.confirmed = true;
    op('potvrzeni', `potvrzeno: ${u.text}`, { klic: u.key, druh: u.kind });
    lastExport = null;
    saveProject();
    renderReview();
  }
  const uncLeft = () => (project && project.result && project.result.uncertain ? project.result.uncertain.filter(u => !u.confirmed).length : 0);
  /** export čeká na potvrzení nejistých míst, dokud je uživatel nepotvrdí nebo nezvolí „Exportovat i tak“ */
  const uncGate = () => uncLeft() > 0 && !(project && project.uncAck);
  const rankDim = (d) => (d.value_mm == null && !/\d/.test(d.value_text || '')) || d.confidence === 'low' ? 1 : 0;

  /* ---------------- export ---------------- */
  // Volby přílohy pro e-mail (obrázek skenu, ZIP) – viz py/vykresy/balik.py a docs/vyvoj/2026-12-09_21_export-velke.md
  const EXP_KEY = 'vykresy.export';
  const EXP_DEF = { image: 'auto', pack: 'auto', pdf: false };
  let expOpts = (() => { try { return { ...EXP_DEF, ...JSON.parse(localStorage.getItem(EXP_KEY) || '{}') }; } catch (e) { return { ...EXP_DEF }; } })();
  // styl kanceláře (zápis 40): styl_kancelare.json z nastroje/uceni/uceni.py styl, uložený jen v tomto zařízení
  const STYL_KEY = 'vykresy.styl';
  const loadStyl = () => { try { const s = JSON.parse(localStorage.getItem(STYL_KEY) || 'null'); return s && s.format === 'vykresy-styl-kancelare' ? s : null; } catch (e) { return null; } };
  const stylSig = () => { const t = localStorage.getItem(STYL_KEY) || ''; let h = 0; for (let i = 0; i < t.length; i += 7) h = (h * 31 + t.charCodeAt(i)) | 0; return t ? '/s' + t.length + ':' + h : ''; };
  const optsSig = () => expOpts.image + '/' + expOpts.pack + (expOpts.pdf ? '/pdf' : '') + stylSig();
  const fmtMB = (b) => { if (b < 0.95e6) return Math.max(1, Math.round(b / 1e3)) + ' kB'; const d = b < 10e6 ? 1 : 0; return (b / 1e6).toLocaleString('cs-CZ', { minimumFractionDigits: d, maximumFractionDigits: d }) + ' MB'; };
  const canLink = () => typeof Cloud !== 'undefined' && !!Cloud.user && Cloud.ready;

  /** jádro vytvoří DXF + obrázek skenu + protokol (+ ZIP) najednou; binární výstup se rozřeže na soubory */
  async function exportPackage(name, opts) {
    const styl = loadStyl();
    const ex = await PY.call('export_package', { name, image: opts.image, pack: opts.pack, pdf: !!opts.pdf, ...(styl ? { styl } : {}) });
    const bin = ex._bin;
    const files = {};
    for (const f of ex.files) files[f.role] = new File([bin.subarray(f.offset, f.offset + f.size)], f.name, { type: f.type });
    return { ex, files };
  }

  async function buildExport() {
    if (!project || !project.result) throw new Error('Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).');
    if (dirty || !PY.isReady || sheetGen !== PY.generation) await reconstruct(true);   // po restartu jádra je model pryč
    else if (!modelReady()) await reconstruct(false);   // projekt otevřený bez přepočtu → model v jádře spočítat až teď
    const name = safeName(project.name), sig = optsSig(), opts = { ...expOpts };
    if (lastExport && lastExport.name === name && lastExport.sig === sig) return lastExport;
    const onlyOpts = !!(lastExport && lastExport.name === name);       // stejný model, jen jiné volby → do cloudu znovu neukládat
    busy('Připravuji soubory exportu…');
    let r;
    try { r = await exportPackage(name, opts); } finally { idle(); }
    const { ex, files } = r;
    const all = [files.dxf, files.img, files.scr, files.pdf, files.txt, files.model, files.zip].filter(Boolean);
    lastExport = {
      name, sig, report: ex.report, protocol: ex.protocol, meta: ex,
      dxf: files.dxf, model: files.model, readme: files.readme || null, png: files.img || null, scr: files.scr || null, txt: files.txt, zip: files.zip || null,
      share: ex.share.map(n => all.find(f => f.name === n)), parts: ex.parts, part: 0, link: null, zipExtra: null,
    };
    if (!onlyOpts) {
      cloud(C => C.saveExport(project, lastExport));
      if (hist) hist.afterExport(project, lastExport);
    }
    op('export', `DXF ${ex.report.entities} entit, chyb kontroly ${ex.report.errors}, příloha ${fmtMB(ex.total)}`,
      { report: ex.report, dxf_b: files.dxf.size, img_b: files.img ? files.img.size : 0, obrazek: ex.image ? `${ex.image.fmt} ${Math.round(ex.image.dpi)} DPI` : 'zadny',
        baleni: ex.pack, celkem_b: ex.total, verdikt: ex.verdict, casti: ex.parts.length });
    renderExport();
    return lastExport;
  }

  function renderExport() {
    const has = !!(project && project.result);
    const gate = has && uncGate();
    for (const id of ['btnShare', 'btnDlZip', 'btnDlDxf', 'btnDlModel', 'btnDlPng', 'btnDlTxt', 'btnPdf']) $(id).disabled = !has || gate;
    $('expUnc').hidden = !gate;
    if (gate) $('expUncText').innerHTML = `<b>${uncLeft()} ${uncLeft() === 1 ? 'místo není' : uncLeft() < 5 ? 'místa nejsou' : 'míst není'} potvrzeno.</b> Výkres se kreslí načisto podle kót – co nejde určit jistě (rozpor v kótách, nečitelné číslo, zeď bez kóty, měřítko), je potřeba potvrdit nebo opravit, jinak bude v DXF chyba.`;
    $('btnPodklad').hidden = !(project && !project.result);
    $('btnBalikCC').hidden = !project;
    if (lastExport && !lastExport.png && exportFresh()) $('btnDlPng').disabled = true;
    $('btnBackup').disabled = !project;
    renderSken();
    $('expOpts').hidden = !has;
    $('expImage').value = expOpts.image; $('expPack').value = expOpts.pack; $('expPdf').checked = !!expOpts.pdf;
    $('expLinkBox').hidden = !(has && canLink());
    renderSize(); renderLink();
    if (!project) { $('expSummary').textContent = 'Nejdřív naskenujte a přečtěte výkres.'; return; }
    const r = project.result;
    $('expSummary').innerHTML = `<b>${esc(project.name)}</b><br>` + (r
      ? `Měřítko 1:${Math.round(r.scale_den)} · zdí ${r.stats.walls} · otvorů ${r.stats.openings} · kót ${r.stats.dims} · místností ${r.rooms.length}<br>` +
        `Ke kontrole: ${r.warnings.filter(w => w.level !== 'info').length} (v DXF hladina KONTROLA)` +
        (lastExport ? `<br>DXF: ${lastExport.report.entities} entit, kontrola souboru – chyb ${lastExport.report.errors}` : '')
      : 'Výkres ještě není přečtený – sken jde stáhnout hned (PDF 1:1 nebo PNG níže), DXF až po přečtení.');
    $('expProto').hidden = !lastExport; if (lastExport) $('expProto').textContent = lastExport.protocol;
  }

  /** krátké jméno souboru do podtitulku tlačítka Sdílet */
  const shareLabel = (n) => /\.zip$/i.test(n) ? 'ZIP' : /\.scr$/i.test(n) ? 'skript pro sken' : /\.txt$/i.test(n) ? 'protokol' : /\.dxf$/i.test(n) ? 'DXF' : /\.pdf$/i.test(n) ? 'PDF' : /\.json$/i.test(n) ? 'model pro AutoCAD' : 'sken';

  /** velikost přílohy a upozornění – uživatel ji vidí před odesláním */
  function renderSize() {
    const el = $('expSize');
    const ex = project && project.result && exportFresh() ? lastExport : null;
    $('btnShareTitle').textContent = 'Sdílet / odeslat';
    $('btnShareSub').textContent = 'DXF + vyčištěný sken + protokol (e-mail, Disk, WhatsApp…)';
    if (!ex) {
      el.hidden = !(project && project.result);
      el.className = 'exp-size';
      el.textContent = preparing ? 'Připravuji soubory a počítám velikost přílohy…' : 'Velikost přílohy se ukáže po přípravě souborů.';
      return;
    }
    const m = ex.meta, n = ex.parts.length;
    const partBytes = (p) => p.reduce((s, i) => s + ex.share[i].size, 0);
    const partsFit = ex.parts.every(p => partBytes(p) <= m.limits.max);
    const img = m.image ? `obrázek ${m.image.fmt === 'png' ? 'PNG' : 'JPEG'} ${Math.round(m.image.dpi)} DPI` : 'bez obrázku skenu';
    const msg = {
      ok: 'Projde do každé běžné schránky (Gmail, Seznam, Outlook, iCloud i firemní pošta).',
      big: 'Gmail, Seznam, Outlook i iCloud ho přijmou, firemní pošta s limitem 10 MB ho může odmítnout. Menší příloha: obrázek „Automaticky“ nebo „JPEG“.',
      too_big: partsFit
        ? `Do jednoho e-mailu se nevejde – odešle se ve ${n} e-mailech (každé klepnutí na „Sdílet“ = další část). Nebo zmenšete obrázek skenu${canLink() ? ' či pošlete odkazem ke stažení' : ''}.`
        : `Na e-mail je to moc velké – zmenšete obrázek skenu${canLink() ? ', nebo pošlete odkazem ke stažení' : ''}.`,
    }[m.verdict];
    el.innerHTML = `<b>Příloha celkem ${fmtMB(m.total)}</b> (v e-mailu ≈ ${fmtMB(m.mail)}) · ${img}` +
      `<ul>${ex.share.map(f => `<li>${esc(f.name)} – ${fmtMB(f.size)}</li>`).join('')}</ul>${msg}`;
    el.className = 'exp-size ' + m.verdict;
    el.hidden = false;
    const cur = ex.parts[ex.part] || ex.parts[0];
    if (n > 1) $('btnShareTitle').textContent = `Sdílet / odeslat – část ${ex.part + 1} z ${n}`;
    $('btnShareSub').textContent = `${cur.map(i => shareLabel(ex.share[i].name)).join(' + ')} · ${fmtMB(partBytes(cur))} (e-mail, Disk, WhatsApp…)`;
  }

  /** soubory exportu připravit hned po otevření obrazovky Export – sdílení pak proběhne okamžitě */
  let preparing = null;
  function exportFresh() { return !!(lastExport && !dirty && project && lastExport.name === safeName(project.name) && lastExport.sig === optsSig()); }
  function prepareExport() {
    if (!project || !project.result || exportFresh() || preparing) return preparing;
    const sig = optsSig();
    preparing = buildExport().catch(e => { error(e, 'export'); return null; }).finally(() => {
      preparing = null;
      if (sig !== optsSig() && project && project.result && $('scr-export').classList.contains('active')) prepareExport();   // volba se mezitím změnila
      else renderSize();
    });
    renderSize();
    return preparing;
  }
  function setExportOpt(key, val) {
    if (expOpts[key] === val) return;
    expOpts[key] = val;
    try { localStorage.setItem(EXP_KEY, JSON.stringify(expOpts)); } catch (e) { /* nic */ }
    renderExport();
    prepareExport();
  }

  /**
   * Sdílení (e-mail, Disk, WhatsApp…). iPhone povolí sdílení souborů jen PŘÍMO po klepnutí:
   * mezi klepnutím a navigator.share() proto nesmí být žádné dlouhé čekání (generování DXF).
   * Když soubory ještě nejsou připravené, připraví se a uživatel klepne znovu.
   * Android Chrome nepovolí sdílet .dxf ani .zip (jen obrázky, PDF, text…) → ty se stáhnou do zařízení.
   */
  async function share() {
    if (!project || !project.result) { error(new Error('Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).')); return; }
    if (uncGate()) { renderExport(); toast('Nejdřív potvrďte nejistá místa (Kontrola → K potvrzení), nebo zvolte „Exportovat i tak“.', 6000); return; }
    if (!exportFresh()) {
      await (prepareExport() || Promise.resolve());
      if (exportFresh()) toast('Soubory jsou připravené – klepněte znovu na „Sdílet / odeslat“.', 6000);
      return;
    }
    const ex = lastExport, n = ex.parts.length;
    const files = (ex.parts[ex.part] || ex.parts[0]).map(i => ex.share[i]);
    op('sdileni', 'sdílení / odeslání exportu' + (n > 1 ? ` – část ${ex.part + 1} z ${n}` : ''), { soubory: files.map(f => f.name), velikost: files.reduce((s, f) => s + f.size, 0) });
    // .dxf jako obecný soubor (typ application/dxf iPhone i Android odmítají); bez title/text
    const types = (f) => /\.dxf$/i.test(f.name) ? ['application/octet-stream', 'text/plain'] : /\.zip$/i.test(f.name) ? ['application/zip', 'application/octet-stream'] : [f.type];
    const as = (f, t) => (f.type === t ? f : new File([f], f.name, { type: t }));
    const sets = [0, 1].map(k => files.map(f => { const t = types(f); return as(f, t[Math.min(k, t.length - 1)]); }));
    const main = files.find(f => /\.(dxf|zip)$/i.test(f.name));
    if (main && files.length > 1) for (const t of types(main)) sets.push([as(main, t)]);
    const next = () => { if (n > 1) { ex.part = (ex.part + 1) % n; renderSize(); } };
    if (navigator.share && navigator.canShare) {
      const ok = sets.find(fs => { try { return navigator.canShare({ files: fs }); } catch (e) { return false; } });
      if (ok) {
        try {
          await navigator.share({ files: ok });            // bez title/text – jinak Mail na iPhonu někdy vloží jen text
          if (ok.length < files.length) toast(`Odeslán jen ${ok[0].name}. Ostatní stáhnete tlačítky níže.`, 6000);
          else if (n > 1) toast(ex.part + 1 < n ? `Část ${ex.part + 1} z ${n} předána. Pro další část klepněte znovu na „Sdílet / odeslat“.` : `Poslední část (${n} z ${n}) předána.`, 7000);
          next();
          return;
        } catch (e) {
          if (e && e.name === 'AbortError') return;          // uživatel sdílení zavřel
          console.warn('share', e);
        }
      }
      // co telefon sdílet neumí (Android Chrome: .dxf, .zip), stáhnout; zbytek sdílet
      const can = (fs) => { try { return navigator.canShare({ files: fs }); } catch (e) { return false; } };
      const rest = files.filter(f => can([f]));
      const down = files.filter(f => !rest.includes(f));
      for (const f of down) Img.download(f, f.name);
      if (rest.length && can(rest)) { try { await navigator.share({ files: rest }); } catch (e) { /* zavřeno / odmítnuto */ } }
      const names = down.map(f => f.name).join(', ');
      if (down.length) toast(`${names} ${down.length > 1 ? 'jsou' : 'je'} ve Stažených souborech (telefon ${down.length > 1 ? 'je' : 'ho'} neumí sdílet). Přiložte do e-mailu odtud${canLink() ? ', nebo pošlete odkazem ke stažení' : ''}.`, 9000);
      next();
      return;
    }
    for (const f of files) Img.download(f, f.name);
    toast('Soubory staženy.');
    next();
  }

  /** ZIP s celým exportem (i když se sdílí samostatné soubory) – pro stažení a odkaz */
  async function zipOf(ex) {
    if (ex.zip) return ex.zip;
    if (ex.zipExtra) return ex.zipExtra;
    busy('Balím ZIP…');
    try { ex.zipExtra = (await exportPackage(ex.name, { ...expOpts, pack: 'zip' })).files.zip; } finally { idle(); }
    return ex.zipExtra;
  }
  async function dl(kind) {
    if (uncGate()) { renderExport(); toast('Nejdřív potvrďte nejistá místa (Kontrola → K potvrzení), nebo zvolte „Exportovat i tak“.', 6000); return; }
    try {
      const ex = await buildExport();
      const f = kind === 'zip' ? await zipOf(ex) : ex[kind];
      if (!f) { toast('Export je bez obrázku skenu (Obrázek skenu → jiná volba).'); return; }
      Img.download(f, f.name);
      if (kind === 'png' && ex.scr) Img.download(ex.scr, ex.scr.name);   // skript, který sken v AutoCADu připojí přesně pod výkres
      if (kind === 'model' && ex.readme) Img.download(ex.readme, ex.readme.name);   // čitelný výpis bloku popis pro AutoCAD/MCP (zápis 39)
      op('stazeni', 'staženo ' + f.name, { druh: kind, velikost: f.size });
    } catch (e) { error(e, 'export'); }
  }

  /** PDF k tisku + náhled PNG z modelu výkresu (py/vykresy/pdfout.py, zápis 32) – bez ezdxf, kreslí se během zlomku sekundy */
  async function pdfPrint() {
    if (uncGate()) { renderExport(); toast('Nejdřív potvrďte nejistá místa (Kontrola → K potvrzení), nebo zvolte „Exportovat i tak“.', 6000); return; }
    try {
      if (!project || !project.result) throw new Error('Nejdřív přečtěte výkres (Kontrola → Přečíst výkres).');
      if (dirty || !PY.isReady || sheetGen !== PY.generation) await reconstruct(true);
      const name = safeName(project.name);
      busy('Kreslím PDF k tisku…');
      let ex;
      try { ex = await PY.call('export_pdf', { name, dpi: 100 }); } finally { idle(); }
      const bin = ex._bin, f = {};
      for (const m of ex.files) f[m.role] = new File([bin.subarray(m.offset, m.offset + m.size)], m.name, { type: m.type });
      const img = $('expPdfPrev');
      if (img.dataset.url) URL.revokeObjectURL(img.dataset.url);
      img.dataset.url = URL.createObjectURL(f.png); img.src = img.dataset.url;
      $('expPdfInfo').textContent = `${ex.info.format} ${ex.info.scale} · PDF ${fmtMB(f.pdf.size)}` + (ex.info.warning ? ' · ' + ex.info.warning : '') +
        (ex.info.unconfirmed ? ` · v razítku: NEPOTVRZENO ${ex.info.unconfirmed} míst` : '');
      $('expPdfBox').hidden = false;
      Img.download(f.pdf, f.pdf.name);
      op('pdf', `PDF k tisku ${ex.info.format} ${ex.info.scale}, ${fmtMB(f.pdf.size)}`, { info: ex.info });
    } catch (e) { error(e, 'export'); }
  }

  /** bez čtení Claudem: jen podklad k překreslení (čáry ze skenu + sken), zřetelně označený – NE hotový výkres */
  async function podklad() {
    if (!project) return;
    if (!confirm('Výkres není přečtený, takže nejde vytvořit čistý výkres podle kót.\n\nStáhnout jen PODKLAD K PŘEKRESLENÍ (čáry ze skenu a obrázek, rozměry nejsou podle kót)?')) return;
    try {
      await ensureSheet();
      busy('Připravuji podklad k překreslení…');
      let ex;
      try { ex = await PY.call('export_podklad', { name: safeName(project.name) }); } finally { idle(); }
      const bin = ex._bin;
      for (const f of ex.files) Img.download(new File([bin.subarray(f.offset, f.offset + f.size)], f.name, { type: f.type }), f.name);
      op('podklad', `podklad k překreslení (bez čtení): ${ex.report.podklad} čar`, { report: ex.report });
      toast('Staženo: PODKLAD k překreslení (není hotový výkres).', 6000);
    } catch (e) { error(e, 'export'); }
  }

  /* ---------------- [zápis 46] sken ke stažení hned po naskenování (bez čtení) ----------------
     PDF: jedna strana ve skutečné velikosti listu (tisk „Skutečná velikost“ = 1:1, AutoCAD PDFATTACH), PNG s DPI v souboru.
     Soubory se drží v paměti pro projekt a rozměr listu (jméno souboru se dosadí až při stažení) – sdílení na iPhonu
     pak proběhne hned po klepnutí, jako u ostatních exportů. */
  let skenCache = null, skenPreparing = null;
  const skenKey = () => (project && project.sheet ? `${project.id}:${project.sheet.w}x${project.sheet.h}@${project.sheet.dpi}` : '');
  const skenReady = () => !!(skenCache && project && skenCache.key === skenKey());
  async function buildSken() {
    if (!project) throw new Error('Nejdřív naskenujte výkres.');
    const key = skenKey();
    if (skenReady()) return skenCache;
    if (skenPreparing && skenPreparing.key === key) return skenPreparing.p;
    const p = (async () => {
      await ensureSheet();
      const t0 = Date.now();
      const ex = await PY.call('export_sken', { name: 'sken' });
      const files = {};
      for (const m of ex.files) files[m.role] = { blob: new Blob([ex._bin.subarray(m.offset, m.offset + m.size)], { type: m.type }), ext: m.name.split('.').pop(), type: m.type };
      skenCache = { key, files, info: ex.info, ms: Date.now() - t0 };
      return skenCache;
    })();
    skenPreparing = { key, p };
    try { return await p; } finally { if (skenPreparing && skenPreparing.p === p) skenPreparing = null; renderSken(); }
  }
  function skenFile(c, role) {
    const f = c.files[role];
    return new File([f.blob], `${safeName(project.name)}_sken.${f.ext}`, { type: f.type });
  }
  /** připravit na pozadí (obrazovka Export) – jen když je list v jádře, jinak až po klepnutí */
  function prepareSken() {
    if (!project || skenReady() || skenPreparing || !PY.isReady || sheetGen !== PY.generation) return;
    buildSken().catch(e => { console.warn('sken', e); });
    renderSken();
  }
  async function skenNow() {
    if (skenReady()) return skenCache;
    busy('Připravuji sken ke stažení…');
    try { return await buildSken(); } finally { idle(); }
  }
  async function skenDl(role) {
    if (!project) { toast('Nejdřív naskenujte výkres.'); return null; }
    try {
      const c = await skenNow();
      const f = skenFile(c, role);
      Img.download(f, f.name);
      const i = role === 'pdf' ? c.info.pdf : c.info.img;
      op('sken_stazeni', `staženo ${f.name} (${fmtMB(f.size)})`, { druh: role, velikost: f.size, fmt: i.fmt, dpi: i.dpi, page_mm: c.info.paper_mm, ms: c.ms });
      toast(role === 'pdf' ? `Staženo ${f.name} – list ${c.info.paper_mm.map(v => Math.round(v)).join('×')} mm. Tiskněte ve „Skutečné velikosti“ (100 %).`
        : `Staženo ${f.name} (${i.fmt === 'png' ? 'PNG' : 'JPEG'}, ${Math.round(i.dpi)} DPI).`, 6000);
      return f;
    } catch (e) { error(e, 'export', 'Sken se nepodařilo připravit'); return null; }
  }
  /** sdílení PDF skenu (e-mail, Disk, WhatsApp…) – iPhone povolí sdílet jen přímo po klepnutí, proto nejdřív připravit */
  async function skenShare() {
    if (!project) { toast('Nejdřív naskenujte výkres.'); return; }
    if (!skenReady()) {
      try { await skenNow(); } catch (e) { error(e, 'export', 'Sken se nepodařilo připravit'); return; }
      toast('Sken je připravený – klepněte znovu na „Sdílet sken“.', 6000);
      return;
    }
    const f = skenFile(skenCache, 'pdf');
    const can = (fs) => { try { return !!(navigator.share && navigator.canShare && navigator.canShare({ files: fs })); } catch (e) { return false; } };
    if (can([f])) {
      try {
        await navigator.share({ files: [f] });          // bez title/text (viz share())
        op('sken_sdileni', `sdílen ${f.name} (${fmtMB(f.size)})`, { velikost: f.size });
        return;
      } catch (e) {
        if (e && e.name === 'AbortError') return;
        console.warn('share', e);
      }
    }
    Img.download(f, f.name);
    op('sken_stazeni', `staženo ${f.name} (sdílení nejde)`, { druh: 'pdf', velikost: f.size });
    toast(`${f.name} je ve Stažených souborech (tady nejde sdílet).`, 6000);
  }
  function renderSken() {
    $('expSken').hidden = !project;
    $('btnSkenRev').hidden = !project;
    if (!project) return;
    const sh = project.sheet, base = `${sh.paper_mm.map(v => Math.round(v)).join('×')} mm, ${Math.round(sh.dpi)} DPI`;
    const c = skenReady() ? skenCache : null;
    $('expSkenInfo').textContent = c
      ? `PDF ${base} (${c.info.pdf.fmt === 'png' ? 'bezztrátově' : 'JPEG ' + Math.round(c.info.pdf.dpi) + ' DPI'}) ${fmtMB(c.files.pdf.blob.size)} · ` +
        `${c.files.img.ext.toUpperCase()} ${fmtMB(c.files.img.blob.size)}. Tisk ve „Skutečné velikosti“ = 1:1; v AutoCADu PDFATTACH (1 mm listu = 1 jednotka).`
      : `PDF ve skutečné velikosti listu (${base}) – tisk 1:1 i podklad do AutoCADu. Výkres nemusí být přečtený.${skenPreparing ? ' Připravuji…' : ''}`;
  }

  /* ---------------- [zápis 42] čtení ve vlastním Claude Code na PC ---------------- */
  const KNOWHOW = ['README.md', '01_struktura-dokumentace.md', '02_slovnik-zkratek-a-znacek.md', '03_koty-a-jednotky.md', '04_srafy-a-materialy.md',
    '05_projekcni-minimum.md', '06_kontrolni-pravidla.md', '07_typicke-chyby-cteni.md', '08_postup-cteni.md', '09_druhy-vykresu.md'];
  async function appVersion() {
    try { const t = await (await fetch('sw.js')).text(); const m = t.match(/const VERSION = '([^']+)'/); if (m) return m[1]; } catch (e) { /* offline bez cache */ }
    return '?';
  }
  /** balík pro Claude Code: sken, výřezy jako při čtení přes API, zadání z js/ai.js, know-how, sloucit.py – bez čtení a bez klíče */
  async function balikCC() {
    if (!project) return toast('Nejdřív naskenujte výkres.');
    try {
      await ensureSheet();
      const cfg = readCfg(settings);
      let skip = [];
      busy('Hledám výřezy bez kresby…');
      try { skip = await AI.emptyTiles(project.sheet, cfg); } catch (e) { ErrLog.add('prázdné výřezy', e); skip = []; }
      const spec = AI.ccSpec(project.sheet, cfg, skip);
      busy('Přibaluji know-how ke čtení…');
      const knowhow = [];
      for (const f of KNOWHOW) {
        try { const r = await fetch('docs/knowhow/cteni/' + f); if (r.ok) knowhow.push({ name: f, text: await r.text() }); } catch (e) { /* offline bez cache – balík bude bez know-how */ }
      }
      busy('Připravuji balík pro Claude Code (sken a výřezy)…');
      let ex;
      try {
        ex = await PY.call('export_claude', { name: safeName(project.name), spec, projekt: project.name, app_version: await appVersion(), knowhow,
          scale_den: (project.result && project.result.scale_den) || (project.ai && project.ai.drawing && project.ai.drawing.scale_denominator) || null });
      } finally { idle(); }
      const m = ex.files[0];
      const file = new File([ex._bin.subarray(m.offset, m.offset + m.size)], m.name, { type: m.type });
      project.ccSkenId = ex.sken_id;
      try { await saveProject(); } catch (e) { /* otisk je jen pomůcka */ }
      Img.download(file, m.name);
      op('balik_cc', `balík pro Claude Code: ${ex.ulohy} úloh, ${ex.vyrezy} výřezů, ${fmtMB(m.size)}`, { ulohy: ex.ulohy, vyrezy: ex.vyrezy, prazdne: ex.prazdne, velikost: m.size, sken_id: ex.sken_id });
      toast(`Staženo: ${m.name} (${fmtMB(m.size)}). Rozbalte ho na PC, otevřete složku v Claude Code a napište „přečti výkres“. Výsledek cteni.json pak nahrajte tlačítkem v Kontrole.`, 9000);
      return { file, ex };
    } catch (e) { error(e, 'export', 'Balík pro Claude Code se nepodařilo připravit'); }
  }

  /** cteni.json z Claude Code → kontrola jako u odpovědi API → nová verze čtení → rekonstrukce */
  async function importCC(file) {
    if (!project) return toast('Nejdřív otevřete projekt.');
    if (abortCtl) return toast('Čtení právě běží – počkejte, až doběhne.');
    const bad = (message, hint) => ErrLog.dialog({ title: 'Čtení z Claude Code nejde načíst', message,
      hint: hint || 'Vyberte soubor cteni.json, který v rozbaleném balíku zapsal příkaz „python sloucit.py“ (viz CTENI.md v balíku).' });
    let d;
    try { d = JSON.parse((await file.text()).replace(/^\uFEFF/, '')); }
    catch (e) { return bad(`${file.name} není platný JSON (${e.message}).`); }
    let r;
    try { r = AI.fromCteni(d, project.sheet); }
    catch (e) { return bad(`${file.name}: ${e.message}.`); }
    try {
      await ensureSheet();
      const id = await PY.call('sheet_id');
      const notes = [];
      if (r.listPx && (Math.round(r.listPx[0]) !== id.w || Math.round(r.listPx[1]) !== id.h)) {
        if (!confirm(`POZOR: čtení je z listu ${r.listPx[0]}×${r.listPx[1]} px, tento sken má ${id.w}×${id.h} px – souřadnice nebudou sedět.\n\nPatří cteni.json opravdu k tomuto projektu? Načíst i tak?`)) return;
        notes.push('jiný rozměr listu');
      } else if (r.skenId && r.skenId !== id.sken_id) {
        if (!confirm('Otisk skenu v cteni.json nesouhlasí s tímto projektem – čtení je nejspíš z jiného (nebo znovu naskenovaného) výkresu.\n\nNačíst i tak?')) return;
        notes.push('jiný otisk skenu');
      } else if (!r.skenId) notes.push('bez otisku skenu');
      const c = r.counts;
      const was = project.ai ? '\n\nDosavadní čtení zůstane v záložce Verze.' : '';
      if (!confirm(`Načíst čtení z Claude Code?\n\nzdí ${c.walls || 0}, otvorů ${c.openings || 0}, kót ${c.dimensions || 0}, textů ${c.texts || 0}, místností ${c.rooms || 0}` +
        (r.warnings.length ? '\n\nPozor: ' + r.warnings.join('; ') : '') + was)) return;
      const usage = { model: 'Claude Code na PC', input: 0, output: 0, usd: 0, requests: 0, zdroj: 'claude_code', casti: (r.env && r.env.casti) || null };
      project.ai = r.ai; project.usage = usage; project.result = null; project.uncAck = false; lastExport = null;
      const hv = hist ? await hist.afterRead(project, { result: r.ai, usage }, { zdroj: 'claude_code', rezim: 'claude_code' }) : null;
      op('cteni_cc', `čtení z Claude Code načteno (${file.name})`, { counts: c, sken_id: r.skenId, poznamka: notes.join(', ') || null, verze: hv && hv.version ? hv.version.id : null });
      await saveProject();
      await reconstruct(true);
      idle(); renderReview();
      const w = project.result.warnings.filter(x => x.level !== 'info').length;
      toast(`Čtení z Claude Code načteno${hv && hv.version ? ` (verze #${hv.version.cislo})` : ''} – ${w ? `${w} míst ke kontrole` : 'bez závažných upozornění'}.` + (notes.length ? ` Pozor: ${notes.join(', ')}.` : ''), 7000);
      return { counts: c, warnings: project.result.warnings, version: hv && hv.version };
    } catch (e) { idle(); renderReview(); error(e, 'rekonstrukce', 'Čtení je načtené, ale výpočet modelu selhal – zkuste „Přepočítat“'); }
  }

  /** velký export: odkaz ke stažení ze soukromého úložiště (podepsaný, platí 7 dní) */
  async function makeLink() {
    try {
      const ex = await buildExport();
      const zip = await zipOf(ex);
      busy(`Nahrávám ${fmtMB(zip.size)} do cloudu…`);
      let r;
      try { r = await Cloud.shareLink(project, zip, 7, (l, t) => { const b = $('busyText'); if (b) b.textContent = `Nahrávám do cloudu… ${Math.round(l / t * 100)} %`; }); }
      finally { idle(); }
      ex.link = r;
      renderLink();
      toast('Odkaz je připravený – klepněte na „Sdílet odkaz“.', 5000);
    } catch (e) { error(e, 'export'); }
  }
  function renderLink() {
    const l = exportFresh() && lastExport.link;
    $('expLinkReady').hidden = !l;
    if (l) { $('expLinkUrl').value = l.url; $('expLinkExp').textContent = ` (platí do ${new Date(l.expires).toLocaleDateString('cs-CZ')})`; }
  }
  async function shareLinkNow() {
    const l = lastExport && lastExport.link;
    if (!l) return;
    const text = `„${project.name}“ – výkres pro AutoCAD (ZIP: DXF + sken + protokol), ke stažení do ${new Date(l.expires).toLocaleDateString('cs-CZ')}:\n${l.url}`;
    if (navigator.share) {
      try { await navigator.share({ text }); op('odkaz_sdilen', 'odkaz ke stažení sdílen'); return; }
      catch (e) { if (e && e.name === 'AbortError') return; }
    }
    copyLink();
  }
  async function copyLink() {
    const l = lastExport && lastExport.link;
    if (!l) return;
    try { await navigator.clipboard.writeText(l.url); }
    catch (e) { const i = $('expLinkUrl'); i.select(); try { document.execCommand('copy'); } catch (x) { /* nic */ } }
    toast('Odkaz zkopírován – vložte ho do e-mailu.');
  }

  async function backup() {
    try {
      busy('Připravuji zálohu…');
      const { sheetPng, ...meta } = project;
      const b64 = await Img.blobToBase64(sheetPng);
      const blob = new Blob([JSON.stringify({ format: 'vykresy-zaloha-1', saved: new Date().toISOString(), project: meta, sheetPng: b64 })], { type: 'application/json' });
      idle();
      Img.download(blob, safeName(project.name) + '_zaloha.json');
      op('zaloha', 'záloha projektu stažena', { velikost: blob.size });
    } catch (e) { error(e); }
  }

  /* ---------------- projekty ---------------- */
  let renderSeq = 0;
  /** seznam: místní projekty (bez účtu nebo přihlášeného účtu) + projekty účtu z cloudu, které tu ještě nejsou */
  async function renderProjects() {
    const el = $('projList');
    const my = ++renderSeq;
    const me = typeof Cloud !== 'undefined' && Cloud.user ? Cloud.user.id : null;
    let list = [];
    try { list = (await Store.list()).filter(p => !p.owner || p.owner === me); }
    catch (e) { el.innerHTML = '<p class="muted">Úložiště není dostupné (anonymní okno?).</p>'; return; }
    const draw = (cloudRows, cloudErr) => {
      if (my !== renderSeq) return;
      const byId = new Map(list.map(p => [p.id, { ...p, where: p.owner ? 'oboje' : 'mistni' }]));
      if (cloudRows) for (const r of cloudRows) {
        const loc = byId.get(r.id);
        if (loc) { loc.inCloud = true; loc.listOk = r.list_ok !== false; }
        else byId.set(r.id, { id: r.id, name: r.nazev, updated: Date.parse(r.upraveno), thumb: r.thumb, hasAi: !!(r.stav && r.stav.hasAi), warnings: r.stav ? r.stav.warnings : null,
          reading: !!(r.stav && r.stav.reading), where: 'cloud', inCloud: true, listOk: r.list_ok !== false });
      }
      const cs = Cloud.status(), pend = new Set(cs.pendingProjects || []);     // [zápis 47] stav nahrávání projektu
      const all = [...byId.values()].sort((a, b) => b.updated - a.updated);
      el.innerHTML = '';
      if (cloudErr) { const n = document.createElement('p'); n.className = 'muted small'; n.textContent = 'Projekty z cloudu teď nejde načíst (' + cloudErr + ') – zobrazené jsou jen projekty v tomto zařízení.'; el.appendChild(n); }
      if (!all.length) { el.insertAdjacentHTML('beforeend', '<p class="empty" data-icon="folder">Zatím žádné projekty. Začněte vyfocením listu.</p>'); return; }
      const loose = me ? list.filter(p => !p.owner) : [];
      if (loose.length) {                  // projekty z doby bez účtu → nabídnout nahrání do účtu
        const n = document.createElement('div'); n.className = 'acctbar';
        n.innerHTML = `<span data-icon="cloud-up"><span>${loose.length === 1 ? '1 projekt je' : loose.length < 5 ? loose.length + ' projekty jsou' : loose.length + ' projektů je'} jen v tomto zařízení (z doby bez účtu).</span></span><button class="btn small primary">Nahrát do účtu</button>`;
        n.querySelector('button').onclick = async () => {
          try { for (const lp of loose) { const full = await Store.get(lp.id); if (full && !full.owner && Cloud.adopt(full)) await Store.put(full); } toast('Projekty se nahrávají do účtu.'); }
          catch (err) { error(err, 'nahrání do účtu'); }
          renderProjects();
        };
        el.appendChild(n);
      }
      for (const p of all) {
        const d = document.createElement('div'); d.className = 'proj';
        // [zápis 47] nahrává se / čeká na připojení / nahráno; z jiného zařízení: v cloudu / ještě se nahrává
        const lost = me && p.where === 'oboje' && cloudRows && !p.inCloud && !pend.has(p.id);
        const badge = !me ? '' : p.where === 'cloud' ? (p.listOk ? '<span class="tag cloud" data-icon="cloud" title="Jen v cloudu – otevřením se stáhne">v cloudu</span>'
            : '<span class="tag" data-icon="cloud-up" title="List se ještě nahrává ze zařízení, kde projekt vznikl">nahrává se z jiného zařízení</span>')
          : p.where === 'mistni' ? '<span class="tag local" title="Jen v tomto zařízení">jen zde</span>'
          : pend.has(p.id) ? (cs.online ? '<span class="tag warn" data-icon="cloud-up" title="Nahrává se do cloudu – nechte appku otevřenou">nahrává se</span>'
            : '<span class="tag bad" data-icon="cloud-off" title="Bez internetu – nahraje se po připojení">čeká na připojení</span>')
          : lost ? '<span class="tag local" title="V cloudu není (nenahrál se, nebo byl smazán na jiném zařízení)">není v cloudu</span>'
          : (p.inCloud ? '<span class="tag ok" data-icon="cloud-check" title="Uloženo v účtu – otevře se i na jiném zařízení">nahráno</span>' : '<span class="tag" data-icon="cloud-up" title="Čeká na nahrání">čeká</span>');
        d.innerHTML = `<img src="${esc(p.thumb || '')}" alt=""><div class="meta"><b>${esc(p.name)}</b><span class="muted small">${new Date(p.updated).toLocaleString('cs-CZ')}${p.reading ? ' · čtení nedokončeno' : p.hasAi ? ` · ${p.warnings ?? '?'} upozornění` : ' · nepřečteno'} ${badge}</span></div>` +
          (me && (p.where === 'mistni' || lost) ? '<button class="up" data-icon="cloud-up" title="Nahrát do účtu" aria-label="Nahrát do účtu"></button>' : '') + '<button class="del" data-icon="trash" title="Smazat projekt" aria-label="Smazat projekt"></button>';
        d.addEventListener('click', () => (p.where === 'cloud' ? openCloudProject(p.id) : openProject(p.id)));
        const up = d.querySelector('.up');
        if (up) up.addEventListener('click', async (e) => {
          e.stopPropagation();
          try { const full = await Store.get(p.id); if (full && (!full.owner || full.owner === me) && Cloud.adopt(full)) { await Store.put(full); toast('Projekt se nahrává do účtu.'); renderProjects(); } }
          catch (err) { error(err, 'nahrání do účtu'); }
        });
        d.querySelector('.del').addEventListener('click', async (e) => {
          e.stopPropagation();
          const where = p.where === 'mistni' ? 'z tohoto zařízení' : p.where === 'cloud' ? 'z cloudu (účtu)' : 'z tohoto zařízení i z cloudu (účtu)';
          if (!confirm(`Smazat projekt „${p.name}“ ${where}? Nejde vrátit.`)) return;
          if (p.where !== 'mistni' && me) { op('smazani_projektu', `smazán projekt „${p.name}“`, { nazev: p.name }, p.id); Cloud.deleteProject(p.id); }
          if (p.where !== 'cloud') await Store.del(p.id);
          if (project && project.id === p.id) project = null;
          renderProjects();
        });
        el.appendChild(d);
      }
    };
    draw(null);
    if (me && Cloud.ready) {
      let rows = null;
      try { rows = await Cloud.listProjects(); draw(rows); }
      catch (e) { draw(null, (Cloud._debug.classify(e).net ? 'bez spojení' : e.message)); }
      // [zápis 47] vlastní projekt, jehož list v cloudu chybí (a nic nečeká ve frontě) → nahrát znovu
      if (rows && my === renderSeq) {
        let n = 0;
        for (const lp of list.filter(x => x.owner === me)) {
          const row = rows.find(r => r.id === lp.id);
          if (!row || row.list_ok) continue;
          try { const full = await Store.get(lp.id); if (full && Cloud.resync(full, row)) { await Store.put(full); if (project && project.id === full.id) project.cloudSheet = full.cloudSheet; n++; } }
          catch (e) { ErrLog.add('cloud – opětovné nahrání listu', e, { project: lp.id }); }
        }
        if (n) { toast(n === 1 ? 'List projektu v cloudu chyběl – nahrává se znovu.' : `Listy ${n} projektů v cloudu chyběly – nahrávají se znovu.`); setTimeout(renderProjects, 300); }
      }
    }
  }

  /** projekt jen v cloudu → stáhnout do zařízení a otevřít */
  async function openCloudProject(id) {
    try {
      busy('Stahuji projekt z cloudu…');
      const p = await Cloud.fetchProject(id, (t) => { $('busyText').textContent = t; });
      await Store.put(p);
      op('stazeni_projektu', `projekt „${p.name}“ stažen z cloudu do zařízení`, { velikost: p.sheetPng.size }, p.id);
      return await openProject(p.id);
    } catch (e) {
      if (e && e.notUploaded) { idle(); toast(e.message, 9000); return; }     // [zápis 47] list ještě není v cloudu – není to chyba
      error(e, 'stažení z cloudu', /Object not found|not found/i.test(e.message) ? 'List se ještě nahrává z původního zařízení – zkuste to za chvíli' : 'Projekt z cloudu se nepodařilo stáhnout');
    }
  }

  /* ---------------- účet ---------------- */
  let regMode = false;
  let lastPristup = null;   // předchozí stav přístupu → hláška „odemčeno“ po zaplacení
  let payData = null;       // {user, vs, castka, iban, cislo_uctu, zprava} z Cloud.zalozitPlatbu
  let payBusy = false;
  const czk = (n) => `${Number(n || 0).toLocaleString('cs-CZ', { maximumFractionDigits: 2 })} Kč`;
  /** bez přihlášení (nebo bez zaplaceného přístupu) je appka zamčená: obrazovka účtu překryje vše, ostatní je inert */
  function setLocked(on) {
    document.body.classList.toggle('locked', on);
    for (const el of document.querySelectorAll('.screen:not(#scr-account), .tabbar, #cloudChip')) el.inert = on;
    $('scr-account').setAttribute('aria-modal', on ? 'true' : 'false');
  }
  function renderAccount(stt) {
    if (typeof Cloud === 'undefined') return;
    const s = stt || Cloud.status();
    const chip = $('cloudChip');
    const wasLocked = document.body.classList.contains('locked');
    const unpaid = !!s.user && s.pristup === false;          // přihlášen, ale nezaplaceno → zamčeno (data hlídá i RLS)
    const locked = !s.user || unpaid;
    setLocked(locked);
    if (!s.user && !wasLocked && s.expired) toast('Přihlášení vypršelo – přihlaste se znovu. Rozpracovaná práce zůstává.', 8000);
    if (s.user && lastPristup === false && s.pristup === true) toast('Platba přijata – appka je odemčená. Děkujeme!', 8000);
    lastPristup = s.user ? s.pristup : null;
    if (!locked && wasLocked) { if (document.querySelector('#scr-account.active')) show('home'); else if (document.querySelector('#scr-home.active')) renderProjects(); }
    $('acctTitle').textContent = !s.user ? 'Přihlášení' : unpaid ? 'Aktivace účtu' : 'Účet';
    $('acctWait').hidden = s.inited;
    $('acctNoCloud').hidden = !s.inited || s.configured;
    $('acctOut').hidden = !s.inited || !s.configured || !!s.user;
    $('acctIn').hidden = !s.user || unpaid;
    $('acctPay').hidden = !unpaid;
    $('btnRegister').hidden = !s.registrace;
    $('btnAskAccess').hidden = regMode || s.registrace;      // s veřejnou registrací se o přístup nežádá
    const trvaly = !!(s.pristupInfo && s.pristupInfo.trvaly);
    $('delAcctBox').hidden = !(s.fake || (s.registrace && !trvaly));     // společný účet (trvalý přístup) se z appky mazat nedá
    $('acctIntro').textContent = s.expired ? `Přihlášení účtu ${s.expired} vypršelo. Přihlaste se znovu – rozpracovaná práce i hotová čtení zůstávají v tomto zařízení a po přihlášení se dopíšou do cloudu.`
      : s.registrace ? 'Přihlaste se e-mailem a heslem, nebo si založte nový účet. Každý sken, čtení, oprava i export se ukládá do cloudu a projekty otevřete i v jiném zařízení.'
      : 'Appka je jen pro přihlášené. Přihlaste se společným účtem – každý sken, čtení, oprava i export se pak ukládá do cloudu a projekty otevřete i v jiném zařízení.';
    $('acctIntro').className = 'small ' + (s.expired ? 'bad' : 'muted');
    chip.hidden = locked;
    if (unpaid) renderPay(s);
    if (locked) { $('acctBar').hidden = true; return; }
    let txt, cls, ico;
    if (s.authExpired) { txt = 'přihlásit znovu'; cls = 'bad'; ico = 'user'; }
    // [zápis 47] nahrává se / čeká na připojení / nahráno
    else if (!s.online && s.pending) { txt = `čeká na připojení (${s.pending})`; cls = 'bad'; ico = 'cloud-off'; }
    else if (s.uploading) { txt = `nahrává se ${Math.round(100 * s.uploading.loaded / Math.max(1, s.uploading.total))} %`; cls = 'warn'; ico = 'cloud-up'; }
    else if (s.pending) { txt = `nahrává se (${s.pending})`; cls = 'warn'; ico = 'cloud-up'; }
    else { txt = 'nahráno'; cls = 'ok'; ico = 'cloud-check'; }
    chip.textContent = txt; chip.className = 'chip cloudchip ' + cls; chip.dataset.icon = ico;
    chip.title = `Účet ${s.user.jmeno}` + (s.lastError ? ` – poslední chyba: ${s.lastError}` : '');
    const bar = $('acctBar');
    bar.hidden = false;
    bar.innerHTML = `<span data-icon="${s.pending ? 'cloud-up' : 'cloud-check'}"><span><b>${esc(s.user.jmeno)}</b> · ${s.pending ? `čeká na nahrání: ${s.pending}${s.online ? '' : ' (offline)'}` : 'vše uloženo v cloudu'}</span></span><button class="btn small" data-icon="user" data-go-acct>Účet</button>`;
    bar.querySelector('[data-go-acct]').onclick = () => show('account');
    if (s.user) {
      $('acctName').textContent = s.user.jmeno + (s.fake ? ' (testovací cloud)' : '');
      const parts = [];
      parts.push(s.online ? 'Připojeno.' : 'Offline – změny se ukládají do fronty a odešlou se po připojení.');
      parts.push(s.pending ? `Čeká na odeslání: ${s.pending}.` : 'Vše je uložené v cloudu.');
      if (s.uploading) parts.push(`Nahrávám ${s.uploading.name}: ${(s.uploading.loaded / 1e6).toFixed(1)} / ${(s.uploading.total / 1e6).toFixed(1)} MB.`);
      if (s.lastSync) parts.push(`Poslední synchronizace ${new Date(s.lastSync).toLocaleTimeString('cs-CZ')}.`);
      if (s.lastError && s.pending) parts.push(`Poslední chyba: ${s.lastError} (zkusím znovu).`);
      $('syncInfo').textContent = parts.join(' ');
      const pr = $('syncProg'); pr.hidden = !s.uploading; if (s.uploading) pr.value = s.uploading.loaded / Math.max(1, s.uploading.total);
      const pi = s.pristupInfo;
      const paid = $('acctPaid');
      paid.hidden = !pi || pi.bezPlateb;
      if (pi && !pi.bezPlateb) {
        paid.textContent = pi.trvaly ? 'Přístup: trvalý, zdarma.'
          : pi.spravce && !pi.zaplaceno_at ? 'Přístup: správce.'
          : `Přístup zaplacen ${pi.zaplaceno_at ? new Date(pi.zaplaceno_at).toLocaleDateString('cs-CZ') : ''}${pi.platba && pi.platba.stav === 'zaplaceno' ? ` (VS ${pi.platba.vs}, ${czk(pi.platba.castka)})` : ''}`
            + (pi.platnost_do ? `, platí do ${new Date(pi.platnost_do).toLocaleDateString('cs-CZ')}.` : ', platí natrvalo.')
            + (pi.doklad !== 'faktura' ? ' Tento řádek slouží jako potvrzení o platbě.'
              : (pi.doklady || []).length ? ' Faktura je níže.' : pi.zaplaceno_at ? ' Fakturu vystavíme a objeví se tu.' : '');
      }
      renderDoklady(pi && !pi.bezPlateb ? pi.doklady || [] : []);
      $('adminBox').hidden = !s.spravce;
    }
  }

  /* ---------------- doklady (faktury) po zaplacení (zápis 43) ---------------- */
  let dokladKey = '';
  function renderDoklady(list) {
    const ol = $('dokladList'), key = list.map(d => d.id).join();
    ol.hidden = !list.length;
    if (key === dokladKey) return;
    dokladKey = key; ol.innerHTML = '';
    for (const d of list) {
      const li = document.createElement('li');
      li.innerHTML = `<span><b>Faktura ${esc(d.cislo)}</b> <span class="muted small">${esc(new Date(d.vystaveno).toLocaleDateString('cs-CZ'))}</span></span>
        <span class="row"><button class="btn small" data-icon="download" data-dl>Stáhnout PDF</button>
        <button class="btn small" data-icon="cloud-up" data-mail>Poslat e-mailem</button>
        ${navigator.canShare ? '<button class="btn small" data-icon="share" data-share>Sdílet</button>' : ''}</span>`;
      li.querySelector('[data-dl]').onclick = async () => {
        busy('Připravuji fakturu…');
        try { const f = await Cloud.dokladPdf(d.id); idle(); Img.download(f, f.name); }
        catch (e) { error(e, 'faktura PDF', 'Fakturu se nepodařilo připravit'); }
      };
      li.querySelector('[data-mail]').onclick = async () => {
        busy('Posílám fakturu…');
        try { const r = await Cloud.poslatDoklad(d.id); idle(); toast(`Faktura ${d.cislo} odeslána${r && r.komu ? ' na ' + r.komu : ''}.`); }
        catch (e) { idle(); toast(e.message); }
      };
      const sh = li.querySelector('[data-share]');
      if (sh) sh.onclick = async () => {
        try {
          const f = await Cloud.dokladPdf(d.id);
          if (!navigator.canShare({ files: [f] })) { Img.download(f, f.name); return; }
          await navigator.share({ files: [f], title: `Faktura ${d.cislo}` });
        } catch (e) { if (e && e.name !== 'AbortError') toast('Sdílet nejde – fakturu si stáhněte.'); }
      };
      ol.appendChild(li);
    }
  }

  /* ---------------- platba (zápis 43) ---------------- */
  let qrLoad = null;
  /** QR kód dodává js/platba_qr.js (PlatbaQR.zobraz); když ještě není, zůstane zástupný blok s údaji */
  function ensureQR() {
    if (window.PlatbaQR) return Promise.resolve(true);
    // knihovna QR (MIT) musí být načtená před js/platba_qr.js – obojí dodává session „QR platba“
    const load = (src) => new Promise((res) => {
      const sc = document.createElement('script');
      sc.src = src; sc.onload = () => res(true); sc.onerror = () => { sc.remove(); res(false); };
      document.head.appendChild(sc);
    });
    return qrLoad || (qrLoad = (async () => (await load('js/lib/qrcode-generator.js')) && (await load('js/platba_qr.js')) && !!window.PlatbaQR)());
  }
  function renderPay(s) {
    const pi = s.pristupInfo || {};
    const cena = pi.cena != null ? czk(pi.cena) : '';
    $('payIntro').innerHTML = `Účet <b>${esc(s.user.jmeno)}</b> je založený. Celou appku odemkne ${pi.platnost_dni ? `platba ${esc(cena)} (platí ${pi.platnost_dni} dní)` : `jednorázová platba ${esc(cena)}`}.`;
    const ceka = s.platba && s.platba.stav === 'ceka';
    $('btnPayStart').hidden = !!(payData && payData.user === s.user.id);
    $('btnPayStart').textContent = cena ? `Zaplatit ${cena}` : 'Zaplatit';
    $('btnPayCheck').hidden = !ceka;
    if (ceka && !(payData && payData.user === s.user.id) && !payBusy) startPay(true);     // čekající platba z dřívějška → hned ukázat údaje
    if (!(payData && payData.user === s.user.id)) $('payBox').hidden = true;
  }
  async function startPay(auto) {
    if (payBusy) return;
    payBusy = true;
    const msg = $('payMsg');
    if (!auto) { msg.textContent = 'Připravuji platbu…'; msg.className = 'small'; }
    $('btnPayStart').disabled = true;
    try {
      const r = await Cloud.zalozitPlatbu();
      payData = { ...r, user: Cloud.user && Cloud.user.id };
      msg.textContent = 'Zaplaťte převodem – nejrychleji naskenováním QR kódu v bankovní aplikaci. Na variabilním symbolu záleží.';
      msg.className = 'small';
      await drawPay();
    } catch (e) { msg.textContent = e.message; msg.className = 'small bad'; }
    finally { payBusy = false; $('btnPayStart').disabled = false; renderAccount(); }
  }
  async function drawPay() {
    const box = $('payBox');
    if (!payData) { box.hidden = true; return; }
    box.hidden = false;
    const d = payData;
    const iban = String(d.iban || '').replace(/(.{4})/g, '$1 ').trim();
    box.innerHTML = `<div id="payQr" class="payqr"></div>
      <dl class="payrows">
        ${d.cislo_uctu ? `<div><dt>Číslo účtu</dt><dd><b>${esc(d.cislo_uctu)}</b></dd></div>` : ''}
        <div><dt>IBAN</dt><dd>${esc(iban)}</dd></div>
        <div><dt>Částka</dt><dd><b>${esc(czk(d.castka))}</b></dd></div>
        <div><dt>Variabilní symbol</dt><dd><b>${esc(d.vs)}</b> <button type="button" class="btn small" data-copy="${esc(d.vs)}" data-icon="copy">Kopírovat</button></dd></div>
        <div><dt>Zpráva pro příjemce</dt><dd>${esc(d.zprava || '')}</dd></div>
      </dl>`;
    for (const b of box.querySelectorAll('[data-copy]')) b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copy); toast('Zkopírováno.'); } catch (e) { toast('Kopírování nejde – opište údaj ručně.'); } };
    const qr = box.querySelector('#payQr');
    if (await ensureQR()) {
      try { window.PlatbaQR.zobraz(qr, { iban: d.iban, castka: d.castka, vs: d.vs, zprava: d.zprava }); }
      catch (e) { ErrLog.add('platba – QR', e); qr.hidden = true; }
    } else {
      qr.className = 'payqr none';
      qr.textContent = 'QR kód tu zatím není – zadejte platbu ručně podle údajů níže.';
    }
  }
  function setRegMode(on) {
    regMode = on;
    $('loginPass2Row').hidden = !on;
    $('loginPass').autocomplete = on ? 'new-password' : 'current-password';
    $('btnLogin').textContent = on ? 'Založit účet' : 'Přihlásit';
    $('btnRegister').textContent = on ? 'Zpět na přihlášení' : 'Nový účet';
    $('loginNameLbl').textContent = on ? 'E-mail' : 'E-mail nebo jméno';
    $('loginName').autocomplete = on ? 'email' : 'username';
    $('loginPass').minLength = on ? 8 : 6; $('loginPass2').minLength = on ? 8 : 6;
    $('btnAskAccess').hidden = on || Cloud.status().registrace;      // s registrací už žádost o přístup není potřeba
    $('loginMsg').textContent = on ? 'Nový účet: zadejte svůj e-mail a heslo (aspoň 8 znaků). Přijde vám e-mail s odkazem na potvrzení. Používání appky je placené – po potvrzení e-mailu zaplatíte převodem a appka se sama odemkne.' : '';
    $('loginMsg').className = 'small';
    $('btnResend').hidden = true;
  }
  function bindAccount() {
    if (typeof Cloud === 'undefined') return;
    Cloud.subscribe((s) => { renderAccount(s); });
    $('cloudChip').addEventListener('click', () => show('account'));
    // [zápis 47] stav nahrávání projektů v seznamu sledovat průběžně (jen při změně a na obrazovce Projekty)
    let pendKey = '', pendT = null;
    Cloud.subscribe((s) => {
      const k = (s.online ? '1' : '0') + (s.pendingProjects || []).join(',');
      if (k === pendKey) return;
      pendKey = k; clearTimeout(pendT);
      pendT = setTimeout(() => { if (document.querySelector('#scr-home.active')) renderProjects(); }, 800);
    });
    $('btnRegister').addEventListener('click', () => setRegMode(!regMode));
    let askOpened = 0;
    const askShow = (on) => { $('loginForm').hidden = on; $('askForm').hidden = !on; if (on) { askOpened = Date.now(); $('askMsg').textContent = ''; $('askName').focus(); } };
    $('btnAskAccess').addEventListener('click', () => askShow(true));
    $('btnAskBack').addEventListener('click', () => askShow(false));
    $('askForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const msg = $('askMsg');
      const done = () => { $('askForm').reset(); askShow(false); $('loginMsg').textContent = 'Žádost odeslána. Majitel appky se vám ozve.'; $('loginMsg').className = 'small ok'; };
      if ($('askWeb').value || Date.now() - askOpened < 3000) return done();     // robot: tvářit se, že prošlo
      msg.textContent = 'Odesílám…'; msg.className = 'small'; $('btnAskSend').disabled = true;
      try { await Cloud.requestAccess({ jmeno: $('askName').value, kontakt: $('askContact').value, pozadovane: $('askUser').value, duvod: $('askReason').value }); done(); }
      catch (err) { msg.textContent = err.message; msg.className = 'small bad'; }
      finally { $('btnAskSend').disabled = false; }
    });
    $('loginForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = $('loginName').value, pass = $('loginPass').value;
      const msg = $('loginMsg');
      if (regMode && pass !== $('loginPass2').value) { msg.textContent = 'Hesla se neshodují.'; msg.className = 'small bad'; return; }
      msg.textContent = regMode ? 'Zakládám účet…' : 'Přihlašuji…'; msg.className = 'small';
      $('btnLogin').disabled = true;
      const wasReg = regMode;
      try {
        const u = wasReg ? await Cloud.register(name, pass) : await Cloud.login(name, pass);
        $('loginPass').value = ''; $('loginPass2').value = ''; setRegMode(false);
        if (u.needsConfirm) {
          $('loginName').value = u.email;
          msg.textContent = `Účet je založený. Na ${u.email} jsme poslali e-mail s odkazem – klikněte na něj (zkontrolujte i spam) a pak se tu přihlaste e-mailem a heslem.`;
          msg.className = 'small ok'; $('btnResend').hidden = false;
          return;
        }
        toast(wasReg ? `Účet ${u.jmeno} založen.` : `Přihlášen(a) jako ${u.jmeno}.`);
        if (project && project.owner && project.owner !== u.id) project = null;    // jiný účet → jeho projekt zavřít
        else if (project && project.owner === u.id) cloud(C => C.saveProject(project));   // po vypršení dopsat, co vzniklo mezitím
        if (document.querySelector('#scr-account.active')) show('home');
      } catch (err) { msg.textContent = err.message; msg.className = 'small bad'; $('btnResend').hidden = !/nen[ií] potvrzen/.test(err.message); }
      finally { $('btnLogin').disabled = false; }
    });
    $('btnResend').addEventListener('click', async () => {
      const msg = $('loginMsg');
      try { await Cloud.resendConfirm($('loginName').value); msg.textContent = 'Potvrzovací e-mail jsme poslali znovu.'; msg.className = 'small ok'; }
      catch (err) { msg.textContent = err.message; msg.className = 'small bad'; }
    });
    $('btnPayStart').addEventListener('click', () => startPay(false));
    $('btnPayCheck').addEventListener('click', async () => {
      const msg = $('payMsg'); msg.textContent = 'Kontroluji platbu…'; msg.className = 'small';
      const ok = await Cloud.refreshAccess();
      if (ok === false) { msg.textContent = 'Platba zatím nedorazila. Převod mezi bankami může trvat i do druhého pracovního dne; appka to hlídá sama.'; msg.className = 'small'; }
      else if (ok == null) { msg.textContent = 'Teď to nejde ověřit (bez spojení). Zkusím to znovu sám.'; msg.className = 'small bad'; }
    });
    $('btnPayLogout').addEventListener('click', async () => {
      busy('Odhlašuji…');
      try { await Cloud.logout(); } catch (e) { ErrLog.add('cloud – odhlášení', e); }
      payData = null; idle(); renderAccount();
    });
    $('btnAdminLoad').addEventListener('click', loadAdmin);
    $('fakBox').addEventListener('toggle', () => {
      const f = ($('fakBox').open && (Cloud.status().pristupInfo || {}).fakturacni) || null;
      if (f) { $('fakJmeno').value = f.jmeno || ''; $('fakAdresa').value = f.adresa || ''; $('fakIco').value = f.ico || ''; $('fakDic').value = f.dic || ''; }
    });
    $('btnFakSave').addEventListener('click', async () => {
      const msg = $('payMsg');
      try {
        await Cloud.nastavFakturacni({ jmeno: $('fakJmeno').value, adresa: $('fakAdresa').value, ico: $('fakIco').value.replace(/\s+/g, ''), dic: $('fakDic').value.replace(/\s+/g, '') });
        msg.textContent = 'Fakturační údaje uložené.'; msg.className = 'small ok';
      } catch (e) { msg.textContent = e.message; msg.className = 'small bad'; }
    });
    $('btnLogout').addEventListener('click', async () => {
      const s = Cloud.status();
      let loose = 0; try { loose = (await Store.list()).filter(p => !p.owner).length; } catch (e) { /* nic */ }
      const warn = ['Po odhlášení půjde appka používat až po novém přihlášení.',
        'Projekty v tomto zařízení zůstanou uložené (nic se nemaže) a po přihlášení se znovu zobrazí.'];
      if (s.pending) warn.push(`Ještě se neodeslalo ${s.pending} změn${s.online ? '' : ' (jste offline)'} – odešlou se po dalším přihlášení.`);
      if (loose) warn.push(`${loose} projekt(ů) je jen v tomto zařízení a není v účtu – zálohu udělá „Nahrát do účtu“.`);
      if (!confirm(warn.join('\n\n') + '\n\nOdhlásit?')) return;
      busy('Odhlašuji…');
      try { await Cloud.logout(); } catch (e) { ErrLog.add('cloud – odhlášení', e); }
      if (project && project.owner) project = null;
      idle(); show('home'); renderAccount();
    });
    $('btnSyncNow').addEventListener('click', () => { Cloud.kick(); toast('Synchronizuji…'); });
    $('btnHistory').addEventListener('click', async () => {
      const ol = $('histList');
      if (!ol.hidden) { ol.hidden = true; return; }
      ol.hidden = false; ol.innerHTML = '<li class="muted">Načítám…</li>';
      try {
        const rows = await Cloud.history(null, 100);
        ol.innerHTML = rows.length ? '' : '<li class="muted">Zatím žádné operace.</li>';
        for (const r of rows) {
          const li = document.createElement('li');
          li.innerHTML = `<span class="muted small">${new Date(r.kdy).toLocaleString('cs-CZ')}</span> <b>${esc(r.typ)}</b> ${esc(r.popis || '')}`;
          ol.appendChild(li);
        }
      } catch (e) { ol.innerHTML = `<li class="bad">Historii nejde načíst: ${esc(e.message)}</li>`; }
    });
    $('btnDelAcct').addEventListener('click', async () => {
      const u = Cloud.user; if (!u) return;
      if (!confirm(`Smazat účet „${u.jmeno}“ a VŠECHNA jeho data v cloudu? Nejde vrátit.`)) return;
      if (prompt(`Pro potvrzení napište jméno účtu (${u.jmeno}):`) !== u.jmeno) return toast('Smazání zrušeno.');
      busy('Mažu účet a data…');
      try { await Cloud.deleteAccount(); project = null; idle(); toast('Účet smazán.'); show('home'); renderAccount(); }
      catch (e) { error(e, 'smazání účtu', 'Účet se nepodařilo smazat'); }
    });
  }

  /** správce: seznam čekajících plateb s ručním potvrzením (záloha za automatické ověření z banky) */
  async function loadAdmin() {
    const ol = $('adminList');
    ol.innerHTML = '<li class="muted">Načítám…</li>';
    try {
      const rows = await Cloud.cekajiciPlatby();
      ol.innerHTML = rows.length ? '' : '<li class="muted">Žádné čekající platby.</li>';
      for (const r of rows) {
        const li = document.createElement('li');
        li.innerHTML = `<span><b>VS ${esc(r.vs)}</b> · ${esc(czk(r.castka))} · ${esc(r.email || r.jmeno || '?')} <span class="muted small">${new Date(r.vytvoreno).toLocaleString('cs-CZ')}</span></span>
          <button class="btn small primary" data-pay="${esc(r.id)}">Potvrdit platbu</button>`;
        li.querySelector('[data-pay]').onclick = async () => {
          if (!confirm(`Opravdu přišlo ${czk(r.castka)} s VS ${r.vs} (${r.email || r.jmeno})? Účet se tím odemkne.`)) return;
          try { await Cloud.potvrditPlatbu(r.id); toast(`Platba VS ${r.vs} potvrzena.`); loadAdmin(); }
          catch (e) { error(e, 'potvrzení platby', 'Platbu se nepodařilo potvrdit'); }
        };
        ol.appendChild(li);
      }
    } catch (e) { ol.innerHTML = `<li class="bad">Platby nejde načíst: ${esc(e.message)}</li>`; }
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
      resetOriginals();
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
      resetOriginals();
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
    $('btnRead').addEventListener('click', () => readDrawing());
    $('btnRecalc').addEventListener('click', recalc);
    $('busyCancel').addEventListener('click', () => abortCtl && abortCtl.abort());
    $('projName').addEventListener('change', (e) => { if (project) { const old = project.name; project.name = e.target.value.trim() || project.name; op('prejmenovani', `„${old}“ → „${project.name}“`, { puvodni: old, nove: project.name }); lastExport = null; saveProject(); } });
    for (const b of document.querySelectorAll('#revTabs button')) b.addEventListener('click', () => {
      for (const x of document.querySelectorAll('#revTabs button')) x.classList.toggle('on', x === b);
      for (const p of document.querySelectorAll('.tabpane')) p.classList.toggle('on', p.dataset.pane === b.dataset.tab);
    });
    $('btnShare').addEventListener('click', share);
    $('btnDlDxf').addEventListener('click', () => dl('dxf'));
    $('btnDlModel').addEventListener('click', () => dl('model'));
    $('btnDlPng').addEventListener('click', () => dl('png'));
    $('btnDlZip').addEventListener('click', () => dl('zip'));
    $('expImage').addEventListener('change', (e) => setExportOpt('image', e.target.value));
    $('expPack').addEventListener('change', (e) => setExportOpt('pack', e.target.value));
    $('expPdf').addEventListener('change', (e) => setExportOpt('pdf', e.target.checked));
    $('btnPdf').addEventListener('click', pdfPrint);
    $('btnLink').addEventListener('click', makeLink);
    $('btnLinkShare').addEventListener('click', shareLinkNow);
    $('btnLinkCopy').addEventListener('click', copyLink);
    $('btnDlTxt').addEventListener('click', () => dl('txt'));
    $('btnBackup').addEventListener('click', backup);
    $('btnPodklad').addEventListener('click', podklad);
    $('btnSkenPdf').addEventListener('click', () => skenDl('pdf'));
    $('btnSkenPng').addEventListener('click', () => skenDl('img'));
    $('btnSkenShare').addEventListener('click', skenShare);
    $('btnSkenRev').addEventListener('click', () => skenDl('pdf'));
    $('btnBalikCC').addEventListener('click', balikCC);
    $('btnImportCC').addEventListener('click', () => { if (!project) return toast('Nejdřív otevřete projekt.'); $('fileCC').value = ''; $('fileCC').click(); });
    $('fileCC').addEventListener('change', (e) => { const f = e.target.files && e.target.files[0]; if (f) importCC(f); });
    $('btnUncGo').addEventListener('click', () => { show('review'); const b = document.querySelector('#revTabs button[data-tab="unc"]'); if (b) b.click(); });
    $('btnUncAck').addEventListener('click', () => { if (!project) return; project.uncAck = true; op('potvrzeni', `export bez potvrzení ${uncLeft()} nejistých míst`, {}); saveProject(); renderExport(); prepareExport(); });

    // nastavení
    const bindSet = (id, key, prop = 'value') => {
      const el = $(id); el[prop] = settings[key];
      el.addEventListener('change', () => { settings[key] = prop === 'checked' ? el.checked : el.value.trim(); saveSettings(); });
    };
    bindSet('setKey', 'apiKey'); bindSet('setModel', 'model'); bindSet('setEffort', 'effort'); bindSet('setTiles', 'tiles'); bindSet('setDepth', 'depth'); bindSet('setTest', 'testMode', 'checked'); bindSet('setVector', 'vector');
    if ($('setSaving')) bindSet('setSaving', 'saving');
    if ($('setBatch')) bindSet('setBatch', 'batch');
    estimateFn = () => {
      const sh = project ? project.sheet : { w: 4961, h: 3508, dpi: 300 };       // bez projektu: A3 při 300 DPI
      $('estInfo').textContent = `Odhad pro ${project ? 'otevřený výkres' : 'list A3'}: ${popisOdhadu(AI.estimate(sh, readCfg(settings)))}.` +
        `${settings.saving !== 'off' ? ' Prázdná místa listu se neposílají, takže skutečná cena bývá nižší.' : ''}`;
    };
    // [první použití] upozornění po dočtení, průvodce, vývojářský režim
    $('setNotify').addEventListener('change', (e) => { settings.notify = e.target.checked; saveSettings(); if (settings.notify) askNotify(); else renderNotify(); });
    renderNotify();
    // styl kanceláře: nahrát (ověří jádro), odebrat
    const renderStyl = (info) => {
      const s = loadStyl();
      $('btnStylDel').hidden = !s;
      if (!s) { $('stylInfo').textContent = 'Nenahraný – výkresy mají standardní hladiny appky.'; return; }
      const zdroj = (s.zdroj || []).slice(0, 2).join(', ');
      const n = s.pocet_vykresu || (s.zdroj || []).length || 1;
      let t = `Nahraný (z ${n} ${n === 1 ? 'výkresu' : 'výkresů'}${zdroj ? ', ' + zdroj : ''}).`;
      if (info) t += ` Hladiny: ${Object.entries(info.mapovani || {}).slice(0, 4).map(([a, b]) => a + ' → ' + b).join(', ')}${Object.keys(info.mapovani || {}).length > 4 ? ` a ${Object.keys(info.mapovani).length - 4} dalších` : ''}. Kóty ${info.koty || 'standardní'} (podle měřítka výkresu), písmo ${info.pismo || 'standardní'}.`;
      $('stylInfo').textContent = t;
    };
    $('inStyl').addEventListener('change', async (e) => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f) return;
      let data;
      try { data = JSON.parse(await f.text()); } catch (err) { return toast('Soubor není platný JSON.', 5000); }
      if (!data || data.format !== 'vykresy-styl-kancelare') return toast('Tohle není styl kanceláře (styl_kancelare.json z uceni.py styl).', 6000);
      let info = null;
      try { info = await PY.call('styl_info', { styl: data }); } catch (err) { return toast('Styl nejde použít: ' + (err.message || err), 7000); }
      try { localStorage.setItem(STYL_KEY, JSON.stringify(info.kompaktni || data)); } catch (err) { return toast('Styl se nevešel do úložiště zařízení.', 6000); }
      localStorage.setItem(STYL_KEY + '.info', JSON.stringify({ ...info, kompaktni: undefined }));
      renderStyl(info); toast('Styl kanceláře nahraný – použije se při exportu.');
    });
    $('btnStylDel').addEventListener('click', () => { localStorage.removeItem(STYL_KEY); localStorage.removeItem(STYL_KEY + '.info'); renderStyl(); toast('Styl kanceláře odebraný.'); });
    renderStyl((() => { try { return JSON.parse(localStorage.getItem(STYL_KEY + '.info') || 'null'); } catch (e) { return null; } })());
    // [zápis 45] instalační soubor MCP pro Claude Code: plná verze (se stylem kanceláře) jen pro účet s přístupem
    const MCP_OBECNE = 'Obecná verze: celá instalace, zkušenosti a učení. Styl kanceláře (hladiny, kóty, písmo) je jen pro zaplacené účty.';
    const renderMcp = () => { if (!$('mcpInfo').dataset.hotovo) $('mcpInfo').textContent = typeof Cloud !== 'undefined' && Cloud.user ? 'Se zaplaceným účtem se stáhne plná verze se stylem kanceláře.' : MCP_OBECNE; };
    $('btnMcpSoubor').addEventListener('click', async () => {
      const btn = $('btnMcpSoubor'); btn.disabled = true;
      const say = (t) => { $('mcpInfo').textContent = t; $('mcpInfo').dataset.hotovo = '1'; };
      try {
        let r = { url: null, duvod: 'ucet' };
        if (typeof Cloud !== 'undefined' && Cloud.user) { say('Ověřuji přístup…'); r = await Cloud.mcpSouborUrl(); }
        if (r.url) {
          try {
            const res = await fetch(r.url, { cache: 'no-store' });
            if (!res.ok) throw new Error('HTTP ' + res.status);
            const b = await res.blob();
            Img.download(new File([b], 'NASTAVENI_AUTOCAD_MCP.md', { type: 'text/markdown' }), 'NASTAVENI_AUTOCAD_MCP.md');
            op('mcp_soubor', 'stažen instalační soubor MCP (plná verze)', { verze: 'plna', velikost: b.size }, null);
            say('Stažena plná verze se stylem kanceláře. Přetáhněte ji do Claude Code a napište „postupuj podle tohoto souboru“.');
            return;
          } catch (e) { ErrLog.add('mcp soubor – plná verze', e); r = { url: null, duvod: 'sit' }; }
        }
        const res = await fetch('autocad/NASTAVENI_AUTOCAD_MCP_obecne.md');        // z cache service workeru i offline
        if (!res.ok) throw new Error('soubor nejde načíst (HTTP ' + res.status + ')');
        const b = await res.blob();
        Img.download(new File([b], 'NASTAVENI_AUTOCAD_MCP.md', { type: 'text/markdown' }), 'NASTAVENI_AUTOCAD_MCP.md');
        op('mcp_soubor', 'stažen instalační soubor MCP (obecná verze)', { verze: 'obecna', duvod: r.duvod, velikost: b.size }, null);
        const proc = { ucet: 'Styl kanceláře je pro zaplacené účty – po přihlášení se stáhne plná verze.',
          pristup: 'Styl kanceláře je pro zaplacené účty – tento účet ho zatím nemá.',
          offline: 'Bez internetu jde jen obecná verze – plnou se stylem kanceláře stáhnete po připojení.',
          sit: 'Plnou verzi se teď nepodařilo stáhnout (spojení) – zkuste to znovu později.' }[r.duvod] || '';
        say(`Stažena obecná verze (bez stylu kanceláře). ${proc} Přetáhněte ji do Claude Code a napište „postupuj podle tohoto souboru“.`);
      } catch (e) {
        ErrLog.add('mcp soubor', e); say('Soubor se nepodařilo stáhnout: ' + (e.message || e));
      } finally { btn.disabled = false; }
    });
    renderMcp();
    if (typeof Cloud !== 'undefined') Cloud.subscribe(renderMcp);
    $('setTest').addEventListener('change', renderDev);
    $('setDiag').addEventListener('change', renderDev);
    const howTo = () => { if (typeof Pruvodce !== 'undefined') Pruvodce.open('foto'); };
    $('btnHowTo').addEventListener('click', howTo);
    $('btnHowTo2').addEventListener('click', howTo);
    $('btnGuide').addEventListener('click', () => { if (typeof Pruvodce !== 'undefined') Pruvodce.open(); });
    // vrstva „Čáry ze skenu“: po otevření bez přepočtu se čáry hledají až na vyžádání
    const cary = document.querySelector('#revLayers input[data-layer="cary"]');
    if (cary) cary.addEventListener('change', async () => {
      if (!cary.checked || !project || segsFor === project.id + ':' + PY.generation) return;
      try {
        await ensureSheet(); busy('Hledám čáry ve skenu…');
        const segs = (await PY.call('linework')).segments;
        segsFor = project.id + ':' + PY.generation; Review.setData({ segs });
      } catch (e) { ErrLog.add('vrstva čar', e); toast('Čáry ze skenu se nepodařilo načíst.'); }
      finally { idle(); }
    });
    for (const id of ['setModel', 'setEffort', 'setTiles', 'setDepth', 'setSaving', 'setBatch']) if ($(id)) $(id).addEventListener('change', estimateFn);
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

  /** aplikace se minule ukončila uprostřed kroku (pád / nedostatek paměti / zavření) → říct to a nabídnout pokračování */
  async function afterCrash() {
    const r = ErrLog.interrupted();
    if (!r) return;
    let p = null;
    try { p = r.project ? await Store.get(r.project) : null; } catch (e) { p = null; }
    if (r.step === 'čtení') {
      const n = p && p.read && p.read.parts ? Object.keys(p.read.parts).length : 0;
      ErrLog.dialog({ title: 'Čtení bylo přerušeno', message: `Aplikace se během čtení zavřela nebo ji telefon ukončil${p ? ` (projekt „${p.name}“)` : ''}.`,
        hint: n ? `${n} hotových částí je uložených – při dokončení se zaplatí jen chybějící.` : 'Žádná část se nestihla uložit.',
        actions: p && n ? [{ label: 'Otevřít a dokončit čtení', icon: 'resume', primary: true, run: async () => { if (await openProject(p.id)) readDrawing('resume'); } }] : [] });
    } else if (r.step === 'rekonstrukce') {
      if (p) { p.lowMem = true; try { await Store.put(p); } catch (e) { /* nic */ } }
      ErrLog.dialog({ title: 'Výpočet modelu minule spadl', message: 'Aplikace se při výpočtu modelu ukončila – na iPhonu je příčinou téměř vždy nedostatek paměti (velká fotka, vektorizace celé kresby).',
        hint: 'Přečtená data jsou uložená. Výpočet teď poběží v úsporném režimu (bez vektorizace celé kresby).',
        actions: p ? [{ label: 'Otevřít projekt', primary: true, run: () => openProject(p.id) }] : [] });
    }
  }

  function init() {
    loadSettings();
    loadDev();
    Corners.bind(); Sweep.bind(); Multi.bind(); Review.init();
    bind();
    bindAccount();
    renderDev();
    show('home');
    if (typeof Pruvodce !== 'undefined') Pruvodce.init();
    startCore();
    if (typeof Cloud !== 'undefined') {
      renderAccount();                    // do ověření přihlášení zamčeno („Ověřuji přihlášení…“)
      Cloud.init().then((cs) => { renderAccount(cs); if (cs.user) renderProjects(); }).catch(e => ErrLog.add('cloud – start', e));
    }
    Store.persist();
    afterCrash();
    if (settingsMigrated) toast('Výchozí způsob čtení je nově „důkladné“ (asi o třetinu rychlejší). Nejdetailnější jde zapnout v Nastavení → Pokročilé.', 8000);
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
      navigator.serviceWorker.register('sw.js').catch(e => console.warn('SW', e));
    }
  }

  return {
    init, show, busy, idle, progress, toast, error, saveSettings, addOriginal, applyAi, readDrawing, readCfg: () => readCfg(settings),
    setDev, popisOdhadu, kc, askNotify, renderNotify,
    get dev() { return dev; },
    get settings() { return settings; }, get project() { return project; },
    _debug: { buildExport, buildSken, skenDl, skenShare, get skenCache() { return skenCache; }, balikCC, importCC, readDrawing, preflight, applyRescue, rescueAll, reconstruct, recalc, onSheet, openProject, openCloudProject, readState, afterCrash, saveProject, renderProjects, resultSig, modelReady, readUi, signal, get pendingOrig() { return pendingOrig; } },
  };
})();

document.addEventListener('DOMContentLoaded', App.init);
