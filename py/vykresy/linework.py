"""
Rozpoznání čar ve skenu (počítačové vidění).

Výsledkem NENÍ hotový výkres, ale "důkazy" o přesné poloze čar:
  - vodorovné a svislé úsečky s tloušťkou (obrysy zdí, plné zdi, kóty, rámečky…)
  - šikmé úsečky (schody, šrafy, střechy…)
  - masky inkoustu a šrafování pro další analýzu
Rekonstrukce (reconstruct.py) pak tyto důkazy páruje s tím, co přečetl Claude.
"""
from __future__ import annotations

import cv2
import numpy as np


def mm2px(mm, dpi):
    return mm / 25.4 * dpi


# ---------------------------------------------------------------- čištění
def normalize(gray: np.ndarray, dpi: float) -> np.ndarray:
    """vyrovná osvětlení: vydělí obraz odhadem pozadí papíru → bílý papír, tmavé čáry"""
    h, w = gray.shape
    f = 4
    small = cv2.resize(gray, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    k = max(5, int(mm2px(6, dpi) / f) | 1)            # větší než nejtlustší čára / plná zeď
    bg = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 2)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    out = gray.astype(np.float32) / np.maximum(bg, 20) * 245.0
    return np.clip(out, 0, 255).astype(np.uint8)


def binarize(norm: np.ndarray, dpi: float) -> np.ndarray:
    """
    Dvouprahová binarizace: jisté čáry (tmavé) + slabé čáry tužkou, pokud navazují
    na jisté. Vrací masku 0/1 (1 = inkoust).
    """
    otsu, _ = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    strong_t = float(np.clip(otsu, 120, 200))
    weak_t = float(min(228, strong_t + 35))
    strong = (norm < strong_t).astype(np.uint8)
    weak = (norm < weak_t).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(weak, connectivity=8)
    has_strong = np.zeros(n, bool)
    has_strong[np.unique(lab[strong > 0])] = True
    has_strong[0] = False
    ink = has_strong[lab].astype(np.uint8)
    # drobné tečky (prach, zrno papíru)
    min_area = max(4, int(mm2px(0.25, dpi) ** 2))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= min_area
    keep[0] = False
    return keep[lab].astype(np.uint8)


# ---------------------------------------------------------------- obsah výřezů (vynechání prázdných)
def tile_content(gray: np.ndarray, dpi: float, tiles, thr: int = 228, band_mm: float = 30.0, frame_mm: float = 40.0,
                 speck_mm: float = 0.8):
    """
    Kolik kresby je ve výřezech listu (pro vynechání prázdných výřezů při čtení Claudem).
    Záměrně citlivé: inkoustem je každý pixel aspoň o ~7 % tmavší než papír (i slabá tužka),
    drobné tečky pod `speck_mm` se nepočítají. Rámeček listu (dlouhé vodorovné/svislé čáry
    v pásu `band_mm` u okraje listu) se odečte – výřez jen s rámečkem je prázdný.
    tiles = [{x, y, w, h}] v px listu. Vrací [{blobs, ink_px, ink_frac}]; prázdný = blobs == 0.
    """
    H, W = gray.shape
    band = int(round(mm2px(band_mm, dpi)))
    L = max(15, int(mm2px(frame_mm, dpi)))
    min_ext = max(3, int(round(mm2px(speck_mm, dpi))))
    # celý list najednou (rychlejší než po výřezech – v Pyodide ~10× pomalejší než CPython)
    ink = (normalize(gray, dpi) < thr).astype(np.uint8)
    # rámeček listu: dlouhé rovné čáry jen v pásech u okraje listu
    r = max(1, int(round(dpi / 300)))
    for sl in ((slice(0, band), slice(None)), (slice(H - band, H), slice(None)), (slice(None), slice(0, band)), (slice(None), slice(W - band, W))):
        strip = ink[sl]
        if not strip.any():
            continue
        frame = np.zeros_like(strip)
        for k in ((L, 1), (1, L)):
            dil = cv2.dilate(strip, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * r + 1) if k[1] == 1 else (2 * r + 1, 1)))
            frame |= cv2.morphologyEx(dil, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))
        frame = cv2.dilate(frame, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * r + 3, 2 * r + 3)))
        ink[sl] = strip & (1 - frame)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    ext = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    big = ext >= min_ext
    big[0] = False
    keep = big[lab].astype(np.uint8)
    bx0, by0 = stats[:, cv2.CC_STAT_LEFT], stats[:, cv2.CC_STAT_TOP]
    bx1, by1 = bx0 + stats[:, cv2.CC_STAT_WIDTH], by0 + stats[:, cv2.CC_STAT_HEIGHT]
    out = []
    for t in tiles:
        x0, y0 = max(0, int(t["x"])), max(0, int(t["y"]))
        x1, y1 = min(W, int(round(t["x"] + t["w"]))), min(H, int(round(t["y"] + t["h"])))
        if x1 <= x0 or y1 <= y0:
            out.append({"blobs": 0, "ink_px": 0, "ink_frac": 0.0})
            continue
        px = int(keep[y0:y1, x0:x1].sum())
        nb = int((big & (bx0 < x1) & (bx1 > x0) & (by0 < y1) & (by1 > y0)).sum()) if px else 0
        out.append({"blobs": nb, "ink_px": px, "ink_frac": round(px / float((x1 - x0) * (y1 - y0)), 6)})
    return out


# ---------------------------------------------------------------- vodorovné / svislé čáry
def _axis_segments(ink: np.ndarray, axis: str, dpi: float, min_len_mm: float = 4.0):
    """
    Morfologické otevření dlouhým "pravítkem" ponechá jen rovné úseky delší než min_len.
    Ruční čáry se mírně vlní – proto nejdřív malé rozšíření napříč.
    """
    r = max(1, int(round(dpi / 300)))
    L = max(15, int(mm2px(min_len_mm, dpi)))
    if axis == "h":
        dil = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * r + 1)))
        opened = cv2.morphologyEx(dil, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1)))
    else:
        dil = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * r + 1, 1)))
        opened = cv2.morphologyEx(dil, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
    opened &= dil
    n, lab, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    segs = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        length = w if axis == "h" else h
        across = h if axis == "h" else w
        if length < L:
            continue
        sub = (lab[y:y + h, x:x + w] == i)
        if axis == "h":
            cols = sub.sum(0)
            ys = (sub * np.arange(h)[:, None]).sum(0) / np.maximum(cols, 1)
            valid = cols > 0
            xs = np.arange(w)[valid] + x
            yy = ys[valid] + y
            if len(xs) < 2:
                continue
            a, b = np.polyfit(xs, yy, 1)
            if abs(a) > 0.035:                         # víc než 2° – není to vodorovná čára
                continue
            thick = float(np.median(cols[valid])) - 2 * r
            x0, x1 = float(xs.min()), float(xs.max() + 1)
            segs.append({"o": "h", "x1": x0, "y1": a * x0 + b, "x2": x1, "y2": a * x1 + b,
                         "t": max(1.0, thick), "n": int(area)})
        else:
            rows = sub.sum(1)
            xs = (sub * np.arange(w)[None, :]).sum(1) / np.maximum(rows, 1)
            valid = rows > 0
            ys = np.arange(h)[valid] + y
            xx = xs[valid] + x
            if len(ys) < 2:
                continue
            a, b = np.polyfit(ys, xx, 1)
            if abs(a) > 0.035:
                continue
            thick = float(np.median(rows[valid])) - 2 * r
            y0, y1 = float(ys.min()), float(ys.max() + 1)
            segs.append({"o": "v", "x1": a * y0 + b, "y1": y0, "x2": a * y1 + b, "y2": y1,
                         "t": max(1.0, thick), "n": int(area)})
    return segs, opened


def _merge_collinear(segs, axis, dpi):
    """spojí úseky jedné čáry přerušené drobnou mezerou (ne ale otvory dveří/oken)"""
    gap = mm2px(1.0, dpi)
    tol = max(2.0, mm2px(0.25, dpi))
    key = (lambda s: (s["y1"] + s["y2"]) / 2) if axis == "h" else (lambda s: (s["x1"] + s["x2"]) / 2)
    a0 = (lambda s: s["x1"]) if axis == "h" else (lambda s: s["y1"])
    a1 = (lambda s: s["x2"]) if axis == "h" else (lambda s: s["y2"])
    segs = sorted(segs, key=lambda s: (round(key(s) / tol), a0(s)))
    out = []
    for s in sorted(segs, key=key):
        merged = False
        for o in out[-12:]:
            if abs(key(o) - key(s)) > tol + max(o["t"], s["t"]) * 0.3:
                continue
            if max(o["t"], s["t"]) > 2.5 * min(o["t"], s["t"]) and max(o["t"], s["t"]) > mm2px(0.6, dpi):
                continue
            if a0(s) - a1(o) > gap or a0(o) - a1(s) > gap:
                continue
            lo, ls = a1(o) - a0(o), a1(s) - a0(s)
            c = (key(o) * lo + key(s) * ls) / (lo + ls)
            t = (o["t"] * lo + s["t"] * ls) / (lo + ls)
            lo_, hi_ = min(a0(o), a0(s)), max(a1(o), a1(s))
            if axis == "h":
                o.update(x1=lo_, x2=hi_, y1=c, y2=c, t=t)
            else:
                o.update(y1=lo_, y2=hi_, x1=c, x2=c, t=t)
            o["n"] += s["n"]
            merged = True
            break
        if not merged:
            out.append(dict(s))
    return out


# ---------------------------------------------------------------- šikmé čáry
def _diagonal_segments(residual: np.ndarray, dpi: float):
    min_len = int(mm2px(5.0, dpi))
    lines = cv2.HoughLinesP(residual * 255, 1, np.pi / 360, threshold=max(20, min_len // 2),
                            minLineLength=min_len, maxLineGap=int(mm2px(0.5, dpi)))
    segs = []
    if lines is None:
        return segs
    for x1, y1, x2, y2 in lines[:, 0, :]:
        ang = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1))) % 180
        if ang < 3 or ang > 177 or abs(ang - 90) < 3:
            continue
        segs.append({"o": "d", "x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2), "t": 1.0, "n": 0,
                     "angle": float(ang)})
    # odstranění téměř shodných
    out = []
    for s in sorted(segs, key=lambda s: -np.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])):
        dup = False
        for o in out:
            if abs(o["angle"] - s["angle"]) < 3:
                d1 = _pt_seg_dist(s["x1"], s["y1"], o)
                d2 = _pt_seg_dist(s["x2"], s["y2"], o)
                if d1 < mm2px(0.4, dpi) and d2 < mm2px(0.4, dpi):
                    dup = True
                    break
        if not dup:
            out.append(s)
    return out


def _pt_seg_dist(px, py, s):
    x1, y1, x2, y2 = s["x1"], s["y1"], s["x2"], s["y2"]
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy or 1.0
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return float(np.hypot(px - (x1 + t * dx), py - (y1 + t * dy)))


# ---------------------------------------------------------------- hlavní funkce
class Linework:
    def __init__(self, gray: np.ndarray, dpi: float):
        self.dpi = dpi
        self.shape = gray.shape
        self.norm = normalize(gray, dpi)
        self.ink = binarize(self.norm, dpi)
        hs, hmask = _axis_segments(self.ink, "h", dpi)
        vs, vmask = _axis_segments(self.ink, "v", dpi)
        self.h = _merge_collinear(hs, "h", dpi)
        self.v = _merge_collinear(vs, "v", dpi)
        r = max(1, int(round(dpi / 150)))
        ortho = cv2.dilate(hmask | vmask, np.ones((2 * r + 1, 2 * r + 1), np.uint8))
        self.residual = (self.ink & (1 - ortho)).astype(np.uint8)   # šrafy, šikmé čáry, texty, oblouky
        self.d = _diagonal_segments(self.residual, dpi)
        for i, s in enumerate(self.h + self.v + self.d):
            s["id"] = i

    def segments(self):
        return self.h + self.v + self.d

    def ink_fraction(self, mask_rect, which="residual"):
        """podíl inkoustu v obdélníku (x0,y0,x1,y1) px – pro rozpoznání šrafy"""
        x0, y0, x1, y1 = [int(round(v)) for v in mask_rect]
        H, W = self.shape
        x0, x1 = max(0, min(x0, x1)), min(W, max(x0, x1))
        y0, y1 = max(0, min(y0, y1)), min(H, max(y0, y1))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return 0.0
        src = self.residual if which == "residual" else self.ink
        return float(src[y0:y1, x0:x1].mean())

    def summary(self):
        return {"h": len(self.h), "v": len(self.v), "d": len(self.d),
                "ink_pct": float(self.ink.mean() * 100)}
