"""
Kvalita podkladu z fotky: zkreslení objektivu, rozmazání, světlo, rozlišení.

  python tests/make_synthetic.py && python tests/make_scan_data.py   (data)
  python tests/test_sken_kvalita.py [--jen cocka,blur,svetlo,dpi]

Fotka A3 se vyrenderuje jako tests/data/real/foto.jpg (slabá tužka, zvlnění 0,6 mm, stín, 4032×3024)
a navíc se jí přidá zkreslení objektivu / rozmazání / stín / odlesk. Měří se:
  - chyba rohů listu (px fotky) a posun kresby po srovnání proti pravdě (mm papíru, 48 míst listu)
    bez opravy zkreslení a s ní,
  - odhad rozmazání (σ v mm papíru) proti skutečnosti a hlášení kontroly kvality fotky.
"""
import argparse
import json
import math
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)
from vykresy import scan  # noqa: E402
import make_scan_data as msd  # noqa: E402
from test_scan import align_error_mm, corner_err, detail_pct  # noqa: E402

RD = os.path.join(HERE, "data", "real")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
cv2.setNumThreads(1)

SHEET = cv2.imread(os.path.join(RD, "list_realny.jpg"))
T = json.load(open(os.path.join(RD, "truth.json"), encoding="utf-8"))
HP = np.array(T["foto_H"])
SIZE = (4032, 3024)
PPMM = math.sqrt(abs(np.linalg.det(HP[:2, :2]))) * 300 / 25.4      # px fotky na mm papíru (≈ střed)


def render(H=HP, **kw):
    args = dict(curl=7.0, shadow=(0.7, 0.75, 0.35, 0.3), blur=0.8)
    args.update(kw)
    return msd.render(SHEET, H, SIZE, **args)


def distort(img, k1):
    """přidá radiální zkreslení objektivu (model scan.lens_distort, střed = střed fotky)"""
    if not k1:
        return img
    h, w = img.shape[:2]
    c, R = np.array([w / 2, h / 2]), math.hypot(w, h) / 2
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    u = scan.lens_undistort(np.stack([xx, yy], -1), k1, c, R)
    return cv2.remap(img, u[..., 0].astype(np.float32), u[..., 1].astype(np.float32), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def true_quad(k1, H=HP):
    Ws, Hs = T["sheet_px"]
    q = cv2.perspectiveTransform(np.float32([[[0, 0]], [[Ws, 0]], [[Ws, Hs]], [[0, Hs]]]), H).reshape(4, 2).astype(np.float64)
    if k1:
        c, R = np.array([SIZE[0] / 2, SIZE[1] / 2]), math.hypot(*SIZE) / 2
        q = scan.lens_distort(q, k1, c, R)
    return q


def st(e):
    return f"{np.median(e):.2f} / {np.percentile(e, 90):.2f} / {e.max():.2f}"


def test_lens(rows):
    print("\n== Zkreslení objektivu (k1; −0,01 ≈ 1 % soudkovitost v rohu fotky) ==")
    print(f"{'k1':>7} | {'rohy px bez / s opravou':>24} | {'posun kresby mm bez opravy':>27} | {'s opravou':>18} | odhad k1 (rms px před→po)")
    for k1 in (0.0, -0.003, -0.01, -0.02, 0.01):
        img = distort(render(), k1)
        tq = true_quad(k1)
        res = {}
        for corr in (False, True):
            t0 = time.time()
            det = scan.detect_page(img, lens_correction=corr)
            rec = scan.rectify(img, det["quad"], "A3", lens=det.get("lens"))
            e = align_error_mm(rec["image"], rec["dpi"], grid=True)
            ce = np.linalg.norm(np.array(det["quad"]) - tq, axis=1)
            res[corr] = (ce, e, det.get("lens", {}), time.time() - t0)
        L = res[True][2]
        print(f"{k1:>7} | {res[False][0].max():>9.1f} / {res[True][0].max():>9.1f}    | {st(res[False][1]):>27} | {st(res[True][1]):>18} | "
              f"{L.get('k1_fit')} {'POUŽITO' if L.get('applied') else 'ne'} ({L.get('rms0')}→{L.get('rms1')}, {L.get('edges_better')}/4) "
              f"{res[True][3]:.1f}s")
        rows.append({"test": "čočka", "k1": k1, "corner_px_before": float(res[False][0].max()), "corner_px_after": float(res[True][0].max()),
                     "err_med_before": float(np.median(res[False][1])), "err_p90_before": float(np.percentile(res[False][1], 90)),
                     "err_max_before": float(res[False][1].max()),
                     "err_med_after": float(np.median(res[True][1])), "err_p90_after": float(np.percentile(res[True][1], 90)),
                     "err_max_after": float(res[True][1].max()), "k1_fit": L.get("k1_fit"), "applied": L.get("applied")})


def test_blur(rows):
    print(f"\n== Rozmazání (fotka {PPMM:.2f} px/mm ≈ {PPMM * 25.4:.0f} DPI) ==")
    print(f"{'případ':>22} | {'skutečné σ mm':>13} | {'odhad nejhorší / medián mm':>26} | posun kresby mm | ostrost % | kontrola")
    cases = [("ostré σ0,8 px", dict(blur=0.8), 0.8), ("σ1,5 px", dict(blur=1.5), 1.5), ("σ2,5 px", dict(blur=2.5), 2.5),
             ("σ4 px", dict(blur=4.0), 4.0), ("pohyb 9 px", dict(motion=(9, 20)), 9 / math.sqrt(12)),
             ("pohyb 17 px", dict(motion=(17, 70)), 17 / math.sqrt(12))]
    for name, kw, sig_px in cases:
        img = render(**kw)
        det = scan.detect_page(img)
        g = scan.to_gray(img)
        q = scan.photo_quality(g, det["quad"], "A3", det.get("lens"), det.get("partial", False))
        rec = scan.rectify(img, det["quad"], "A3", lens=det.get("lens"))
        e = align_error_mm(rec["image"], rec["dpi"], grid=True)
        dp = detail_pct(rec["image"], rec["dpi"])
        tags = "; ".join(f"{i['level']}: {i['text'][:30]}" for i in q["issues"]) or "OK"
        print(f"{name:>22} | {sig_px / PPMM:>13.3f} | {q['blur_mm'] or float('nan'):>12.3f} / {q['blur_med_mm'] or float('nan'):<6.3f} {q.get('blur_worst_mm')} {q.get('motion')} | {st(e)} | {dp:>6.0f}    | {tags} ({q['ms']} ms)")
        rows.append({"test": "blur", "case": name, "sigma_true_mm": sig_px / PPMM, "blur_mm": q["blur_mm"], "blur_med_mm": q["blur_med_mm"],
                     "err_med": float(np.median(e)), "err_p90": float(np.percentile(e, 90)), "detail": dp,
                     "issues": [i["level"] for i in q["issues"]]})


def test_light(rows):
    print("\n== Světlo, odlesk, rozlišení ==")
    Ws, Hs = T["sheet_px"]
    src = np.float32([[0, 0], [Ws, 0], [Ws, Hs], [0, Hs]])
    small = cv2.getPerspectiveTransform(src, np.float32([[1300, 1000], [2750, 960], [2790, 2030], [1250, 1990]]))
    oblique = cv2.getPerspectiveTransform(src, np.float32([[900, 700], [3150, 690], [3750, 2800], [300, 2810]]))
    cases = [("výchozí stín 30 %", {}, HP), ("hluboký stín 65 %", dict(shadow=(0.6, 0.6, 0.45, 0.65)), HP),
             ("tma (expozice 35 %)", dict(gain=0.35), HP), ("odlesk", "glare", HP),
             ("list malý v záběru", {}, small), ("hodně šikmo", {}, oblique)]
    for name, kw, H in cases:
        if kw == "glare":
            img = render(H=H)
            yy, xx = np.mgrid[0:SIZE[1], 0:SIZE[0]]
            spot = np.exp(-(((xx - 2300) / 260.0) ** 2 + ((yy - 1300) / 200.0) ** 2))
            img = np.clip(img.astype(np.float32) + spot[..., None] * 160, 0, 255).astype(np.uint8)
        else:
            img = render(H=H, **kw)
        det = scan.detect_page(img)
        q = scan.photo_quality(scan.to_gray(img), det["quad"], "A3", det.get("lens"), det.get("partial", False))
        rec = scan.rectify(img, det["quad"], "A3", lens=det.get("lens"))
        e = align_error_mm(rec["image"], rec["dpi"], grid=True)
        tags = " | ".join(f"{i['level']}: {i['text'][:60]}" for i in q["issues"]) or "OK"
        print(f"{name:>22}: DPI {q['dpi_min']}–{q['dpi_max']}, světlo {q['light_ratio']}, papír {q['paper_level']}, odlesk {q['glare']}, "
              f"rozmazání {q['blur_mm']}/{q.get('blur_worst_mm')} mm, posun kresby {st(e) if len(e) else '–'} mm → {tags}")
        rows.append({"test": "světlo", "case": name, "dpi_min": q["dpi_min"], "light_ratio": q["light_ratio"], "glare": q["glare"],
                     "err_med": float(np.median(e)) if len(e) else None, "issues": [i["text"][:40] for i in q["issues"]]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jen", default="cocka,blur,svetlo")
    a = ap.parse_args()
    rows = []
    if "cocka" in a.jen:
        test_lens(rows)
    if "blur" in a.jen:
        test_blur(rows)
    if "svetlo" in a.jen:
        test_light(rows)
    out = os.path.join(HERE, "data", "out", "sken_kvalita.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    print("\nvýsledky:", out)


if __name__ == "__main__":
    main()
