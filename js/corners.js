/* corners.js – ruční doladění 4 rohů listu tažením (s lupou pod prstem) */
'use strict';

const Corners = (() => {
  let st = null;   // {img, iw, ih, quad, canvas, ctx, view:{s,ox,oy}, drag, loupe}

  function open(opts) {
    const cv = document.getElementById('cornerCanvas');
    const [iw, ih] = Img.srcSize(opts.image);
    st = { img: opts.image, iw, ih, quad: opts.quad.map(p => [p[0], p[1]]), canvas: cv, ctx: cv.getContext('2d'),
      drag: -1, pt: null, sel: -1, opts };
    document.getElementById('cornerTitle').textContent = opts.title || 'Rohy listu';
    document.getElementById('cornerHint').textContent = opts.found === false
      ? 'List se nepodařilo najít automaticky – přetáhněte kolečka do rohů papíru.'
      : 'Zkontrolujte rohy. Kolečkem táhněte přesně do rohu papíru (pod prstem se ukáže lupa).';
    document.getElementById('cornerFlat').hidden = !opts.onFlat;
    showQuality(opts.quality, opts.onRetake);
    const sel = document.getElementById('cornerPaper');
    sel.value = opts.paper || 'A3';
    resize();
  }

  /** výsledek kontroly kvality fotky (py: photo_quality) – rozlišení, rozmazání, světlo, odlesk, zkreslení */
  function showQuality(q, onRetake) {
    const box = document.getElementById('cornerQuality'), txt = document.getElementById('cornerQText');
    const btn = document.getElementById('cornerRetake');
    if (!q || q.error) { box.hidden = true; return; }
    const iss = q.issues || [];
    const bad = iss.some(i => i.level === 'bad');
    const facts = [];
    if (q.dpi_min) facts.push(`${q.dpi_min} DPI`);
    if (q.blur_mm != null) facts.push(`rozmazání ${q.blur_mm.toFixed(2).replace('.', ',')} mm`);
    if (q.lens_k1) facts.push(`opraveno zkreslení objektivu ${(Math.abs(q.lens_k1) * 100).toFixed(1).replace('.', ',')} %`);
    box.className = 'qbox ' + (bad ? 'bad' : iss.length ? 'warn' : 'ok');
    const esc = (t) => String(t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    txt.innerHTML = (iss.length ? `<b>${bad ? 'Fotka není dost dobrá' : 'Fotku by šlo vylepšit'}</b> (${esc(facts.join(', '))})<ul>`
      + iss.map(i => `<li>${esc(i.text)}</li>`).join('') + '</ul>'
      : `Kvalita fotky v pořádku: ${esc(facts.join(', '))}`);
    btn.hidden = !(onRetake && iss.length);
    btn.classList.toggle('primary', bad);
    box.hidden = false;
    if (typeof Diag !== 'undefined') Diag.event('photo_quality', { dpi_min: q.dpi_min, blur_mm: q.blur_mm, blur_worst_mm: q.blur_worst_mm,
      light_ratio: q.light_ratio, glare: q.glare, lens_k1: q.lens_k1, issues: iss.map(i => i.level + ':' + i.text.slice(0, 40)) });
  }

  function resize() {
    if (!st) return;
    const cv = st.canvas, box = cv.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(box.width * dpr); cv.height = Math.round(box.height * dpr);
    cv.style.width = box.width + 'px'; cv.style.height = box.height + 'px';
    const pad = 28 * dpr;
    const s = Math.min((cv.width - 2 * pad) / st.iw, (cv.height - 2 * pad) / st.ih);
    st.view = { s, ox: (cv.width - st.iw * s) / 2, oy: (cv.height - st.ih * s) / 2, dpr };
    draw();
  }

  const toScr = (p) => [st.view.ox + p[0] * st.view.s, st.view.oy + p[1] * st.view.s];
  const toImg = (x, y) => [(x - st.view.ox) / st.view.s, (y - st.view.oy) / st.view.s];

  function draw() {
    const { ctx, canvas: cv, view: v } = st;
    ctx.fillStyle = '#1b1d22'; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.drawImage(st.img, v.ox, v.oy, st.iw * v.s, st.ih * v.s);
    const q = st.quad.map(toScr);
    // ztmavení mimo list
    ctx.save();
    ctx.beginPath(); ctx.rect(0, 0, cv.width, cv.height);
    ctx.moveTo(q[0][0], q[0][1]); for (let i = 3; i >= 0; i--) ctx.lineTo(q[i][0], q[i][1]); ctx.closePath();
    ctx.fillStyle = 'rgba(0,0,0,.45)'; ctx.fill('evenodd');
    ctx.restore();
    ctx.lineWidth = 2.5 * v.dpr; ctx.strokeStyle = '#3fd07a';
    ctx.beginPath(); q.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])); ctx.closePath(); ctx.stroke();
    q.forEach((p, i) => {
      ctx.beginPath(); ctx.arc(p[0], p[1], 16 * v.dpr, 0, Math.PI * 2);
      ctx.fillStyle = i === st.drag ? 'rgba(255,200,0,.35)' : 'rgba(63,208,122,.25)'; ctx.fill();
      ctx.lineWidth = 3 * v.dpr; ctx.strokeStyle = i === st.drag ? '#ffc800' : '#3fd07a'; ctx.stroke();
    });
    if (st.drag >= 0) drawLoupe(q[st.drag], st.quad[st.drag]);
  }

  function drawLoupe(scr, imgPt) {
    const { ctx, view: v, canvas: cv } = st;
    const R = 70 * v.dpr, zoom = 4;
    let cx = scr[0], cy = scr[1] - R - 40 * v.dpr;
    if (cy - R < 0) cy = scr[1] + R + 40 * v.dpr;
    cx = Math.max(R, Math.min(cv.width - R, cx));
    const srcR = R / (v.s * zoom);
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.clip();
    ctx.fillStyle = '#000'; ctx.fillRect(cx - R, cy - R, 2 * R, 2 * R);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(st.img, imgPt[0] - srcR, imgPt[1] - srcR, 2 * srcR, 2 * srcR, cx - R, cy - R, 2 * R, 2 * R);
    ctx.strokeStyle = '#ff3b30'; ctx.lineWidth = 1.5 * v.dpr;
    ctx.beginPath(); ctx.moveTo(cx - R, cy); ctx.lineTo(cx + R, cy); ctx.moveTo(cx, cy - R); ctx.lineTo(cx, cy + R); ctx.stroke();
    ctx.restore();
    ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.lineWidth = 3 * v.dpr; ctx.strokeStyle = '#fff'; ctx.stroke();
  }

  function evPos(e) {
    const r = st.canvas.getBoundingClientRect();
    return [(e.clientX - r.left) * st.view.dpr, (e.clientY - r.top) * st.view.dpr];
  }

  function bind() {
    const cv = document.getElementById('cornerCanvas');
    cv.addEventListener('pointerdown', (e) => {
      if (!st) return;
      const [x, y] = evPos(e);
      let best = -1, bd = 60 * st.view.dpr;
      st.quad.forEach((p, i) => { const s = toScr(p); const d = Math.hypot(s[0] - x, s[1] - y); if (d < bd) { bd = d; best = i; } });
      if (best < 0) return;
      st.drag = best; st.start = [x, y]; st.startPt = st.quad[best].slice();
      cv.setPointerCapture(e.pointerId);
      e.preventDefault(); draw();
    });
    cv.addEventListener('pointermove', (e) => {
      if (!st || st.drag < 0) return;
      const [x, y] = evPos(e);
      // pohyb se zpomalením 0.5 → jemné doladění
      const k = 0.5;
      const nx = st.startPt[0] + (x - st.start[0]) / st.view.s * k;
      const ny = st.startPt[1] + (y - st.start[1]) / st.view.s * k;
      st.quad[st.drag] = [Math.max(0, Math.min(st.iw - 1, nx)), Math.max(0, Math.min(st.ih - 1, ny))];
      draw();
    });
    const end = () => { if (st && st.drag >= 0) { st.drag = -1; draw(); } };
    cv.addEventListener('pointerup', end);
    cv.addEventListener('pointercancel', end);
    window.addEventListener('resize', () => { if (st && document.getElementById('scr-corners').classList.contains('active')) resize(); });
    document.getElementById('cornerOk').addEventListener('click', () => {
      if (!st) return;
      const paper = document.getElementById('cornerPaper').value;
      const o = st.opts; const q = st.quad.map(p => [p[0] / (o.scale || 1), p[1] / (o.scale || 1)]);
      o.onDone && o.onDone(q, paper);
    });
    document.getElementById('cornerReset').addEventListener('click', () => {
      if (!st) return;
      st.quad = [[0, 0], [st.iw - 1, 0], [st.iw - 1, st.ih - 1], [0, st.ih - 1]]; draw();
    });
    document.getElementById('cornerFlat').addEventListener('click', () => {
      if (!st) return;
      st.opts.onFlat && st.opts.onFlat(document.getElementById('cornerPaper').value);
    });
    document.getElementById('cornerCancel').addEventListener('click', () => st && st.opts.onCancel && st.opts.onCancel());
    document.getElementById('cornerRetake').addEventListener('click', () => st && st.opts.onRetake && st.opts.onRetake());
  }

  return { open, resize, bind, get state() { return st; } };
})();
