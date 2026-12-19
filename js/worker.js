/* Web Worker: Pyodide + Python jádro (py/vykresy). Těžké výpočty mimo UI vlákno. */
'use strict';
const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.28.3/full/';
const PY_FILES = ['__init__.py', 'scan.py', 'linework.py', 'reconstruct.py', 'dxfout.py', 'kancelar.py', 'vectorize.py', 'classify.py', 'kontrola.py', 'zdi.py', 'balik.py', 'model.py', 'popisky.py', 'pismo.py', 'pdfout.py', 'cteni.py', 'doklad.py', 'api.py'];
const PY_VERSION = '2026-12-19-sken-stazeni';   // zvýšit při změně .py (obchází cache)

// ezdxf (export DXF): přibalený wheel z vlastního webu, závislosti z Pyodide CDN (žádné PyPI za běhu).
// Když wheel chybí, záloha: micropip z PyPI (původní cesta).
const EZDXF_WHEEL = 'py/wheels/ezdxf-1.4.5-py3-none-any.whl';
const EZDXF_DEPS = ['pyparsing', 'typing-extensions', 'fonttools'];

let pyodide = null, api = null, ezdxfReady = null;

function progress(stage, text, done = 0, total = 0) {
  self.postMessage({ type: 'progress', stage, text, done, total });
}

const T = {};                                  // časy startu (ms od vytvoření workeru)
const now = () => Math.round(performance.now());
const quiet = { messageCallback: () => {} };

async function hasModule(name) {
  return pyodide.runPython(`import importlib.util\nimportlib.util.find_spec(${JSON.stringify(name)}) is not None`);
}

async function loadEzdxf(base) {
  try {
    await pyodide.loadPackage([...EZDXF_DEPS, base + EZDXF_WHEEL], quiet);
    if (await hasModule('ezdxf')) { T.mode = 'wheel'; return true; }
  } catch (e) { /* níže záloha */ }
  const r = await fetch(base + EZDXF_WHEEL, { method: 'HEAD' }).catch(() => null);
  T.wheel_status = r ? r.status : 'síť';
  await pyodide.loadPackage(['micropip'], quiet);                    // záloha: PyPI
  const micropip = pyodide.pyimport('micropip');
  try { await micropip.install('ezdxf==1.4.5'); } finally { micropip.destroy(); }
  T.mode = 'pypi';
  return true;
}

async function init(base) {
  T.init = now();
  const warm = (self.caches ? caches.match(PYODIDE_URL + 'pyodide.asm.wasm').then(Boolean) : Promise.resolve(null)).catch(() => null);
  // soubory jádra se stahují souběžně se startem Pyodide (dřív až po balíčcích)
  const files = Promise.all(PY_FILES.map(async (f) => {
    const r = await fetch(`${base}py/vykresy/${f}?v=${PY_VERSION}`);
    if (!r.ok) throw new Error(`Soubor ${f} nejde načíst (${r.status})`);
    return [f, await r.text()];
  }));
  files.catch(() => {});
  progress('init', 'Stahuji Python (Pyodide)…');
  importScripts(PYODIDE_URL + 'pyodide.js');
  pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  T.pyodide = now();
  T.warm = await warm;
  progress('init', 'Načítám numpy a OpenCV…');
  await pyodide.loadPackage(['numpy', 'opencv-python'], quiet);
  T.packages = now();
  progress('init', 'Nahrávám jádro appky…');
  pyodide.FS.mkdirTree('/app/vykresy');
  for (const [f, text] of await files) pyodide.FS.writeFile('/app/vykresy/' + f, text);
  T.files = now();
  pyodide.runPython("import sys\nsys.path.insert(0, '/app')");
  api = pyodide.pyimport('vykresy.api');
  T.ready = now();
  api.set_progress((s) => { const p = JSON.parse(s); self.postMessage({ type: 'progress', ...p }); });
  const ping = api.dispatch('ping', '{}');
  const info = JSON.parse(ping.get(0));
  ping.destroy();
  T.info = now();
  // ezdxf (export DXF) se doinstaluje na pozadí – jádro je použitelné hned
  ezdxfReady = loadEzdxf(base).then(() => {
    T.ezdxf = now();
    self.postMessage({ type: 'timing', timing: { ...T } });
    return true;
  });
  ezdxfReady.catch((e) => { T.ezdxf_error = String(e && e.message || e).slice(0, 300); self.postMessage({ type: 'timing', timing: { ...T } }); });
  return { ...info, timing: { ...T } };
}

function wasmMb() {
  try { const m = pyodide && (pyodide._module || pyodide._api && pyodide._api.Module); return m && m.HEAP8 ? Math.round(m.HEAP8.length / 1048576) : null; }
  catch (e) { return null; }
}

function call(cmd, args, buf) {
  let out = null, jb = null;
  try {
    out = api.dispatch(cmd, JSON.stringify(args || {}), buf || undefined);
    const json = out.get(0);
    jb = out.get(1);
    let bin = null;
    if (jb !== undefined && jb !== null) {
      bin = jb.toJs();
      if (!(bin instanceof Uint8Array)) bin = new Uint8Array(bin);
    }
    return { result: JSON.parse(json), bin };
  } finally {
    if (jb && jb.destroy) jb.destroy();
    if (out && out.destroy) out.destroy();
  }
}

function pyError(e) {
  const msg = String((e && e.message) || e);
  // z Python tracebacku vezmeme poslední řádek (vlastní text chyby)
  const lines = msg.trim().split('\n').filter(Boolean);
  const last = lines[lines.length - 1] || msg;
  return { message: last.replace(/^\w+Error: /, ''), detail: msg };
}

self.onmessage = async (ev) => {
  const { id, cmd, args, buf } = ev.data;
  try {
    if (cmd === '__init') {
      const info = await init(args.base);
      self.postMessage({ id, ok: true, result: info });
      return;
    }
    if (cmd === '__mem') {                       // paměť WebAssembly (roste, nikdy neklesá → = špička)
      self.postMessage({ id, ok: true, result: { wasm_mb: wasmMb() } });
      return;
    }
    if (cmd === 'export' || cmd === 'export_package' || cmd === 'check_dxf') {
      progress('export', 'Připravuji knihovnu ezdxf…');
      await ezdxfReady;
    }
    const { result, bin } = call(cmd, args, buf);
    const transfer = bin ? [bin.buffer] : [];
    self.postMessage({ id, ok: true, result, bin }, transfer);
  } catch (e) {
    const err = pyError(e);
    // fatální chyba Pyodide (např. nedostatek paměti WebAssembly) – jádro už nejde použít, UI ho spustí znovu
    const fatal = !!(pyodide && pyodide._api && pyodide._api.fatal_error_occurred) || /fatal error|Aborted\(|RuntimeError: (unreachable|memory access)/i.test(err.detail || '');
    self.postMessage({ id, ok: false, error: err.message, detail: err.detail, fatal, wasm_mb: wasmMb() });
  }
};
