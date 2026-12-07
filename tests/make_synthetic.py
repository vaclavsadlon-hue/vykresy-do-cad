"""
Generátor realistického testovacího "ručně kresleného" výkresu.

Vytvoří:
  tests/data/vykres_300dpi.png   – čistý list A3 (300 DPI) – "dokonalý sken"
  tests/data/foto.jpg            – simulovaná fotka telefonem (perspektiva, světlo, stůl)
  tests/data/sweep/frame_XXX.jpg – simulovaný průjezd telefonem nad výkresem (video snímky)
  tests/data/ground_truth.json   – přesná geometrie ve skutečných mm (pro vyhodnocení)

Spuštění:  python tests/make_synthetic.py
"""
import json
import math
import os
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data")
DPI = 300
SCALE = 100                        # M 1:100
PAPER_W, PAPER_H = 420.0, 297.0    # A3 na šířku
ORIGIN = (95.0, 75.0)              # poloha levého horního rohu stavby na papíře (mm)
PX = DPI / 25.4                    # px na 1 mm papíru

rng = random.Random(7)
np_rng = np.random.default_rng(7)


def P(x_mm, y_mm):
    """skutečné mm (y dolů) → px na listu"""
    return ((ORIGIN[0] + x_mm / SCALE) * PX, (ORIGIN[1] + y_mm / SCALE) * PX)


# ----------------------------------------------------------------- model domu (mm, y dolů)
EXT = 450
W_TOTAL, H_TOTAL = 12450, 9450
walls = [  # (x0, y0, x1, y1) obdélníky zdí, materiál
    ((0, 0, W_TOTAL, EXT), "brick"),
    ((0, H_TOTAL - EXT, W_TOTAL, H_TOTAL), "brick"),
    ((0, 0, EXT, H_TOTAL), "brick"),
    ((W_TOTAL - EXT, 0, W_TOTAL, H_TOTAL), "brick"),
    ((5400, EXT, 5700, H_TOTAL - EXT), "brick"),          # nosná 300
    ((5700, 4500, W_TOTAL - EXT, 4650), "partition"),     # příčka 150
    ((EXT, 6000, 5400, 6150), "partition"),               # příčka 150
]
windows = [  # (stěna, od, do) – poloha podél stěny v mm
    ("top", 1500, 2700), ("top", 7500, 9300),
    ("bottom", 2000, 3200), ("bottom", 8000, 9200),
    ("left", 2500, 3700), ("right", 6000, 7200),
]
doors = [  # (orientace stěny, souřadnice stěny od/do napříč, od, do podél, pant)
    ("v", 5400, 5700, 1500, 2400),
    ("h", 4500, 4650, 9800, 10600),
    ("h", 6000, 6150, 3500, 4300),
]
rooms = [
    ("101", "Obývací pokoj", 27.47, (2900, 3000), "parkety"),
    ("102", "Pokoj", 14.11, (2900, 7500), "parkety"),
    ("103", "Kuchyň", 25.52, (8800, 2400), "dlažba"),
    ("104", "Ložnice", 27.41, (8800, 6800), "koberec"),
]
dim_chains = [  # (orientace, poloha čáry, [body], text v cm)
    ("h", -2000, [0, W_TOTAL]),
    ("h", -1200, [0, 1500, 2700, 7500, 9300, W_TOTAL]),
    ("h", H_TOTAL + 1200, [0, 2000, 3200, 8000, 9200, W_TOTAL]),
    ("v", -2000, [0, H_TOTAL]),
    ("v", -1200, [0, 2500, 3700, H_TOTAL]),
    ("v", W_TOTAL + 1200, [0, 4500, 4650, 6000, 7200, H_TOTAL]),
]


# ----------------------------------------------------------------- kreslení "rukou"
def smooth_noise(n, amp, corr=6):
    raw = np_rng.normal(0, 1, n + corr * 2)
    k = np.ones(corr) / corr
    sm = np.convolve(raw, k, mode="same")[corr:corr + n]
    return sm / (np.std(sm) + 1e-9) * amp


def hand_line(img, a, b, width_mm, gray=60, overshoot_mm=0.0, wobble_mm=0.12):
    ax, ay = a
    bx, by = b
    L = math.hypot(bx - ax, by - ay)
    if L < 1:
        return
    ux, uy = (bx - ax) / L, (by - ay) / L
    ov = overshoot_mm * PX
    ax, ay, bx, by = ax - ux * ov * rng.uniform(0.2, 1), ay - uy * ov * rng.uniform(0.2, 1), bx + ux * ov * rng.uniform(0.2, 1), by + uy * ov * rng.uniform(0.2, 1)
    L = math.hypot(bx - ax, by - ay)
    n = max(4, int(L / 12))
    t = np.linspace(0, 1, n)
    off = smooth_noise(n, wobble_mm * PX)
    nx, ny = -uy, ux
    xs = ax + (bx - ax) * t + nx * off
    ys = ay + (by - ay) * t + ny * off
    pts = np.stack([xs, ys], 1)
    w = max(1, int(round(width_mm * PX * rng.uniform(0.85, 1.15))))
    g = int(np.clip(gray + rng.uniform(-15, 15), 0, 200))
    cv2.polylines(img, [np.round(pts * 4).astype(np.int32)], False, g, w, cv2.LINE_AA, shift=2)


def hand_rect_outline(img, x0, y0, x1, y1, w=0.45):
    for a, b in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        hand_line(img, P(*a), P(*b), w, gray=45, overshoot_mm=0.8)


def hatch_rect(img, x0, y0, x1, y1, spacing_mm=1.6):
    """45° šrafa uvnitř obdélníku (souřadnice v px)"""
    (px0, py0), (px1, py1) = P(x0, y0), P(x1, y1)
    mask = np.zeros_like(img)
    s = spacing_mm * PX
    lay = np.full_like(img, 255)
    for c in np.arange(-(py1 - py0), (px1 - px0) + (py1 - py0), s):
        a = (px0 + c, py1)
        b = (px0 + c + (py1 - py0), py0)
        hand_line(lay, a, b, 0.16, gray=95, wobble_mm=0.05)
    cv2.rectangle(mask, (int(px0), int(py0)), (int(px1), int(py1)), 255, -1)
    img[:] = np.where(mask > 0, np.minimum(img, lay), img)


FONT_HAND = None
for name in ["segoepr.ttf", "segoesc.ttf", "comic.ttf", "arial.ttf"]:
    try:
        FONT_HAND = name
        ImageFont.truetype(name, 20)
        break
    except OSError:
        FONT_HAND = None


def text(img, s, x_px, y_px, h_mm, angle=0, gray=40):
    size = max(8, int(h_mm * PX * 1.35))
    font = ImageFont.truetype(FONT_HAND, size)
    bbox = font.getbbox(s)
    tw, th = bbox[2] - bbox[0] + 8, bbox[3] - bbox[1] + 14
    tile = Image.new("L", (tw, th), 255)
    ImageDraw.Draw(tile).text((4 - bbox[0], 4 - bbox[1]), s, font=font, fill=gray)
    if angle:
        tile = tile.rotate(angle, expand=True, fillcolor=255)
    arr = np.array(tile)
    h, w = arr.shape
    x0, y0 = int(x_px - w / 2), int(y_px - h / 2)
    sub = img[max(0, y0):y0 + h, max(0, x0):x0 + w]
    a = arr[max(0, -y0):max(0, -y0) + sub.shape[0], max(0, -x0):max(0, -x0) + sub.shape[1]]
    img[max(0, y0):y0 + h, max(0, x0):x0 + w] = np.minimum(sub, a)


def cm_label(v_mm):
    cm = v_mm / 10
    whole = int(cm)
    rest = round((cm - whole) * 10)
    return f"{whole}" + ("⁵" if rest == 5 else "")


# ----------------------------------------------------------------- další prvky (izolace, šrafy, výšky, osy, drobná kresba)
# Souřadnice v mm PAPÍRU (x doprava, y dolů). Pro simulaci AI (fake_ai) se ukládají do ground_truth["extras"].
EXTRAS = {"hatch_regions": [], "insulation": [], "levels": [], "texts": [], "omitted_dims": [], "axes": []}


def Q(x, y):
    """mm papíru → px"""
    return (x * PX, y * PX)


def hatch_box(img, x0, y0, x1, y1, spacing_mm, angle_deg, w_mm=0.16, gray=95):
    """rovnoběžná šrafa pod úhlem v obdélníku (mm papíru)"""
    (px0, py0), (px1, py1) = Q(x0, y0), Q(x1, y1)
    lay = np.full_like(img, 255)
    a = math.radians(angle_deg)
    d = (math.cos(a), -math.sin(a))                 # směr čáry (y dolů → úhel proti směru hodin)
    n = (-d[1], d[0])
    cx, cy = (px0 + px1) / 2, (py0 + py1) / 2
    R = math.hypot(px1 - px0, py1 - py0) / 2 + 5
    s = spacing_mm * PX
    for c in np.arange(-R, R, s):
        p0 = (cx + n[0] * c - d[0] * R, cy + n[1] * c - d[1] * R)
        p1 = (cx + n[0] * c + d[0] * R, cy + n[1] * c + d[1] * R)
        hand_line(lay, p0, p1, w_mm, gray=gray, wobble_mm=0.05)
    mask = np.zeros_like(img)
    cv2.rectangle(mask, (int(px0), int(py0)), (int(px1), int(py1)), 255, -1)
    img[:] = np.where(mask > 0, np.minimum(img, lay), img)


def box_outline(img, x0, y0, x1, y1, w=0.45, gray=45):
    for a, b in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        hand_line(img, Q(*a), Q(*b), w, gray=gray, overshoot_mm=0.3)


def dashed(img, a, b, w_mm, dash_mm, gap_mm, dot=False, gray=50):
    """čárkovaná (dot=True: čerchovaná – čárka, tečka) čára mezi body v mm papíru"""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    t = 0.0
    while t < L:
        e = min(L, t + dash_mm)
        hand_line(img, Q(a[0] + u[0] * t, a[1] + u[1] * t), Q(a[0] + u[0] * e, a[1] + u[1] * e), w_mm, gray=gray, wobble_mm=0.04)
        t = e + gap_mm
        if dot and t < L:
            c = Q(a[0] + u[0] * (t + 0.15), a[1] + u[1] * (t + 0.15))
            cv2.circle(img, (int(round(c[0])), int(round(c[1]))), max(2, int(w_mm * PX * 0.7)), gray, -1, cv2.LINE_AA)
            t += 0.3 + gap_mm


def zigzag(img, x0, x1, y0, y1, period_mm, w_mm=0.25, gray=55):
    """tepelná izolace: cik-cak mezi svislými hranicemi x0, x1 od y0 do y1"""
    pts = []
    y, k = y0, 0
    while y <= y1 + 1e-6:
        pts.append((x0 if k % 2 == 0 else x1, y))
        y += period_mm / 2
        k += 1
    for a, b in zip(pts, pts[1:]):
        hand_line(img, Q(*a), Q(*b), w_mm, gray=gray, wobble_mm=0.03)
    return pts


def concrete_dots(img, x0, y0, x1, y1, spacing_mm=1.3):
    r = random.Random(11)
    for yy in np.arange(y0 + 0.6, y1 - 0.4, spacing_mm):
        for xx in np.arange(x0 + 0.6, x1 - 0.4, spacing_mm):
            x, y = xx + r.uniform(-0.45, 0.45), yy + r.uniform(-0.45, 0.45)
            if r.random() < 0.12:            # kamenivo – malý trojúhelník
                s = r.uniform(0.7, 1.0)
                a = r.uniform(0, 2 * math.pi)
                tri = [Q(x + s * 0.6 * math.cos(a + k * 2.094), y + s * 0.6 * math.sin(a + k * 2.094)) for k in range(3)]
                cv2.polylines(img, [np.round(np.array(tri) * 4).astype(np.int32)], True, 70, 2, cv2.LINE_AA, shift=2)
            else:
                c = Q(x, y)
                cv2.circle(img, (int(round(c[0] * 4)), int(round(c[1] * 4))), int(r.uniform(0.2, 0.3) * PX * 4), 70, -1, cv2.LINE_AA, shift=2)


def gravel(img, x0, y0, x1, y1, spacing_mm=2.0):
    r = random.Random(12)
    for yy in np.arange(y0 + 1.0, y1 - 0.8, spacing_mm * 0.9):
        for xx in np.arange(x0 + 1.0, x1 - 0.8, spacing_mm):
            x, y = xx + r.uniform(-0.3, 0.3) + (spacing_mm / 2 if int(yy) % 2 else 0), yy + r.uniform(-0.3, 0.3)
            if x > x1 - 0.9:
                continue
            c = Q(x, y)
            rad = r.uniform(0.45, 0.75) * PX
            cv2.ellipse(img, (int(round(c[0] * 4)), int(round(c[1] * 4))), (int(rad * 4), int(rad * 0.8 * 4)), r.uniform(0, 180), 0, 360, 70, 2, cv2.LINE_AA, shift=2)


def earth(img, x0, x1, y_line, period_mm=4.0):
    """rostlá zemina: skupinky tří krátkých šikmých čar pod čarou terénu"""
    for x in np.arange(x0 + 1.0, x1 - 2.5, period_mm):
        for k in range(3):
            a = (x + k * 0.7, y_line + 0.6)
            b = (a[0] + 1.8, a[1] + 1.8)
            hand_line(img, Q(*a), Q(*b), 0.18, gray=60, wobble_mm=0.02)


def level_mark(img, x, y, txt):
    """výšková kóta: trojúhelník hrotem na čáře (x, y), vodorovná čárka a text"""
    hw, hh = 1.4, 2.4
    for a, b in [((x - hw, y - hh), (x, y)), ((x, y), (x + hw, y - hh)), ((x - hw, y - hh), (x + 11, y - hh))]:
        hand_line(img, Q(*a), Q(*b), 0.25, gray=45, wobble_mm=0.02)
    text(img, txt, (x + 5.5) * PX, (y - hh - 2.0) * PX, 2.3)


def dim_chain_paper(img, orient, pos, pts, labels):
    """řetězec kót v mm papíru (kótovací čára, vynášecí čáry, šikmé značky, text)"""
    if orient == "h":
        hand_line(img, Q(pts[0] - 3, pos), Q(pts[-1] + 3, pos), 0.18, gray=60)
        for x in pts:
            hand_line(img, Q(x, pos - 3), Q(x, pos + 3), 0.18, gray=60)
            cx, cy = Q(x, pos)
            hand_line(img, (cx - 9, cy + 9), (cx + 9, cy - 9), 0.35, gray=40)
        for (a, b), s in zip(zip(pts, pts[1:]), labels):
            text(img, s, (a + b) / 2 * PX, (pos - 2.2) * PX, 2.4)
    else:
        hand_line(img, Q(pos, pts[0] - 3), Q(pos, pts[-1] + 3), 0.18, gray=60)
        for y in pts:
            hand_line(img, Q(pos - 3, y), Q(pos + 3, y), 0.18, gray=60)
            cx, cy = Q(pos, y)
            hand_line(img, (cx - 9, cy + 9), (cx + 9, cy - 9), 0.35, gray=40)
        for (a, b), s in zip(zip(pts, pts[1:]), labels):
            text(img, s, (pos - 2.2) * PX, (a + b) / 2 * PX, 2.4, angle=90)
    for a, b in zip(pts, pts[1:]):
        EXTRAS["omitted_dims"].append({"o": orient, "pos_paper": pos, "a_paper": a, "b_paper": b})


def label(img, s, x, y, h=2.3, leader_to=None):
    text(img, s, x * PX, y * PX, h)
    EXTRAS["texts"].append({"text": s, "x": x, "y": y, "h": h})
    if leader_to:
        hand_line(img, Q(x - len(s) * h * 0.32, y + h * 0.75), Q(*leader_to), 0.18, gray=60)


def draw_extras(img):
    # ---- DETAIL A 1:20 – řez obvodovou stěnou a základem (vpravo nahoře)
    text(img, "DETAIL A  1:20", 320 * PX, 40 * PX, 4)
    EXTRAS["texts"].append({"text": "DETAIL A 1:20", "x": 320, "y": 40, "h": 4})
    wall = (290, 62, 308, 150)
    ins = (280, 62, 290, 150)
    found = (276, 150, 322, 185)
    slab = (308, 140, 395, 150)
    grav = (322, 153, 395, 163)
    hatch_box(img, *wall, 1.6, 45)
    concrete_dots(img, *found)
    hatch_box(img, *slab, 1.2, 45, w_mm=0.14)
    hatch_box(img, *slab, 1.2, 135, w_mm=0.14)
    gravel(img, *grav)
    zz = zigzag(img, 280.4, 289.6, 62, 150, 5.0)
    box_outline(img, *wall, 0.5)
    hand_line(img, Q(280, 62), Q(280, 150), 0.25, gray=50)
    hand_line(img, Q(280, 62), Q(290, 62), 0.25, gray=50)
    box_outline(img, *found, 0.5)
    box_outline(img, *slab, 0.4)
    # hydroizolace: silná čárkovaná – pod deskou a na líci základu
    dashed(img, (322, 151.5), (395, 151.5), 0.7, 3.0, 1.2)
    dashed(img, (274.4, 150), (274.4, 185), 0.7, 3.0, 1.2)
    # terén a zemina
    hand_line(img, Q(246, 150), Q(274, 150), 0.5, gray=40)
    earth(img, 246, 273, 150)
    earth(img, 277, 321, 185)
    # osa stěny s kroužkem
    dashed(img, (299, 58), (299, 212), 0.18, 8.0, 1.0, dot=True, gray=60)
    c = Q(299, 54)
    cv2.circle(img, (int(c[0]), int(c[1])), int(3.5 * PX), 50, 3, cv2.LINE_AA)
    text(img, "A", 299 * PX, 54 * PX, 3)
    EXTRAS["axes"].append({"label": "A", "p1": (299, 58), "p2": (299, 212), "bubble": (299, 54, 3.5)})
    # výškové kóty
    level_mark(img, 380, 140, "±0,000")
    level_mark(img, 252, 150, "-0,150")
    hand_line(img, Q(258, 185), Q(276, 185), 0.18, gray=60)
    level_mark(img, 260, 185, "-0,850")
    for v, x, y, t in [(0.0, 380, 140, "±0,000"), (-0.15, 252, 150, "-0,150"), (-0.85, 260, 185, "-0,850")]:
        EXTRAS["levels"].append({"text": t, "value_m": v, "x": x, "y": y})
    # popisky s odkazovými čarami
    label(img, "tep. izolace 100", 252, 95, leader_to=(284, 100))
    label(img, "zdivo CP 450", 335, 80, leader_to=(304, 84))
    label(img, "ŽB deska 100", 345, 128, leader_to=(345, 141))
    label(img, "hydroizolace", 352, 172, leader_to=(340, 151.5))
    label(img, "štěrk 100", 375, 178)
    label(img, "zemina", 258, 175)
    label(img, "beton", 340, 192, leader_to=(318, 180))
    # kóty detailu – AI je v simulaci vynechá
    dim_chain_paper(img, "v", 403, [62, 140, 150, 185], ["156", "20", "70"])
    dim_chain_paper(img, "h", 205, [276, 290, 308, 322], ["28", "36", "28"])
    # oblasti a izolace pro simulaci AI
    def poly(b):
        return [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
    EXTRAS["hatch_regions"] += [
        {"polygon": poly(wall), "pattern": "brick", "angle_deg": 45, "spacing_mm": 1.6, "note": "zdivo"},
        {"polygon": poly(found), "pattern": "concrete", "angle_deg": 0, "spacing_mm": 1.3, "note": "základ"},
        {"polygon": poly(slab), "pattern": "reinforced_concrete", "angle_deg": 45, "spacing_mm": 1.2, "note": "ŽB deska"},
        {"polygon": poly(grav), "pattern": "gravel", "angle_deg": 0, "spacing_mm": 2.0, "note": "štěrk"},
        {"polygon": poly(ins), "pattern": "insulation_thermal", "angle_deg": 0, "spacing_mm": 5.0, "note": "tepelná izolace"},
        {"polygon": [(246, 150), (273, 150), (273, 153), (246, 153)], "pattern": "earth", "angle_deg": 45, "spacing_mm": 4.0, "note": "zemina"},
    ]
    EXTRAS["insulation"] += [
        {"kind": "thermal", "polyline": [(285, 62), (285, 150)], "thickness_mm": 10, "label": "tep. izolace 100"},
        {"kind": "waterproofing", "polyline": [(322, 151.5), (395, 151.5)], "thickness_mm": 0.7, "label": "hydroizolace"},
        {"kind": "waterproofing", "polyline": [(274.4, 150), (274.4, 185)], "thickness_mm": 0.7, "label": "hydroizolace"},
    ]

    # ---- půdorys: osa nosné zdi, výška podlahy, stůl se židlemi, směrovka, vnější celková kóta
    xa = ORIGIN[0] + 5550 / SCALE
    dashed(img, (xa, ORIGIN[1] - 33), (xa, ORIGIN[1] - 3), 0.18, 8.0, 1.0, dot=True, gray=60)
    c = Q(xa, ORIGIN[1] - 36.5)
    cv2.circle(img, (int(c[0]), int(c[1])), int(3.5 * PX), 50, 3, cv2.LINE_AA)
    text(img, "B", c[0], c[1], 3)
    EXTRAS["axes"].append({"label": "B", "p1": (xa, ORIGIN[1] - 33), "p2": (xa, ORIGIN[1] - 3), "bubble": (xa, ORIGIN[1] - 36.5, 3.5)})
    lx, ly = ORIGIN[0] + 13.0, ORIGIN[1] + 53.0
    level_mark(img, lx, ly, "±0,000")
    hand_line(img, Q(lx - 4, ly), Q(lx + 4, ly), 0.25, gray=45)
    EXTRAS["levels"].append({"text": "±0,000", "value_m": 0.0, "x": lx, "y": ly})
    tx0, ty0 = ORIGIN[0] + 102, ORIGIN[1] + 72
    box_outline(img, tx0, ty0, tx0 + 12, ty0 + 8, 0.25, gray=55)
    for cx, cy in [(tx0 + 3, ty0 - 2.5), (tx0 + 9, ty0 - 2.5), (tx0 + 3, ty0 + 10.5), (tx0 + 9, ty0 + 10.5)]:
        p = Q(cx, cy)
        cv2.circle(img, (int(p[0]), int(p[1])), int(1.6 * PX), 60, 2, cv2.LINE_AA)
    # směrovka (sever)
    nc = Q(45, 130)
    cv2.circle(img, (int(nc[0]), int(nc[1])), int(8 * PX), 50, 3, cv2.LINE_AA)
    tri = np.array([Q(45, 122), Q(48, 136), Q(45, 133), Q(42, 136)])
    cv2.polylines(img, [np.round(tri * 4).astype(np.int32)], True, 45, 3, cv2.LINE_AA, shift=2)
    half = np.array([Q(45, 122), Q(45, 133), Q(42, 136)])
    cv2.fillPoly(img, [np.round(half * 4).astype(np.int32)], 45, cv2.LINE_AA, shift=2)
    text(img, "S", 45 * PX, 117 * PX, 3.5)
    # celková vnější kóta dole – AI ji v simulaci vynechá
    y2 = ORIGIN[1] + (H_TOTAL + 2000) / SCALE
    dim_chain_paper(img, "h", y2, [ORIGIN[0], ORIGIN[0] + W_TOTAL / SCALE], [cm_label(W_TOTAL)])


# ----------------------------------------------------------------- list
def draw_sheet():
    W, H = int(PAPER_W * PX), int(PAPER_H * PX)
    img = np.full((H, W), 255, np.uint8)

    # zdi: obrys + šrafa (příčky jen obrys + hustší šrafa)
    for (x0, y0, x1, y1), mat in walls:
        hatch_rect(img, x0, y0, x1, y1, spacing_mm=1.6 if mat == "brick" else 0.9)

    # otvory: vymazat šrafu/obrys v otvoru, pak nakreslit symbol
    def clear_rect(x0, y0, x1, y1):
        (a, b), (c, d) = P(x0, y0), P(x1, y1)
        cv2.rectangle(img, (int(a) + 1, int(b) - 6), (int(c) - 1, int(d) + 6), 255, -1)

    def clear_rect_v(x0, y0, x1, y1):
        (a, b), (c, d) = P(x0, y0), P(x1, y1)
        cv2.rectangle(img, (int(a) - 6, int(b) + 1), (int(c) + 6, int(d) - 1), 255, -1)

    for (x0, y0, x1, y1), mat in walls:
        hand_rect_outline(img, x0, y0, x1, y1, 0.5 if mat == "brick" else 0.35)

    for side, a, b in windows:
        if side in ("top", "bottom"):
            y0 = 0 if side == "top" else H_TOTAL - EXT
            clear_rect(a, y0, b, y0 + EXT)
            for yy in (y0, y0 + EXT / 2 - 40, y0 + EXT / 2 + 40, y0 + EXT):
                hand_line(img, P(a, yy), P(b, yy), 0.25, gray=50)
            hand_line(img, P(a, y0), P(a, y0 + EXT), 0.4, gray=45)
            hand_line(img, P(b, y0), P(b, y0 + EXT), 0.4, gray=45)
        else:
            x0 = 0 if side == "left" else W_TOTAL - EXT
            clear_rect_v(x0, a, x0 + EXT, b)
            for xx in (x0, x0 + EXT / 2 - 40, x0 + EXT / 2 + 40, x0 + EXT):
                hand_line(img, P(xx, a), P(xx, b), 0.25, gray=50)
            hand_line(img, P(x0, a), P(x0 + EXT, a), 0.4, gray=45)
            hand_line(img, P(x0, b), P(x0 + EXT, b), 0.4, gray=45)

    for orient, c0, c1, a, b in doors:
        if orient == "v":
            clear_rect_v(c0, a, c1, b)
            hand_line(img, P(c0, a), P(c1, a), 0.4)
            hand_line(img, P(c0, b), P(c1, b), 0.4)
            # křídlo do místnosti vpravo, pant nahoře
            hand_line(img, P(c1, a), P(c1 + (b - a), a), 0.3)
            r = (b - a) / SCALE * PX
            cx, cy = P(c1, a)
            cv2.ellipse(img, (int(cx), int(cy)), (int(r), int(r)), 0, 0, 90, 70, 2, cv2.LINE_AA)
        else:
            clear_rect(a, c0, b, c1)
            hand_line(img, P(a, c0), P(a, c1), 0.4)
            hand_line(img, P(b, c0), P(b, c1), 0.4)
            hand_line(img, P(a, c1), P(a, c1 + (b - a)), 0.3)
            r = (b - a) / SCALE * PX
            cx, cy = P(a, c1)
            cv2.ellipse(img, (int(cx), int(cy)), (int(r), int(r)), 0, 0, 90, 70, 2, cv2.LINE_AA)

    # kóty – tenké čáry, pomocné čáry, šikmé značky, text v cm
    for orient, pos, pts in dim_chains:
        if orient == "h":
            hand_line(img, P(pts[0] - 300, pos), P(pts[-1] + 300, pos), 0.18, gray=60)
            for x in pts:
                hand_line(img, P(x, pos - 300), P(x, pos + 300), 0.18, gray=60)
                cx, cy = P(x, pos)
                hand_line(img, (cx - 9, cy + 9), (cx + 9, cy - 9), 0.35, gray=40)
            for a, b in zip(pts, pts[1:]):
                x, y = P((a + b) / 2, pos)
                text(img, cm_label(b - a), x, y - 2.2 * PX, 2.4)
        else:
            hand_line(img, P(pos, pts[0] - 300), P(pos, pts[-1] + 300), 0.18, gray=60)
            for y in pts:
                hand_line(img, P(pos - 300, y), P(pos + 300, y), 0.18, gray=60)
                cx, cy = P(pos, y)
                hand_line(img, (cx - 9, cy + 9), (cx + 9, cy - 9), 0.35, gray=40)
            for a, b in zip(pts, pts[1:]):
                x, y = P(pos, (a + b) / 2)
                text(img, cm_label(b - a), x - 2.2 * PX, y, 2.4, angle=90)

    # místnosti
    for num, name, area, (x, y), floor in rooms:
        cx, cy = P(x, y)
        text(img, num, cx, cy - 6.5 * PX, 3.0)
        text(img, name, cx, cy, 3.0)
        text(img, f"{area:.2f} m²".replace(".", ","), cx, cy + 5.5 * PX, 2.5)
        text(img, floor, cx, cy + 10 * PX, 2.0)

    # nadpis a razítko
    text(img, "PŮDORYS 1.NP", 205 * PX, 22 * PX, 6)
    text(img, "M 1:100", 205 * PX, 32 * PX, 4)
    bx0, by0, bx1, by1 = 250 * PX, 245 * PX, 410 * PX, 287 * PX
    for a, b in [((bx0, by0), (bx1, by0)), ((bx1, by0), (bx1, by1)), ((bx1, by1), (bx0, by1)), ((bx0, by1), (bx0, by0)),
                 ((bx0, by0 + 14 * PX), (bx1, by0 + 14 * PX)), ((bx0, by0 + 28 * PX), (bx1, by0 + 28 * PX)), ((bx0 + 60 * PX, by0), (bx0 + 60 * PX, by1))]:
        hand_line(img, a, b, 0.35, gray=40)
    text(img, "Stavba:", bx0 + 30 * PX, by0 + 7 * PX, 2.5)
    text(img, "Rodinný dům Novákovi", bx0 + 110 * PX, by0 + 7 * PX, 3)
    text(img, "Vypracoval:", bx0 + 30 * PX, by0 + 21 * PX, 2.5)
    text(img, "Ing. J. Dvořák  1978", bx0 + 110 * PX, by0 + 21 * PX, 3)
    text(img, "Výkres č.:", bx0 + 30 * PX, by0 + 35 * PX, 2.5)
    text(img, "3   Půdorys 1.NP   M 1:100", bx0 + 110 * PX, by0 + 35 * PX, 3)

    # izolace, další šrafy, výškové kóty, osy, drobná kresba, kóty mimo AI
    draw_extras(img)

    # papír: lehce zažloutlý, zrno, přehyb, skvrna od kávy přes část kóty
    paper = np.full((H, W, 3), (232, 240, 246), np.float32)  # BGR – teplá bílá
    paper += np_rng.normal(0, 3, (H, W, 1)).astype(np.float32)
    ink = img.astype(np.float32) / 255.0
    out = paper * ink[..., None] + np.array([30, 30, 40], np.float32) * (1 - ink[..., None]) * 0.3
    # přehyb uprostřed
    cx = W // 2
    out[:, cx - 3:cx + 3] *= 0.93
    # skvrna
    yy, xx = np.mgrid[0:H, 0:W]
    sx, sy = P(10600, -1500)
    d = np.hypot(xx - sx, yy - sy)
    stain = np.clip(1 - d / (9 * PX), 0, 1) ** 0.6
    out = out * (1 - 0.35 * stain[..., None]) + np.array([60, 110, 160], np.float32) * 0.35 * stain[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------- fotka a průjezd
def desk(w, h):
    base = np.zeros((h, w, 3), np.float32)
    base[:] = (60, 90, 125)
    grain = cv2.resize(np_rng.normal(0, 18, (h // 8, w // 64)).astype(np.float32), (w, h))
    base += grain[..., None]
    return base


def render_view(sheet, H_sheet_to_view, size, light=(1.05, 0.8), blur=0.0, motion=None):
    w, h = size
    bg = desk(w, h)
    warped = cv2.warpPerspective(sheet, H_sheet_to_view, (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    m = cv2.warpPerspective(np.full(sheet.shape[:2], 255, np.uint8), H_sheet_to_view, (w, h), flags=cv2.INTER_LINEAR)
    m = (m.astype(np.float32) / 255.0)[..., None]
    img = bg * (1 - m) + warped.astype(np.float32) * m
    gx = np.linspace(light[0], light[1], w, dtype=np.float32)[None, :, None]
    img *= gx
    yy, xx = np.mgrid[0:h, 0:w]
    vig = 1 - 0.25 * (((xx - w / 2) / w) ** 2 + ((yy - h / 2) / h) ** 2) * 2
    img *= vig[..., None].astype(np.float32)
    if blur > 0:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    if motion is not None:
        k = np.zeros((motion[0], motion[0]), np.float32)
        k[motion[0] // 2, :] = 1
        rot = cv2.getRotationMatrix2D((motion[0] / 2 - 0.5, motion[0] / 2 - 0.5), motion[1], 1)
        k = cv2.warpAffine(k, rot, k.shape)
        img = cv2.filter2D(img, -1, k / k.sum())
    img += np_rng.normal(0, 2.5, img.shape).astype(np.float32)
    return np.clip(img, 0, 255).astype(np.uint8)


def main():
    os.makedirs(os.path.join(OUT, "sweep"), exist_ok=True)
    sheet = draw_sheet()
    cv2.imwrite(os.path.join(OUT, "vykres_300dpi.png"), sheet)
    Hs, Ws = sheet.shape[:2]
    src = np.float32([[0, 0], [Ws, 0], [Ws, Hs], [0, Hs]])

    # fotka 4032×3024 z ruky – mírná perspektiva a natočení
    dst = np.float32([[430, 380], [3640, 290], [3720, 2720], [330, 2610]])
    Hp = cv2.getPerspectiveTransform(src, dst)
    photo = render_view(sheet, Hp, (4032, 3024), blur=0.7)
    cv2.imwrite(os.path.join(OUT, "foto.jpg"), photo, [cv2.IMWRITE_JPEG_QUALITY, 90])

    # průjezd: přehledový snímek + hadovitý průjezd zblízka (1920×1080)
    frames = []
    ov_dst = np.float32([[230, 110], [1700, 70], [1730, 1010], [190, 960]])
    Hov = cv2.getPerspectiveTransform(src, ov_dst)
    cv2.imwrite(os.path.join(OUT, "sweep", "overview.jpg"), render_view(sheet, Hov, (1920, 1080), blur=0.6), [cv2.IMWRITE_JPEG_QUALITY, 90])
    foot_w = 150.0  # mm papíru v šířce snímku
    path = []
    for row, cy in enumerate(np.linspace(55, 245, 4)):
        xs = np.linspace(60, 360, 9)
        if row % 2:
            xs = xs[::-1]
        for cx in xs:
            path.append((cx, cy))
    for i, (cx, cy) in enumerate(path):
        ang = math.radians(rng.uniform(-4, 4))
        s = 1920 / foot_w / PX           # px snímku na px listu
        cos, sin = math.cos(ang) * s, math.sin(ang) * s
        tx, ty = cx * PX, cy * PX
        A = np.array([[cos, -sin, 960 - (cos * tx - sin * ty)], [sin, cos, 540 - (sin * tx + cos * ty)], [0, 0, 1]])
        tilt = np.array([[1, 0, 0], [0, 1, 0], [rng.uniform(-4e-5, 4e-5), rng.uniform(-4e-5, 4e-5), 1]])
        H = tilt @ A
        fast = i in (5, 6, 14, 22)
        img = render_view(sheet, H, (1920, 1080), blur=0.5, motion=(25, rng.uniform(0, 180)) if fast else None)
        cv2.imwrite(os.path.join(OUT, "sweep", f"frame_{i:03d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        frames.append({"file": f"frame_{i:03d}.jpg", "H_sheet_to_frame": H.tolist(), "motion_blur": fast})

    gt = {
        "paper_mm": [PAPER_W, PAPER_H], "dpi": DPI, "scale": SCALE, "origin_paper_mm": ORIGIN,
        "walls": [{"rect_mm": r, "material": m} for r, m in walls],
        "windows": windows, "doors": doors,
        "rooms": [{"number": n, "name": nm, "area": a, "pos_mm": p, "floor": f} for n, nm, a, p, f in rooms],
        "dim_chains": dim_chains,
        "photo_H_sheet_to_photo": Hp.tolist(),
        "sweep_overview_H": Hov.tolist(),
        "sweep_frames": frames,
        "extras": EXTRAS,
    }
    with open(os.path.join(OUT, "ground_truth.json"), "w", encoding="utf-8") as f:
        json.dump(gt, f, ensure_ascii=False, indent=1)
    print("hotovo:", OUT, "list", sheet.shape, "snímků", len(frames))


if __name__ == "__main__":
    main()
