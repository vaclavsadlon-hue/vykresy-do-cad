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

  /** první stránka PDF → šedotón ~300 DPI (max. 7000 px) + rozměr papíru v mm */
  async function pdfToGray(file, dpi = 300) {
    const lib = await loadPdfJs();
    const doc = await lib.getDocument({ data: await file.arrayBuffer() }).promise;
    const page = await doc.getPage(1);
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
    return { ...g, dpi: scale * 72, paper_mm: mm, pages: doc.numPages };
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

  return { makeCanvas, fileToBitmap, urlToBitmap, toGray, grayToCanvas, pdfToGray, download, blobToBase64, srcSize };
})();
