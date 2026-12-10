/* errlog.js – trvalý protokol chyb a chybový dialog
 *
 * - Protokol: posledních 50 záznamů v localStorage (čas, krok, zpráva, stack, HTTP status, request id API,
 *   podrobnosti). Přežije pád a znovunačtení aplikace. Klíče ani obrázky se neukládají.
 * - Dialog: chyba nezmizí sama, zavře ji uživatel; tlačítko „Kopírovat / Sdílet“.
 * - Zachytí i globální chyby (window.onerror, unhandledrejection) a „běžící krok“: když se aplikace
 *   ukončí uprostřed kroku (iPhone ukončí stránku při nedostatku paměti), zapíše se to při dalším spuštění.
 * Načítá se jako první skript.
 */
'use strict';

const ErrLog = (() => {
  const KEY = 'vykresy.errlog';
  const RUN_KEY = 'vykresy.running';
  const MAX = 50;
  const BUILD = 'spolehlivost-2026-12-09';

  function load() { try { const a = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function store(a) {
    try { localStorage.setItem(KEY, JSON.stringify(a.slice(-MAX))); }
    catch (e) { try { localStorage.setItem(KEY, JSON.stringify(a.slice(-10).map(x => ({ ...x, stack: '', detail: '' })))); } catch (e2) { /* nic */ } }
  }
  const clip = (s, n) => { s = s == null ? '' : String(s); return s.length > n ? s.slice(0, n) + '…' : s; };
  const scrub = (s) => String(s || '').replace(/sk-ant-[\w-]+/g, 'sk-ant-***');      // klíč nikdy do protokolu

  /** údaje z chyby (Error, chyba SDK Anthropic, chyba z workeru, cokoli) */
  function describe(e) {
    if (e == null) return { message: 'neznámá chyba' };
    if (typeof e !== 'object') return { message: String(e) };
    const o = {
      name: e.name || (e.constructor && e.constructor.name) || '',
      message: e.message || e.reason || String(e),
      stack: e.stack || '',
    };
    if (e.status != null) o.status = e.status;
    const rid = e.requestID || e.request_id || (e.headers && (typeof e.headers.get === 'function' ? e.headers.get('request-id') : e.headers['request-id']));
    if (rid) o.request_id = rid;
    const typ = e.error && e.error.error && e.error.error.type || e.error && e.error.type;
    if (typ) o.api_type = typ;
    if (e.detail) o.detail = e.detail;
    if (e.part) o.part = e.part;
    if (e.wasm_mb) o.wasm_mb = e.wasm_mb;
    return o;
  }

  /** zapíše chybu; step = krok (čtení, rekonstrukce, export…), extra = další údaje */
  function add(step, e, extra = {}) {
    const d = describe(e);
    const rec = { t: new Date().toISOString(), step: step || '', build: BUILD };
    for (const [k, v] of Object.entries({ ...d, ...extra })) {
      if (v === undefined || v === null || v === '') continue;
      rec[k] = typeof v === 'string' ? clip(scrub(v), k === 'stack' || k === 'detail' ? 2500 : 600) : v;
    }
    const a = load(); a.push(rec); store(a);
    try { if (typeof Diag !== 'undefined') Diag.event('error', { where: step, message: rec.message }); } catch (x) { /* nic */ }
    try {   // do časové osy účtu (chyby samotné synchronizace ne – zacyklilo by se to)
      if (typeof Cloud !== 'undefined' && Cloud.user && !/^cloud/.test(step || '')) {
        const { t, build, stack, ...par } = rec;
        Cloud.op(rec.level === 'info' ? 'udalost' : 'chyba', `${step}: ${rec.message || ''}`, par, extra.project || (typeof App !== 'undefined' && App.project ? App.project.id : null));
      }
    } catch (x) { /* nic */ }
    updateInfo();
    return rec;
  }
  /** událost bez chyby (např. přechod na pozadí, čekání na limit) – krátce, do stejného protokolu */
  function note(step, message, extra = {}) { return add(step, { name: 'info', message }, { level: 'info', ...extra }); }

  function device() {
    const n = navigator;
    return `${n.userAgent} | obrazovka ${screen.width}×${screen.height}@${window.devicePixelRatio || 1} | jader ${n.hardwareConcurrency || '?'} | paměť ${n.deviceMemory || '?'} GB | ` +
      `${(window.matchMedia && matchMedia('(display-mode: standalone)').matches) || n.standalone ? 'nainstalovaná appka' : 'prohlížeč'} | verze ${BUILD}`;
  }

  function text() {
    const a = load();
    const L = ['PROTOKOL CHYB – Výkresy do CAD', '='.repeat(50), `Vytvořeno: ${new Date().toLocaleString('cs-CZ')}`, `Zařízení: ${device()}`, `Záznamů: ${a.length}`, ''];
    for (const r of a.slice().reverse()) {
      const head = `[${new Date(r.t).toLocaleString('cs-CZ')}] ${r.level === 'info' ? 'info' : 'CHYBA'} · ${r.step || '?'}`;
      L.push(head, `  ${r.message || ''}`);
      const meta = [];
      if (r.status != null) meta.push(`HTTP ${r.status}`);
      if (r.api_type) meta.push(`typ ${r.api_type}`);
      if (r.request_id) meta.push(`request id ${r.request_id}`);
      if (r.part) meta.push(`část ${r.part}`);
      if (r.wasm_mb) meta.push(`paměť jádra ${r.wasm_mb} MB`);
      for (const [k, v] of Object.entries(r)) {
        if (['t', 'step', 'message', 'stack', 'detail', 'status', 'api_type', 'request_id', 'part', 'wasm_mb', 'level', 'name', 'build'].includes(k)) continue;
        meta.push(`${k} ${typeof v === 'object' ? JSON.stringify(v) : v}`);
      }
      if (meta.length) L.push('  ' + meta.join(' · '));
      if (r.detail) L.push('  podrobnosti: ' + r.detail.split('\n').slice(-12).join('\n    '));
      if (r.stack) L.push('  stack: ' + r.stack.split('\n').slice(0, 8).join('\n    '));
      L.push('');
    }
    return L.join('\n');
  }

  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); return true; } catch (e) { /* níže záloha */ }
    try {
      const ta = document.createElement('textarea'); ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); ta.remove(); return ok;
    } catch (e) { return false; }
  }
  /** sdílet protokol (soubor .txt), jinak zkopírovat do schránky, jinak stáhnout */
  async function share(extraText) {
    const t = (extraText ? extraText + '\n\n' : '') + text();
    const f = new File([t], `protokol-chyb_${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.txt`, { type: 'text/plain' });
    try {
      if (navigator.canShare && navigator.canShare({ files: [f] })) { await navigator.share({ files: [f] }); return 'shared'; }
      if (navigator.share) { await navigator.share({ title: 'Protokol chyb – Výkresy do CAD', text: t }); return 'shared'; }
    } catch (e) { if (e && e.name === 'AbortError') return 'aborted'; }
    if (await copyText(t)) return 'copied';
    const a = document.createElement('a'); a.href = URL.createObjectURL(f); a.download = f.name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    return 'downloaded';
  }

  /* ---------- dialog ---------- */
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  let dlgActions = [];
  /**
   * Zobrazí dialog, který zmizí až po zavření uživatelem.
   * opts: {title, message, hint, rec (záznam protokolu), actions: [{label, primary, run}]}
   */
  function dialog(opts) {
    const d = $('errDlg');
    if (!d) { alert((opts.title ? opts.title + '\n\n' : '') + (opts.message || '')); return; }
    $('errTitle').textContent = opts.title || 'Chyba';
    $('errMsg').textContent = opts.message || '';
    $('errHint').textContent = opts.hint || '';
    $('errHint').hidden = !opts.hint;
    const r = opts.rec;
    const det = r ? [r.status != null ? `HTTP ${r.status}` : '', r.api_type || '', r.request_id ? `request id ${r.request_id}` : '', r.part ? `část ${r.part}` : '',
      r.wasm_mb ? `paměť jádra ${r.wasm_mb} MB` : '', r.detail ? '\n' + r.detail.split('\n').slice(-8).join('\n') : ''].filter(Boolean).join(' · ') : '';
    $('errDetail').textContent = det;
    $('errDetailBox').hidden = !det;
    const box = $('errActions'); box.innerHTML = '';
    dlgActions = opts.actions || [];
    for (const a of dlgActions) {
      const b = document.createElement('button'); b.className = 'btn' + (a.primary ? ' primary' : ''); b.textContent = a.label; if (a.icon) b.dataset.icon = a.icon;
      b.addEventListener('click', () => { close(); try { a.run(); } catch (e) { add('dialog', e); } });
      box.appendChild(b);
    }
    d.dataset.copy = `${opts.title || ''}\n${opts.message || ''}\n${det}`;
    d.hidden = false;
    $('errClose').focus();
  }
  function close() { const d = $('errDlg'); if (d) d.hidden = true; }

  /** chyba → záznam do protokolu + dialog */
  function report(step, e, opts = {}) {
    const rec = add(step, e, opts.extra || {});
    dialog({ title: opts.title || 'Něco se nepovedlo', message: opts.message || rec.message, hint: opts.hint, rec, actions: opts.actions });
    return rec;
  }

  /* ---------- Nastavení: počet záznamů a tlačítka ---------- */
  function updateInfo() {
    const el = $('errLogInfo'); if (!el) return;
    const a = load(), n = a.filter(r => r.level !== 'info').length;
    const m = a.length - n, pl = (k, one, few, many) => `${k} ${k === 1 ? one : k >= 2 && k <= 4 ? few : many}`;
    el.textContent = a.length ? `${pl(n, 'chyba', 'chyby', 'chyb')} a ${pl(m, 'událost', 'události', 'událostí')}, poslední ${new Date(a[a.length - 1].t).toLocaleString('cs-CZ')}.` : 'Zatím žádné chyby.';
    for (const id of ['btnErrShow', 'btnErrShare', 'btnErrClear']) if ($(id)) $(id).disabled = !a.length;
  }

  /* ---------- běžící krok (detekce pádu / ukončení stránky) ---------- */
  function begin(step, info = {}) { try { localStorage.setItem(RUN_KEY, JSON.stringify({ step, t: Date.now(), ...info })); } catch (e) { /* nic */ } }
  function end() { try { localStorage.removeItem(RUN_KEY); } catch (e) { /* nic */ } }
  /** při startu: krok, který nedoběhl (stránka se mezitím ukončila) → záznam do protokolu, vrátí ho */
  function interrupted() {
    let r = null;
    try { r = JSON.parse(localStorage.getItem(RUN_KEY) || 'null'); } catch (e) { r = null; }
    end();
    if (!r || !r.step) return null;
    const ago = Math.round((Date.now() - r.t) / 1000);
    add(r.step, { name: 'Přerušeno', message: `Aplikace se ukončila během kroku „${r.step}“ (před ${ago} s). Na iPhonu je obvyklou příčinou nedostatek paměti nebo zavření appky na pozadí.` },
      { project: r.project, ...(r.extra || {}) });
    return r;
  }

  /* ---------- globální chyby ---------- */
  let lastGlobal = 0;
  window.addEventListener('error', (ev) => {
    if (!ev || (!ev.error && !ev.message)) return;                     // chyby načtení obrázků apod.
    const rec = add('globální chyba', ev.error || { message: ev.message, stack: `${ev.filename || ''}:${ev.lineno || ''}:${ev.colno || ''}` });
    if (Date.now() - lastGlobal > 5000) { lastGlobal = Date.now(); dialog({ title: 'Neočekávaná chyba aplikace', message: rec.message, rec, hint: 'Chyba je zapsaná v protokolu chyb (Nastavení → Protokol chyb).' }); }
  });
  window.addEventListener('unhandledrejection', (ev) => {
    const e = ev && ev.reason;
    if (e && e.name === 'AbortError') return;
    const rec = add('nezachycená chyba', e);
    if (Date.now() - lastGlobal > 5000) { lastGlobal = Date.now(); dialog({ title: 'Neočekávaná chyba aplikace', message: rec.message, rec, hint: 'Chyba je zapsaná v protokolu chyb (Nastavení → Protokol chyb).' }); }
  });

  function bind() {
    if ($('errClose')) $('errClose').addEventListener('click', close);
    if ($('errCopy')) $('errCopy').addEventListener('click', async () => {
      const r = await share($('errDlg').dataset.copy || '');
      $('errCopy').textContent = r === 'copied' ? 'Zkopírováno' : r === 'downloaded' ? 'Staženo' : 'Kopírovat / Sdílet';
      $('errCopy').dataset.icon = r === 'copied' || r === 'downloaded' ? 'check' : 'copy';
      setTimeout(() => { $('errCopy').textContent = 'Kopírovat / Sdílet'; $('errCopy').dataset.icon = 'copy'; }, 3000);
    });
    if ($('btnErrShow')) $('btnErrShow').addEventListener('click', () => {
      const p = $('errLogText'); p.hidden = !p.hidden; if (!p.hidden) p.textContent = text();
    });
    if ($('btnErrShare')) $('btnErrShare').addEventListener('click', async () => {
      const r = await share();
      if (r === 'copied') $('errLogInfo').textContent = 'Protokol je ve schránce – vložte ho do e-mailu nebo zprávy.';
    });
    if ($('btnErrClear')) $('btnErrClear').addEventListener('click', () => {
      if (!confirm('Smazat protokol chyb?')) return;
      store([]); $('errLogText').hidden = true; updateInfo();
    });
    updateInfo();
  }
  document.addEventListener('DOMContentLoaded', bind);

  return { add, note, describe, report, dialog, close, text, share, updateInfo, begin, end, interrupted, device, BUILD, get entries() { return load(); } };
})();
