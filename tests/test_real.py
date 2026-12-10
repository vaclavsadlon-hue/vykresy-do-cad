"""
Skutečný výkres (fotka z telefonu) → čisté překreslení podle porozumění (zápis 25).

python tests/test_real.py [cesta k fotce] [--vector] [--bez-cteni]

Tok: fotka → detekce listu → srovnání → dorovnání podle čar kresby (scan.straighten)
     → čtení výkresu (JSON z js/ai.js; zatím ruční přepis tests/data/real/<foto>_cteni.json, mimo git)
     → model (reconstruct.py: osy a zdi z řetězců kót, pravoúhle) → čistý DXF (dxfout.py).
Bez čtení vznikne jen PODKLAD K PŘEKRESLENÍ (dxfout.export_podklad), ne hotový výkres.

Výstupy (mimo git): tests/data/out/real_*, v kořeni projektu <foto>_cisty_vykres.dxf + _sken.png pro AutoCAD.
Fotky ani jejich čtení se NEcommitují (repozitář je veřejný).
"""
import json
import os
import shutil
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "py"))
from vykresy import dxfout, scan  # noqa: E402
from vykresy.linework import Linework  # noqa: E402
from vykresy.reconstruct import Reconstructor  # noqa: E402

sys.path.insert(0, HERE)
from cistota import cleanliness, ok as clean_ok  # noqa: E402


def find_default():
    """fotky leží v hlavním checkoutu (mimo git); z worktree je hledej i o úroveň výš"""
    for base in (ROOT, os.path.abspath(os.path.join(ROOT, "..", "..", ".."))):
        p = os.path.join(base, "testovaci-vykresy", "IMG_3255.jpeg")
        if os.path.exists(p):
            return p
    return None


def underlay_offset(r, model):
    """jak přesně leží rastr skenu pod výkresem: odchylka lineárního vložení obrázku od skutečného převodu px → mm (v mm papíru)"""
    A = model["px_affine"]
    S = model["scale_den"]
    dev = []
    for g, ax in ((r.gx, "x"), (r.gy, "y")):
        if g is None:
            continue
        for px in g["px"]:
            if ax == "x":
                dev.append(abs(r.X(px) - (A["x0"] + A["kx"] * px)))
            else:
                dev.append(abs(r.Y(px) - (A["y0"] + A["ky"] * px)))
    return (float(np.median(dev)) / S, float(np.max(dev)) / S) if dev else (0.0, 0.0)


def render(path, out_png, plotted_only=True, with_scan=None, dpi=110):
    import ezdxf
    from ezdxf.addons.drawing import matplotlib as ezmpl

    doc = ezdxf.readfile(path)
    for lay in doc.layers:
        if plotted_only and lay.dxf.plot == 0:
            lay.off()
    ezmpl.qsave(doc.modelspace(), out_png, bg="#FFFFFF", dpi=dpi, size_inches=(16, 11.3))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    vector = "--vector" in sys.argv
    no_read = "--bez-cteni" in sys.argv
    src = args[0] if args else find_default()
    if not src or not os.path.exists(src):
        print("Skutečný výkres není k dispozici (testovaci-vykresy/) – test přeskočen.")
        return 0
    stem = os.path.splitext(os.path.basename(src))[0]
    out = os.path.join(HERE, "data", "out")
    os.makedirs(out, exist_ok=True)
    real = os.path.join(HERE, "data", "real")
    ai_path = os.path.join(real, f"{stem}_cteni.json")
    t0 = time.time()
    img = cv2.imread(src)
    det = scan.detect_page(img)
    rec = scan.rectify(img, det["quad"], "A3", lens=det.get("lens"))
    st = scan.straighten(rec["image"], rec["dpi"])
    sheet, dpi = st["image"], rec["dpi"]
    print(f"[1] fotka {img.shape[1]}×{img.shape[0]}, list {'zčásti' if det.get('partial') else 'celý'} (jistota {det.get('confidence', 0):.2f}), "
          f"srovnáno {sheet.shape[1]}×{sheet.shape[0]} px, {dpi:.0f} DPI; dorovnání podle {st['n_lines']} čar: odchylka čar "
          f"{st['deg_before']:.2f}° → {st['deg_after']:.2f}° (90. percentil), vybělený okraj {st['masked_pct']:.1f} % ({time.time() - t0:.1f}s)")
    fixed = os.path.join(real, f"{stem}_list.png")
    if os.path.exists(ai_path) and os.path.exists(fixed) and not no_read:
        sheet = cv2.imread(fixed, cv2.IMREAD_GRAYSCALE)        # souřadnice čtení patří k tomuto listu
        print(f"    čtení {os.path.basename(ai_path)} patří k listu {os.path.basename(fixed)} – použit ten")
    H, W = sheet.shape
    lw = Linework(sheet, dpi)
    cv2.imwrite(os.path.join(out, "real_sken.png"), sheet)

    if no_read or not os.path.exists(ai_path):
        # ---- bez čtení: jen podklad k překreslení
        segs = [(s["x1"], s["y1"], s["x2"], s["y2"]) for s in lw.segments()]
        S = 100.0
        text, rep = dxfout.export_podklad((W / dpi * 25.4 * S, H / dpi * 25.4 * S), (W, H), segs, "real_sken.png", (W, H), S)
        path = os.path.join(out, "real_PODKLAD.dxf")
        open(path, "w", encoding="utf-8").write(text)
        import ezdxf
        aud = ezdxf.readfile(path).audit()
        print(f"[2] BEZ ČTENÍ → jen PODKLAD K PŘEKRESLENÍ: {rep['podklad']} čar v hladině PODKLAD, audit chyb {len(aud.errors)} – {path}")
        return 0 if not aud.errors else 1

    ai = json.load(open(ai_path, encoding="utf-8"))
    t = time.time()
    r = Reconstructor(json.loads(json.dumps(ai)), lw, dpi, (W, H))
    model = r.run()
    if vector:
        from vykresy import classify
        classify.attach(model, r, lw.ink, dpi, json.loads(json.dumps(ai)))
    s = model["stats"]
    print(f"[2] model z čtení ({time.time() - t:.1f}s): zdí {s['walls']} (oporu ve skenu má {s['walls_with_evidence']}), otvorů {s['openings']}, "
          f"kót {s['dims']} (použito {s['dims_used']}, v rozporu {s['dims_conflict']}), os {s['axes']}, měřítko z kót 1:{model['scale_real']:.0f} → tisk 1:{model['scale_den']}")
    print(f"    nejistá místa k potvrzení: {s['uncertain']}")
    for u in model["uncertain"]:
        print(f"      [{u['level']}] {u['text']}")
    # název pro AutoCAD (kořen projektu); když je soubor otevřený v AutoCADu (zamčený), další volné číslo
    base, n = f"{stem}_cisty_vykres", 1
    while True:
        try:
            with open(os.path.join(ROOT, base + ".dxf"), "ab"):
                pass
            break
        except PermissionError:
            n += 1
            base = f"{stem}_cisty_vykres_{n}"
    text, rep = dxfout.export(model, f"{base}_sken.png", (W, H))
    path = os.path.join(out, "real_vystup.dxf")
    open(path, "w", encoding="utf-8").write(text)
    import ezdxf
    aud = ezdxf.readfile(path).audit()
    print(f"[3] DXF {len(text) / 1024:.0f} kB, entit {rep['entities']} (tiskne se {rep['plotted']}, v PODKLAD {rep['podklad']}), "
          f"rozvržení {rep['layout']}, audit chyb {len(aud.errors) + rep['errors']}")
    # model výkresu jako samostatný JSON (docs/model-vykresu.md): uložit, načíst zpět, DXF z načteného musí být stejný
    from vykresy import model as mdl
    mjson = mdl.dumps(model)
    mpath = os.path.join(os.path.dirname(ai_path), f"{stem}_model.json")
    open(mpath, "w", encoding="utf-8").write(mjson)
    text2, rep2 = dxfout.export(mdl.loads(open(mpath, encoding="utf-8").read()), f"{base}_sken.png", (W, H))
    import io
    from collections import Counter

    def per_layer(t):
        return Counter((e.dxf.layer, e.dxftype()) for e in ezdxf.read(io.StringIO(t)).modelspace())
    same_model = rep2["plotted"] == rep["plotted"] and per_layer(text2) == per_layer(text)
    print(f"    model výkresu: {mpath} ({len(mjson) / 1024:.0f} kB, bez podkladu {len(mdl.dumps(model, underlay=False)) / 1024:.0f} kB); "
          f"DXF z načteného JSON stejný: {same_model}")
    c = cleanliness(path, model)
    du_med, du_max = underlay_offset(r, model)
    print(f"[4] čistota: ze skenu v tisku {c['sken_v_tisku']}, nepravoúhlé hrany zdí {c['zdi_nepravouhle']}/{c['zdi_hran']}, "
          f"DIMENSION {c['koty_dim']}/{c['koty_model']} (geometrie ≠ napsaná hodnota: {c['koty_nesedi']}), "
          f"asociativní šrafy zdí {c['hatch_asoc']}/{c['hatch_zdi']}, PODKLAD vypnutý {c['podklad_vypnuty']}, SKEN vypnutý {c['sken_vypnuty']}")
    print(f"    sken pod výkresem: odchylka lineárního vložení medián {du_med:.2f} mm, max {du_max:.2f} mm papíru")
    render(path, os.path.join(out, "real_tisk.png"))
    print(f"[5] vykresleno (jen tisknuté hladiny): {os.path.join(out, 'real_tisk.png')}")
    # soubor pro kontrolu v AutoCADu (kořen projektu, mimo git: /*.dxf, /*_sken.png)
    dst = os.path.join(ROOT, base + ".dxf")
    shutil.copy(path, dst)
    # sken se do DXF nedává (hláška ISM) – obrázek se čtvercovými pixely + skript, který ho připojí přesně pod výkres
    sq = dxfout.square_size(model, (W, H))
    cv2.imwrite(os.path.join(ROOT, f"{base}_sken.png"), cv2.resize(sheet, sq, interpolation=cv2.INTER_AREA))
    att = rep["attach"]
    open(os.path.join(ROOT, f"{base}_sken_pripojit.scr"), "w", encoding="utf-8", newline="").write(att["script"] + "\r\n")
    no_ism = not any(c_ in rep["classes"] for c_ in ("IMAGE", "IMAGEDEF", "IMAGEDEF_REACTOR", "RASTERVARIABLES")) and "ISM" not in text
    print(f"[6] pro AutoCAD: {dst} (+ {base}_sken.png {sq[0]}×{sq[1]} px, skript {base}_sken_pripojit.scr: "
          f"bod {att['insert'][0]:.1f},{att['insert'][1]:.1f}, šířka {att['width']:.1f} mm)  (celkem {time.time() - t0:.1f}s)")
    print(f"    rastr ani třídy ISM v DXF: {'žádné' if no_ism else 'JSOU'} (třídy: {', '.join(rep['classes'])})")
    ok = (len(aud.errors) + rep["errors"]) == 0 and clean_ok(c) and same_model and no_ism
    print("VÝSLEDEK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
