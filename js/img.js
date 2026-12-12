/* img.js – práce s obrázky v prohlížeči (dekódování, šedotón, PDF, stahování) */
'use strict';

const Img = (() => {
  const MAX_PIXELS = 16.7e6;          // limit plochy canvasu v iOS Safari

  function makeCanvas(w, h) {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    return c;
  }

  async function fileToBitmap(file) {
    if (window.createImageBitmap) {
      try { return await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch (e) { /* níže */ }
    }
    const url = URL.createObjectURL(file);
    try {
      const im = new Image();
      im.decoding = 'async';
      im.src = url;
      await im.decode();
      return im;
    } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
  }

  async function urlToBitmap(url) {
    const r = await fetch(url);
    if (!r.ok) throw new Error('Nelze načíst ' + url);
    return fileToBitmap(await r.blob());
  }

  function srcSize(src) {
    return [src.videoWidth || src.naturalWidth || src.width, src.videoHeight || src.naturalHeight || src.height];
  }

  /** obrázek/video/canvas → šedotón (Uint8Array) s omezením velikosti */
  function toGray(src, maxSide = 0, maxPixels = MAX_PIXELS) {
    const [sw, sh] = srcSize(src);
    let s = 1;
    if (maxSide) s = Math.min(1, maxSide / Math.max(sw, sh));
    s = Math.min(s, Math.sqrt(maxPixels / (sw * sh)));
    const w = Math.max(1, Math.round(sw * s)), h = Math.max(1, Math.round(sh * s));
    const c = makeCanvas(w, h);
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(src, 0, 0, w, h);
    const d = ctx.getImageData(0, 0, w, h).data;
    const g = new Uint8Array(w * h);
    for (let i = 0, j = 0; j < g.length; i += 4, j++) g[j] = (d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8;
    c.width = c.height = 1;
    return { gray: g, w, h, scale: s };
  }

  /** šedotón → canvas */
  function grayToCanvas(g, w, h, canvas) {
    const c = canvas || makeCanvas(w, h);
    c.width = w; c.height = h;
    const ctx = c.getContext('2d');
    const id = ctx.createImageData(w, h);
    const d = id.data;
    for (let i = 0, j = 0; j < w * h; i += 4, j++) { d[i] = d[i + 1] = d[i + 2] = g[j]; d[i + 3] = 255; }
    ctx.putImageData(id, 0, 0);
    return c;
  }

  let pdfjs = null;
  async function loadPdfJs() {
    if (pdfjs) return pdfjs;
    await new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js';
      s.onload = res; s.onerror = () => rej(new Error('Knihovnu pro PDF se nepodařilo stáhnout.'));
      document.head.appendChild(s);
    });
    pdfjs = window.pdfjsLib;
    pdfjs.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
    return pdfjs;
  }

  /* PDF: dokument se otevře jednou a drží se pro výběr strany i vykreslení (stejný File) */
  let pdfDoc = null, pdfFile = null;
  async function openPdf(file) {
    if (pdfDoc && pdfFile === file) return pdfDoc;
    const lib = await loadPdfJs();
    if (pdfDoc) { try { pdfDoc.destroy(); } catch (e) { /* nic */ } }
    pdfDoc = null; pdfFile = null;
    const doc = await lib.getDocument({ data: await file.arrayBuffer() }).promise;
    pdfDoc = doc; pdfFile = file;
    return doc;
  }
  function closePdf() { if (pdfDoc) { try { pdfDoc.destroy(); } catch (e) { /* nic */ } } pdfDoc = null; pdfFile = null; }

  /** stránka PDF (výchozí 1.) → šedotón ~300 DPI (max. 7000 px) + rozměr papíru v mm */
  async function pdfToGray(file, dpi = 300, opts = {}) {
    const doc = await openPdf(file);
    const pageNo = Math.min(Math.max(1, opts.page | 0 || 1), doc.numPages);
    const page = await doc.getPage(pageNo);
    const vp1 = page.getViewport({ scale: 1 });
    const mm = [vp1.width / 72 * 25.4, vp1.height / 72 * 25.4];
    let scale = dpi / 72;
    scale = Math.min(scale, 7000 / Math.max(vp1.width, vp1.height), Math.sqrt(MAX_PIXELS / (vp1.width * vp1.height)));
    const vp = page.getViewport({ scale });
    const c = makeCanvas(Math.round(vp.width), Math.round(vp.height));
    const ctx = c.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
    await page.render({ canvasContext: ctx, viewport: vp }).promise;
    const g = toGray(c, 0, Infinity);
    const pages = doc.numPages;
    page.cleanup();
    closePdf();                                   // vykreslený list stačí, dokument uvolnit (paměť telefonu)
    return { ...g, dpi: scale * 72, paper_mm: mm, pages, page: pageNo };
  }

  /** Vícestránkové PDF: dialog s náhledy stran → číslo strany, nebo null (zrušeno). Jednostránkové → 1 bez dialogu.
   *  opts.beforeShow() se zavolá těsně před zobrazením dialogu (např. skrýt „pracuji“). */
  async function pdfChoosePage(file, opts = {}) {
    const doc = await openPdf(file);
    const n = doc.numPages;
    if (n <= 1) return 1;
    if (opts.beforeShow) opts.beforeShow();
    if (!document.getElementById('pdfPagesCss')) {
      const st = document.createElement('style');
      st.id = 'pdfPagesCss';
      st.textContent = `.dlgbox.pdfpages { padding-top: var(--sp-5); max-width: 720px; }
.dlgbox.pdfpages::before, .dlgbox.pdfpages::after { display: none; }
.pdfpages .pdfgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: var(--sp-3); margin-top: var(--sp-3); max-height: 60vh; overflow: auto; padding: 2px; }
.pdfpages .pdfgrid button { display: flex; flex-direction: column; align-items: center; gap: var(--sp-1); min-height: var(--tap); padding: var(--sp-2);
  font: inherit; font-size: var(--fs-sm); color: var(--c-ink); background: var(--c-surface-2); border: 1px solid var(--c-line); border-radius: var(--r-sm); cursor: pointer; }
.pdfpages .pdfgrid button:hover { border-color: var(--c-primary); }
.pdfpages .pdfgrid button:focus-visible { outline: 3px solid var(--c-focus); outline-offset: 2px; }
.pdfpages .pdfgrid canvas { width: 100%; height: auto; background: #fff; box-shadow: var(--sh-1); }
.pdfpages .pdfgrid .ph { width: 100%; aspect-ratio: 1 / 1.414; background: var(--c-sunken); border-radius: 4px; }`;
      document.head.appendChild(st);
    }
    return new Promise((resolve) => {
      const dlg = document.createElement('div');
      dlg.className = 'dlg';
      dlg.setAttribute('role', 'dialog'); dlg.setAttribute('aria-modal', 'true'); dlg.setAttribute('aria-labelledby', 'pdfPagesTitle');
      dlg.innerHTML = `<div class="dlgbox pdfpages"><h3 id="pdfPagesTitle">PDF má ${n} ${n >= 2 && n <= 4 ? 'strany' : 'stran'}</h3>
        <p class="small muted">Vyberte stranu s výkresem, který chcete zpracovat.</p>
        <div class="pdfgrid"></div><div class="row"><button type="button" class="btn" data-act="cancel">Zrušit</button></div></div>`;
      const grid = dlg.querySelector('.pdfgrid');
      const prev = document.activeElement;
      let done = false;
      const finish = (v) => {
        if (done) return; done = true;
        document.removeEventListener('keydown', onKey, true);
        dlg.remove();
        if (v == null) closePdf();
        try { if (prev && prev.focus) prev.focus(); } catch (e) { /* nic */ }
        resolve(v);
      };
      const onKey = (e) => { if (e.key === 'Escape') { e.preventDefault(); finish(null); } };
      document.addEventListener('keydown', onKey, true);
      dlg.querySelector('[data-act="cancel"]').addEventListener('click', () => finish(null));
      const slots = [];
      for (let i = 1; i <= n; i++) {
        const b = document.createElement('button');
        b.type = 'button';
        b.innerHTML = `<span class="ph"></span><span>Strana ${i}</span>`;
        b.setAttribute('aria-label', `Zpracovat stranu ${i}`);
        b.addEventListener('click', () => finish(i));
        grid.appendChild(b); slots.push(b);
      }
      document.body.appendChild(dlg);
      slots[0].focus();
      (async () => {                              // náhledy postupně (malé, ať nezatíží paměť)
        for (let i = 1; i <= n && !done; i++) {
          try {
            const page = await doc.getPage(i);
            const vp1 = page.getViewport({ scale: 1 });
            const vp = page.getViewport({ scale: 220 / Math.max(vp1.width, vp1.height) });
            const c = makeCanvas(Math.round(vp.width), Math.round(vp.height));
            const ctx = c.getContext('2d');
            ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
            await page.render({ canvasContext: ctx, viewport: vp }).promise;
            page.cleanup();
            if (done) break;
            slots[i - 1].querySelector('.ph').replaceWith(c);
          } catch (e) { /* náhled se nepovedl – tlačítko zůstane */ }
        }
      })();
    });
  }

  function download(blob, name) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
  }

  function blobToBase64(blob) {
    return new Promise((res, rej) => {
      const fr = new FileReader();
      fr.onload = () => res(String(fr.result).split(',')[1]);
      fr.onerror = () => rej(fr.error);
      fr.readAsDataURL(blob);
    });
  }

  return { makeCanvas, fileToBitmap, urlToBitmap, toGray, grayToCanvas, pdfToGray, pdfChoosePage, download, blobToBase64, srcSize };
})();
