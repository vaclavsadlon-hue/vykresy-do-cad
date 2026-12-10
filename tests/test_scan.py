"""
Test skenování: detekce listu, srovnání, sledování průjezdu, skládání a detailní sken z více fotek.

  python tests/make_synthetic.py      (kontrastní syntetická data, tests/data/)
  python tests/make_scan_data.py      (realistická data – slabá tužka, stín, zvlnění, tests/data/real/)
  python tests/test_scan.py [--jen synt|real] [--dpi 300,400,600]

Přesnost = posun kresby proti pravdě v mm papíru (fázová korelace ve výřezech po celém listu).
Ostrost = Laplacián skenu převzorkovaného na 300 DPI proti ideálnímu listu 300 DPI (oba s vyrovnaným kontrastem), v %.
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
from vykresy import scan  # noqa: E402

D = os.path.join(HERE, "data")
RD = os.path.join(D, "real")
OUT = os.path.join(D, "out")
os.makedirs(OUT, exist_ok=True)
PX = 300 / 25.4
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
cv2.setNumThreads(1)          # Pyodide běží v jednom vlákně – časy ať jsou srovnatelné

truth = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
TH, TW = truth.shape
RESULTS = {}


def corner_err(found_quad, H_sheet_to_img):
    true = cv2.perspectiveTransform(np.float32([[[0, 0]], [[TW, 0]], [[TW, TH]], [[0, TH]]]), np.array(H_sheet_to_img)).reshape(4, 2)
    return np.linalg.norm(np.array(found_quad) - true, axis=1)


def align_error_mm(img, dpi, grid=False):
    """posun kresby proti pravdě v několika místech listu (mm na papíře)"""
    t = cv2.resize(truth, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
    errs = []
    h, w = img.shape
    if grid:
        pts = [(fx, fy) for fy in np.linspace(0.2, 0.9, 6) for fx in np.linspace(0.15, 0.9, 8)]
    else:
        pts = [(0.3, 0.3), (0.45, 0.3), (0.3, 0.55), (0.45, 0.55), (0.8, 0.88), (0.65, 0.88)]
    r = int(w * 0.05)
    for fx, fy in pts:
        cx, cy = int(w * fx), int(h * fy)
        a = img[max(0, cy - r):cy + r, max(0, cx - r):cx + r].astype(np.float32)
        b = t[max(0, cy - r):cy + r, max(0, cx - r):cx + r].astype(np.float32)
        if a.shape != (2 * r, 2 * r) or b.std() < 12:
            continue
        a = scan.normalize_contrast(a.astype(np.uint8)).astype(np.float32)
        win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
        (dx, dy), resp = cv2.phaseCorrelate(b, a, win)
        if resp < 0.05:
            continue
        errs.append(np.hypot(dx, dy) / dpi * 25.4)
    return np.array(errs)


def stat(e):
    if len(e) == 0:
        return "–"
    return f"medián {np.median(e):.2f} / p90 {np.percentile(e, 90):.2f} / max {e.max():.2f} mm (n={len(e)})"


_ideal = {}


def detail_pct(img, dpi):
    """ostrost proti ideálnímu realistickému listu (300 DPI – víc testovací list nemá), oba s vyrovnaným kontrastem.
    Sken se převzorkuje na 300 DPI, takže čísla jsou mezi režimy srovnatelná."""
    if img.shape != (TH, TW):
        img = cv2.resize(img, (TW, TH), interpolation=cv2.INTER_AREA if img.shape[1] > TW else cv2.INTER_CUBIC)
    key = img.shape
    if key not in _ideal:
        ideal = cv2.imread(os.path.join(RD, "list_realny.jpg"), cv2.IMREAD_GRAYSCALE)
        interp = cv2.INTER_AREA if img.shape[1] < ideal.shape[1] else cv2.INTER_CUBIC
        _ideal[key] = scan.normalize_contrast(cv2.resize(ideal, (img.shape[1], img.shape[0]), interpolation=interp))
    ideal = _ideal[key]
    # jen oblast s kresbou (prázdný papír nic neřekne)
    m = cv2.dilate((ideal < 128).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
    a = cv2.Laplacian(scan.normalize_contrast(img), cv2.CV_32F)[m].var()
    b = cv2.Laplacian(ideal, cv2.CV_32F)[m].var()
    return 100.0 * a / max(b, 1e-6)


# ===================================================================== syntetická data
def test_synthetic():
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    photo = cv2.imread(os.path.join(D, "foto.jpg"))
    t0 = time.time()
    det = scan.detect_page(photo)
    e = corner_err(det["quad"], gt["photo_H_sheet_to_photo"])
    print(f"[synt foto] nalezen={det['found']} jistota={det['confidence']:.2f} chyba rohů px={np.round(e, 1)} ({time.time() - t0:.2f}s)")
    rec = scan.rectify(photo, det["quad"], "A3", lens=det.get("lens"))
    cv2.imwrite(os.path.join(OUT, "foto_srovnane.png"), rec["image"])
    print(f"[synt foto] srovnáno {rec['image'].shape} dpi={rec['dpi']:.0f}, posun kresby: {stat(align_error_mm(rec['image'], rec['dpi']))}")

    ov = cv2.imread(os.path.join(D, "sweep", "overview.jpg"))
    det = scan.detect_page(ov)
    print(f"[synt průjezd] přehled: chyba rohů px={np.round(corner_err(det['quad'], gt['sweep_overview_H']), 1)}")
    ref = scan.rectify(ov, det["quad"], "A3", lens=det.get("lens"))
    tr = scan.Tracker(ref["image"], ref["paper_mm"])
    kfs, prior, t, n_ok, errs = [], None, 0.0, 0, []
    content = tr.content_mask()
    for f in gt["sweep_frames"]:
        img = cv2.imread(os.path.join(D, "sweep", f["file"]), cv2.IMREAD_GRAYSCALE)
        small = cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)
        t += 1.6
        loc = tr.locate(small, t, prior)
        if loc["ok"]:
            prior = np.array(loc["H"])
            Hinv = np.linalg.inv(np.array(f["H_sheet_to_frame"]))
            c = cv2.perspectiveTransform(np.float32([[[960, 540]]]), Hinv).reshape(2) / PX
            errs.append(np.linalg.norm(np.array(loc["center_mm"]) - c))
            n_ok += 1
        else:
            prior = None
        if tr.should_capture(loc, 0.25):
            tr.mark_covered(loc["corners_mm"])
            kfs.append({"image": img, "H_small": loc["H"], "small_scale": 640 / 1920})
    print(f"[synt průjezd] poloha nalezena {n_ok}/{len(gt['sweep_frames'])}, chyba polohy medián {np.median(errs):.1f} mm; "
          f"vybráno {len(kfs)} snímků, pokrytí kresby {tr.coverage_fraction(content) * 100:.0f} %")
    t0 = time.time()
    comp = scan.composite(ref["image"], ref["dpi"], ref["paper_mm"], kfs, tr, out_dpi=300)
    cv2.imwrite(os.path.join(OUT, "pruchod_slozeny.png"), comp["image"])
    print(f"[synt průjezd] složeno za {time.time() - t0:.1f}s, použito {sum(r['used'] for r in comp['report'])}/{len(kfs)}, "
          f"posun kresby: {stat(align_error_mm(comp['image'], comp['dpi']))}")


# ===================================================================== realistická data
def test_real_photo(T):
    photo = cv2.imread(os.path.join(RD, "foto.jpg"))
    t0 = time.time()
    det = scan.detect_page(photo)
    e = corner_err(det["quad"], T["foto_H"])
    rec = scan.rectify(photo, det["quad"], "A3", lens=det.get("lens"))
    err = align_error_mm(rec["image"], rec["dpi"], grid=True)
    dp = detail_pct(cv2.resize(rec["image"], (TW, TH), interpolation=cv2.INTER_CUBIC), 300)
    cv2.imwrite(os.path.join(OUT, "real_foto_srovnane.png"), rec["image"])
    print(f"[real foto] rohy px={np.round(e, 1)}, {rec['native_dpi']:.0f} DPI nativně, posun kresby: {stat(err)}, "
          f"ostrost {dp:.0f} % ({time.time() - t0:.1f}s)")
    RESULTS["Jedna fotka 12 Mpx"] = {"err": err, "detail": dp, "dpi": rec["native_dpi"], "s": time.time() - t0}


def run_sweep(T, overview_name, label, frame_dt=0.35):
    """průjezd: přehled → sledování každého snímku → výběr detailů → složení"""
    ov = cv2.imread(os.path.join(RD, "sweep", overview_name + ".jpg"))
    det = scan.detect_page(ov)
    e = corner_err(det["quad"], T[overview_name + "_H"])
    ref = scan.rectify(ov, det["quad"], "A3", lens=det.get("lens"))
    t0 = time.time()
    tr = scan.Tracker(ref["image"], ref["paper_mm"])
    t_init = time.time() - t0
    content = tr.content_mask()
    frames = T["sweep_frames"]
    kfs, prior, n_ok, n_cont, errs, ms = [], None, 0, 0, [], []
    for i, f in enumerate(frames):
        img = cv2.imread(os.path.join(RD, "sweep", f["file"]), cv2.IMREAD_GRAYSCALE)
        h, w = img.shape
        small = cv2.resize(img, (640, int(round(h * 640 / w))), interpolation=cv2.INTER_AREA)
        tt = time.perf_counter()
        loc = tr.locate(small, i * frame_dt, prior)
        ms.append((time.perf_counter() - tt) * 1000)
        tv = cv2.warpPerspective(truth, np.array(f["H"]), (w, h), borderValue=255)
        has = (tv < 200).mean() > 0.012
        n_cont += has
        if loc["ok"]:
            prior = np.array(loc["H"])
            c = cv2.perspectiveTransform(np.float32([[[w / 2, h / 2]]]), np.linalg.inv(np.array(f["H"]))).reshape(2) / PX
            err = np.linalg.norm(np.array(loc["center_mm"]) - c)
            errs.append(err)
            n_ok += (err < 10) and has
        else:
            prior = None
        # rychlost pohybu by v prohlížeči měřil optický tok; tady je pohyb mezi snímky velký → zadá se „pomalu“,
        # rozmazané snímky z testovacích dat mají rychlost vysokou
        motion = 0.9 if f["motion_blur"] else 0.15
        if tr.should_capture(loc, 0.25, motion=motion):
            tr.mark_covered(loc["corners_mm"])
            kfs.append({"image": img, "H_small": loc["H"], "small_scale": 640 / w})
    cov = tr.coverage_fraction(content)
    t0 = time.time()
    comp = scan.composite(ref["image"], ref["dpi"], ref["paper_mm"], kfs, tr, out_dpi=300)
    t_comp = time.time() - t0
    used = sum(r["used"] for r in comp["report"])
    for r in comp["report"]:
        print("     ", {k: r.get(k) for k in ("index", "used", "method", "inliers", "ncc", "reason")})
    err = align_error_mm(comp["image"], comp["dpi"], grid=True)
    dp = detail_pct(comp["image"], comp["dpi"])
    dp_ref = detail_pct(cv2.resize(ref["image"], (comp["image"].shape[1], comp["image"].shape[0]), interpolation=cv2.INTER_CUBIC), 300)
    cv2.imwrite(os.path.join(OUT, f"real_pruchod_{overview_name}.png"), comp["image"])
    print(f"[real průjezd, {label}] rohy px={np.round(e, 1)}, reference {tr.ref.shape[1]} px ({t_init:.2f}s)")
    print(f"    poloha správně {n_ok}/{n_cont} snímků s kresbou, chyba polohy medián {np.median(errs) if errs else float('nan'):.1f} mm, "
          f"sledování {np.mean(ms):.0f} ms/snímek (CPython 1 vlákno)")
    print(f"    vybráno {len(kfs)} detailů, pokrytí kresby {cov * 100:.0f} %, složeno {used}/{len(kfs)} za {t_comp:.1f}s")
    print(f"    posun kresby: {stat(err)}; ostrost {dp:.0f} % (samotný přehled {dp_ref:.0f} %)")
    RESULTS[f"Průjezd ({label})"] = {"err": err, "detail": dp, "dpi": 300, "s": t_comp, "located": f"{n_ok}/{n_cont}",
                                     "ms": np.mean(ms), "cov": cov}
    return comp


PLAN = True
MULTI_PLAN = [[x0, y0, x0 + 170, y0 + 160] for y0 in (0, 137) for x0 in (0, 125, 250)]   # stejné jako js/multishot.js (A3 na šířku)


def run_multi(T, dpis):
    """detailní sken z více fotek: přehled + 6 detailů v plném rozlišení"""
    ov = cv2.imread(os.path.join(RD, "multi", "overview.jpg"))
    det = scan.detect_page(ov)
    e = corner_err(det["quad"], T["multi_overview_H"])
    ref = scan.rectify(ov, det["quad"], "A3", lens=det.get("lens"))
    tr = scan.Tracker(ref["image"], ref["paper_mm"])
    print(f"[real více fotek] přehled: rohy px={np.round(e, 1)}, srovnaný přehled {ref['image'].shape[1]} px ({ref['dpi']:.0f} DPI)")
    kfs = []
    t_reg = 0.0
    n_fail = 0
    for d in T["multi_details"]:
        img = cv2.imread(os.path.join(RD, "multi", d["file"]), cv2.IMREAD_GRAYSCALE)
        st = {}
        t0 = time.time()
        # plán snímání jako v aplikaci (mřížka 3×2 přes list, překryv)
        rect = MULTI_PLAN[len(kfs) + n_fail] if PLAN else None
        H, n_in = scan._register_to_ref(img, tr, stats=st, hint_rect_mm=rect)
        dt = time.time() - t0
        t_reg += dt
        if H is None:
            print(f"    {d['file']}: NENAPASOVÁNO {st}")
            n_fail += 1
            continue
        # skutečná homografie snímek → ref trackeru: ref = list300 · (ref_px/list_px)
        S = np.diag([tr.ref.shape[1] / TW, tr.ref.shape[0] / TH, 1.0])
        Ht = S @ np.linalg.inv(np.array(d["H"]))
        hh, ww = img.shape
        pts = np.float32([[[x, y]] for x in np.linspace(0, ww, 5) for y in np.linspace(0, hh, 4)])
        de = np.linalg.norm(cv2.perspectiveTransform(pts, H) - cv2.perspectiveTransform(pts, Ht), axis=2).ravel() / tr.px_per_mm
        print(f"    {d['file']}: {st.get('method')} inlierů {n_in}, korelace {st.get('ncc')}, ECC {st.get('ecc')}, "
              f"odchylka od pravdy medián {np.median(de):.2f} / max {de.max():.2f} mm, {dt:.1f}s")
        kfs.append({"image": img, "H_ref": H, "inliers": n_in})
    for dpi in dpis:
        t0 = time.time()
        comp = scan.composite(ref["image"], ref["dpi"], ref["paper_mm"], kfs, tr, out_dpi=dpi, max_px=10000)
        tc = time.time() - t0
        err = align_error_mm(comp["image"], comp["dpi"], grid=True)
        dp = detail_pct(comp["image"], comp["dpi"])
        cv2.imwrite(os.path.join(OUT, f"real_vice_fotek_{dpi}.png"), comp["image"])
        print(f"    {dpi} DPI: {comp['image'].shape[1]}×{comp['image'].shape[0]} px, detail pokrývá {comp['coverage'] * 100:.0f} % listu, "
              f"posun kresby: {stat(err)}; ostrost {dp:.0f} %; lícování {t_reg:.1f}s + skládání {tc:.1f}s")
        RESULTS[f"Více fotek {dpi} DPI"] = {"err": err, "detail": dp, "dpi": dpi, "s": t_reg + tc}


def test_real():
    T = json.load(open(os.path.join(RD, "truth.json"), encoding="utf-8"))
    test_real_photo(T)
    run_sweep(T, "overview_video", "přehled z videa 1920×1080")
    run_sweep(T, "overview_photo", "přehled fotkou 12 Mpx")
    run_multi(T, ARGS.dpi)
    print("\nSOUHRN (realistická data: slabá tužka, stín, zvlněný papír)")
    print(f"{'režim':34} {'posun medián':>12} {'p90':>6} {'max':>6} {'ostrost':>8} {'čas':>7}")
    for k, v in RESULTS.items():
        e = v["err"]
        print(f"{k:34} {np.median(e):10.2f}mm {np.percentile(e, 90):6.2f} {e.max():6.2f} {v['detail']:7.0f}% {v['s']:6.1f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jen", choices=["synt", "real"], default=None)
    ap.add_argument("--dpi", default="300,400,600")
    ARGS = ap.parse_args()
    ARGS.dpi = [int(x) for x in ARGS.dpi.split(",")]
    if ARGS.jen in (None, "synt"):
        test_synthetic()
    if ARGS.jen in (None, "real"):
        if not os.path.exists(os.path.join(RD, "truth.json")):
            raise SystemExit("Chybí realistická data: python tests/make_scan_data.py")
        test_real()
