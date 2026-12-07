"""
Celý proces na testovacím výkrese:  sken → čáry → (simulovaný) Claude → rekonstrukce → DXF → kontrola.

python tests/test_pipeline.py [zdroj] [sigma_pct] [seed]
  zdroj: foto (výchozí) | pruchod | dokonaly
"""
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)
import fake_ai  # noqa: E402
from evaluate import evaluate  # noqa: E402
from vykresy import dxfout, scan  # noqa: E402
from vykresy.linework import Linework  # noqa: E402
from vykresy.reconstruct import Reconstructor  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(D, "out")
os.makedirs(OUT, exist_ok=True)

_sheet_cache = {}


def load_sheet(src):
    """vrací (šedotónový sken listu, dpi, Linework) – výsledek se kešuje (pro více běhů v jednom procesu)"""
    if src in _sheet_cache:
        return _sheet_cache[src]
    if src == "foto":
        img = cv2.imread(os.path.join(D, "foto.jpg"))
        det = scan.detect_page(img)
        rec = scan.rectify(img, det["quad"], "A3")
        sheet, dpi = rec["image"], rec["dpi"]
    elif src == "pruchod":
        p = os.path.join(OUT, "pruchod_slozeny.png")
        if not os.path.exists(p):
            raise SystemExit("Chybí složený sken – nejdřív spusťte tests/test_scan.py")
        sheet = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        dpi = 300.0
    else:
        sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
        dpi = 300.0
    lw = Linework(sheet, dpi)
    _sheet_cache[src] = (sheet, dpi, lw)
    return _sheet_cache[src]


def run(src="foto", sigma=0.3, seed=1, verbose=True, render=True, write_dxf=True):
    log = print if verbose else (lambda *a, **k: None)
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    t0 = time.time()
    sheet, dpi, lw = load_sheet(src)
    H, W = sheet.shape
    log(f"[1] sken {W}×{H} px, {dpi:.0f} DPI")
    log(f"[2] čáry: {lw.summary()}")

    ai = fake_ai.make(gt, dpi, sigma_pct=sigma, seed=seed)
    log(f"[3] AI (simulace, nepřesnost σ={sigma} % listu, seed {seed}): {len(ai['walls'])} zdí, {len(ai['openings'])} otvorů, {len(ai['dimensions'])} kót")

    t = time.time()
    r = Reconstructor(ai, lw, dpi, (W, H))
    model = r.run()
    log(f"[4] rekonstrukce ({time.time() - t:.2f}s): {model['stats']}")

    ev = evaluate(gt, r, model)
    log(f"[5] chyba líců zdí X (mm): {[round(v) for v in ev['wall_x']]}  Y: {[round(v) for v in ev['wall_y']]}")
    log("    otvory (max chyba hrany, mm):", ", ".join(f"{n} {e:.0f}" for n, e in ev["openings"]))
    log("    plochy místností (% rozdíl):", ", ".join(f"{n} {a:+.2f}" for n, a in ev["areas"]))
    log(f"    kóta 345 odhalena: {ev['dim345']}, neprávem vyřazené kóty: {ev['dims_false_reject']}, nepřiřazené: {ev['dims_unassigned']}")

    log("[6] upozornění:")
    for wn in model["warnings"]:
        log(f"    [{wn['level']}] {wn['text']}")

    ev["audit_errors"] = None
    if write_dxf:
        t = time.time()
        cv2.imwrite(os.path.join(OUT, "sken.png"), sheet)
        text, rep = dxfout.export(model, "sken.png", (W, H))
        path = os.path.join(OUT, "vystup.dxf")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        log(f"[7] DXF {len(text) / 1024:.0f} kB, entit {rep['entities']}, kontrola souboru: chyb {rep['errors']}, oprav {rep['fixes']} ({time.time() - t:.1f}s)")

        import ezdxf  # noqa: E402
        doc = ezdxf.readfile(path)
        aud = doc.audit()
        ev["audit_errors"] = len(aud.errors) + rep["errors"]
        cnt = {}
        for e in doc.modelspace():
            cnt[e.dxftype()] = cnt.get(e.dxftype(), 0) + 1
        log(f"[8] znovu načteno: verze {doc.dxfversion}, chyby auditu {len(aud.errors)}, entity {cnt}")
        if render:
            from ezdxf.addons.drawing import matplotlib as ezmpl  # noqa: E402
            for lay in ("SKEN", "PODKLAD_CARY", "PODKLAD_NEZARAZENO", "MISTNOSTI_OBRYS"):
                doc.layers.get(lay).off()
            ezmpl.qsave(doc.modelspace(), os.path.join(OUT, "vystup_render.png"), bg="#FFFFFF", dpi=170, size_inches=(16, 11.3))
            log(f"[9] vykresleno: {os.path.join(OUT, 'vystup_render.png')}  (celkem {time.time() - t0:.1f}s)")
    return ev, model, r


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "foto"
    sigma = float(sys.argv[2]) if len(sys.argv) > 2 else 0.3
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    run(src, sigma, seed)
