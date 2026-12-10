/* multishot.js – „Detailní sken z více fotek“
 *
 * 1) přehled celého listu nativním fotoaparátem (plné rozlišení) → rohy → reference
 * 2) schéma listu rozdělené na překrývající se části (A3 na šířku 3×2); části bez kresby se
 *    přeskočí. Každou část uživatel vyfotí nativním fotoaparátem (12–48 Mpx), fotka se hned
 *    napasuje na přehled (ORB/SIFT + ECC, py: add_photo) – nepovedenou jde hned vyfotit znovu
 * 3) složení do jednoho skenu 300/400/600 DPI (py: composite)
 */
'use strict';

const Multi = (() => {
  const OVERLAP = 0.25;                      // překryv sousedních částí (podíl části)
  let ref = null, cells = [], cur = -1, sim = false, onFinish = null, nPhotos = 0, busy = false;
  const $ = (id) => document.getElementById(id);

  /** rozdělení listu na části (stejné jako tests/test_scan.py) */
  function plan(paper_mm, grid, content) {
    const [W, H] = paper_mm, L = Math.max(W, H);
    let n = L <= 310 ? [2, 2] : L <= 430 ? [3, 2] : L <= 610 ? [4, 3] : [5, 4];
    const [cols, rows] = W >= H ? n : [n[1], n[0]];
    const cw = W / (cols - (cols - 1) * OVERLAP), ch = H / (rows - (rows - 1) * OVERLAP);
    const [gh, gw] = grid, out = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x0 = c * cw * (1 - OVERLAP), y0 = r * ch * (1 - OVERLAP);
      const rect = [x0, y0, x0 + cw, y0 + ch];
      let need = false;
      for (let i = Math.floor(y0 / H * gh); i < Math.min(gh, Math.ceil(rect[3] / H * gh)) && !need; i++)
        for (let j = Math.floor(x0 / W * gw); j < Math.min(gw, Math.ceil(rect[2] / W * gw)); j++)
          if (content[i * gw + j]) { need = true; break; }
      out.push({ n: out.length + 1, rect, need, state: need ? 'todo' : 'skip', kf: -1, info: '' });
    }
    return out;
  }

  async function begin({ simulate = false, finish }) {
    sim = simulate; onFinish = finish;
    ref = null; cells = []; cur = -1; nPhotos = 0;
    Diag.begin(sim ? 'více fotek – simulace' : 'více fotek');
    await PY.call('sweep_reset');
    $('msOvInfo').textContent = sim ? 'Simulace z tests/data/real/multi' : '';
    $('msStep2').hidden = true; $('msStep3').hidden = true; $('msLog').textContent = '';
    $('msOvBtn').classList.add('primary');
    App.show('multi');
  }

  /* ---------------- 1) přehled ---------------- */
  async function overviewFile(file) {
    try {
      App.addOriginal(file, 'prehled');
      const bm = await Img.fileToBitmap(file);
      await useOverview(bm, sim ? 'simulace' : 'fotoaparát');
    } catch (e) { App.error(e); }
  }

  async function useOverview(bm, source) {
    const t0 = performance.now();
    App.busy('Hledám okraje listu…');
    let g, det;
    try {
      g = Img.toGray(bm, 0);
      det = await PY.call('load_photo', { w: g.w, h: g.h, paper: App.settings.paper }, g.gray);
    } finally { App.idle(); }
    const [bw, bh] = Img.srcSize(bm), sc = bw / g.w;
    Diag.event('overview', { source, w: bw, h: bh, found: det.found, confidence: det.confidence, partial: det.partial, ms: performance.now() - t0 });
    if (det.partial && !det.quality) App.toast('List není celý v záběru (roh leží na okraji fotky). Vyfoťte přehled znovu tak, aby byly vidět všechny 4 rohy – jinak bude sken zkreslený.', 9000);
    App.show('corners');
    Corners.open({
      image: bm, title: 'Rohy přehledu', found: det.found, paper: App.settings.paper,
      quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), scale: sc,
      quality: det.quality, onRetake: sim ? null : () => { App.show('multi'); $('msOvIn').click(); },
      onDone: async (quad, paper) => {
        App.busy('Připravuji přehled…');
        try {
          const r = await PY.call('rectify', { quad, paper, role: 'reference' });
          ref = r;
          ref.prev = Img.grayToCanvas(r._bin, r.prev_w, r.prev_h);
          App.settings.paper = paper; App.saveSettings();
          Diag.event('reference', { w: r.w, h: r.h, dpi: r.dpi, native_dpi: r.native_dpi, n_kp: r.n_kp, ms: r.ms, source });
          cells = plan(r.paper_mm, r.grid, r.content);
          cur = cells.findIndex(c => c.state === 'todo');
          $('msOvInfo').textContent = `✓ ${bw}×${bh} px, list ${Math.round(r.paper_mm[0])}×${Math.round(r.paper_mm[1])} mm`;
          $('msOvBtn').classList.remove('primary');
          $('msStep2').hidden = false; $('msStep3').hidden = false;
          App.show('multi');
          update();
        } catch (e) { App.error(e); App.show('multi'); } finally { App.idle(); }
      },
      onCancel: () => App.show('multi'),
    });
  }

  /* ---------------- 2) části ---------------- */
  async function partFile(file, idx = cur) {
    if (idx < 0 || busy) return;
    const cell = cells[idx];
    busy = true;
    App.busy(`Lícuji část ${cell.n} na přehled…`);
    try {
      const t0 = performance.now();
      App.addOriginal(file, 'cast', { n: cell.n, rect_mm: cell.rect });
      const bm = await Img.fileToBitmap(file);
      const [bw, bh] = Img.srcSize(bm);
      if (cell.kf >= 0) {                       // fotí se znovu → stará fotka pryč
        await PY.call('remove_photo', { index: cell.kf });
        for (const c of cells) if (c.kf > cell.kf) c.kf--;
        cell.kf = -1; nPhotos--;
      }
      const g = Img.toGray(bm, 0);
      if (bm.close) bm.close();
      const r = await PY.call('add_photo', { w: g.w, h: g.h, rect_mm: cell.rect }, g.gray);
      const q = r.quality || {};
      Diag.event('photo', { cell: cell.n, w: bw, h: bh, gray_w: g.w, ok: r.ok, method: r.method, inliers: r.inliers, ncc: r.ncc, blur_mm: q.blur_mm, motion: q.motion,
        reason: r.reason, photo_dpi: r.photo_dpi, ms: r.ms, total_ms: performance.now() - t0, tried: (r.tried || []).join(' ') });
      if (r.ok) {
        cell.state = 'ok'; cell.kf = nPhotos++; cell.corners = r.corners_mm;
        cell.info = `${r.photo_dpi} DPI, ${r.inliers} shod, korelace ${r.ncc}` + (q.blur_mm != null ? `, rozmazání ${q.blur_mm} mm` : '');
        ref.cov = r.coverage;
        if (navigator.vibrate) navigator.vibrate(30);
        const nx = cells.findIndex((c, i) => i > idx && c.state === 'todo');
        cur = nx >= 0 ? nx : cells.findIndex(c => c.state === 'todo' || c.state === 'fail');
        if ((q.issues || []).length) {
          // napasováno, ale rozmazané: fotka zůstává (lepší než nic), další krok je vyfotit tuto část znovu
          cell.info += ' ⚠ ' + q.issues.map(i => i.text).join(', ');
          if (!q.ok) cur = idx;
          App.toast(`Část ${cell.n}: ${q.issues.map(i => i.text).join(', ')}. ${q.ok ? 'Můžete ji vyfotit znovu.' : 'Doporučuji ji vyfotit znovu – opřete lokty a ťukněte na kresbu pro zaostření.'}`, 6000);
        }
      } else {
        cell.state = 'fail';
        cell.info = r.reason || 'nenapasováno';
        App.toast(`Část ${cell.n} se nepodařilo napasovat (${cell.info}). Vyfoťte ji znovu – víc kresby v záběru, bez stínu.`, 6000);
        cur = idx;
      }
      log(`Část ${cell.n}: ${r.ok ? '✓ ' + cell.info : '✗ ' + cell.info} (${(r.ms / 1000).toFixed(1)} s)`);
    } catch (e) {
      Diag.event('error', { where: 'add_photo', message: e.message });
      App.error(e);
    } finally { busy = false; App.idle(); update(); }
  }

  function log(t) { const el = $('msLog'); el.textContent = t + (el.textContent ? '\n' + el.textContent : ''); }

  function update() {
    const done = cells.filter(c => c.state === 'ok').length, need = cells.filter(c => c.need).length;
    const c = cells[cur];
    $('msShoot').disabled = !c;
    $('msShoot').textContent = c ? `Vyfotit část ${c.n}` + (c.state === 'ok' ? ' znovu' : '') : 'Všechny části nafoceny';
    $('msShoot').dataset.icon = c ? 'camera' : 'check';
    $('msHint').textContent = c
      ? `Část ${c.n}: vyfoťte vyznačenou oblast z výšky asi 15–20 cm, telefon rovnoběžně s papírem, bez stínu. Přesah do sousedních částí nevadí.`
      : 'Hotovo – můžete složit sken (nebo klepnutím na část ve schématu fotku zopakovat).';
    $('msSkip').disabled = !c;
    $('msCompose').classList.toggle('primary', done >= need && done > 0);
    $('msCompose').disabled = done === 0;
    $('msState').textContent = `Napasováno ${done} z ${need} částí s kresbou` + (cells.length > need ? ` (${cells.length - need} bez kresby se přeskakuje)` : '');
    drawPlan();
  }

  function drawPlan() {
    const cv = $('msPlan');
    if (!ref) return;
    const W = Math.min(cv.parentElement.clientWidth || 340, 640), H = Math.round(W * ref.paper_mm[1] / ref.paper_mm[0]);
    const dpr = window.devicePixelRatio || 1;
    cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px';
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, W, H);
    ctx.globalAlpha = 0.9; ctx.drawImage(ref.prev, 0, 0, W, H); ctx.globalAlpha = 1;
    const s = W / ref.paper_mm[0];
    cells.forEach((c, i) => {
      const [x0, y0, x1, y1] = c.rect.map(v => v * s);
      const col = { ok: '26,156,74', fail: '214,58,58', todo: '230,120,0', skip: '120,120,120' }[c.state];
      if (c.state === 'ok' || c.state === 'fail') { ctx.fillStyle = `rgba(${col},.18)`; ctx.fillRect(x0, y0, x1 - x0, y1 - y0); }
      ctx.setLineDash(c.state === 'skip' ? [4, 4] : []);
      ctx.lineWidth = i === cur ? 4 : 1.5;
      ctx.strokeStyle = i === cur ? '#1f6feb' : `rgb(${col})`;
      const inset = i === cur ? 2 : 0.75;
      ctx.strokeRect(x0 + inset, y0 + inset, x1 - x0 - 2 * inset, y1 - y0 - 2 * inset);
      ctx.setLineDash([]);
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      ctx.beginPath(); ctx.arc(cx, cy, 15, 0, 7); ctx.fillStyle = i === cur ? '#1f6feb' : `rgb(${col})`; ctx.fill();
      ctx.fillStyle = '#fff'; ctx.font = 'bold 15px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(c.state === 'ok' ? '✓' : c.state === 'skip' ? '–' : String(c.n), cx, cy + 1);
    });
  }

  function tapPlan(ev) {
    if (!ref) return;
    const r = $('msPlan').getBoundingClientRect();
    const x = (ev.clientX - r.left) / r.width * ref.paper_mm[0], y = (ev.clientY - r.top) / r.height * ref.paper_mm[1];
    // nejbližší střed části (části se překrývají)
    let best = -1, bd = Infinity;
    cells.forEach((c, i) => {
      const d = Math.hypot((c.rect[0] + c.rect[2]) / 2 - x, (c.rect[1] + c.rect[3]) / 2 - y);
      if (d < bd) { bd = d; best = i; }
    });
    if (best >= 0) {
      if (cells[best].state === 'skip') { cells[best].state = 'todo'; cells[best].need = true; }
      cur = best; update();
    }
  }

  /* ---------------- 3) složení ---------------- */
  async function compose() {
    const dpi = Number($('msDpi').value) || 400;
    const off = PY.onProgress((p) => { if (p.stage === 'composite') App.progress(p.done, p.total, p.text); });
    App.busy('Skládám detailní fotky…');
    try {
      const r = await PY.call('composite', { out_dpi: dpi, max_px: 10000, source: 'fotky' });
      Diag.event('composite', { used: r.used, keyframes: r.keyframes, coverage: r.coverage, dpi: r.dpi, s: r.s });
      App.idle();
      onFinish && onFinish(r);
    } catch (e) {
      Diag.event('error', { where: 'composite', message: e.message });
      App.error(e);
    } finally { off(); App.idle(); }
  }

  /* ---------------- vstupy (fotoaparát / simulace) ---------------- */
  async function simFile(name) {
    const r = await fetch('tests/data/real/multi/' + name);
    if (!r.ok) throw new Error('Chybí testovací data – python tests/make_scan_data.py');
    return new File([await r.blob()], name, { type: 'image/jpeg' });
  }

  function bind() {
    $('msOvBtn').addEventListener('click', async () => {
      if (sim) { try { overviewFile(await simFile('overview.jpg')); } catch (e) { App.error(e); } }
      else $('msOvIn').click();
    });
    $('msOvIn').addEventListener('change', (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) overviewFile(f); });
    $('msShoot').addEventListener('click', async () => {
      if (cur < 0) return;
      if (sim) {
        // simulační fotky jsou nafocené po řádcích 3×2 jako plán
        try { partFile(await simFile(`detail_${cur}.jpg`)); } catch (e) { App.error(e); }
      } else $('msPartIn').click();
    });
    $('msPartIn').addEventListener('change', (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) partFile(f); });
    $('msSkip').addEventListener('click', () => {
      if (cur < 0) return;
      if (cells[cur].state !== 'ok') cells[cur].state = 'skip';
      const nx = cells.findIndex((c, i) => i > cur && c.state === 'todo');
      cur = nx >= 0 ? nx : cells.findIndex(c => c.state === 'todo');
      update();
    });
    $('msPlan').addEventListener('click', tapPlan);
    $('msCompose').addEventListener('click', compose);
    $('msCancel').addEventListener('click', () => { App.show('home'); });
    window.addEventListener('resize', () => { if (ref && !$('msStep2').hidden) drawPlan(); });
  }

  return { begin, bind, plan };
})();
