/* flow.js – rychlé sledování pohybu telefonu v prohlížeči (bez Pythonu)
 *
 * Každý snímek z kamery se zmenší na ~192 px a porovná s předchozím: posun obrazu se
 * najde hledáním minima součtu absolutních rozdílů v pyramidě (48 → 96 → 192 px),
 * nakonec subpixelově (parabola). Trvá pár ms, běží 15–30× za sekundu, takže pokyny
 * „Zpomalte / Držte klidně“ a poloha na minimapě reagují hned – Python (ORB lícování
 * na přehled) jen občas zpřesní absolutní polohu.
 * K tomu gyroskop (DeviceMotion): rychlé otáčení = rozmazané snímky, i když obraz
 * nemá kresbu, podle které by šel posun změřit.
 */
'use strict';

const Flow = (() => {
  const W = 192;              // šířka obrazu pro odhad pohybu
  const LEVELS = 3;           // pyramida 192 → 96 → 48
  const R0 = 6;               // hledání ±6 px na nejhrubší úrovni = ±24 px ve 192 px

  /** šedotón Uint8 → pásmová propust (odečte se rozmazané pozadí → světlo a stín nevadí) */
  function bandpass(g, w, h) {
    const n = w * h, out = new Float32Array(n), tmp = new Float32Array(n);
    const r = 4, k = 2 * r + 1;
    for (let y = 0; y < h; y++) {               // vodorovný box filtr
      let s = 0; const o = y * w;
      for (let x = -r; x <= r; x++) s += g[o + Math.min(w - 1, Math.max(0, x))];
      for (let x = 0; x < w; x++) {
        tmp[o + x] = s / k;
        s += g[o + Math.min(w - 1, x + r + 1)] - g[o + Math.max(0, x - r)];
      }
    }
    for (let x = 0; x < w; x++) {               // svislý
      let s = 0;
      for (let y = -r; y <= r; y++) s += tmp[Math.min(h - 1, Math.max(0, y)) * w + x];
      for (let y = 0; y < h; y++) {
        out[y * w + x] = g[y * w + x] - s / k;
        s += tmp[Math.min(h - 1, y + r + 1) * w + x] - tmp[Math.max(0, y - r) * w + x];
      }
    }
    return out;
  }

  function down2(a, w, h) {
    const w2 = w >> 1, h2 = h >> 1, out = new Float32Array(w2 * h2);
    for (let y = 0; y < h2; y++) for (let x = 0; x < w2; x++) {
      const i = 2 * y * w + 2 * x;
      out[y * w2 + x] = 0.25 * (a[i] + a[i + 1] + a[i + w] + a[i + w + 1]);
    }
    return { a: out, w: w2, h: h2 };
  }

  function pyramid(g, w, h) {
    const lv = [{ a: bandpass(g, w, h), w, h }];
    for (let i = 1; i < LEVELS; i++) lv.push(down2(lv[i - 1].a, lv[i - 1].w, lv[i - 1].h));
    return lv;
  }

  /** průměrný absolutní rozdíl cur(x) – prev(x + d) ve vnitřní oblasti */
  function sad(prev, cur, w, h, dx, dy, m) {
    let s = 0, n = 0;
    const x0 = m, x1 = w - m, y0 = m, y1 = h - m;
    for (let y = y0; y < y1; y++) {
      const oc = y * w, op = (y + dy) * w + dx;
      for (let x = x0; x < x1; x++) { s += Math.abs(cur[oc + x] - prev[op + x]); }
      n += x1 - x0;
    }
    return n ? s / n : 1e9;
  }

  /** posun cur proti prev (px na nejjemnější úrovni) + jistota 0..1 */
  function estimate(P, C) {
    let dx = 0, dy = 0, best = 0, costs = null;
    for (let l = LEVELS - 1; l >= 0; l--) {
      const { a: pa, w, h } = P[l], ca = C[l].a;
      const R = l === LEVELS - 1 ? R0 : 2;
      const cx = l === LEVELS - 1 ? 0 : dx * 2, cy = l === LEVELS - 1 ? 0 : dy * 2;
      const m = Math.max(R0, Math.abs(cx) + R + 1, Math.abs(cy) + R + 1);
      if (2 * m + 8 > Math.min(w, h)) return { dx: 0, dy: 0, conf: 0 };
      let bx = cx, by = cy; best = Infinity;
      const side = 2 * R + 1; costs = new Float32Array(side * side);
      for (let oy = -R; oy <= R; oy++) for (let ox = -R; ox <= R; ox++) {
        const c = sad(pa, ca, w, h, cx + ox, cy + oy, m);
        costs[(oy + R) * side + ox + R] = c;
        if (c < best) { best = c; bx = cx + ox; by = cy + oy; }
      }
      dx = bx; dy = by;
      if (l === 0) {
        // subpixel + jistota (jak výrazné je minimum proti okolí)
        const ix = bx - cx + R, iy = by - cy + R, at = (x, y) => costs[y * side + x];
        let sx = 0, sy = 0;
        if (ix > 0 && ix < side - 1) { const a = at(ix - 1, iy), b = at(ix, iy), c = at(ix + 1, iy), d = a - 2 * b + c; if (d > 1e-6) sx = 0.5 * (a - c) / d; }
        if (iy > 0 && iy < side - 1) { const a = at(ix, iy - 1), b = at(ix, iy), c = at(ix, iy + 1), d = a - 2 * b + c; if (d > 1e-6) sy = 0.5 * (a - c) / d; }
        let mean = 0; for (const c of costs) mean += c; mean /= costs.length;
        const conf = Math.max(0, Math.min(1, (mean - best) / (mean + 1e-6) * 3));
        return { dx: dx + Math.max(-0.5, Math.min(0.5, sx)), dy: dy + Math.max(-0.5, Math.min(0.5, sy)), conf, texture: mean };
      }
    }
    return { dx, dy, conf: 0 };
  }

  /* ---------------- gyroskop ---------------- */
  const gyro = { rate: 0, on: false, t: 0 };
  function onMotion(e) {
    const r = e.rotationRate;
    if (!r || r.alpha == null) return;
    const v = Math.hypot(r.alpha || 0, r.beta || 0, r.gamma || 0);       // °/s
    gyro.rate = gyro.rate * 0.7 + v * 0.3;
    gyro.on = true; gyro.t = performance.now();
  }
  function startGyro() { window.addEventListener('devicemotion', onMotion); }
  function stopGyro() { window.removeEventListener('devicemotion', onMotion); gyro.on = false; gyro.rate = 0; }

  /** Sledovač: tracker.push(element) každý snímek → stav pohybu */
  class Tracker {
    constructor() {
      this.canvas = document.createElement('canvas');
      this.ctx = this.canvas.getContext('2d', { willReadFrequently: true });
      this.prev = null; this.tPrev = 0;
      this.speed = 0;            // šířek záběru za sekundu (vyhlazené)
      this.fps = 0; this.ms = 0; this.conf = 0; this.bright = 0;
      this.log = [];             // přírůstky posunu [{t, dx, dy}] v px obrazu šířky W
      this.w = W; this.h = 0;
    }
    reset() { this.prev = null; this.log = []; this.speed = 0; }
    /** el: video nebo canvas; t: čas v s (performance.now()/1000) */
    push(el, t) {
      const t0 = performance.now();
      const sw = el.videoWidth || el.width, sh = el.videoHeight || el.height;
      if (!sw || !sh) return null;
      const h = Math.max(16, Math.round(W * sh / sw));
      if (this.canvas.width !== W || this.canvas.height !== h) { this.canvas.width = W; this.canvas.height = h; this.prev = null; }
      this.h = h;
      this.ctx.drawImage(el, 0, 0, W, h);
      const d = this.ctx.getImageData(0, 0, W, h).data;
      const g = new Uint8Array(W * h);
      let sum = 0;
      for (let i = 0, j = 0; j < g.length; i += 4, j++) { g[j] = (d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8; sum += g[j]; }
      this.bright = sum / g.length;
      const pyr = pyramid(g, W, h);
      let res = { dx: 0, dy: 0, conf: 0 };
      if (this.prev) {
        res = estimate(this.prev, pyr);
        const dt = Math.max(1e-3, t - this.tPrev);
        // obraz se posune opačně než kamera; rychlost v šířkách záběru za sekundu
        let v = Math.hypot(res.dx, res.dy) / W / dt;
        if (res.conf < 0.08) v = this.speed;             // bez kresby se posun změřit nedá – drží se poslední
        if (gyro.on && performance.now() - gyro.t < 500) v = Math.max(v, gyro.rate / 60);   // ~60°/s ≈ šířka záběru
        this.speed = this.speed * 0.6 + v * 0.4;
        this.fps = this.fps * 0.85 + (1 / dt) * 0.15;
        if (res.conf >= 0.08) this.log.push({ t, dx: res.dx, dy: res.dy });
        if (this.log.length > 400) this.log.splice(0, this.log.length - 400);
      }
      this.prev = pyr; this.tPrev = t; this.conf = res.conf;
      this.ms = this.ms * 0.8 + (performance.now() - t0) * 0.2;
      return res;
    }
    /** součet posunu obrazu od času t (px šířky W) */
    since(t) {
      let dx = 0, dy = 0;
      for (const e of this.log) if (e.t > t) { dx += e.dx; dy += e.dy; }
      return { dx, dy };
    }
  }

  return { Tracker, W, estimate, pyramid, startGyro, stopGyro, gyro };
})();
