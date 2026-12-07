/* sweep.js – „Průjezd“: přehled celého listu + pomalý průjezd zblízka → složený sken ve vysokém rozlišení */
'use strict';

const Sweep = (() => {
  const SMALL_W = 640;          // snímek pro sledování polohy
  const KF_MAX = 2560;          // max. šířka ukládaného detailního snímku
  let src = null, running = false, paused = false, ref = null, lastLoc = null, tilt = null, wakeLock = null;
  let onFinish = null, nFrames = 0, tStart = 0;
  const $ = (id) => document.getElementById(id);

  /* ---------------- zdroje snímků ---------------- */
  class CameraSource {
    constructor(video) { this.video = video; this.full = Img.makeCanvas(2, 2); }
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
      return { w: this.video.videoWidth, h: this.video.videoHeight, torch: this.canTorch };
    }
    async torch(on) {
      if (!this.canTorch) return false;
      try { await this.track.applyConstraints({ advanced: [{ torch: on }] }); return true; } catch (e) { return false; }
    }
    /** fotka celého listu v co nejvyšším rozlišení */
    async overview() {
      if (window.ImageCapture && this.track) {
        try {
          const ic = new ImageCapture(this.track);
          const blob = await ic.takePhoto();
          return await Img.fileToBitmap(blob);
        } catch (e) { /* níže – snímek z videa */ }
      }
      const [w, h] = Img.srcSize(this.video);
      const c = Img.makeCanvas(w, h);
      c.getContext('2d').drawImage(this.video, 0, 0, w, h);
      return c;
    }
    /** aktuální snímek → canvas (max KF_MAX px na šířku) */
    frame() {
      const [w, h] = Img.srcSize(this.video);
      if (!w) return null;
      const s = Math.min(1, KF_MAX / w);
      const fw = Math.round(w * s), fh = Math.round(h * s);
      if (this.full.width !== fw || this.full.height !== fh) { this.full.width = fw; this.full.height = fh; }
      this.full.getContext('2d').drawImage(this.video, 0, 0, fw, fh);
      return { canvas: this.full, t: performance.now() / 1000 };
    }
    stop() { if (this.stream) this.stream.getTracks().forEach(t => t.stop()); this.stream = null; }
  }

  /** simulace průjezdu z testovacích snímků (tests/data/sweep) – pro ověření bez kamery */
  class SimSource {
    constructor(imgEl, base, n) { this.img = imgEl; this.base = base; this.n = n; this.i = 0; this.t = 0; this.full = Img.makeCanvas(2, 2); }
    async start() { this.img.hidden = false; return { w: 1920, h: 1080, torch: false, sim: true }; }
    async torch() { return false; }
    async overview() { return Img.urlToBitmap(this.base + 'overview.jpg'); }
    async next() {
      if (this.i >= this.n) return null;
      const url = this.base + 'frame_' + String(this.i++).padStart(3, '0') + '.jpg';
      const bm = await Img.urlToBitmap(url);
      this.img.src = url;
      const [w, h] = Img.srcSize(bm);
      this.full.width = w; this.full.height = h;
      this.full.getContext('2d').drawImage(bm, 0, 0);
      this.t += 1.6;               // simulace pomalého pohybu
      return { canvas: this.full, t: this.t };
    }
    frame() { return null; }
    stop() { this.img.hidden = true; }
  }

  /* ---------------- UI ---------------- */
  function phase(p) {
    for (const el of document.querySelectorAll('#scr-sweep [data-phase]')) el.hidden = !el.dataset.phase.split(' ').includes(p);
    $('scr-sweep').dataset.phase = p;
  }

  function setAdvice(text, level) {
    const el = $('swAdvice');
    el.textContent = text;
    el.className = 'advice lvl-' + (level || 'info');
  }

  async function begin({ sim = false, finish }) {
    onFinish = finish;
    ref = null; lastLoc = null; nFrames = 0;
    await PY.call('sweep_reset');
    phase('overview');
    setAdvice('Namiřte telefon na celý list a vyfoťte ho celý (shora, ať jsou vidět všechny 4 rohy).', 'info');
    $('swCount').textContent = '';
    const video = $('swVideo'), img = $('swSimImg');
    src = sim ? new SimSource(img, 'tests/data/sweep/', 36) : new CameraSource(video);
    video.hidden = sim;
    try {
      const info = await src.start();
      $('swTorch').hidden = !info.torch;
      $('swRes').textContent = info.sim ? 'simulace' : `${info.w}×${info.h}`;
      if (sim) { const bm = await src.overview(); img.src = 'tests/data/sweep/overview.jpg'; void bm; }
    } catch (e) {
      stop();
      throw e;
    }
    requestSensors();
    try { if (navigator.wakeLock) wakeLock = await navigator.wakeLock.request('screen'); } catch (e) { /* nic */ }
  }

  async function requestSensors() {
    // iOS 13+: povolení pohybových senzorů musí vyžádat klepnutí uživatele
    try {
      if (window.DeviceOrientationEvent && typeof DeviceOrientationEvent.requestPermission === 'function') {
        const r = await DeviceOrientationEvent.requestPermission();
        if (r !== 'granted') return;
      }
      if (window.DeviceMotionEvent && typeof DeviceMotionEvent.requestPermission === 'function') {
        await DeviceMotionEvent.requestPermission().catch(() => {});
      }
    } catch (e) { return; }
    window.addEventListener('deviceorientation', onOrient);
  }
  function onOrient(e) {
    if (e.beta == null) return;
    tilt = Math.max(Math.abs(e.beta), Math.abs(e.gamma || 0));
    const el = $('swTilt');
    if (tilt > 12 && running) { el.hidden = false; el.textContent = `Nakloněno o ${tilt.toFixed(0)}° – držte telefon rovnoběžně s výkresem`; }
    else el.hidden = true;
  }

  async function takeOverview() {
    $('swShoot').disabled = true;
    try {
      const bm = await src.overview();
      const g = Img.toGray(bm, 0);
      const det = await PY.call('load_photo', { w: g.w, h: g.h }, g.gray);
      const [bw] = Img.srcSize(bm);
      const sc = bw / g.w;
      App.show('corners');
      Corners.open({
        image: bm, title: 'Rohy přehledového snímku', found: det.found,
        quad: det.quad.map(p => [p[0] * sc, p[1] * sc]), scale: sc, paper: App.settings.paper,
        onDone: async (quad, paper) => {
          App.busy('Připravuji sledování listu…');
          try {
            const r = await PY.call('rectify', { quad, paper, role: 'reference' });
            ref = r;
            ref.prev = Img.grayToCanvas(r._bin, r.prev_w, r.prev_h);
            App.settings.paper = paper; App.saveSettings();
            App.show('sweep');
            startTracking();
          } catch (e) { App.error(e); } finally { App.idle(); }
        },
        onCancel: () => { App.show('sweep'); },
      });
    } catch (e) { App.error(e); } finally { $('swShoot').disabled = false; }
  }

  function startTracking() {
    phase('track');
    setAdvice('Přibližte telefon na ~1/4 listu a pomalu přejíždějte po kresbě – řádek po řádku.', 'info');
    running = true; paused = false; tStart = performance.now();
    drawMap();
    loop();
  }

  async function loop() {
    while (running) {
      if (paused) { await sleep(150); continue; }
      let f = src instanceof SimSource ? await src.next() : src.frame();
      if (!f) {
        if (src instanceof SimSource) { running = false; setAdvice('Simulace dokončena – složte sken.', 'ok'); break; }
        await sleep(100); continue;
      }
      const small = Img.toGray(f.canvas, SMALL_W);
      try {
        const loc = await PY.call('track', { w: small.w, h: small.h, t: f.t, min_new: 0.25 }, small.gray);
        lastLoc = loc; nFrames++;
        if (loc.capture) {
          const g = Img.toGray(f.canvas, 0);
          const k = await PY.call('add_keyframe', { w: g.w, h: g.h }, g.gray);
          if (k.added) { flash(); ref.cov = k.coverage; ref.covered = k.covered; ref.nkf = k.n_kf; if (navigator.vibrate) navigator.vibrate(25); }
        }
        showLoc(loc);
      } catch (e) {
        console.error(e); setAdvice('Chyba sledování: ' + e.message, 'bad'); await sleep(500);
      }
      if (!(src instanceof SimSource)) await sleep(0);
    }
  }

  function showLoc(loc) {
    setAdvice(loc.advice || '…', loc.level);
    const sp = Math.min(1, (loc.rel_speed || 0) / 0.6);
    const bar = $('swSpeedBar');
    bar.style.width = (loc.ok ? Math.max(4, sp * 100) : 0) + '%';
    bar.className = 'bar ' + (sp > 0.58 ? 'bad' : sp > 0.4 ? 'warn' : 'ok');
    const cov = ref.covered != null ? Math.round(ref.covered * 100) : 0;
    $('swCount').textContent = `Snímků: ${ref.nkf || 0} · pokryto ${cov} % kresby`;
    $('swDone').classList.toggle('primary', cov >= 90);
    drawMap(loc);
  }

  function drawMap(loc) {
    const c = $('swMap');
    if (!ref || !ref.prev) return;
    const W = 168, H = Math.round(W * ref.paper_mm[1] / ref.paper_mm[0]);
    const dpr = window.devicePixelRatio || 1;
    c.width = W * dpr; c.height = H * dpr; c.style.width = W + 'px'; c.style.height = H + 'px';
    const ctx = c.getContext('2d');
    ctx.scale(dpr, dpr);
    ctx.globalAlpha = 0.85; ctx.drawImage(ref.prev, 0, 0, W, H); ctx.globalAlpha = 1;
    const [gh, gw] = ref.grid, cw = W / gw, ch = H / gh;
    for (let i = 0; i < gh; i++) for (let j = 0; j < gw; j++) {
      const k = i * gw + j, has = ref.content[k], done = ref.cov && ref.cov[k];
      if (done) { ctx.fillStyle = 'rgba(40,190,100,.45)'; ctx.fillRect(j * cw, i * ch, cw + .5, ch + .5); }
      else if (has) { ctx.fillStyle = 'rgba(255,140,0,.28)'; ctx.fillRect(j * cw, i * ch, cw + .5, ch + .5); }
    }
    if (loc && loc.ok && loc.corners_mm) {
      const s = W / ref.paper_mm[0];
      ctx.beginPath();
      loc.corners_mm.forEach((p, i) => i ? ctx.lineTo(p[0] * s, p[1] * s) : ctx.moveTo(p[0] * s, p[1] * s));
      ctx.closePath();
      ctx.lineWidth = 2.5; ctx.strokeStyle = loc.level === 'ok' ? '#00e676' : loc.level === 'bad' ? '#ff3b30' : '#ffcc00'; ctx.stroke();
    }
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.strokeRect(0.5, 0.5, W - 1, H - 1);
  }

  function flash() {
    const el = $('swFlash');
    el.classList.remove('on'); void el.offsetWidth; el.classList.add('on');
  }

  async function finish() {
    running = false;
    phase('compose');
    setAdvice('Skládám detailní snímky do jednoho skenu – chvíli strpení…', 'info');
    const st = await PY.call('sweep_status');
    if (!st.n_kf) {
      App.toast('Nebyl uložen žádný detailní snímek – použije se jen přehled.');
    }
    const off = PY.onProgress((p) => {
      if (p.stage === 'composite') { $('swProg').value = p.done / Math.max(1, p.total); $('swProgText').textContent = p.text; }
    });
    $('swProg').value = 0; $('swProgText').textContent = 'Skládám detailní snímky…';
    try {
      const r = await PY.call('composite', { out_dpi: 300 });
      stop();
      onFinish && onFinish(r);
    } catch (e) { App.error(e); phase('track'); } finally { off(); }
  }

  function stop() {
    running = false;
    if (src) { src.torch && src.torch(false); src.stop(); }
    src = null;
    window.removeEventListener('deviceorientation', onOrient);
    if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  }

  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  function bind() {
    $('swShoot').addEventListener('click', takeOverview);
    $('swDone').addEventListener('click', finish);
    $('swPause').addEventListener('click', () => { paused = !paused; $('swPause').textContent = paused ? '▶ Pokračovat' : '⏸ Pauza'; });
    $('swCancel').addEventListener('click', () => { stop(); App.show('home'); });
    let torchOn = false;
    $('swTorch').addEventListener('click', async () => { torchOn = !torchOn; await src.torch(torchOn); $('swTorch').classList.toggle('on', torchOn); });
  }

  return { begin, bind, stop, get running() { return running; } };
})();
