/* Service worker: appka funguje offline a Pyodide + balíčky se stahují jen poprvé. */
'use strict';
const VERSION = 'v22-2026-12-12-pdf-tisk';
const APP_CACHE = 'vykresy-app-' + VERSION;
const CDN_CACHE = 'vykresy-cdn-v1';        // Pyodide, balíčky, SDK – neměnné verze, drží se přes aktualizace
const APP_FILES = [
  './', 'index.html', 'manifest.webmanifest', 'css/style.css', 'css/ikony.css',
  'js/config.js', 'js/errlog.js', 'js/pyrt.js', 'js/worker.js', 'js/img.js', 'js/store.js', 'js/cloud.js', 'js/ai.js', 'js/shoda.js', 'js/historie.js', 'js/corners.js', 'js/diag.js', 'js/flow.js', 'js/sweep.js', 'js/multishot.js', 'js/review.js', 'js/app.js',
  'py/vykresy/__init__.py', 'py/vykresy/api.py', 'py/vykresy/scan.py', 'py/vykresy/linework.py', 'py/vykresy/reconstruct.py', 'py/vykresy/dxfout.py', 'py/vykresy/vectorize.py', 'py/vykresy/classify.py', 'py/vykresy/kontrola.py', 'py/vykresy/zdi.py', 'py/vykresy/balik.py', 'py/vykresy/model.py', 'py/vykresy/pismo.py', 'py/vykresy/pdfout.py',
  'ikony/ikona.svg', 'ikony/ikona-180.png', 'ikony/ikona-192.png', 'ikony/ikona-512.png',
];
const CDN_HOSTS = ['cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'files.pythonhosted.org'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(APP_CACHE).then(c => c.addAll(APP_FILES.map(u => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('vykresy-app-') && k !== APP_CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.hostname === 'api.anthropic.com') return;                    // volání Claude nikdy necachovat
  if (url.hostname.endsWith('.supabase.co') || url.hostname.endsWith('.supabase.in')) return;   // cloud (účty, data, soubory) nikdy necachovat
  if (CDN_HOSTS.includes(url.hostname)) {                               // neměnné verze → cache-first
    e.respondWith(caches.open(CDN_CACHE).then(async (c) => {
      const hit = await c.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) c.put(req, res.clone());
      return res;
    }));
    return;
  }
  if (url.hostname === 'pypi.org') {                                   // seznam verzí z PyPI: síť, offline z cache
    e.respondWith(caches.open(CDN_CACHE).then(async (c) => {
      try { const res = await fetch(req); if (res.ok) c.put(req, res.clone()); return res; }
      catch (err) { const hit = await c.match(req); if (hit) return hit; throw err; }
    }));
    return;
  }
  if (url.origin === self.location.origin) {
    if (url.pathname.includes('/tests/')) return;                       // testovací data necachovat
    // vlastní soubory: síť (čerstvá verze), offline z cache
    e.respondWith((async () => {
      const c = await caches.open(APP_CACHE);
      try {
        const res = await fetch(req);
        if (res.ok) c.put(req, res.clone());
        return res;
      } catch (err) {
        const hit = await c.match(req, { ignoreSearch: true }) || (req.mode === 'navigate' ? await c.match('index.html') : null);
        if (hit) return hit;
        throw err;
      }
    })());
  }
});
