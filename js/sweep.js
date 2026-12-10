/* sweep.js – „Průjezd“: přehled celého listu + pomalý průjezd zblízka → složený sken ve vysokém rozlišení
 *
 * Dvě nezávislé smyčky:
 *  - rychlá (každý snímek videa, 15–30 fps): Flow měří posun obrazu a gyroskop otáčení →
 *    okamžité pokyny (Zpomalte / Držte klidně …), poloha na minimapě se posouvá mrtvým výpočtem
 *  - pomalá (Python ve Web Workeru, vždy jen jeden požadavek, vždy nejnovější snímek – nic se
 *    nehromadí): ORB lícování na přehled → absolutní poloha, ostrost, rozhodnutí o uložení
 *    detailního snímku v plném rozlišení
 */
'use strict';

const Sweep = (() => {
  const SMALL_W = 640;          // snímek pro lícování v Pythonu
  const KF_MAX = 2560;          // max. šířka ukládaného detailního snímku
  let src = null, running = false, paused = false, ref = null, wakeLock = null, onFinish = null;
  let flow = null, anchor = null, lastLoc = null, lastLocT = 0, lastOkT = 0, tilt = 0;
  let adv = { text: '', level: '', t: 0 }, phaseName = '', pyCount = 0, tTrack = 0;
  let sensorsAsked = null;
  const simStats = { err: [], n: 0 };
  const $ = (id) => document.getElementById(id);
  const now = () => performance.now() / 1000;

  /* ---------------- zdroje snímků ---------------- */
  class CameraSource {
    constructor(video) { this.video = video; this.full = Img.makeCanvas(2, 2); }
    get view() { return this.video; }
    async start() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia)
        throw new Error('Kamera není dostupná. Appka musí běžet přes HTTPS (nebo localhost) a prohlížeč musí mít povolenou kameru.');
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 3840 }, height: { ideal: 2160 }, frameRate: { ideal: 30 } },
      });
      this.video.srcObject = this.stream;
      this.video.setAttribute('playsinline', ''); this.video.muted = true;
      await this.video.play();
      this.track = this.stream.getVideoTracks()[0];
      try { await this.track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] }); } catch (e) { /* nepodporováno */ }
      const caps = this.track.getCapabilities ? this.track.getCapabilities() : {};
      this.canTorch = !!caps.torch;
      this.photoW = 0;
      if (window.ImageCapture) {
        try {
          this.ic = new ImageCapture(this.track);
          const pc = await this.ic.getPhotoCapabilities();
          this.photoW = pc && pc.imageWidth ? pc.imageWidth.max : 0;
        } catch (e) { this.ic = null; }
      }
      Diag.camera(this.track, { video_w: this.video.videoWidth, video_h: this.video.videoHeight, photo_w: this.photoW });
      return { w: this.video.videoWidth, h: this.video.videoHeight, torch: this.canTorch, photoW: this.photoW };
    }
    /** po návratu z nativního fotoaparátu (iOS) bývá stream zastavený → znovu spustit */
    async ensure() {
      const dead = !this.track || this.track.readyState === 'ended' || this.track.muted || this.video.paused || !this.video.videoWidth;
      if (!dead) return;
      this.stop();
      await this.start();
    }
    async torch(on) {
      if (!this.canTorch) return false;
      try { await this.track.applyConstraints({ advanced: [{ torch: on }] }); return true; } catch (e) { return false; }
    }
    /** fotka celého listu v co nejvyšším rozlišení: ImageCapture.takePhoto (Android), jinak snímek z videa */
    async overview() {
      if (this.ic) {
        try {
          const opts = this.photoW ? { imageWidth: this.photoW } : {};
          const blob = await this.ic.takePhoto(opts);
          return { image: await Img.fileToBitmap(blob), source: 'takePhoto' };
        } catch (e) { Diag.event('error', { where: 'takePhoto', message: e.message }); }
      }
      const [w, h] = Img.srcSize(this.video);
      const c = Img.makeCanvas(w, h);
      c.getContext('2d').drawImage(this.video, 0, 0, w, h);
      return { image: c, source: 'video' };
    }
    /** aktuální snímek → canvas (max KF_MAX px na šířku) */
    frame() {
      const [w, h] = Img.srcSize(this.video);
      if (!w) return null;
      const s = Math.min(1, KF_MAX / Math.max(w, h));
      const fw = Math.round(w * s), fh = Math.round(h * s);
      if (this.full.width !== fw || this.full.height !== fh) { this.full.width = fw; this.full.height = fh; }
      this.full.getContext('2d').drawImage(this.video, 0, 0, fw, fh);
      return { canvas: this.full, t: now() };
    }
    stop() { if (this.stream) this.stream.getTracks().forEach(t => t.stop()); this.stream = null; this.track = null; }
  }

  /**
   * Simulovaná kamera pro ověření bez telefonu: virtuální kamera nad realistickým listem
   * (tests/data/real/list_realny.jpg – slabá tužka, zažloutlý papír) jede hadovitě po řádcích,
   * jeden úsek schválně rychle (má se objevit „Zpomalte!“). Skutečná poloha je známá → měří se
   * chyba polohy na minimapě.
   */
  class SimCamera {
    constructor(canvas) {
      this.canvas = canvas; this.ctx = canvas.getContext('2d');
      this.full = Img.makeCanvas(1280, 720);
      this.t0 = 0; this.moving = false; this.pose = null;
    }
    get view() { return this.canvas; }
    async start() {
      let bm = null;
      for (const u of ['tests/data/real/list_realny.jpg', 'tests/data/vykres_300dpi.png']) {
        try { bm = await Img.urlToBitmap(u); break; } catch (e) { /* další */ }
      }
      if (!bm) throw new Error('Chybí testovací list – spusťte python tests/make_synthetic.py a tests/make_scan_data.py');
      this.bm = bm;
      this.pxmm = Img.srcSize(bm)[0] / 420;
      this.canvas.width = 1280; this.canvas.height = 720; this.canvas.hidden = false;
      this.path = this.buildPath();
      this.renderOverviewView();
      return { w: 1280, h: 720, torch: false, sim: true };
    }
    buildPath() {
      // waypointy [x, y, rychlost mm/s do bodu]; záběr 130 mm na šířku
      const P = [[60, 50, 0]];
      const rows = [50, 102, 154, 206, 258];
      rows.forEach((y, i) => {
        const [xa, xb] = i % 2 ? [360, 60] : [60, 360];
        if (i) P.push([xa, y, 30]);
        if (i === 1) { P.push([(xa + xb) / 2, y, 30]); P.push([xb, y, 110]); }     // schválně rychle
        else P.push([xb, y, 32]);
      });
      let t = 1.5;                                              // chvíli stát na začátku
      const out = [{ x: P[0][0], y: P[0][1], t: 0 }, { x: P[0][0], y: P[0][1], t }];
      for (let i = 1; i < P.length; i++) {
        const d = Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]);
        t += d / P[i][2];
        out.push({ x: P[i][0], y: P[i][1], t });
        if (P[i][2] < 50 && i % 2 === 0) { t += 0.8; out.push({ x: P[i][0], y: P[i][1], t }); }   // zastavení na konci řádku
      }
      return out;
    }
    poseAt(t) {
      const p = this.path;
      if (t >= p[p.length - 1].t) return null;
      let i = 1;
      while (i < p.length && p[i].t < t) i++;
      const a = p[i - 1], b = p[i], u = (t - a.t) / Math.max(1e-6, b.t - a.t);
      const wob = Math.sin(t * 1.3) * 1.5, wob2 = Math.cos(t * 0.9) * 1.2;
      return { cx: a.x + (b.x - a.x) * u + wob, cy: a.y + (b.y - a.y) * u + wob2, foot: 130 + Math.sin(t * 0.4) * 6, ang: Math.sin(t * 0.5) * 3 };
    }
    draw(ctx, W, H, pose) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.fillStyle = '#3c4f66'; ctx.fillRect(0, 0, W, H);
      const s = W / pose.foot / this.pxmm;
      ctx.save();
      ctx.translate(W / 2, H / 2); ctx.rotate(pose.ang * Math.PI / 180); ctx.scale(s, s);
      ctx.translate(-pose.cx * this.pxmm, -pose.cy * this.pxmm);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(this.bm, 0, 0);
      ctx.restore();
      // nerovnoměrné světlo
      const g = ctx.createLinearGradient(0, 0, W, H * 0.4);
      g.addColorStop(0, '#ffffff'); g.addColorStop(1, '#a8a8a8');
      ctx.globalCompositeOperation = 'multiply'; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      ctx.globalCompositeOperation = 'source-over';
    }
    renderOverviewView() { this.draw(this.ctx, 1280, 720, { cx: 210, cy: 148.5, foot: 420 / 0.8, ang: 2 }); }
    async ensure() { }
    async torch() { return false; }
    async overview() {
      const c = Img.makeCanvas(1920, 1080);
      this.draw(c.getContext('2d'), 1920, 1080, { cx: 210, cy: 148.5, foot: 420 / 0.8, ang: 2 });
      return { image: c, source: 'sim-video' };
    }
    startMoving() { this.moving = true; this.t0 = now(); }
    tick(t) {
      if (!this.moving) return true;
      this.pose = this.poseAt(t - this.t0);
      if (!this.pose) { this.moving = false; return false; }
      this.draw(this.ctx, 1280, 720, this.pose);
      return true;
    }
    frame() {
      const c = this.full.getContext('2d');
      c.drawImage(this.canvas, 0, 0);
      return { canvas: this.full, t: now(), pose: this.pose };
    }
    stop() { this.moving = false; this.canvas.hidden = true; }
  }

  /* ---------------- UI ---------------- */
  function phase(p) {
    phaseName = p;
    for (const el of document.querySelectorAll('#scr-sweep [data-phase]')) el.hidden = !el.dataset.phase.split(' ').includes(p);
    $('scr-sweep').dataset.phase = p;
  }

  function setAdvice(text, level, arrowDeg) {
    const el = $('swAdvice');
    if (el.textContent !== text) { el.textContent = text; Diag.event('advice', { text }); }
    el.className = 'advice lvl-' + (level || 'info');
    const ar = $('swArrow');
    if (arrowDeg == null) ar.hidden = true;
    else { ar.hidden = false; ar.style.transform = `translate(-50%, -50%) rotate(${arrowDeg}deg)`; }
  }

  /** iOS: povolení pohybových senzorů musí zaznít přímo v klepnutí (před prvním await) */
  function prime() {
    try {
      const reqs = [];
      if (window.DeviceOrientationEvent && typeof DeviceOrientationEvent.requestPermission === 'function') reqs.push(DeviceOrientationEvent.requestPermission());
      if (window.DeviceMotionEvent && typeof DeviceMotionEvent.requestPermission === 'function') reqs.push(DeviceMotionEvent.requestPermission());
      sensorsAsked = Promise.all(reqs.map(p => p.catch(() => 'denied')));
    } catch (e) { sensorsAsked = Promise.resolve([]); }
  }

  async function begin({ sim = false, finish }) {
    onFinish = finish;
    ref = null; lastLoc = null; anchor = null; pyCount = 0;
    simStats.err = []; simStats.n = 0;
    Diag.begin(sim ? 'průjezd-simulace' : 'průjezd');
    await PY.call('sweep_reset');
    phase('overview');
    setAdvice('Vyfoťte celý list shora – musí být vidět všechny 4 rohy.', 'info');
    $('swCount').textContent = '';
    const video = $('swVideo'), simc = $('swSimCanvas');
    src = sim ? new SimCamera(simc) : new CameraSource(video);
    video.hidden = sim; simc.hidden = !sim;
    flow = new Flow.Tracker();
    try {
      const info = await src.start();
      $('swTorch').hidden = !info.torch;
      const hi = info.photoW >= 3000 || info.w >= 3000;
      $('swRes').textContent = info.sim ? 'simulace' : `kamera ${info.w}×${info.h}` + (info.photoW ? `, foto ${info.photoW} px` : '');
      $('swNativeHint').hidden = hi && !info.sim;
    } catch (e) {
      stop();
      throw e;
    }
    running = true;
    startSensors();
    try { if (navigator.wakeLock) wakeLock = await navigator.wakeLock.request('screen'); } catch (e) { /* nic */ }
    fastLoop();
  }

  async function startSensors() {
    if (sensorsAsked) { try { await sensorsAsked; } catch (e) { /* nic */ } }
    window.addEventListener('deviceorientation', onOrient);
    Flow.startGyro();
  }
  function onOrient(e) {
    if (e.beta == null) return;
    // telefon držený displejem nahoru nad stolem: beta ≈ 0, gamma ≈ 0
    tilt = Math.max(Math.abs(e.beta), Math.abs(e.gamma || 0));
  }

  /* ---------------- přehled ---------------- */
  async function shootOverview() {
    $('swShoot').disabled = true;
    try {
      const ov = await src.overview();
      await useOverview(ov.image, ov.source);
    } catch (e) { App.error(e); } finally { $('swShoot').disabled = false; }
  }

  async function nativeOverview(file) {
    App.addOriginal(file, 'prehled');
    try {
      const bm = await Img.fileToBitmap(file);
      await useOverview(bm, 'fotoaparát');
    } catch (e) { App.error(e); }
  }

  async function useOverview(bm, source) {
    const t0 = performance.now();
    App.busy('Hledám okraje listu…');
    let det, g;
    try {
      g = Img.toGray(bm, 0);
      det = await PY.call('load_photo', { w: g.w, h: g.h, paper: App.settings.paper }, g.gray);
    } finally { App.idle(); }
    const [bw, bh] = Img.srcSize(bm);
    Diag.event('overview', { source, w: bw, h: bh, found: det.found, confidence: det.confidence, partial: det.partial, ms: performance.now() - t0 });
    if (det.partial && !det.quality) App.toast('List není celý v záběru (roh leží na okraji fotky). Vyfoťte přehled znovu tak, aby byly vidět všechny 4 rohy – jinak bude sken zkreslený.', 9000);
    const sc = bw / g.w;
    App.show('corners');
    Corners.open({
      image: bm, title: 'Rohy přehledového snímku', found: det.found,
      quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), scale: sc, paper: App.settings.paper,
      quality: det.quality,
      onRetake: () => { App.show('sweep'); src.ensure().catch(() => {}); },
      onDone: async (quad, paper) => {
        App.busy('Připravuji sledování listu…');
        try {
          const r = await PY.call('rectify', { quad, paper, role: 'reference' });
          ref = r;
          ref.prev = Img.grayToCanvas(r._bin, r.prev_w, r.prev_h);
          ref.cov = null; ref.covered = 0; ref.nkf = 0;
          Diag.event('reference', { w: r.w, h: r.h, dpi: r.dpi, native_dpi: r.native_dpi, n_kp: r.n_kp, ms: r.ms, source });
          App.settings.paper = paper; App.saveSettings();
          App.show('sweep');
          await src.ensure();
          startTracking();
        } catch (e) { App.error(e); } finally { App.idle(); }
      },
      onCancel: () => { App.show('sweep'); src.ensure().catch(() => {}); },
    });
  }

  /* ---------------- sledování ---------------- */
  function startTracking() {
    phase('track');
    setAdvice('Přibližte telefon na ~1/4 listu a pomalu přejíždějte po kresbě – řádek po řádku.', 'info');
    paused = false; tTrack = now();
    flow.reset(); anchor = null; lastLoc = null;
    if (src.startMoving) src.startMoving();
    drawMap(null);
    pyLoop();
  }

  /** rychlá smyčka – každý snímek videa */
  function fastLoop() {
    if (!running) return;
    const t = now();
    let alive = true;
    if (src.tick) alive = src.tick(t);
    if (phaseName === 'track' && !paused) {
      if (alive === false && src instanceof SimCamera) { setAdvice('Simulace dokončena – klepněte „Hotovo – složit“.', 'ok'); }
      else {
        const r = flow.push(src.view, t);
        if (r) guide(t);
      }
    }
    if (src instanceof CameraSource && src.video.requestVideoFrameCallback) src.video.requestVideoFrameCallback(() => fastLoop());
    else requestAnimationFrame(fastLoop);
  }

  /** pomalá smyčka – Python, jeden požadavek najednou, vždy nejnovější snímek */
  async function pyLoop() {
    let lastDiag = 0;
    while (running && phaseName === 'track') {
      if (paused) { await sleep(150); continue; }
      const f = src.frame();
      if (!f) { await sleep(100); continue; }
      const t0 = performance.now();
      const small = Img.toGray(f.canvas, SMALL_W);
      try {
        const motion = flow.speed;
        const loc = await PY.call('track', { w: small.w, h: small.h, t: f.t, min_new: 0.25, motion }, small.gray);
        pyCount++;
        lastLoc = loc; lastLocT = now();
        if (loc.ok) {
          lastOkT = lastLocT;
          setAnchor(loc, f.t, small.w, small.h);
          if (f.pose) simCheck(f.pose, loc.center_mm);
        }
        Diag.event('track', { ok: loc.ok, why: loc.why, ms: loc.ms, rt: performance.now() - t0, n_kp: loc.n_kp, n_good: loc.n_good,
          inliers: loc.inliers, sharp_rel: loc.sharp_rel, content: loc.content, frac_sheet: loc.frac_sheet, motion,
          ms_prep: loc.ms_prep, ms_match: loc.ms_match, capture: loc.capture });
        if (loc.capture) {
          const tk = performance.now();
          const g = Img.toGray(f.canvas, 0);
          const k = await PY.call('add_keyframe', { w: g.w, h: g.h }, g.gray);
          if (k.added) {
            flash(); ref.cov = k.coverage; ref.covered = k.covered; ref.nkf = k.n_kf;
            if (navigator.vibrate) navigator.vibrate(25);
            Diag.event('keyframe', { w: g.w, h: g.h, ms: performance.now() - tk, covered: k.covered });
          }
        }
        if (Diag.on && performance.now() - lastDiag > 1000) {
          lastDiag = performance.now();
          Diag.event('flow', { fps: flow.fps, ms: flow.ms, conf: flow.conf, speed: flow.speed, gyro: Flow.gyro.on, gyro_rate: Flow.gyro.rate, tilt, bright: flow.bright });
        }
        showHud(loc, performance.now() - t0);
      } catch (e) {
        console.error(e); Diag.event('error', { where: 'track', message: e.message });
        setAdvice('Chyba sledování: ' + e.message, 'bad'); await sleep(500);
      }
      await sleep(0);
    }
  }

  function setAnchor(loc, t, w, h) {
    const c = loc.corners_mm;
    const ex = [((c[1][0] - c[0][0]) + (c[2][0] - c[3][0])) / 2 / w, ((c[1][1] - c[0][1]) + (c[2][1] - c[3][1])) / 2 / w];
    const ey = [((c[3][0] - c[0][0]) + (c[2][0] - c[1][0])) / 2 / h, ((c[3][1] - c[0][1]) + (c[2][1] - c[1][1])) / 2 / h];
    anchor = { t, corners: c, center: loc.center_mm, ex, ey, k: w / Flow.W, frac: loc.frac_sheet };
  }

  /** aktuální poloha záběru na listu (mm): poslední poloha z Pythonu + posun změřený od té doby v JS */
  function pose(t) {
    if (!anchor || t - anchor.t > 6) return null;
    const d = flow.since(anchor.t), k = anchor.k;
    // cur(x) = prev(x + d) → bod listu pod středem se posunul o J·d
    const ox = (anchor.ex[0] * d.dx + anchor.ey[0] * d.dy) * k, oy = (anchor.ex[1] * d.dx + anchor.ey[1] * d.dy) * k;
    return { corners: anchor.corners.map(p => [p[0] + ox, p[1] + oy]), center: [anchor.center[0] + ox, anchor.center[1] + oy], age: t - anchor.t };
  }

  function simCheck(truePose, pyCenter) {
    simStats.n++;
    simStats.err.push(Math.hypot(pyCenter[0] - truePose.cx, pyCenter[1] - truePose.cy));
  }

  /** pokyny – priorita: náklon > rychlost > světlo > poloha (Python) > pokrytí */
  function guide(t) {
    const sp = flow.speed;
    const p = pose(t);
    if (src instanceof SimCamera && src.pose && p) {
      simStats.dr = simStats.dr || [];
      simStats.dr.push(Math.hypot(p.center[0] - src.pose.cx, p.center[1] - src.pose.cy));
      if (simStats.dr.length > 5000) simStats.dr.shift();
    }
    let text = 'Dobře – pomalu dál', level = 'ok', arrow = null;
    const locFresh = lastLoc && t - lastLocT < 2.5;
    const target = p ? nextTarget(p.center) : null;
    if (tilt > 18) { text = `Držte telefon rovně nad výkresem (náklon ${tilt.toFixed(0)}°)`; level = 'warn'; }
    else if (sp > 0.6) { text = 'Zpomalte!'; level = 'bad'; }
    else if (sp > 0.35) { text = 'Pomaleji'; level = 'warn'; }
    else if (flow.bright < 45) { text = 'Málo světla – rozsviťte nebo zapněte svítilnu'; level = 'warn'; }
    else if (!lastLoc) { text = 'Hledám polohu na listu – držte chvíli klidně'; level = 'info'; }
    else if (locFresh && !lastLoc.ok && lastLoc.why === 'blank') { text = 'Prázdný papír – najeďte na kresbu'; level = 'info'; if (target) arrow = target; }
    else if (t - lastOkT > 1.8) { text = 'Ztráta polohy – oddalte telefon, ať je vidět víc kresby'; level = 'warn'; }
    else if (locFresh && lastLoc.ok && lastLoc.frac_sheet > 0.45) { text = 'Přibližte telefon k výkresu'; level = 'warn'; }
    else if (locFresh && lastLoc.ok && lastLoc.frac_sheet < 0.035) { text = 'Oddalte telefon'; level = 'warn'; }
    else if (locFresh && lastLoc.ok && lastLoc.sharp_rel != null && lastLoc.sharp_rel < 0.7) { text = 'Rozmazané – držte telefon klidně'; level = 'bad'; }
    else if (ref && ref.covered >= 0.97) { text = 'Hotovo – klepněte „Složit“'; level = 'ok'; }
    else if (target && p && covered(p.center)) { text = 'Najeďte na nepokrytou část'; level = 'info'; arrow = target; }
    // hystereze: lehčí pokyn nepřebije těžší dřív než za 0,6 s (bez blikání)
    const rank = { bad: 3, warn: 2, info: 1, ok: 0 };
    if (text !== adv.text && rank[level] < rank[adv.level] && t - adv.t < 0.6) { drawMap(p); return; }
    if (text !== adv.text) adv = { text, level, t };
    setAdvice(text, level, arrow ? screenAngle(arrow, p) : null);
    const bar = $('swSpeedBar'), sv = Math.min(1, sp / 0.6);
    bar.style.width = Math.max(3, sv * 100) + '%';
    bar.className = 'bar ' + (sp > 0.6 ? 'bad' : sp > 0.35 ? 'warn' : 'ok');
    drawMap(p, arrow);
  }

  function cellOf(mm) {
    const [gh, gw] = ref.grid;
    const j = Math.floor(mm[0] / ref.paper_mm[0] * gw), i = Math.floor(mm[1] / ref.paper_mm[1] * gh);
    return (i < 0 || j < 0 || i >= gh || j >= gw) ? -1 : i * gw + j;
  }
  function covered(mm) { const k = cellOf(mm); return k < 0 || !ref.content[k] || (ref.cov && ref.cov[k]); }

  /** nejbližší nepokrytá buňka s kresbou (střed v mm) */
  function nextTarget(c) {
    if (!ref || !ref.grid) return null;
    const [gh, gw] = ref.grid, cw = ref.paper_mm[0] / gw, ch = ref.paper_mm[1] / gh;
    let best = null, bd = Infinity;
    for (let i = 0; i < gh; i++) for (let j = 0; j < gw; j++) {
      const k = i * gw + j;
      if (!ref.content[k] || (ref.cov && ref.cov[k])) continue;
      const x = (j + 0.5) * cw, y = (i + 0.5) * ch, d = Math.hypot(x - c[0], (y - c[1]) * 1.6);   // raději ve stejném řádku
      if (d < bd) { bd = d; best = [x, y]; }
    }
    return best;
  }

  /** směr k cíli na obrazovce (ve stupních) – převod vektoru na listu do souřadnic obrazu kamery */
  function screenAngle(target, p) {
    if (!anchor || !p) return null;
    const dx = target[0] - p.center[0], dy = target[1] - p.center[1];
    const [a, c] = anchor.ex, [b, d] = anchor.ey;          // [x;y]_mm = [a b; c d]·[u;v]_px
    const det = a * d - b * c;
    if (Math.abs(det) < 1e-12) return null;
    const u = (d * dx - b * dy) / det, v = (-c * dx + a * dy) / det;
    return Math.atan2(v, u) * 180 / Math.PI;
  }

  function showHud(loc, rt) {
    const cov = ref && ref.covered != null ? Math.round(ref.covered * 100) : 0;
    $('swCount').textContent = `Snímků: ${(ref && ref.nkf) || 0} · pokryto ${cov} % kresby`;
    $('swDone').classList.toggle('primary', cov >= 90);
    const el = $('swDiag');
    el.hidden = !Diag.on;
    if (Diag.on) el.textContent = `${flow.fps.toFixed(0)} fps · pohyb ${flow.ms.toFixed(1)} ms · Python ${loc.ms} ms (cyklus ${rt.toFixed(0)}) · body ${loc.n_kp ?? '–'} shody ${loc.n_good ?? '–'} inliery ${loc.inliers ?? '–'} · ostrost ${loc.sharp_rel != null ? loc.sharp_rel.toFixed(2) : '–'}`;
  }

  function drawMap(p, target) {
    const c = $('swMap');
    if (!ref || !ref.prev) return;
    const W = Math.min(200, Math.round(window.innerWidth * 0.42)), H = Math.round(W * ref.paper_mm[1] / ref.paper_mm[0]);
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== W * dpr) { c.width = W * dpr; c.height = H * dpr; c.style.width = W + 'px'; c.style.height = H + 'px'; }
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 0.85; ctx.drawImage(ref.prev, 0, 0, W, H); ctx.globalAlpha = 1;
    const [gh, gw] = ref.grid, cw = W / gw, ch = H / gh;
    for (let i = 0; i < gh; i++) for (let j = 0; j < gw; j++) {
      const k = i * gw + j, has = ref.content[k], done = ref.cov && ref.cov[k];
      if (done) { ctx.fillStyle = 'rgba(40,190,100,.45)'; ctx.fillRect(j * cw, i * ch, cw + .5, ch + .5); }
      else if (has) { ctx.fillStyle = 'rgba(255,140,0,.32)'; ctx.fillRect(j * cw, i * ch, cw + .5, ch + .5); }
    }
    const s = W / ref.paper_mm[0];
    if (target) {
      ctx.beginPath(); ctx.arc(target[0] * s, target[1] * s, 6, 0, 7);
      ctx.strokeStyle = '#ff6d00'; ctx.lineWidth = 2.5; ctx.stroke();
    }
    if (p) {
      ctx.beginPath();
      p.corners.forEach((q, i) => i ? ctx.lineTo(q[0] * s, q[1] * s) : ctx.moveTo(q[0] * s, q[1] * s));
      ctx.closePath();
      ctx.setLineDash(p.age > 1.5 ? [4, 3] : []);
      ctx.lineWidth = 2.5; ctx.strokeStyle = adv.level === 'bad' ? '#ff3b30' : adv.level === 'warn' ? '#ffcc00' : '#00e676'; ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.strokeRect(0.5, 0.5, W - 1, H - 1);
  }

  function flash() {
    const el = $('swFlash');
    el.classList.remove('on'); void el.offsetWidth; el.classList.add('on');
  }

  async function finish() {
    phase('compose');
    setAdvice('Skládám detailní snímky do jednoho skenu – chvíli strpení…', 'info');
    const st = await PY.call('sweep_status');
    if (!st.n_kf) App.toast('Nebyl uložen žádný detailní snímek – použije se jen přehled.');
    const off = PY.onProgress((p) => {
      if (p.stage === 'composite') { $('swProg').value = p.done / Math.max(1, p.total); $('swProgText').textContent = p.text; }
    });
    $('swProg').value = 0; $('swProgText').textContent = 'Skládám detailní snímky…';
    try {
      const r = await PY.call('composite', { out_dpi: 300 });
      Diag.event('composite', { used: r.used, keyframes: r.keyframes, coverage: r.coverage, dpi: r.dpi, s: r.s, track_calls: pyCount, track_s: now() - tTrack });
      stop();
      onFinish && onFinish(r);
    } catch (e) { App.error(e); Diag.event('error', { where: 'composite', message: e.message }); phase('track'); pyLoop(); } finally { off(); }
  }

  function stop() {
    running = false; phaseName = '';
    if (src) { src.torch && src.torch(false); src.stop(); }
    src = null;
    window.removeEventListener('deviceorientation', onOrient);
    Flow.stopGyro();
    if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  }

  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  function bind() {
    $('swShoot').addEventListener('click', shootOverview);
    $('swNative').addEventListener('change', (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) nativeOverview(f); });
    $('swDone').addEventListener('click', finish);
    $('swPause').addEventListener('click', () => { paused = !paused; $('swPause').textContent = paused ? 'Pokračovat' : 'Pauza'; $('swPause').dataset.icon = paused ? 'play' : 'pause'; if (!paused) flow.reset(); });
    $('swCancel').addEventListener('click', () => { stop(); App.show('home'); });
    $('swCancel2').addEventListener('click', () => { stop(); App.show('home'); });
    let torchOn = false;
    $('swTorch').addEventListener('click', async () => { torchOn = !torchOn; await src.torch(torchOn); $('swTorch').classList.toggle('on', torchOn); });
  }

  function debug() {
    const e = simStats.err, dr = simStats.dr || [];
    const med = (a) => a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null;
    const p90 = (a) => a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length * 0.9)] : null;
    return { pyCalls: pyCount, pyOk: e.length, pyErrMed: med(e), pyErrP90: p90(e), drN: dr.length, drErrMed: med(dr), drErrP90: p90(dr),
      fps: flow && flow.fps, flowMs: flow && flow.ms, kf: ref && ref.nkf, covered: ref && ref.covered, advice: adv.text };
  }

  return { begin, bind, stop, prime, debug, get running() { return running; } };
})();
