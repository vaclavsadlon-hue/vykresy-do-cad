/* review.js – náhled listu s vrstvami (posun/zoom prsty), upozornění, opravy textů a kót */
'use strict';

const Review = (() => {
  const $ = (id) => document.getElementById(id);
  let cv, ctx, img = null, pv = 1;        // img = náhled listu, pv = px náhledu / px listu
  let full = { w: 1, h: 1 };
  let view = { z: 1, x: 0, y: 0 };        // obrazovka = (px listu * pv) * z + x
  let data = { ai: null, segs: null, warnings: [] };
  let hl = null;                          // zvýrazněné místo {x,y,r}
  const layers = { sken: true, cary: false, zdi: true, otvory: true, koty: true, texty: true, mistnosti: true, necitelne: true, upozorneni: true };
  const pointers = new Map();
  let pinch = null;

  function init() {
    cv = $('revCanvas'); ctx = cv.getContext('2d');
    cv.addEventListener('pointerdown', (e) => { cv.setPointerCapture(e.pointerId); pointers.set(e.pointerId, [e.clientX, e.clientY]); pinch = null; });
    cv.addEventListener('pointermove', (e) => {
      if (!pointers.has(e.pointerId)) return;
      const prev = pointers.get(e.pointerId);
      pointers.set(e.pointerId, [e.clientX, e.clientY]);
      const dpr = window.devicePixelRatio || 1;
      if (pointers.size === 1) { view.x += (e.clientX - prev[0]) * dpr; view.y += (e.clientY - prev[1]) * dpr; draw(); }
      else if (pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        const d = Math.hypot(a[0] - b[0], a[1] - b[1]), c = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        if (pinch) zoomAt(c[0], c[1], d / pinch.d, c[0] - pinch.c[0], c[1] - pinch.c[1]);
        pinch = { d, c };
      }
    });
    const up = (e) => { pointers.delete(e.pointerId); pinch = null; };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('wheel', (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
    cv.addEventListener('dblclick', (e) => zoomAt(e.clientX, e.clientY, 2));
    for (const el of document.querySelectorAll('#revLayers input')) {
      el.checked = !!layers[el.dataset.layer];
      el.addEventListener('change', () => { layers[el.dataset.layer] = el.checked; draw(); });
    }
    $('revFit').addEventListener('click', fit);
    window.addEventListener('resize', () => { if ($('scr-review').classList.contains('active')) { resize(); } });
  }

  function zoomAt(cx, cy, f, dx = 0, dy = 0) {
    const r = cv.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    const x = (cx - r.left) * dpr, y = (cy - r.top) * dpr;
    const nz = Math.max(0.05, Math.min(40, view.z * f));
    f = nz / view.z;
    view.x = x - (x - view.x) * f + dx * dpr; view.y = y - (y - view.y) * f + dy * dpr; view.z = nz;
    draw();
  }

  function resize() {
    const r = cv.parentElement.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    cv.width = Math.max(1, Math.round(r.width * dpr)); cv.height = Math.max(1, Math.round(r.height * dpr));
    cv.style.width = r.width + 'px'; cv.style.height = r.height + 'px';
    if (!view.fitted) fit(); else draw();
  }

  function fit() {
    if (!img) return;
    const z = Math.min(cv.width / img.width, cv.height / img.height) * 0.96;
    view = { z, x: (cv.width - img.width * z) / 2, y: (cv.height - img.height * z) / 2, fitted: true };
    draw();
  }

  /** sheet: {canvas náhledu, full_w, full_h} */
  function setSheet(previewCanvas, fw, fh) {
    img = previewCanvas; full = { w: fw, h: fh }; pv = previewCanvas.width / fw;
    view.fitted = false; hl = null;
    if (cv && document.getElementById('scr-review').classList.contains('active')) resize();
  }
  function setData(d) { Object.assign(data, d); draw(); }

  /** přiblížit na místo v px listu */
  function zoomTo(x, y, r = 0) {
    if (x == null || !img) return;
    const z = Math.max(view.z, Math.min(cv.width, cv.height) / Math.max(300 * pv, (r * 4 + 200) * pv));
    view.z = Math.min(z, 12);
    view.x = cv.width / 2 - x * pv * view.z; view.y = cv.height / 2 - y * pv * view.z;
    hl = { x, y, r: Math.max(r, 60) };
    draw();
  }

  function draw() {
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = '#2a2d33'; ctx.fillRect(0, 0, cv.width, cv.height);
    if (!img) return;
    const k = pv * view.z;
    ctx.setTransform(k, 0, 0, k, view.x, view.y);      // kreslíme v px listu
    const lw = (px) => px * (window.devicePixelRatio || 1) / k;
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, full.w, full.h);
    if (layers.sken) { ctx.imageSmoothingEnabled = view.z < 2; ctx.drawImage(img, 0, 0, full.w, full.h); }
    const ai = data.ai;
    const line = (x1, y1, x2, y2) => { ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); };
    if (layers.cary && data.segs) {
      ctx.beginPath(); ctx.strokeStyle = 'rgba(0,150,255,.8)'; ctx.lineWidth = lw(1.5);
      for (const s of data.segs) line(s[0], s[1], s[2], s[3]);
      ctx.stroke();
    }
    if (ai) {
      if (layers.zdi) for (const w of ai.walls || []) {
        ctx.beginPath(); line(w.x1, w.y1, w.x2, w.y2);
        ctx.strokeStyle = 'rgba(220,40,40,.35)'; ctx.lineWidth = Math.max(w.thickness_px || 0, lw(3)); ctx.stroke();
        ctx.beginPath(); line(w.x1, w.y1, w.x2, w.y2); ctx.strokeStyle = '#d02828'; ctx.lineWidth = lw(1.5); ctx.stroke();
      }
      if (layers.otvory) for (const o of ai.openings || []) {
        ctx.beginPath(); line(o.x1, o.y1, o.x2, o.y2);
        ctx.strokeStyle = o.kind === 'window' ? '#00a3c4' : '#e08a00'; ctx.lineWidth = lw(5); ctx.stroke();
        if (o.hinge_x != null && o.swing_x != null) {
          ctx.beginPath(); line(o.hinge_x, o.hinge_y, o.swing_x, o.swing_y); ctx.lineWidth = lw(1.5); ctx.setLineDash([lw(4), lw(3)]); ctx.stroke(); ctx.setLineDash([]);
          ctx.beginPath(); ctx.arc(o.hinge_x, o.hinge_y, lw(4), 0, 7); ctx.fillStyle = '#e08a00'; ctx.fill();
        }
      }
      if (layers.koty) for (const d of ai.dimensions || []) {
        const bad = d.confidence === 'low' || d.value_mm === null;
        ctx.beginPath(); line(d.x1, d.y1, d.x2, d.y2); ctx.strokeStyle = bad ? '#ff2d55' : '#2e9d3a'; ctx.lineWidth = lw(1.5); ctx.stroke();
        for (const [x, y] of [[d.x1, d.y1], [d.x2, d.y2]]) { ctx.beginPath(); ctx.arc(x, y, lw(3), 0, 7); ctx.fillStyle = ctx.strokeStyle; ctx.fill(); }
        label(d.value_text, d.text_x, d.text_y, bad ? '#ff2d55' : '#2e9d3a', lw);
      }
      if (layers.texty) for (const t of ai.texts || []) label(t.text, t.x, t.y, t.confidence === 'low' ? '#ff2d55' : '#6b3fd6', lw, false, t.height_px);
      if (layers.mistnosti) for (const r of ai.rooms || []) label(`${r.number} ${r.name}${r.area_m2 ? ' ' + r.area_m2 + ' m²' : ''}`, r.label_x, r.label_y, '#0057d9', lw, true);
      if (layers.necitelne) for (const u of ai.unreadable || []) {
        ctx.fillStyle = 'rgba(255,45,85,.18)'; ctx.fillRect(u.x0, u.y0, u.x1 - u.x0, u.y1 - u.y0);
        ctx.strokeStyle = '#ff2d55'; ctx.lineWidth = lw(2); ctx.setLineDash([lw(6), lw(4)]); ctx.strokeRect(u.x0, u.y0, u.x1 - u.x0, u.y1 - u.y0); ctx.setLineDash([]);
      }
    }
    if (layers.upozorneni) data.warnings.forEach((w, i) => {
      if (w.x == null) return;
      const r = lw(11);
      ctx.beginPath(); ctx.arc(w.x, w.y, r, 0, 7);
      ctx.fillStyle = w.level === 'info' ? '#1e88e5' : w.level === 'error' ? '#c62828' : '#f9a825'; ctx.fill();
      ctx.lineWidth = lw(2); ctx.strokeStyle = '#fff'; ctx.stroke();
      ctx.fillStyle = '#fff'; ctx.font = `bold ${lw(12)}px system-ui`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(String(i + 1), w.x, w.y + lw(0.5));
    });
    if (hl) {
      ctx.beginPath(); ctx.arc(hl.x, hl.y, hl.r, 0, 7); ctx.strokeStyle = '#ff00d4'; ctx.lineWidth = lw(3); ctx.stroke();
    }
  }

  function label(text, x, y, color, lw, bold, hpx) {
    if (!text || x == null) return;
    // skutečná velikost písma na listu, ale čitelná: 8–13 px na obrazovce
    const fs = Math.max(lw(8), Math.min(lw(13), (hpx || full.w * 0.006) * 1.1));
    ctx.font = `${bold ? 'bold ' : ''}${fs}px system-ui`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    const w = ctx.measureText(text).width + lw(6);
    ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.fillRect(x - w / 2, y - fs * 0.7, w, fs * 1.4);
    ctx.fillStyle = color; ctx.fillText(text, x, y);
  }

  return { init, resize, fit, setSheet, setData, zoomTo, draw };
})();
