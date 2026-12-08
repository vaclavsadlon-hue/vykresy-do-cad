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
    # zdi, otvory, prostupy, sloupy a osy z kresby (pravidla body 3 a 8)
    z = st.get("zdi", {})
    print(f"[6] zdi {z.get('walls')} (kótované {z.get('walls_kotovane')}), otvory {z.get('openings')}, prostupy {st.get('prostupy')}, "
          f"sloupy {z.get('columns')}, osy {z.get('axes')} (spárované se zdí/sloupem {z.get('axes_paired')}, odchylka od středu "
          f"průměr {z.get('axis_dev_mean_mm') or 0:.2f} mm, max {z.get('axis_dev_max_mm') or 0:.2f} mm), "
          f"označení {st.get('oznaceni')}, nezařazeno {st.get('nezarazeno')}")
    n_axis_warn = sum(1 for w in res["warnings"] if w.get("kind") == "axis_offset")
    print(f"    upozornění KONTROLA: osa mimo střed {n_axis_warn}")
    ov = cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR) // 3 + 170
    sc_ = res["scan"]

    def px(pts):
        return np.round(mapper.inv(np.array(pts, float)) * 4).astype(np.int32)
    for g in sc_["walls"]:
        for lp in g["loops"]:
            cv2.polylines(ov, [px(lp)], True, (200, 0, 0) if g["layer"] == "ZDIVO_NOSNE" else (230, 150, 0), 6, cv2.LINE_AA, shift=2)
    for o_ in sc_["openings"]:
        cv2.polylines(ov, [px(o_["corners"])], True, (0, 170, 0), 6, cv2.LINE_AA, shift=2)
    for x0, y0, x1, y1 in sc_["prostupy"]:
        q = px([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        cv2.polylines(ov, [q], True, (0, 190, 255), 6, cv2.LINE_AA, shift=2)
        cv2.line(ov, tuple(q[0] // 4), tuple(q[2] // 4), (0, 190, 255), 2)
        cv2.line(ov, tuple(q[1] // 4), tuple(q[3] // 4), (0, 190, 255), 2)
    for cc in sc_["columns"]:
        cv2.polylines(ov, [px(cc)], True, (0, 0, 0), 6, cv2.LINE_AA, shift=2)
    for a_ in sc_["axes"]:
        q = px([a_["p1"], a_["p2"]])
        cv2.polylines(ov, [q], False, (0, 0, 230) if a_["wall"] else (120, 120, 255), 4, cv2.LINE_AA, shift=2)
    cv2.imwrite(os.path.join(out, "real_zdi_osy.png"), cv2.resize(ov, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA))
    print(f"[7] obrázky: {os.path.join(out, 'real_srovnani_*.png')}, {os.path.join(out, 'real_zdi_osy.png')}  (celkem {time.time() - t0:.1f}s)")
    return 0 if vm["coverage_pct"] >= 98 and vm["false_pct"] <= 2 and (len(aud.errors) + rep["errors"]) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
