"""Vyrobí ikony aplikace (ikony/*.png, ikony/ikona.svg). python nastroje/vyrob_ikony.py"""
import os

import cv2
import numpy as np

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ikony")
os.makedirs(OUT, exist_ok=True)
BG = (87, 59, 31)        # BGR #1f3b57
FG = (255, 255, 255)
ACC = (40, 200, 255)     # oranžová/žlutá kóta


def draw(n, pad_frac=0.0, rounded=True):
    S = 4 * n                                  # kreslíme 4× větší a zmenšíme (vyhlazení)
    img = np.zeros((S, S, 4), np.uint8)
    r = int(S * 0.2) if rounded else 0
    cv2.rectangle(img, (r, 0), (S - r, S), (*BG, 255), -1)
    cv2.rectangle(img, (0, r), (S, S - r), (*BG, 255), -1)
    for cx, cy in ((r, r), (S - r, r), (r, S - r), (S - r, S - r)):
        cv2.circle(img, (cx, cy), r, (*BG, 255), -1)
    p = S * (0.2 + pad_frac)
    q = S - p
    t = max(4, int(S * 0.045))
    P = lambda x, y: (int(p + (q - p) * x), int(p + (q - p) * y))
    # půdorys: obvod + příčka + dveře
    cv2.rectangle(img, P(0, 0.12), P(1, 0.88), (*FG, 255), t)
    cv2.line(img, P(0.55, 0.12), P(0.55, 0.5), (*FG, 255), t)
    cv2.line(img, P(0.55, 0.72), P(0.55, 0.88), (*FG, 255), t)
    cv2.ellipse(img, P(0.55, 0.72), (int((q - p) * 0.22),) * 2, 0, 180, 270, (*FG, 255), max(2, t // 2))
    # kóta
    y = P(0, 1.0)[1]
    cv2.line(img, P(0, 1.0), P(1, 1.0), (*ACC, 255), max(2, t // 2))
    for x in (0, 1):
        a = P(x, 1.0)
        cv2.line(img, (a[0] - t, a[1] + t), (a[0] + t, a[1] - t), (*ACC, 255), max(2, t // 2))
    del y
    return cv2.resize(img, (n, n), interpolation=cv2.INTER_AREA)


for n in (180, 192, 512):
    cv2.imwrite(os.path.join(OUT, f"ikona-{n}.png"), draw(n))
cv2.imwrite(os.path.join(OUT, "ikona-maskable-512.png"), draw(512, pad_frac=0.08, rounded=False))

svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<rect width="100" height="100" rx="20" fill="#1f3b57"/>
<g fill="none" stroke="#fff" stroke-width="4.5">
<rect x="20" y="27" width="60" height="38"/><path d="M53 27v23M53 59v6"/></g>
<path d="M53 59a13 13 0 0 0-13 -13" fill="none" stroke="#fff" stroke-width="2.2"/>
<g stroke="#ffc828" stroke-width="2.2"><path d="M20 80h60"/><path d="M17 83l6-6M77 83l6-6"/></g>
</svg>"""
open(os.path.join(OUT, "ikona.svg"), "w", encoding="utf-8").write(svg)
print("ikony hotové:", sorted(os.listdir(OUT)))
