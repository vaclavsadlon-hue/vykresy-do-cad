"""
Vektorizace skutečného výkresu (fotka z telefonu) bez AI: sken → kresba → DXF → srovnání se skenem.

python tests/test_real.py [cesta k fotce] [měřítko]
Výchozí fotka: testovaci-vykresy/IMG_3255.jpeg (mimo git – fotky se NEcommitují).
Výstupy: tests/data/out/real_* (DXF, PNG srovnání) – také mimo git.
"""
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "py"))
sys.path.insert(0, HERE)
import vector_metrics  # noqa: E402
from vykresy import classify, dxfout, scan  # noqa: E402
from vykresy import vectorize as V  # noqa: E402
from vykresy.linework import Linework  # noqa: E402


def find_default():
    """fotky leží v hlavním checkoutu (mimo git); z worktree je hledej i o úroveň výš"""
    for base in (ROOT, os.path.abspath(os.path.join(ROOT, "..", "..", ".."))):
        p = os.path.join(base, "testovaci-vykresy", "IMG_3255.jpeg")
        if os.path.exists(p):
            return p
    return None


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else find_default()
    scale = float(sys.argv[2]) if len(sys.argv) > 2 else 100.0
    if not src or not os.path.exists(src):
        print("Skutečný výkres není k dispozici (testovaci-vykresy/) – test přeskočen.")
        return 0
    out = os.path.join(HERE, "data", "out")
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    img = cv2.imread(src)
    det = scan.detect_page(img)
    rec = scan.rectify(img, det["quad"], "A3")
    sheet, dpi = rec["image"], rec["dpi"]
    H, W = sheet.shape
    print(f"[1] fotka {img.shape[1]}×{img.shape[0]}, list nalezen (jistota {det.get('confidence', 0):.2f}), srovnáno {W}×{H} px, {dpi:.0f} DPI ({time.time() - t0:.1f}s)")
    t = time.time()
    lw = Linework(sheet, dpi)
    print(f"[2] čáry: {lw.summary()} ({time.time() - t:.1f}s)")
    t = time.time()
    vec = V.vectorize(lw.ink, dpi)
    t_vec = time.time() - t
    t = time.time()
    res = classify.run(vec, dpi, None, None, None, sheet.shape, lw.ink)
    t_cls = time.time() - t
    st = res["stats"]
    print(f"[3] vektorizace {t_vec:.1f}s + třídění {t_cls:.1f}s: entit {st['entities']}, HATCH {st['hatches']} {st['hatch_kinds']}, "
          f"kóty v kresbě {st.get('dims_detected_spans')} úseků")
    print(f"    hladiny: {st['by_layer']}")
    mapper = classify.IdentityMapper(sheet.shape, dpi, scale)
    model = {"scale_den": scale, "sheet": {"w": W * mapper.k, "h": H * mapper.k, "px": [W, H]}, "vector": res,
             "warnings": list(res["warnings"]), "drawing": {"dimension_unit": "mm"}}
    cv2.imwrite(os.path.join(out, "real_sken.png"), sheet)
    text, rep = dxfout.export(model, "real_sken.png", (W, H))
    path = os.path.join(out, "real_vystup.dxf")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    import ezdxf
    aud = ezdxf.readfile(path).audit()
    print(f"[4] DXF {len(text) / 1024:.0f} kB, entit {rep['entities']}, audit: chyb {len(aud.errors) + rep['errors']}")
    vm = vector_metrics.measure(path, lw.ink, mapper, dpi, out_prefix=os.path.join(out, "real_srovnani"), sheet=sheet)
    col = vm.pop("_color")
    print(f"[5] pokrytí inkoustu {vm['coverage_pct']:.2f} %, falešná kresba {vm['false_pct']:.2f} %, odchylka osy 95 % {vm['dev_p95_mm']:.3f} mm, "
          f"99 % {vm['dev_p99_mm']:.3f} mm")
    pw, ph = W / dpi * 25.4, H / dpi * 25.4
    vector_metrics.crop_pair(sheet, col, (0, 0, pw, ph), dpi, os.path.join(out, "real_srovnani_cely.png"), 0.25)
    vector_metrics.crop_pair(sheet, col, (pw * 0.55, ph * 0.08, pw * 0.92, ph * 0.55), dpi, os.path.join(out, "real_srovnani_detail.png"), 0.55)
    vector_metrics.crop_pair(sheet, col, (pw * 0.0, ph * 0.80, pw * 0.5, ph * 1.0), dpi, os.path.join(out, "real_srovnani_koty.png"), 0.55)
    print(f"[6] obrázky: {os.path.join(out, 'real_srovnani_*.png')}  (celkem {time.time() - t0:.1f}s)")
    return 0 if vm["coverage_pct"] >= 98 and vm["false_pct"] <= 2 and (len(aud.errors) + rep["errors"]) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
