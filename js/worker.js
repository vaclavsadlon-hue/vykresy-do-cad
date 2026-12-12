/* Web Worker: Pyodide + Python jádro (py/vykresy). Těžké výpočty mimo UI vlákno. */
'use strict';
const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.28.3/full/';
const PY_FILES = ['__init__.py', 'scan.py', 'linework.py', 'reconstruct.py', 'dxfout.py', 'vectorize.py', 'classify.py', 'kontrola.py', 'zdi.py', 'balik.py', 'model.py', 'pismo.py', 'pdfout.py', 'api.py'];
const PY_VERSION = '2026-12-12-pdf-tisk';   // zvýšit při změně .py (obchází cache)

let pyodide = null, api = null, ezdxfReady = null;

function progress(stage, text, done = 0, total = 0) {
  self.postMessage({ type: 'progress', stage, text, done, total });
}

async function init(base) {
  progress('init', 'Stahuji Python (Pyodide)…');
  importScripts(PYODIDE_URL + 'pyodide.js');
  pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  progress('init', 'Načítám numpy a OpenCV…');
  await pyodide.loadPackage(['numpy', 'opencv-python', 'micropip']);
  progress('init', 'Nahrávám jádro appky…');
  pyodide.FS.mkdirTree('/app/vykresy');
  await Promise.all(PY_FILES.map(async (f) => {
    const r = await fetch(`${base}py/vykresy/${f}?v=${PY_VERSION}`);
    if (!r.ok) throw new Error(`Soubor ${f} nejde načíst (${r.status})`);
    pyodide.FS.writeFile('/app/vykresy/' + f, await r.text());
  }));
  pyodide.runPython("import sys\nsys.path.insert(0, '/app')");
  api = pyodide.pyimport('vykresy.api');
  api.set_progress((s) => { const p = JSON.parse(s); self.postMessage({ type: 'progress', ...p }); });
  const ping = api.dispatch('ping', '{}');
  const info = JSON.parse(ping.get(0));
  ping.destroy();
  // ezdxf (export DXF) se doinstaluje na pozadí
  ezdxfReady = (async () => {
    const micropip = pyodide.pyimport('micropip');
    await micropip.install('ezdxf==1.4.5');
    micropip.destroy();
    return true;
  })();
  ezdxfReady.catch(() => {});
  return info;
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
