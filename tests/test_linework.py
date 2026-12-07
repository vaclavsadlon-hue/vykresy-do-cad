"""Vizuální test rozpoznání čar: python tests/test_linework.py [obrázek] [dpi]"""
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
from vykresy.linework import Linework  # noqa: E402

src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data", "out", "foto_srovnane.png")
dpi = float(sys.argv[2]) if len(sys.argv) > 2 else 229
g = cv2.imread(src, cv2.IMREAD_GRAYSCALE)
t = time.time()
lw = Linework(g, dpi)
print("čas", round(time.time() - t, 2), "s", lw.summary())
vis = cv2.cvtColor((lw.norm * 0.35 + 165).astype(np.uint8), cv2.COLOR_GRAY2BGR)
for s in lw.segments():
    col = {"h": (0, 0, 220), "v": (220, 0, 0), "d": (0, 160, 0)}[s["o"]]
    th = max(1, int(round(s["t"]))) if s["t"] > 4 else 2
    cv2.line(vis, (int(s["x1"]), int(s["y1"])), (int(s["x2"]), int(s["y2"])), col, th)
out = os.path.join(HERE, "data", "out", "linework.png")
cv2.imwrite(out, vis)
h, w = vis.shape[:2]
crop = vis[int(h * 0.15):int(h * 0.62), int(w * 0.15):int(w * 0.57)]
cv2.imwrite(os.path.join(HERE, "data", "out", "linework_crop.jpg"), cv2.resize(crop, None, fx=0.75, fy=0.75))
print("tloušťky H:", sorted(round(s["t"], 1) for s in lw.h if s["x2"] - s["x1"] > 200)[:40])
