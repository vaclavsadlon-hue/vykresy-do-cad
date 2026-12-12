/* diag.js – diagnostika skenování pro ladění na skutečném telefonu
 *
 * Když je v Nastavení zapnutá, zaznamenává: zařízení, kameru (rozlišení, schopnosti),
 * rychlost sledování (fps, ms), dobu lícování v Pythonu, počty bodů/shod/inlierů, ostrost,
 * uložené snímky a chyby. Protokol jde sdílet (e-mail, WhatsApp…) nebo stáhnout jako JSON + TXT.
 * Žádné obrázky ani klíče se do protokolu neukládají.
 */
'use strict';

const Diag = (() => {
  const KEY = 'vykresy.diag';
  const MAX = 6000;
  let on = false, log = [], t0 = Date.now(), session = null;
  const $ = (id) => document.getElementById(id);

  try { on = localStorage.getItem(KEY) === '1'; } catch (e) { /* nic */ }

  function event(type, data = {}) {
    if (!on) return;
    const e = { t: Date.now() - t0, type };
    for (const [k, v] of Object.entries(data)) {
      if (v === undefined || typeof v === 'function') continue;
      e[k] = typeof v === 'number' ? Math.round(v * 1000) / 1000 : v;
    }
    log.push(e);
    if (log.length > MAX) log.splice(0, log.length - MAX);
    if (type === 'error') updateInfo();
  }

  function begin(mode) {
    if (!on) return;
    session = mode;
    event('session', { mode, ...device() });
  }

  function device() {
    const n = navigator;
    return {
      ua: n.userAgent, platform: n.platform, lang: n.language,
      screen: `${screen.width}×${screen.height}@${window.devicePixelRatio || 1}`,
      viewport: `${innerWidth}×${innerHeight}`, cores: n.hardwareConcurrency, mem_gb: n.deviceMemory,
      standalone: !!(window.matchMedia && matchMedia('(display-mode: standalone)').matches) || !!n.standalone,
      imagecapture: 'ImageCapture' in window, rvfc: 'requestVideoFrameCallback' in HTMLVideoElement.prototype,
      app: typeof APP_BUILD !== 'undefined' ? APP_BUILD : '',
    };
  }

  function camera(track, extra = {}) {
    if (!on || !track) return;
    let settings = {}, caps = {};
    try { settings = track.getSettings ? track.getSettings() : {}; } catch (e) { /* nic */ }
    try { caps = track.getCapabilities ? track.getCapabilities() : {}; } catch (e) { /* nic */ }
    const pick = (o) => {
      const r = {};
      for (const k of ['width', 'height', 'frameRate', 'facingMode', 'focusMode', 'exposureMode', 'whiteBalanceMode', 'zoom', 'torch', 'resizeMode', 'aspectRatio'])
        if (o[k] !== undefined) r[k] = o[k];
      return r;
    };
    event('camera', { label: track.label, settings: pick(settings), caps: pick(caps), ...extra });
  }

  /* ---------------- souhrn ---------------- */
  const med = (a) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
  const pct = (a, p) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(s.length * p))]; };
  const avg = (a) => a.length ? a.reduce((x, y) => x + y, 0) / a.length : null;
  const f1 = (v, d = 0) => v == null ? '–' : Number(v).toFixed(d);

  function summary() {
    const by = (t) => log.filter(e => e.type === t);
    const L = [];
    const s = by('session').pop();
    L.push('DIAGNOSTIKA SKENOVÁNÍ – Výkresy do CAD', '='.repeat(50), `Datum: ${new Date().toLocaleString('cs-CZ')}`);
    if (s) L.push(`Zařízení: ${s.ua}`, `Obrazovka ${s.screen}, jader ${s.cores ?? '?'}, paměť ${s.mem_gb ?? '?'} GB, ImageCapture ${s.imagecapture ? 'ano' : 'ne'}, aplikace ${s.app || '?'}`);
    if (typeof PY !== 'undefined' && PY.startHistory) {       // start výpočetního jádra (posledních 10, i mimo záznam)
      const st = PY.startHistory();
      if (st.length) L.push('Start výpočetního jádra:', ...st.slice(-10).map(r => `  ${new Date(r.t).toLocaleString('cs-CZ')}: ${PY.startText(r)}${r.online === false ? ' (offline)' : ''}`));
    }
    for (const c of by('camera')) L.push(`Kamera: ${c.label || ''} ${JSON.stringify(c.settings)} schopnosti ${JSON.stringify(c.caps)}`);
    for (const o of by('overview')) L.push(`Přehled: zdroj ${o.source}, ${o.w}×${o.h} px, list nalezen ${o.found}, jistota ${f1(o.confidence, 2)}, ${o.ms} ms`);
    for (const r of by('reference')) L.push(`Reference: ${r.w}×${r.h} px (${f1(r.dpi)} DPI, nativně ${f1(r.native_dpi)}), bodů ${r.n_kp}, příprava ${r.ms} ms`);
    const fl = by('flow');
    if (fl.length) L.push(`Rychlé sledování (JS): ${f1(avg(fl.map(e => e.fps)))} fps, ${f1(avg(fl.map(e => e.ms)), 1)} ms/snímek, jistota medián ${f1(med(fl.map(e => e.conf)), 2)}, rychlost p90 ${f1(pct(fl.map(e => e.speed), 0.9), 2)} šířek/s, gyro ${fl.some(e => e.gyro) ? 'ano' : 'ne'}`);
    const tr = by('track');
    if (tr.length) {
      const ok = tr.filter(e => e.ok);
      const why = {};
      for (const e of tr) if (!e.ok) why[e.why || '?'] = (why[e.why || '?'] || 0) + 1;
      L.push(`Lícování v Pythonu: ${tr.length}×, poloha nalezena ${ok.length} (${f1(100 * ok.length / tr.length)} %), důvody selhání ${JSON.stringify(why)}`,
        `  čas v Pythonu medián ${f1(med(tr.map(e => e.ms)))} ms (p90 ${f1(pct(tr.map(e => e.ms), 0.9))}), celý cyklus medián ${f1(med(tr.map(e => e.rt)))} ms`,
        `  body snímku medián ${f1(med(tr.map(e => e.n_kp)))}, shod ${f1(med(tr.map(e => e.n_good)))}, inlierů (nalezené) ${f1(med(ok.map(e => e.inliers)))}`,
        `  ostrost rel. medián ${f1(med(tr.map(e => e.sharp_rel).filter(v => v != null)), 2)}, kresba v záběru medián ${f1(med(tr.map(e => e.content).filter(v => v != null)), 3)}`,
        `  záběr (podíl listu) medián ${f1(med(ok.map(e => e.frac_sheet)), 3)}`);
    }
    const kf = by('keyframe');
    if (kf.length) L.push(`Uložené detailní snímky: ${kf.length}, ${kf[0].w}×${kf[0].h} px, převod+přenos medián ${f1(med(kf.map(e => e.ms)))} ms`);
    const ph = by('photo');
    for (const p of ph) L.push(`Fotka části ${p.cell}: ${p.w}×${p.h} px, ${p.ok ? 'napasováno' : 'NENAPASOVÁNO'} (${p.method || p.reason || ''}, inlierů ${p.inliers ?? '–'}, korelace ${p.ncc ?? '–'}), ${p.photo_dpi ?? '–'} DPI, ${p.ms} ms`);
    for (const c of by('composite')) L.push(`Složení: ${c.used}/${c.keyframes} snímků, pokrytí ${f1(100 * c.coverage)} %, ${f1(c.dpi)} DPI, ${c.s} s`);
    const adv = {};
    for (const e of by('advice')) adv[e.text] = (adv[e.text] || 0) + 1;
    if (Object.keys(adv).length) L.push('Zobrazené pokyny: ' + Object.entries(adv).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k} (${v}×)`).join(', '));
    const er = by('error');
    if (er.length) L.push('Chyby:', ...er.slice(-15).map(e => `  ${e.where || ''}: ${e.message}`));
    return L.join('\n');
  }

  function files() {
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-');
    const txt = summary();
    const json = JSON.stringify({ format: 'vykresy-diag-1', created: new Date().toISOString(), device: device(), core_starts: typeof PY !== 'undefined' && PY.startHistory ? PY.startHistory() : [], events: log }, null, 0);
    return [
      new File([txt], `diagnostika_${stamp}.txt`, { type: 'text/plain' }),
      new File([json], `diagnostika_${stamp}.json`, { type: 'application/octet-stream' }),
    ];
  }

  async function share() {
    const fs = files();
    try {
      if (navigator.canShare && navigator.canShare({ files: fs })) {
        await navigator.share({ files: fs, title: 'Diagnostika skenování', text: 'Diagnostika skenování – Výkresy do CAD' });
        return;
      }
    } catch (e) {
      if (e && e.name === 'AbortError') return;
    }
    download();
  }

  function download() { for (const f of files()) Img.download(f, f.name); }

  function updateInfo() {
    const el = $('diagInfo');
    if (!el) return;
    const last = typeof PY !== 'undefined' && PY.startHistory ? PY.startHistory().pop() : null;
    el.textContent = (on ? `Záznam běží – ${log.length} událostí.` : 'Vypnuto.') + (last ? ` Poslední ${PY.startText(last)}.` : '');
    for (const id of ['btnDiagShare', 'btnDiagDl']) if ($(id)) $(id).disabled = !log.length && !last;
    if ($('btnDiagClear')) $('btnDiagClear').disabled = !log.length;
  }

  function bind() {
    const cb = $('setDiag');
    if (!cb) return;
    cb.checked = on;
    cb.addEventListener('change', () => {
      on = cb.checked;
      try { localStorage.setItem(KEY, on ? '1' : '0'); } catch (e) { /* nic */ }
      updateInfo();
    });
    $('btnDiagShare').addEventListener('click', share);
    $('btnDiagDl').addEventListener('click', download);
    $('btnDiagClear').addEventListener('click', () => { log = []; t0 = Date.now(); updateInfo(); });
    window.addEventListener('error', (e) => event('error', { where: 'window', message: String(e.message) }));
    window.addEventListener('unhandledrejection', (e) => event('error', { where: 'promise', message: String(e.reason && e.reason.message || e.reason) }));
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') updateInfo(); });
    updateInfo();
  }

  document.addEventListener('DOMContentLoaded', bind);

  return { event, begin, camera, summary, share, download, updateInfo, get on() { return on; }, get count() { return log.length; } };
})();
