/* Service worker: appka funguje offline a Pyodide + balíčky se stahují jen poprvé. */
'use strict';
const VERSION = 'v28-2026-12-19-registrace-platba';
const APP_CACHE = 'vykresy-app-' + VERSION;
// CDN cache: Pyodide, balíčky, SDK, pdf.js a přibalené wheely – neměnné verze, drží se přes aktualizace appky.
// Jméno podle verze Pyodide. Při aktivaci se ze staré CDN cache převezme vše kromě zastaralých verzí známých
// knihoven (CDN_VERZE: [rodina, aktuální verze]) – ty se smažou, aktuální soubory se znovu nestahují.
// Při změně verze knihovny v index.html / js/ai.js / js/img.js / js/worker.js upravit i CDN_VERZE
// (nastroje/zvys_verze.py hlídá, že sedí).
const PYODIDE_VERSION = '0.28.3';
const CDN_CACHE = 'vykresy-cdn-pyodide-' + PYODIDE_VERSION;
const WHEELS = new URL('py/wheels/', self.registration.scope).href;    // přibalené wheely (jméno obsahuje verzi → neměnné)
const CDN_VERZE = [
  ['https://cdn.jsdelivr.net/pyodide/', 'https://cdn.jsdelivr.net/pyodide/v' + PYODIDE_VERSION + '/full/'],
  ['https://cdn.jsdelivr.net/npm/@supabase/supabase-js@', 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.120.0/'],
  ['https://cdn.jsdelivr.net/npm/@anthropic-ai/sdk@', 'https://cdn.jsdelivr.net/npm/@anthropic-ai/sdk@1.12.0/'],
  ['https://cdnjs.cloudflare.com/ajax/libs/pdf.js/', 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/'],
  [WHEELS + 'ezdxf-', WHEELS + 'ezdxf-1.4.5-'],
  // záloha, když přibalený wheel chybí (micropip z PyPI)
  ['https://pypi.org/', 'https://pypi.org/simple/ezdxf/'],
  ['https://files.pythonhosted.org/', 'https://files.pythonhosted.org/packages/fb/d7/9f420747a1edf562cabff228f8d1f7a16530ad021ea6f84c775ca15dec9b/ezdxf-1.4.5-'],
];
const staleCdn = (url) => CDN_VERZE.some(([rodina, aktualni]) => url.startsWith(rodina) && !url.startsWith(aktualni));
const APP_FILES = [
  './', 'index.html', 'manifest.webmanifest', 'css/style.css', 'css/ikony.css',
  'js/config.js', 'js/errlog.js', 'js/pyrt.js', 'js/worker.js', 'js/img.js', 'js/store.js', 'js/cloud.js', 'js/ai.js', 'js/shoda.js', 'js/historie.js', 'js/corners.js', 'js/diag.js', 'js/flow.js', 'js/sweep.js', 'js/multishot.js', 'js/review.js', 'js/pruvodce.js', 'js/app.js',
  // QR platba (zápis 44): přibalená knihovna qrcode-generator 1.4.4 (MIT) a modul
  'js/lib/qrcode-generator.js', 'js/platba_qr.js',
  'py/vykresy/__init__.py', 'py/vykresy/api.py', 'py/vykresy/scan.py', 'py/vykresy/linework.py', 'py/vykresy/reconstruct.py', 'py/vykresy/dxfout.py', 'py/vykresy/kancelar.py', 'py/vykresy/vectorize.py', 'py/vykresy/classify.py', 'py/vykresy/kontrola.py', 'py/vykresy/zdi.py', 'py/vykresy/balik.py', 'py/vykresy/model.py', 'py/vykresy/popisky.py', 'py/vykresy/pismo.py', 'py/vykresy/pdfout.py', 'py/vykresy/cteni.py', 'py/vykresy/doklad.py',
  // know-how ke čtení – přibaluje se do balíku pro Claude Code (zápis 42), i offline
  'docs/knowhow/cteni/README.md', 'docs/knowhow/cteni/01_struktura-dokumentace.md', 'docs/knowhow/cteni/02_slovnik-zkratek-a-znacek.md', 'docs/knowhow/cteni/03_koty-a-jednotky.md', 'docs/knowhow/cteni/04_srafy-a-materialy.md', 'docs/knowhow/cteni/05_projekcni-minimum.md', 'docs/knowhow/cteni/06_kontrolni-pravidla.md', 'docs/knowhow/cteni/07_typicke-chyby-cteni.md', 'docs/knowhow/cteni/08_postup-cteni.md', 'docs/knowhow/cteni/09_druhy-vykresu.md',
  // obecná verze instalačního souboru MCP pro Claude Code (zápis 45) – stáhne se i offline
  'autocad/NASTAVENI_AUTOCAD_MCP_obecne.md',
  'ikony/ikona.svg', 'ikony/ikona-180.png', 'ikony/ikona-192.png', 'ikony/ikona-512.png',
];
const CDN_HOSTS = ['cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'files.pythonhosted.org'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(APP_CACHE).then(c => c.addAll(APP_FILES.map(u => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

/** staré CDN cache: platné soubory převzít (bez nového stahování), zastaralé verze smazat; totéž v aktuální cache */
async function cleanCdn() {
  const keys = await caches.keys();
  const cur = await caches.open(CDN_CACHE);
  for (const k of keys.filter(k => k.startsWith('vykresy-cdn-') && k !== CDN_CACHE)) {
    const old = await caches.open(k);
    for (const req of await old.keys()) {
      if (staleCdn(req.url) || await cur.match(req)) continue;
      const res = await old.match(req);
      if (res) await cur.put(req, res);
    }
    await caches.delete(k);
  }
  for (const req of await cur.keys()) if (staleCdn(req.url)) await cur.delete(req);
}

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('vykresy-app-') && k !== APP_CACHE).map(k => caches.delete(k))))
    .then(() => cleanCdn().catch(err => console.warn('SW: čištění CDN cache', err)))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.hostname === 'api.anthropic.com') return;                    // volání Claude nikdy necachovat
  if (url.hostname.endsWith('.supabase.co') || url.hostname.endsWith('.supabase.in')) return;   // cloud (účty, data, soubory) nikdy necachovat
  if (CDN_HOSTS.includes(url.hostname) || req.url.startsWith(WHEELS)) { // neměnné verze → cache-first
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
