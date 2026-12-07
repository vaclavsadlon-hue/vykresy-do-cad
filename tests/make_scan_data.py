"""
Realistická testovací data pro skenování (navazuje na tests/make_synthetic.py – potřebuje
tests/data/vykres_300dpi.png a ground_truth.json).

Proti make_synthetic.py jsou snímky „zlé“ jako ve skutečnosti:
  - slabá tužka (kontrast čar ~30 %), zrnitost grafitu, zažloutlý a skvrnitý papír, přehyb
  - nerovnoměrné světlo, stín telefonu/ruky, vinětace, kolísání expozice
  - zvlněný papír (nelineární deformace – homografie ho úplně nevyrovná)
  - šum snímače, JPEG, rozmazání pohybem / neostření

Vytvoří tests/data/real/:
  list_realny.jpg        list 300 DPI (pro simulovanou kameru v prohlížeči)
  list_realny_150.jpg    totéž 150 DPI (rychlejší simulace v prohlížeči)
  foto.jpg               jedna fotka 4032×3024
  sweep/overview_video.jpg   přehled ze streamu 1920×1080
  sweep/overview_photo.jpg   přehled fotkou 4032×3024
  sweep/frame_XXX.jpg    hustý průjezd 1280×720 (had, 5 řad)
  multi/overview.jpg + multi/detail_X.jpg   detailní sken z více fotek (4032×3024)
  truth.json             homografie list(300 DPI) → snímek a parametry zvlnění

Spuštění: python tests/make_scan_data.py
"""
from __future__ import annotations

import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
OUT = os.path.join(D, "real")
PX = 300 / 25.4
rng = np.random.default_rng(7)


def realistic_sheet(sheet_bgr: np.ndarray) -> np.ndarray:
    """kontrastní syntetická kresba → slabá tužka na zažloutlém papíře"""
    g = cv2.cvtColor(sheet_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = g.shape
    ink = np.clip((250 - g) / 210.0, 0, 1)                       # 0 papír … 1 plná čára
    grain = cv2.resize(rng.uniform(0.45, 1.0, (h // 2, w // 2)).astype(np.float32), (w, h))
    ink *= grain * 0.32                                             # tužka: max ~32 % ztmavení
    # papír: zažloutlý, skvrnitý (nízkofrekvenční), vlákna (vysokofrekvenční)
    mott = cv2.resize(rng.normal(0, 1, (12, 17)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    fib = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 0.8)
    paper = np.empty((h, w, 3), np.float32)
    paper[:] = (196, 222, 232)                                      # BGR – zažloutlý
    paper += (mott * 5)[..., None] + (fib * 3)[..., None]
    # přehyb uprostřed (světlejší / tmavší pruh)
    xx = np.arange(w, dtype=np.float32)[None, :]
    fold = 6 * np.exp(-((xx - w * 0.52) / 6.0) ** 2) - 4 * np.exp(-((xx - w * 0.52 - 9) / 10.0) ** 2)
    paper += np.repeat(fold, h, 0)[..., None]
    # graphite je šedomodrý
    out = paper * (1 - ink[..., None]) + np.array([95, 92, 90], np.float32) * ink[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def desk(w, h):
    base = np.zeros((h, w, 3), np.float32)
    base[:] = (55, 80, 110)
    grain = cv2.resize(rng.normal(0, 14, (h // 6, w // 40)).astype(np.float32), (w, h))
    base += grain[..., None]
    return base


def curl_offset(xs, ys, Ws, Hs, amp_px):
    """zvlnění listu: posun bodů listu (px 300 DPI) – vlna podél dlouhé strany + zvednutý roh"""
    u, v = xs / Ws, ys / Hs
    dx = amp_px * 0.35 * np.sin(math.pi * v) * (u - 0.5)
    dy = amp_px * (np.sin(math.pi * u) * 0.6 + 0.8 * np.clip(u - 0.75, 0, None) * np.clip(v - 0.6, 0, None) * 10)
    return dx, dy


def render(sheet, H, size, *, curl=0.0, light=(1.1, 0.65), shadow=None, gain=1.0, blur=0.0, motion=None,
           noise=4.0, desk_bg=True):
    """pohled kamery: homografie list→snímek + zvlnění + světlo + šum"""
    w, h = size
    Hs, Ws = sheet.shape[:2]
    Hinv = np.linalg.inv(H)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    pts = np.stack([xx.ravel(), yy.ravel(), np.ones(w * h, np.float32)])
    sp = Hinv @ pts
    sx = (sp[0] / sp[2]).reshape(h, w).astype(np.float32)
    sy = (sp[1] / sp[2]).reshape(h, w).astype(np.float32)
    if curl:
        dx, dy = curl_offset(sx, sy, Ws, Hs, curl)
        sx, sy = sx - dx, sy - dy
    # antialiasing: když je snímek hrubší než list, list se nejdřív zmenší
    scale = math.sqrt(abs(np.linalg.det(H[:2, :2]))) / max(1e-6, (H[2, 0] * Ws / 2 + H[2, 1] * Hs / 2 + H[2, 2]))
    src = sheet
    f = 1.0
    if scale < 0.7:
        f = max(scale * 1.25, 0.05)
        src = cv2.resize(sheet, (int(Ws * f), int(Hs * f)), interpolation=cv2.INTER_AREA)
    warped = cv2.remap(src, (sx * f).astype(np.float32), (sy * f).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0).astype(np.float32)
    inside = ((sx >= 0) & (sy >= 0) & (sx < Ws - 1) & (sy < Hs - 1)).astype(np.float32)
    inside = cv2.GaussianBlur(inside, (0, 0), 0.7)[..., None]
    img = (desk(w, h) if desk_bg else np.full((h, w, 3), 40, np.float32)) * (1 - inside) + warped * inside
    gx = np.linspace(light[0], light[1], w, dtype=np.float32)[None, :, None]
    gy = np.linspace(1.0, 0.9, h, dtype=np.float32)[:, None, None]
    img *= gx * gy * gain
    vig = 1 - 0.32 * (((xx - w / 2) / w) ** 2 + ((yy - h / 2) / h) ** 2) * 2
    img *= vig[..., None]
    if shadow is not None:
        cx, cy, r, depth = shadow
        d = np.hypot(xx - cx * w, yy - cy * h) / (r * w)
        img *= (1 - depth * np.clip(1.2 - d, 0, 1) ** 1.5)[..., None]
    if blur > 0:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    if motion is not None:
        L, ang = motion
        k = np.zeros((L, L), np.float32)
        k[L // 2, :] = 1
        rot = cv2.getRotationMatrix2D((L / 2 - 0.5, L / 2 - 0.5), ang, 1)
        k = cv2.warpAffine(k, rot, k.shape)
        img = cv2.filter2D(img, -1, k / k.sum())
    img += rng.normal(0, noise, img.shape).astype(np.float32)
    return np.clip(img, 0, 255).astype(np.uint8)


def similarity_view(cx_mm, cy_mm, foot_mm, size, ang_deg=0.0, tilt=(0.0, 0.0)):
    """kamera nad bodem listu (mm), záběr foot_mm papíru na šířku snímku"""
    w, h = size
    s = w / foot_mm / PX
    a = math.radians(ang_deg)
    c, si = math.cos(a) * s, math.sin(a) * s
    tx, ty = cx_mm * PX, cy_mm * PX
    A = np.array([[c, -si, w / 2 - (c * tx - si * ty)], [si, c, h / 2 - (si * tx + c * ty)], [0, 0, 1]])
    T = np.array([[1, 0, 0], [0, 1, 0], [tilt[0], tilt[1], 1]])
    # perspektiva kolem středu snímku
    C = np.array([[1, 0, w / 2], [0, 1, h / 2], [0, 0, 1]])
    return C @ T @ np.linalg.inv(C) @ A


def main():
    os.makedirs(os.path.join(OUT, "sweep"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "multi"), exist_ok=True)
    sheet0 = cv2.imread(os.path.join(D, "vykres_300dpi.png"))
    if sheet0 is None:
        raise SystemExit("Nejdřív spusťte python tests/make_synthetic.py")
    sheet = realistic_sheet(sheet0)
    Hs, Ws = sheet.shape[:2]
    cv2.imwrite(os.path.join(OUT, "list_realny.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite(os.path.join(OUT, "list_realny_150.jpg"), cv2.resize(sheet, (Ws // 2, Hs // 2), interpolation=cv2.INTER_AREA),
                [cv2.IMWRITE_JPEG_QUALITY, 92])
    src = np.float32([[0, 0], [Ws, 0], [Ws, Hs], [0, Hs]])
    CURL = 7.0           # px při 300 DPI ≈ 0,6 mm
    truth = {"curl_px": CURL, "sheet_px": [Ws, Hs]}

    # jedna fotka
    dst = np.float32([[470, 420], [3600, 330], [3690, 2700], [360, 2590]])
    Hp = cv2.getPerspectiveTransform(src, dst)
    cv2.imwrite(os.path.join(OUT, "foto.jpg"), render(sheet, Hp, (4032, 3024), curl=CURL, shadow=(0.7, 0.75, 0.35, 0.3), blur=0.8),
                [cv2.IMWRITE_JPEG_QUALITY, 88])
    truth["foto_H"] = Hp.tolist()

    # přehledy pro průjezd
    ovv = np.float32([[250, 120], [1690, 80], [1720, 1000], [210, 950]])
    Hov = cv2.getPerspectiveTransform(src, ovv)
    cv2.imwrite(os.path.join(OUT, "sweep", "overview_video.jpg"),
                render(sheet, Hov, (1920, 1080), curl=CURL, blur=1.0, noise=5, shadow=(0.3, 0.8, 0.3, 0.25)), [cv2.IMWRITE_JPEG_QUALITY, 85])
    truth["overview_video_H"] = Hov.tolist()
    Hop = cv2.getPerspectiveTransform(src, dst)
    cv2.imwrite(os.path.join(OUT, "sweep", "overview_photo.jpg"),
                render(sheet, Hop, (4032, 3024), curl=CURL, blur=0.8, shadow=(0.7, 0.75, 0.35, 0.3)), [cv2.IMWRITE_JPEG_QUALITY, 88])
    truth["overview_photo_H"] = Hop.tolist()

    # hustý průjezd 1280×720, záběr 130 mm na šířku, had po 5 řadách
    frames = []
    k = 0
    for row, cy in enumerate(np.linspace(45, 252, 5)):
        xs = np.linspace(55, 365, 14)
        if row % 2:
            xs = xs[::-1]
        for cx in xs:
            ang = rng.uniform(-6, 6)
            tilt = (rng.uniform(-6e-5, 6e-5), rng.uniform(-6e-5, 6e-5))
            H = similarity_view(cx + rng.normal(0, 2), cy + rng.normal(0, 2), 130 * rng.uniform(0.92, 1.08), (1280, 720), ang, tilt)
            fast = k in (9, 10, 31, 47)
            img = render(sheet, H, (1280, 720), curl=CURL, light=(rng.uniform(0.95, 1.1), rng.uniform(0.6, 0.8)),
                         shadow=(rng.uniform(0.2, 0.8), rng.uniform(0.6, 1.0), 0.35, 0.3) if k % 3 == 0 else None,
                         gain=rng.uniform(0.85, 1.08), blur=0.7, noise=5,
                         motion=(17, rng.uniform(0, 180)) if fast else None)
            cv2.imwrite(os.path.join(OUT, "sweep", f"frame_{k:03d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            frames.append({"file": f"frame_{k:03d}.jpg", "H": H.tolist(), "motion_blur": fast})
            k += 1
    truth["sweep_frames"] = frames

    # detailní sken z více fotek: přehled + 3×2 detaily (A3 na šířku 420×297 mm)
    mo = np.float32([[300, 360], [3740, 300], [3800, 2760], [230, 2690]])
    Hmo = cv2.getPerspectiveTransform(src, mo)
    cv2.imwrite(os.path.join(OUT, "multi", "overview.jpg"),
                render(sheet, Hmo, (4032, 3024), curl=CURL, blur=0.8, shadow=(0.5, 0.9, 0.3, 0.2)), [cv2.IMWRITE_JPEG_QUALITY, 88])
    truth["multi_overview_H"] = Hmo.tolist()
    details = []
    i = 0
    for cy in (80, 217):
        for cx in (75, 210, 345):
            H = similarity_view(cx + rng.normal(0, 4), cy + rng.normal(0, 4), 185, (4032, 3024), rng.uniform(-5, 5),
                                (rng.uniform(-2e-5, 2e-5), rng.uniform(-2e-5, 2e-5)))
            img = render(sheet, H, (4032, 3024), curl=CURL, light=(rng.uniform(0.95, 1.12), rng.uniform(0.65, 0.85)),
                         shadow=(rng.uniform(0.2, 0.8), rng.uniform(0.7, 1.0), 0.3, 0.25), gain=rng.uniform(0.9, 1.05),
                         blur=1.1, noise=4, desk_bg=True)
            cv2.imwrite(os.path.join(OUT, "multi", f"detail_{i}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
            details.append({"file": f"detail_{i}.jpg", "H": H.tolist()})
            i += 1
    truth["multi_details"] = details
    with open(os.path.join(OUT, "truth.json"), "w", encoding="utf-8") as f:
        json.dump(truth, f, indent=1)
    print("hotovo:", OUT, "snímků průjezdu", len(frames), "detailů", len(details))


if __name__ == "__main__":
    main()
