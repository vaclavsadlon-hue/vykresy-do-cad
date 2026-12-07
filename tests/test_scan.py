"""Test skenování: detekce listu, srovnání, sledování průjezdu a skládání. python tests/test_scan.py"""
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
OUT = os.path.join(D, "out")
os.makedirs(OUT, exist_ok=True)
gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
truth = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
TH, TW = truth.shape


def corner_err(found_quad, H_sheet_to_img):
    true = cv2.perspectiveTransform(np.float32([[[0, 0]], [[TW, 0]], [[TW, TH]], [[0, TH]]]), np.array(H_sheet_to_img)).reshape(4, 2)
    return np.linalg.norm(np.array(found_quad) - true, axis=1)


def align_error_mm(img, dpi):
    """posun kresby proti pravdě v několika místech listu (mm na papíře)"""
    t = cv2.resize(truth, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
    errs = []
    h, w = img.shape
    for fx, fy in [(0.3, 0.3), (0.45, 0.3), (0.3, 0.55), (0.45, 0.55), (0.8, 0.88), (0.65, 0.88)]:
        cx, cy, r = int(w * fx), int(h * fy), int(w * 0.06)
        a = img[cy - r:cy + r, cx - r:cx + r].astype(np.float32)
        b = t[cy - r:cy + r, cx - r:cx + r].astype(np.float32)
        if a.std() < 5 or b.std() < 5:
            continue
        win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
        (dx, dy), resp = cv2.phaseCorrelate(b, a, win)
        errs.append(np.hypot(dx, dy) / dpi * 25.4)
    return errs


# 1) fotka
photo = cv2.imread(os.path.join(D, "foto.jpg"))
t0 = time.time()
det = scan.detect_page(photo)
e = corner_err(det["quad"], gt["photo_H_sheet_to_photo"])
print(f"[foto] nalezen={det['found']} jistota={det['confidence']:.2f} chyba rohů px={np.round(e, 1)} ({time.time() - t0:.2f}s)")
rec = scan.rectify(photo, det["quad"], "A3")
print(f"[foto] srovnáno {rec['image'].shape} dpi={rec['dpi']:.0f} (nativně {rec['native_dpi']:.0f})")
cv2.imwrite(os.path.join(OUT, "foto_srovnane.png"), rec["image"])
print(f"[foto] posun kresby proti pravdě (mm papíru): {np.round(align_error_mm(rec['image'], rec['dpi']), 2)}")

# 2) průjezd
ov = cv2.imread(os.path.join(D, "sweep", "overview.jpg"))
det = scan.detect_page(ov)
e = corner_err(det["quad"], gt["sweep_overview_H"])
print(f"[průjezd] přehled: chyba rohů px={np.round(e, 1)}")
ref = scan.rectify(ov, det["quad"], "A3")
tr = scan.Tracker(ref["image"], ref["paper_mm"])
kfs, prior, t = [], None, 0.0
content = tr.content_mask()
for f in gt["sweep_frames"]:
    img = cv2.imread(os.path.join(D, "sweep", f["file"]), cv2.IMREAD_GRAYSCALE)
    small = cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)
    t += 1.6     # simulace pomalého pohybu (mezi testovacími snímky je velký skok)
    t1 = time.time()
    loc = tr.locate(small, t, prior)
    dt = (time.time() - t1) * 1000
    cap = tr.should_capture(loc, 0.25)
    if loc["ok"]:
        prior = np.array(loc["H"])
        # skutečná poloha středu snímku na listu (mm)
        Hinv = np.linalg.inv(np.array(f["H_sheet_to_frame"]))
        c = cv2.perspectiveTransform(np.float32([[[960, 540]]]), Hinv).reshape(2) / (300 / 25.4)
        err = np.linalg.norm(np.array(loc["center_mm"]) - c)
    else:
        prior, err = None, float("nan")
    if cap:
        tr.mark_covered(loc["corners_mm"])
        kfs.append({"image": img, "H_small": loc["H"], "small_scale": 640 / 1920})
    print(f"  {f['file']} ok={loc['ok']!s:5} chyba polohy={err:5.1f} mm  ostrost={loc['sharp_rel']:.2f} "
          f"rozmaz={f['motion_blur']!s:5} rada='{loc['advice']}' snímek={'ANO' if cap else '-'} {dt:.0f} ms")
print(f"[průjezd] vybráno {len(kfs)} snímků, pokrytí kresby {tr.coverage_fraction(content) * 100:.0f} %")
t0 = time.time()
comp = scan.composite(ref["image"], ref["dpi"], ref["paper_mm"], kfs, tr, out_dpi=300)
print(f"[průjezd] složeno {comp['image'].shape} za {time.time() - t0:.1f}s, detail pokrývá {comp['coverage'] * 100:.0f} % listu, "
      f"použito {sum(r['used'] for r in comp['report'])}/{len(kfs)}")
cv2.imwrite(os.path.join(OUT, "pruchod_slozeny.png"), comp["image"])
print(f"[průjezd] posun kresby proti pravdě (mm papíru): {np.round(align_error_mm(comp['image'], comp['dpi']), 2)}")
print(f"[průjezd] ostrost: přehled {scan.sharpness(cv2.resize(ref['image'], (TW, TH))):.0f}, složený {scan.sharpness(comp['image']):.0f}, pravda {scan.sharpness(truth):.0f}")
