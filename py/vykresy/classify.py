"""
Třídění vektorů z kresby (vectorize.py) do hladin a převod na mm výkresu.

Hladiny kresby (vše ze skenu, nic se nevynechává):
  KRESBA_ZDI      líce zdí (u obrysů zdí z rekonstrukce)
  KRESBA_OTVORY   okna, dveře (čáry a oblouky v otvorech)
  KRESBA_SRAFY    původní čáry/tečky šraf (skutečné HATCH jsou v hladině SRAFY)
  KRESBA_IZOLACE  cik-cak tepelné izolace, silné čárkované hydroizolace, čáry izolací od AI
  KRESBA_KOTY     kótovací a vynášecí čáry, kótovací značky
  KRESBA_OSY      čerchované osy a jejich kroužky
  KRESBA_SKRYTE   čárkované čáry
  KRESBA_VYSKY    značky výškových kót
  KRESBA_RAZITKO  čáry razítka
  TEXT_KRESBA     tahy písmen a číslic (pod skutečnými texty od AI)
  KRESBA_PLOCHY   plně vybarvené plochy
  KRESBA_OSTATNI  vše ostatní (drobná kresba, nábytek, symboly…)

Rozpoznává i šrafované oblasti (úhel a rozteč, křížová, tečky = beton, kroužky = štěrk,
krátké trojice = zemina, cik-cak = tepelná izolace) a kóty v kresbě, které AI nepřečetla.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import vectorize as V

# platné tloušťky čar AutoCADu (1/100 mm)
LINEWEIGHTS = [5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211]

PATTERN_CZ = {"brick": "cihelné zdivo", "block": "tvárnice", "stone": "kámen", "concrete": "beton",
              "reinforced_concrete": "železobeton", "insulation_thermal": "tepelná izolace",
              "insulation_water": "hydroizolace", "earth": "zemina", "gravel": "štěrk", "sand": "písek",
              "wood": "dřevo", "steel": "ocel", "glass": "sklo", "other": "šrafa", "lines": "šrafa",
              "cross": "křížová šrafa"}


# interní třída → hladina v DXF podle docs/pravidla-vykresu.md (bod 9); tloušťka čáry zůstává změřená u entity (1:1)
OUT_LAYER = {
    "KRESBA_ZDI": "KRESBA_ZDI",              # líce zdí ze skenu (nosné/příčky rozliší až rekonstrukce)
    "KRESBA_OTVORY": "KRESBA_OTVORY",
    "KRESBA_SRAFY": "SRAFA_KRESBA",
    "KRESBA_IZOLACE_T": "IZOLACE_TEPELNA",
    "KRESBA_IZOLACE_H": "IZOLACE_HYDRO",
    "KRESBA_KOTY": "KOTY_KRESBA",
    "KRESBA_OSY": "OSY_KRESBA",
    "KRESBA_OZNACENI": "OZNACENI",
    "KRESBA_OSY_Z": "OSY_ZNACKY",
    "KRESBA_SKRYTE": "HRANY_SKRYTE",
    "KRESBA_HRANY_NAD": "HRANY_NAD",
    "KRESBA_POHLED": "HRANY_POHLED",
    "KRESBA_PROSTUPY": "OTVORY_PROSTUPY",
    "KRESBA_VYSKY": "KOTY_VYSKOVE",
    "KRESBA_RAZITKO": "RAZITKO",
    "KRESBA_PLOCHY": "KRESBA_PLOCHY",
    "KRESBA_OSTATNI": "KRESBA_NEZARAZENO",
    "TEXT_KRESBA": "TEXT_KRESBA",
}
# šrafa (HATCH) podle materiálu → hladina SRAFA_*
HATCH_LAYER = {"brick": "SRAFA_CIHLA", "block": "SRAFA_TVARNICE", "stone": "SRAFA_KAMEN", "concrete": "SRAFA_BETON",
               "reinforced_concrete": "SRAFA_ZELEZOBETON", "insulation_thermal": "SRAFA_IZOLACE", "earth": "SRAFA_ZEMINA",
               "gravel": "SRAFA_STERK", "sand": "SRAFA_PISEK", "wood": "SRAFA_DREVO", "steel": "SRAFA_OCEL"}
VECTOR_LAYERS = set(OUT_LAYER.values())


def snap_lw(w_paper_mm):
    v = w_paper_mm * 100
    return min(LINEWEIGHTS, key=lambda x: abs(x - v))


# ------------------------------------------------------------------ převod px ↔ mm
class Mapper:
    """stejný převod px → mm jako zbytek výkresu (Reconstructor.X/Y), plus inverze"""

    def __init__(self, r):
        self.r = r
        self.k = float(r.k)
        self.W, self.H = r.W, r.H
        xs = np.arange(-200.0, self.W + 201.0, 2.0)
        ys = np.arange(-200.0, self.H + 201.0, 2.0)
        self.f0 = float(r.fx(0.0))
        self.gH = float(r.fy(float(self.H)))
        self.xs, self.Xs = xs, np.asarray(r.fx(xs), float) - self.f0
        self.ys, self.Ys = ys, self.gH - np.asarray(r.fy(ys), float)

    def fwd(self, P):
        P = np.asarray(P, float).reshape(-1, 2)
        X = np.asarray(self.r.fx(P[:, 0]), float) - self.f0
        Y = self.gH - np.asarray(self.r.fy(P[:, 1]), float)
        return np.stack([X, Y], 1)

    def inv(self, M):
        M = np.asarray(M, float).reshape(-1, 2)
        x = np.interp(M[:, 0], self.Xs, self.xs)
        y = np.interp(M[:, 1], self.Ys[::-1], self.ys[::-1])
        return np.stack([x, y], 1)

    def local_k(self, x, y):
        kx = float(self.r.fx(x + 1.0) - self.r.fx(x - 1.0)) / 2
        ky = float(self.r.fy(y + 1.0) - self.r.fy(y - 1.0)) / 2
        return kx, ky


class IdentityMapper:
    """bez rekonstrukce: px → mm papíru × měřítko (y nahoru)"""

    def __init__(self, shape, dpi, scale=100.0):
        self.H, self.W = shape
        self.k = 25.4 / dpi * scale

    def fwd(self, P):
        P = np.asarray(P, float).reshape(-1, 2)
        return np.stack([P[:, 0] * self.k, (self.H - P[:, 1]) * self.k], 1)

    def inv(self, M):
        M = np.asarray(M, float).reshape(-1, 2)
        return np.stack([M[:, 0] / self.k, self.H - M[:, 1] / self.k], 1)

    def local_k(self, x, y):
        return self.k, self.k


# ------------------------------------------------------------------ pomocné geometrické funkce
def _seg_dist(P, A, B):
    """vzdálenosti bodů P (n,2) k úsečkám A→B (m,2) → (n,m)"""
    d = B - A
    L2 = (d * d).sum(1)
    L2[L2 == 0] = 1.0
    t = ((P[:, None, :] - A[None]) * d[None]).sum(2) / L2[None]
    t = np.clip(t, 0, 1)
    proj = A[None] + t[..., None] * d[None]
    return np.hypot(*(P[:, None, :] - proj).transpose(2, 0, 1))


def _pip(poly, pts):
    """bod v polygonu (pole bodů)"""
    poly = np.asarray(poly, np.float32).reshape(-1, 1, 2)
    return np.array([cv2.pointPolygonTest(poly, (float(x), float(y)), False) >= 0 for x, y in pts], bool)


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def f(self, i):
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def u(self, a, b):
        a, b = self.f(a), self.f(b)
        if a != b:
            self.p[a] = b


# ------------------------------------------------------------------ hlavní třída
class Classifier:
    def __init__(self, vec, dpi, ai=None, model=None, mapper=None, shape=None, ink=None):
        self.vec = vec
        self.ink = None if ink is None else (ink > 0).astype(np.uint8)
        self.dpi = dpi
        self.ai = ai or {}
        self.model = model or {}
        self.S = float(self.model.get("scale_den") or (self.ai.get("drawing") or {}).get("scale_denominator") or 100)
        self.shape = shape or vec["shape"]
        self.map = mapper or IdentityMapper(self.shape, dpi, self.S)
        self.mmp = 25.4 / dpi                     # mm papíru na px
        self.st = vec["strokes"]
        n = len(self.st)
        self.layer = [None] * n
        self.P = [V.stroke_points(s, 2.0) for s in self.st]
        self.bb = np.array([(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()) if len(p) else (0, 0, 0, 0) for p in self.P])
        # tloušťka „tenké“ čáry na tomto listu (fotka rozmaže čáry: pevné limity nestačí)
        ws, ls = [], []
        for st_ in self.st:
            if st_["kind"] == "poly" and st_.get("len", 0) > self.px(3):
                ws.append(st_["w"] * self.mmp)
                ls.append(st_["len"])
        if ws:
            o = np.argsort(ws)
            cum = np.cumsum(np.array(ls)[o])
            w_thin = float(np.array(ws)[o][np.searchsorted(cum, 0.3 * cum[-1])])
        else:
            w_thin = 0.2
        self.w_thin = w_thin
        self.thin_max = max(0.4, 1.5 * w_thin)        # mm papíru – tenké čáry (kóty, šrafy, osy)
        self.thick_min = max(0.45, 1.8 * w_thin)      # mm papíru – silné čáry (hydroizolace čárkovaná)
        self.warn = []
        self.hatches = []
        self.extra_dims = []
        self.info = {}

    def px(self, mm):
        return mm / self.mmp

    def set(self, idx, layer, force=False):
        for i in idx:
            if force or self.layer[i] is None:
                self.layer[i] = layer

    # ---------------------------------------------------------- přímé úseky
    def _segments(self):
        """přímé tahy (lomená čára bez oblouků, jejíž vrcholy leží do ~0,2 mm od spojnice konců):
        pole (i, x0,y0,x1,y1, L, úhel 0–180, w)"""
        if hasattr(self, "_segc"):
            return self._segc
        rows = []
        for i, s in enumerate(self.st):
            if s["kind"] != "poly" or s.get("closed"):
                continue
            v = s["v"]
            if any(abs(p[2]) > 1e-6 for p in v[:-1]):
                continue
            x0, y0 = v[0][0], v[0][1]
            x1, y1 = v[-1][0], v[-1][1]
            L = math.hypot(x1 - x0, y1 - y0)
            if L < 1:
                continue
            if len(v) > 2:
                d = np.array([(x1 - x0) / L, (y1 - y0) / L])
                P = np.array([p[:2] for p in v[1:-1]]) - (x0, y0)
                dev = np.abs(P @ np.array([-d[1], d[0]]))
                if dev.max() > max(self.px(0.22), 0.6 * s["w"]):
                    continue
                # tah se nesmí vracet (háček na konci je v toleranci, smyčka ne)
                t = P @ d
                if t.min() < -self.px(0.4) or t.max() > L + self.px(0.4):
                    continue
            a = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180
            rows.append((i, x0, y0, x1, y1, L, a, s["w"]))
        self._segc = np.array(rows, float).reshape(-1, 8)
        return self._segc

    def _straight_long(self, min_len_mm=8.0, max_w_mm=None, tol_mm=0.35):
        """dlouhé přímé tahy (i víc vrcholů, pokud leží na přímce; háčky do 1 mm u konců se tolerují)"""
        out = []
        if max_w_mm is None:
            max_w_mm = self.thin_max
        for i, s in enumerate(self.st):
            if s["kind"] != "poly" or s.get("closed") or s["w"] * self.mmp > max_w_mm:
                continue
            if any(abs(p[2]) > 0.09 for p in s["v"][:-1]):
                continue
            v = np.array([p[:2] for p in s["v"]])
            if math.hypot(*(v[-1] - v[0])) < self.px(min_len_mm):
                continue
            # přímka proložená hustými body (háčky na koncích nevadí)
            P = self.P[i]
            c0 = P.mean(0)
            _, _, vt = np.linalg.svd(P - c0, full_matrices=False)
            d = vt[0]
            if d @ (v[-1] - v[0]) < 0:
                d = -d
            nrm = np.array([-d[1], d[0]])
            t = (P - c0) @ d
            dev = np.abs((P - c0) @ nrm)
            lo_, hi_ = t.min(), t.max()
            inner = (t > lo_ + self.px(1.0)) & (t < hi_ - self.px(1.0))
            if inner.any() and dev[inner].max() > self.px(tol_mm):
                continue
            if dev.max() > self.px(1.0):
                continue
            a, b = c0 + d * lo_, c0 + d * hi_
            out.append((i, a, b, float(hi_ - lo_), d))
        return out

    # ---------------------------------------------------------- kóty v kresbě
    def find_dims(self):
        """
        Kóty v kresbě bez ohledu na AI: dlouhá tenká přímá čára (i z více kusů) + aspoň 2 kótovací
        značky (šikmá čárka 25–65° ke kótovací čáře přes čáru, tečka nebo plná značka) – u značek
        obvykle kolmé vynášecí čáry.
        """
        lines = [ln for ln in self._straight_long(min_len_mm=3.0, tol_mm=0.5) if self.layer[ln[0]] is None]
        if not lines:
            self.dims_found = []
            return []
        # řádky jako u _segments: (i, x0,y0,x1,y1, L, úhel, w)
        segs = np.array([(i, a[0], a[1], b[0], b[1], L, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180, self.st[i]["w"])
                         for i, a, b, L, d in lines], float)
        cand = np.arange(len(segs))
        # spojení kolineárních kusů do nosných čar
        order = cand[np.argsort(-segs[cand, 5])]
        taken = set()
        carriers = []
        for k in order:
            if k in taken:
                continue
            x0, y0, x1, y1, L = segs[k, 1:6]
            d = np.array([x1 - x0, y1 - y0]) / L
            n = np.array([-d[1], d[0]])
            a = np.array([x0, y0])
            mid = (segs[cand, 1:3] + segs[cand, 3:5]) / 2
            dang = np.abs((segs[cand, 6] - segs[k, 6] + 90) % 180 - 90)
            off = np.abs((mid - a) @ n)
            sel = [int(cand[j]) for j in np.flatnonzero((dang < 2.5) & (off < self.px(0.35))) if int(cand[j]) not in taken]
            if not sel:
                continue
            t0 = np.minimum((segs[sel, 1:3] - a) @ d, (segs[sel, 3:5] - a) @ d)
            t1 = np.maximum((segs[sel, 1:3] - a) @ d, (segs[sel, 3:5] - a) @ d)
            o = np.argsort(t0)
            runs, cur, hi = [], [o[0]], t1[o[0]]
            for j in o[1:]:
                if t0[j] - hi <= self.px(2.5):
                    cur.append(j)
                    hi = max(hi, t1[j])
                else:
                    runs.append(cur)
                    cur, hi = [j], t1[j]
            runs.append(cur)
            for run in runs:
                rows = [sel[j] for j in run]
                if k not in rows:
                    continue
                lo_, hi_ = float(t0[run].min()), float(t1[run].max())
                if hi_ - lo_ < self.px(8):
                    continue
                taken.update(rows)
                carriers.append({"ids": [int(segs[r, 0]) for r in rows], "a": a, "d": d, "n": n, "t0": lo_, "t1": hi_,
                                 "w": float(np.median(segs[rows, 7]))})
        self.carriers = carriers
        # značky kót přímo z masky inkoustu: podél nosné čáry hledá místa, kde z čáry vychází
        # šikmá čárka (±45°) na obě strany, nebo tečka; u značky musí být kolmá vynášecí čára
        ink = self.ink
        found = []
        if ink is None:
            self.dims_found = []
            return []
        H, W = ink.shape

        def frac(c, u, r0, r1, nstep=7):
            rr = np.linspace(r0, r1, nstep)
            q = c[None, :] + rr[:, None] * u[None, :]
            xi = np.round(q[:, 0]).astype(int)
            yi = np.round(q[:, 1]).astype(int)
            ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
            v = np.zeros(nstep)
            v[ok] = ink[yi[ok], xi[ok]]
            return float(v.mean())

        def fracv(C, u, r0, r1, nstep=7):
            """totéž pro mnoho středů najednou"""
            rr = np.linspace(r0, r1, nstep)
            q = C[:, None, :] + rr[None, :, None] * u[None, None, :]
            xi = np.clip(np.round(q[..., 0]).astype(int), 0, W - 1)
            yi = np.clip(np.round(q[..., 1]).astype(int), 0, H - 1)
            return ink[yi, xi].mean(1)

        step = self.px(0.2)
        allx = self._segments_exploded()
        for cr in carriers:
            a, d, n = cr["a"], cr["d"], cr["n"]
            hw = cr["w"] / 2
            r0, r1 = hw + self.px(0.3), hw + self.px(0.75)
            u1 = (d + n) / math.sqrt(2)
            u2 = (d - n) / math.sqrt(2)
            T = np.arange(cr["t0"] - self.px(1.5), cr["t1"] + self.px(1.5), step)
            C0 = a[None, :] + T[:, None] * d[None, :]
            ok_any = np.zeros(len(T), bool)
            for q in (-self.px(0.2), 0.0, self.px(0.2)):
                C = C0 + n[None, :] * q
                for u in (u1, u2):
                    v = np.minimum(fracv(C, u, r0, r1), fracv(C, -u, r0, r1))
                    # značka je krátká: dál po úhlopříčce už inkoust nepokračuje (jinak je to jiná čára)
                    far = np.maximum(fracv(C, u, hw + self.px(2.0), hw + self.px(3.0), 5), fracv(C, -u, hw + self.px(2.0), hw + self.px(3.0), 5))
                    ok_any |= (v >= 0.8) & (far < 0.6)
            hits = list(T[ok_any])
            if len(hits) < 2:
                continue
            pos = [[hits[0]]]
            for v in hits[1:]:
                if v - pos[-1][-1] <= self.px(0.6):
                    pos[-1].append(v)
                else:
                    pos.append([v])
            pos = [float(np.mean(p)) for p in pos if len(p) >= 2]     # aspoň 2 zásahy (0,2 mm) – ne náhodný bod
            if not pos:
                continue
            mg = [pos[0]]
            for v in pos[1:]:
                if v - mg[-1] < self.px(1.1):
                    mg[-1] = (mg[-1] + v) / 2
                else:
                    mg.append(v)
            # u značky musí být vynášecí čára přes kótovací čáru (do ±0,8 mm od středu značky)

            def ext_ok(m):
                for o_ in np.arange(-self.px(0.8), self.px(0.81), self.px(0.1)):
                    c = a + d * (m + o_)
                    s1 = frac(c, n, hw + self.px(0.25), hw + self.px(0.8), 4)
                    s2 = frac(c, -n, hw + self.px(0.25), hw + self.px(0.8), 4)
                    if min(s1, s2) < 0.7:
                        continue
                    if max(frac(c, n, hw + self.px(0.6), hw + self.px(2.0), 9), frac(c, -n, hw + self.px(0.6), hw + self.px(2.0), 9)) >= 0.85:
                        return True
                return False
            pos = [m for m in mg if ext_ok(m)]
            if len(pos) < 2:
                continue
            # tahy u značek (čárky) a kolmé vynášecí čáry
            mark_ids, ext = [], []
            for p in pos:
                c = a + d * p
                for i in range(len(self.st)):
                    b = self.bb[i]
                    if b[2] < c[0] - self.px(1.6) or b[0] > c[0] + self.px(1.6) or b[3] < c[1] - self.px(1.6) or b[1] > c[1] + self.px(1.6):
                        continue
                    if max(b[2] - b[0], b[3] - b[1]) <= self.px(4.5):
                        mark_ids.append(i)
                if len(allx):
                    vv = allx[:, 3:5] - allx[:, 1:3]
                    L = np.maximum(allx[:, 5], 1e-9)
                    perp = np.abs(vv @ d) / L < 0.2
                    tt = np.clip(((c - allx[:, 1:3]) * vv).sum(1) / (L * L), 0, 1)
                    q = allx[:, 1:3] + vv * tt[:, None]
                    dist = np.hypot(*(q - c).T)
                    sel = perp & (dist < self.px(1.0)) & (allx[:, 5] < self.px(25))
                    ext += [int(x) for x in allx[sel, 0]]
            ext = [i for i in ext if max(self.bb[i][2] - self.bb[i][0], self.bb[i][3] - self.bb[i][1]) < self.px(25)]
            # kótovací číslo: drobné tahy (≤ 4 mm) 0,4–5 mm od čáry ve střední části úseku, aspoň u poloviny úseků
            cx = (self.bb[:, 0] + self.bb[:, 2]) / 2
            cy = (self.bb[:, 1] + self.bb[:, 3]) / 2
            sz = np.maximum(self.bb[:, 2] - self.bb[:, 0], self.bb[:, 3] - self.bb[:, 1])
            small = (sz <= self.px(4.0)) & (sz >= self.px(0.6))
            rel = np.stack([cx, cy], 1) - a
            tt, oo = rel @ d, np.abs(rel @ n)
            with_txt = 0
            for p0, p1 in zip(pos, pos[1:]):
                m0, m1 = p0 + 0.15 * (p1 - p0), p1 - 0.15 * (p1 - p0)
                if (small & (tt > m0) & (tt < m1) & (oo > self.px(0.4)) & (oo < self.px(5.0))).sum() >= 2:
                    with_txt += 1
            if with_txt * 2 < len(pos) - 1:
                continue
            found.append({"ids": cr["ids"], "a": a, "d": d, "n": n, "pos": pos, "ticks": mark_ids, "ext": ext})
        self.dims_found = found
        idx = set()
        for f in found:
            idx |= set(f["ids"]) | set(f["ticks"]) | set(f["ext"])
        self.set(idx, "KRESBA_KOTY")
        return found

    def dims_vs_ai(self):
        """kótové úseky z kresby, které nejsou mezi kótami od AI → doplnit + upozornit"""
        md = self.model.get("dims") or []
        tol = self.px(1.6)
        ai_spans = []
        for d in md:
            p = self.map.inv([d["p1"], d["p2"]])
            ai_spans.append(p)
        # kóty od AI ještě bez rekonstrukce (souřadnice v px)
        if not md:
            for d in self.ai.get("dimensions", []):
                ai_spans.append(np.array([[d["x1"], d["y1"]], [d["x2"], d["y2"]]], float))
        missing = []
        for f in self.dims_found:
            pts = [f["a"] + f["d"] * p for p in f["pos"]]
            for p0, p1 in zip(pts, pts[1:]):
                hit = False
                for q in ai_spans:
                    # porovnání podél kótovací čáry (AI kóty jsou na pomocných čarách – mohou ležet jinde napříč)
                    along_ok = (abs((q[0] - p0) @ f["d"]) < tol and abs((q[1] - p1) @ f["d"]) < tol) or \
                               (abs((q[1] - p0) @ f["d"]) < tol and abs((q[0] - p1) @ f["d"]) < tol)
                    qd = q[1] - q[0]
                    ql = math.hypot(*qd) or 1
                    par = abs(qd @ f["d"]) / ql > 0.97
                    across = abs(((q[0] + q[1]) / 2 - p0) @ f["n"]) < self.px(4.0)
                    if along_ok and par and across:
                        hit = True
                        break
                if not hit:
                    missing.append((p0, p1, f))
        for p0, p1, f in missing:
            m = self.map.fwd([p0, p1])
            meas = float(math.hypot(*(m[1] - m[0])))
            unit = ((self.model.get("drawing") or self.ai.get("drawing") or {}).get("dimension_unit") or "cm")
            val = meas / (10 if unit == "cm" else 1000 if unit == "m" else 1)
            txt = (f"{val:.2f}" if unit == "m" else f"{val:.0f}") + "?"
            horiz = abs(f["d"][0]) >= abs(f["d"][1])
            self.extra_dims.append({"p1": tuple(m[0]), "p2": tuple(m[1]), "angle": 0 if horiz and abs(f["d"][1]) < 0.035 else (90 if abs(f["d"][0]) < 0.035 else None),
                                    "text": txt, "measured": meas})
            c = (m[0] + m[1]) / 2
            self.warn.append({"level": "warn", "kind": "dim_missing", "p": (float(c[0]), float(c[1])), "x": float((p0[0] + p1[0]) / 2), "y": float((p0[1] + p1[1]) / 2),
                              "text": f"Kóta v kresbě, kterou AI nepřečetla – doplněna změřenou délkou {txt} (hladina KOTY_DOPLNENE). Ověřte číslo ve skenu."})
        self.info["dims_detected_spans"] = sum(len(f["pos"]) - 1 for f in self.dims_found)
        self.info["dims_missing_added"] = len(missing)
        return missing

    def ai_dims_proximity(self):
        """tahy u kótovacích čar od AI/rekonstrukce → KRESBA_KOTY"""
        md = self.model.get("dims") or []
        if not md:
            return
        segs = []
        for d in md:
            p = self.map.inv([d["p1"], d["p2"]])
            segs.append(p)
        A = np.array([s[0] for s in segs])
        B = np.array([s[1] for s in segs])
        lines = self._straight_long(min_len_mm=3.0)
        for i, a, b, L, dd in lines:
            if self.layer[i] is not None:
                continue
            P = np.vstack([a, b, (a + b) / 2])
            dist = _seg_dist(P, A, B).min(1)
            if dist.max() < self.px(0.6):
                self.layer[i] = "KRESBA_KOTY"

    # ---------------------------------------------------------- zdi a otvory (z rekonstrukce, v mm)
    def walls(self):
        ol = list(self.model.get("outlines") or [])
        if not ol:
            return
        # líce zdí pokračují přes okna (rám okna leží v líci) → přidat hrany otvorů podél zdi
        for op in self.model.get("openings") or []:
            x0, y0, x1, y1 = op["rect"]
            if op["wall_o"] == "h":
                ol += [((x0, y0), (x1, y0)), ((x0, y1), (x1, y1))]
            else:
                ol += [((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))]
        A = self.map.inv(np.array([a for a, b in ol], float))
        B = self.map.inv(np.array([b for a, b in ol], float))
        tol = self.px(0.6)
        lo = np.minimum(A, B).min(0) - self.px(2)
        hi = np.maximum(A, B).max(0) + self.px(2)
        for i, s in enumerate(self.st):
            if self.layer[i] is not None or s["kind"] in ("dot",):
                continue
            bb = self.bb[i]
            if bb[2] < lo[0] or bb[0] > hi[0] or bb[3] < lo[1] or bb[1] > hi[1]:
                continue
            P = self.P[i][::3]
            if len(P) == 0:
                continue
            d = _seg_dist(P, A, B).min(1)
            if (d < tol + s["w"] / 2).mean() >= 0.65:
                self.layer[i] = "KRESBA_ZDI"

    def openings(self):
        ops = self.model.get("openings") or []
        for op in ops:
            x0, y0, x1, y1 = op["rect"]
            horiz = op["wall_o"] == "h"
            width = (x1 - x0) if horiz else (y1 - y0)
            ex = 0.8 * self.S
            if op["kind"] in ("door", "double_door", "gate"):
                if horiz:
                    box = (x0 - ex, y0 - width - ex, x1 + ex, y1 + width + ex)
                else:
                    box = (x0 - width - ex, y0 - ex, x1 + width + ex, y1 + ex)
            else:
                box = (x0 - ex, y0 - ex, x1 + ex, y1 + ex)
            q = self.map.inv([(box[0], box[1]), (box[2], box[3])])
            bx0, bx1 = sorted(q[:, 0])
            by0, by1 = sorted(q[:, 1])
            for i in range(len(self.st)):
                if self.layer[i] is not None:
                    continue
                b = self.bb[i]
                if b[0] >= bx0 and b[2] <= bx1 and b[1] >= by0 and b[3] <= by1:
                    self.layer[i] = "KRESBA_OTVORY"

    # ---------------------------------------------------------- cik-cak (tepelná izolace)
    def zigzags(self):
        segs = self._segments()
        if len(segs) < 6:
            return
        L = segs[:, 5]
        cand = np.flatnonzero((L > self.px(0.8)) & (L < self.px(20)))
        if len(cand) < 6:
            return
        cell = self.px(1.2)
        grid = {}
        ends = []
        for k in cand:
            for e in (0, 1):
                x, y = segs[k, 1 + 2 * e], segs[k, 2 + 2 * e]
                key = (int(x // cell), int(y // cell))
                grid.setdefault(key, []).append((k, e))
                ends.append((k, e, x, y))
        adj = {}
        tol = self.px(1.2)
        for k, e, x, y in ends:
            cx, cy = int(x // cell), int(y // cell)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for (k2, e2) in grid.get((cx + dx, cy + dy), []):
                        if k2 == k:
                            continue
                        x2, y2 = segs[k2, 1 + 2 * e2], segs[k2, 2 + 2 * e2]
                        if abs(x2 - x) > tol or abs(y2 - y) > tol:
                            continue
                        # vektory od společného bodu
                        v1 = segs[k, [3 - 2 * e, 4 - 2 * e]] - (x, y)
                        v2 = segs[k2, [3 - 2 * e2, 4 - 2 * e2]] - (x2, y2)
                        c = float(v1 @ v2) / (np.hypot(*v1) * np.hypot(*v2) + 1e-9)
                        ang = math.degrees(math.acos(max(-1, min(1, c))))
                        r = max(segs[k, 5], segs[k2, 5]) / max(1e-9, min(segs[k, 5], segs[k2, 5]))
                        if 8 < ang < 75 and r < 1.6:
                            adj.setdefault(k, set()).add(k2)
        uf = _UF(len(segs))
        for k, ns in adj.items():
            for k2 in ns:
                if k in adj.get(k2, ()):          # vzájemně
                    uf.u(k, k2)
        groups = {}
        for k in adj:
            groups.setdefault(uf.f(k), []).append(k)
        for g in groups.values():
            if len(g) < 6:
                continue
            # cik-cak: dva směry střídavě (úhly čar ~ symetrické)
            angs = segs[g, 6]
            if np.std(np.minimum(angs, 180 - angs)) > 12:
                continue
            ids = sorted({int(segs[k, 0]) for k in g})
            self.set(ids, "KRESBA_IZOLACE_T", force=True)
            pts = np.vstack([segs[g, 1:3], segs[g, 3:5]]).astype(np.float32)
            rect = cv2.minAreaRect(pts)
            poly = cv2.boxPoints(rect)
            self.hatches.append({"pattern": "insulation_thermal", "poly_px": poly, "angle_px": 0.0,
                                 "spacing_px": float(np.median(segs[g, 5])), "members": ids, "source": "kresba"})

    def _segments_exploded(self):
        """všechny přímé části lomených čar: (i, x0,y0,x1,y1, L, úhel, w)"""
        if hasattr(self, "_segx"):
            return self._segx
        rows = []
        for i, s in enumerate(self.st):
            if s["kind"] != "poly":
                continue
            v = s["v"]
            n = len(v)
            for k in range(n if s.get("closed") else n - 1):
                (x0, y0, b), (x1, y1, _) = v[k], v[(k + 1) % n]
                if abs(b) > 1e-6:
                    continue
                L = math.hypot(x1 - x0, y1 - y0)
                if L < 1:
                    continue
                rows.append((i, x0, y0, x1, y1, L, math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180, s["w"]))
        self._segx = np.array(rows, float).reshape(-1, 8)
        return self._segx

    # ---------------------------------------------------------- čárkované a čerchované čáry
    def dashed(self):
        segs = self._segments()
        if len(segs) < 3:
            return
        L = segs[:, 5]
        free = np.array([self.layer[int(i)] is None for i in segs[:, 0]], bool)
        cand = segs[(L > self.px(0.4)) & (L < self.px(30)) & free]
        if len(cand) < 3:
            return
        dots = [(i, s["c"]) for i, s in enumerate(self.st) if s["kind"] == "dot" and self.layer[i] is None]
        dot_xy = np.array([c for _, c in dots], float).reshape(-1, 2)
        order = np.argsort(cand[:, 6])
        cand = cand[order]
        used = set()
        n = len(cand)
        for a in range(n):
            if a in used:
                continue
            base = cand[a]
            ang = math.radians(base[6])
            d = np.array([math.cos(ang), math.sin(ang)])
            nrm = np.array([-d[1], d[0]])
            mid = (cand[:, 1:3] + cand[:, 3:5]) / 2
            dang = np.abs((cand[:, 6] - base[6] + 90) % 180 - 90)
            rho = (mid - mid[a]) @ nrm
            sel = np.flatnonzero((dang < 4) & (np.abs(rho) < self.px(0.5)))
            sel = [s for s in sel if s not in used]
            if len(sel) < 3:
                continue
            t0 = np.minimum(cand[sel, 1:3] @ d, cand[sel, 3:5] @ d)
            t1 = np.maximum(cand[sel, 1:3] @ d, cand[sel, 3:5] @ d)
            o = np.argsort(t0)
            runs, cur = [], [o[0]]
            for p, q in zip(o, o[1:]):
                gap = t0[q] - t1[p]
                if self.px(0.25) < gap < self.px(8.0):
                    cur.append(q)
                else:
                    if len(cur) >= 3:
                        runs.append(cur)
                    cur = [q]
            if len(cur) >= 3:
                runs.append(cur)
            for run in runs:
                ids = [sel[k] for k in run]
                lens = cand[ids, 5]
                # čerchovaná čára: dlouhé čárky + krátké „tečky“ (< 30 % nejdelší čárky)
                short = lens < 0.3 * lens.max()
                n_short = int(short.sum())
                if n_short >= 2 and (~short).sum() >= 2:
                    ll = lens[~short]
                    if np.std(ll) / np.mean(ll) > 0.6:
                        continue
                elif np.std(lens) / np.mean(lens) > 0.6:
                    continue
                used.update(ids)
                strokes = [int(cand[k, 0]) for k in ids]
                w = float(np.median(cand[ids, 7])) * self.mmp
                lo, hi = t0[run].min(), t1[run].max()
                # tečky mezi čárkami → osa
                ndots = 0
                dot_ids = []
                if len(dot_xy):
                    rel = dot_xy - mid[a]
                    tt = rel @ d + (mid[a] @ d)
                    off = np.abs(rel @ nrm)
                    m = (off < self.px(0.5)) & (tt > lo) & (tt < hi)
                    ndots = int(m.sum())
                    dot_ids = [dots[j][0] for j in np.flatnonzero(m)]
                if ndots + n_short >= max(2, (len(run) - n_short) // 2) and (ndots + n_short) >= 2:
                    layer = "KRESBA_OSY"
                    self.set(dot_ids, layer)
                    self.axes = getattr(self, "axes", []) + [(mid[a] + d * (lo - mid[a] @ d), mid[a] + d * (hi - mid[a] @ d))]
                elif w >= self.thick_min:
                    # tlustá čárkovaná = hrany nosné konstrukce nad rovinou řezu (pravidla bod 5);
                    # hydroizolace jen podle AI (ai_insulation), samotná tlustá čárkovaná ji neznamená
                    layer = "KRESBA_HRANY_NAD"
                else:
                    layer = "KRESBA_SKRYTE"
                self.set(strokes, layer, force=True)
        # kroužky os: kružnice na konci osy
        for (p0, p1) in getattr(self, "axes", []):
            for i, s in enumerate(self.st):
                if s["kind"] != "circle" or not (self.px(1.5) < s["r"] < self.px(7)):
                    continue
                c = np.array(s["c"])
                if min(np.hypot(*(c - p0)), np.hypot(*(c - p1))) < s["r"] + self.px(2.5):
                    self.layer[i] = "KRESBA_OSY_Z"
                    # písmeno v kroužku
                    for j in range(len(self.st)):
                        b = self.bb[j]
                        if self.layer[j] is None and np.hypot((b[0] + b[2]) / 2 - c[0], (b[1] + b[3]) / 2 - c[1]) < s["r"] * 0.8:
                            self.layer[j] = "TEXT_KRESBA"

    # ---------------------------------------------------------- šrafy (rovnoběžné čáry, tečky, kroužky)
    def hatch_lines(self):
        segs = self._segments()
        if len(segs) < 5:
            return
        free = np.array([self.layer[int(i)] is None for i in segs[:, 0]], bool)
        segs = segs[free & (segs[:, 5] > self.px(0.6)) & (segs[:, 5] < self.px(80)) & (segs[:, 7] * self.mmp < max(0.5, self.thin_max))]
        if len(segs) < 5:
            return
        comp_sz = self._comp_size_mm()
        # shluky podle úhlu: vrcholy histogramu (kruhově, 1°), členové ±3° od vrcholu
        hist = np.zeros(180)
        np.add.at(hist, np.round(segs[:, 6]).astype(int) % 180, 1)
        sm = sum(np.roll(hist, k) for k in (-2, -1, 0, 1, 2))
        peaks = [k for k in range(180) if sm[k] >= 5 and sm[k] >= sm[(k - 1) % 180] and sm[k] > sm[(k + 1) % 180]]
        groups_a = []
        dpk = np.array([[abs((a - p + 90) % 180 - 90) for p in peaks] for a in segs[:, 6]]).reshape(len(segs), -1)
        if len(peaks):
            near = dpk.argmin(1)
            for j, p in enumerate(peaks):
                ga = np.flatnonzero((near == j) & (dpk[:, j] <= 3.0))
                if len(ga) >= 5:
                    groups_a.append(list(ga))
        found = []
        for ga in groups_a:
            if len(ga) < 5:
                continue
            sub = segs[ga]
            ref = float(sub[0, 6])
            th = math.radians(float(np.median((sub[:, 6] - ref + 90) % 180 - 90 + ref)))
            d = np.array([math.cos(th), math.sin(th)])
            n = np.array([-d[1], d[0]])
            mid = (sub[:, 1:3] + sub[:, 3:5]) / 2
            rho = mid @ n
            t0 = np.minimum(sub[:, 1:3] @ d, sub[:, 3:5] @ d)
            t1 = np.maximum(sub[:, 1:3] @ d, sub[:, 3:5] @ d)
            o = np.argsort(rho)
            uf = _UF(len(sub))
            gap_max = self.px(4.5)
            for ii, p in enumerate(o):
                for q in o[ii + 1:]:
                    if rho[q] - rho[p] > gap_max:
                        break
                    ov = min(t1[p], t1[q]) - max(t0[p], t0[q])
                    if ov > 0.4 * min(t1[p] - t0[p], t1[q] - t0[q]) or (ov > -self.px(1.0) and max(t1[p] - t0[p], t1[q] - t0[q]) < self.px(4.0)):
                        uf.u(p, q)
            cl = {}
            for k in range(len(sub)):
                cl.setdefault(uf.f(k), []).append(k)
            # rozdělení skupiny tam, kde se trvale mění rozteč (dvě sousední šrafy stejného směru)
            parts = []
            for members in cl.values():
                members = sorted(members, key=lambda k: rho[k])
                r = rho[members]
                uq_idx = [0]
                for j in range(1, len(r)):
                    if r[j] - r[uq_idx[-1]] > self.px(0.25):
                        uq_idx.append(j)
                ur = r[uq_idx]
                df = np.diff(ur)
                cuts = []
                for j in range(4, len(df) - 3):
                    lm, rm = np.median(df[j - 4:j]), np.median(df[j:j + 4])
                    if lm > 0 and rm > 0 and (rm / lm > 1.2 or lm / rm > 1.2):
                        if not cuts or j - cuts[-1] >= 4:
                            cuts.append(j)
                bounds = [ur[0] - 1] + [(ur[j] + ur[j - 1]) / 2 if j > 0 else ur[0] for j in cuts] + [ur[-1] + 1]
                for lo_, hi_ in zip(bounds, bounds[1:]):
                    parts.append([k for k in members if lo_ < rho[k] <= hi_])
            for members in parts:
                if len(members) < 5:
                    continue
                r = np.sort(rho[members])
                # stejná čára rozdělená na kusy → jedna hodnota
                uniq = [r[0]]
                for v in r[1:]:
                    if v - uniq[-1] > self.px(0.25):
                        uniq.append(v)
                if len(uniq) < 4:
                    continue
                diffs = np.diff(uniq)
                s = float(np.median(diffs))
                cv = float(np.std(diffs) / (np.mean(diffs) + 1e-9))
                medL = float(np.median(sub[members, 5]))
                ortho = min(abs(math.degrees(th) % 90), 90 - abs(math.degrees(th) % 90)) < 5
                ids = [int(sub[k, 0]) for k in members]
                small = np.mean([comp_sz.get(self.st[i].get("comp", 0), 0) < 6 for i in ids])
                if medL < self.px(4.0) and cv > 0.35 and small > 0.5:
                    kind = "earth"
                elif cv <= 0.35 and self.px(0.3) <= s <= self.px(6):
                    if ortho and (s > self.px(2.5) or len(uniq) < 6):
                        continue
                    if small > 0.5 and len(uniq) < 6:
                        continue
                    kind = "lines"
                else:
                    continue
                found.append({"pattern": kind, "angle_px": math.degrees(th) % 180, "spacing_px": s, "members": ids,
                              "segs": sub[members, 1:5].copy()})
        # křížová šrafa: dvě skupiny ~90° se stejnou oblastí
        for f in found:
            f["poly_px"] = self._region(f["segs"], f["spacing_px"])
        merged = set()
        for a in range(len(found)):
            for b in range(a + 1, len(found)):
                fa, fb = found[a], found[b]
                if fa["pattern"] != "lines" or fb["pattern"] != "lines" or a in merged or b in merged:
                    continue
                da = abs((fa["angle_px"] - fb["angle_px"]) % 180 - 90)
                if da < 12 and self._iou(fa["poly_px"], fb["poly_px"]) > 0.4:
                    fa["pattern"] = "cross"
                    fa["members"] = fa["members"] + fb["members"]
                    fa["spacing_px"] = (fa["spacing_px"] + fb["spacing_px"]) / 2
                    fa["segs"] = np.vstack([fa["segs"], fb["segs"]])
                    fa["poly_px"] = self._region(fa["segs"], fa["spacing_px"])
                    merged.add(b)
        for k, f in enumerate(found):
            if k in merged:
                continue
            self.set(f["members"], "KRESBA_SRAFY")
            f["source"] = "kresba"
            self.hatches.append(f)

    def hatch_points(self):
        """tečky (beton), kroužky (štěrk), drobné trojúhelníky (kamenivo) ve shlucích"""
        items = []
        for i, s in enumerate(self.st):
            if self.layer[i] is not None:
                continue
            if s["kind"] == "dot":
                items.append((i, s["c"][0], s["c"][1], "dot"))
            elif s["kind"] == "circle" and s["r"] < self.px(1.3):
                items.append((i, s["c"][0], s["c"][1], "ring"))
            elif s["kind"] in ("poly", "arc", "circle"):
                b = self.bb[i]
                sz = max(b[2] - b[0], b[3] - b[1])
                closed = s["kind"] == "circle" or s.get("closed")
                if (closed and sz < self.px(2.0)) or sz < self.px(1.2):
                    ring = s["kind"] == "circle" or (closed and len(s.get("v", [])) > 5)
                    items.append((i, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, "ring" if ring else "tri"))
        if len(items) < 10:
            return
        for kinds in (("dot", "tri"), ("ring",)):
            sub = [it for it in items if it[3] in kinds]
            if len(sub) >= 12:
                self._point_clusters(sub)

    def _point_clusters(self, items):
        xy = np.array([(x, y) for _, x, y, _ in items])
        cell = self.px(2.3)
        grid = {}
        for k, (x, y) in enumerate(xy):
            grid.setdefault((int(x // cell), int(y // cell)), []).append(k)
        uf = _UF(len(items))
        for (cx, cy), ks in grid.items():
            nb = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb += grid.get((cx + dx, cy + dy), [])
            for k in ks:
                for j in nb:
                    if j > k and math.hypot(*(xy[k] - xy[j])) < cell:
                        uf.u(k, j)
        cl = {}
        for k in range(len(items)):
            cl.setdefault(uf.f(k), []).append(k)
        for members in cl.values():
            if len(members) < 12:
                continue
            kinds = [items[k][3] for k in members]
            rings = kinds.count("ring") / len(kinds)
            pattern = "gravel" if rings > 0.5 else "concrete"
            ids = [items[k][0] for k in members]
            pts = xy[members]
            # rozteč = medián vzdálenosti k nejbližšímu sousedovi
            if len(pts) < 2000:
                dd = np.hypot(pts[:, None, 0] - pts[None, :, 0], pts[:, None, 1] - pts[None, :, 1])
                np.fill_diagonal(dd, 1e9)
                sp = float(np.median(dd.min(1)))
            else:
                sp = self.px(1.3)
            hull = cv2.convexHull(pts.astype(np.float32)).reshape(-1, 2)
            # další drobné tahy uvnitř obalu (trojúhelníčky kameniva, neuzavřené kroužky)
            hp = hull.astype(np.float32).reshape(-1, 1, 2)
            for i in range(len(self.st)):
                if self.layer[i] is not None or i in ids:
                    continue
                b = self.bb[i]
                if max(b[2] - b[0], b[3] - b[1]) <= self.px(2.5) and cv2.pointPolygonTest(hp, (float((b[0] + b[2]) / 2), float((b[1] + b[3]) / 2)), False) >= 0:
                    ids.append(i)
            self.set(ids, "KRESBA_SRAFY")
            self.hatches.append({"pattern": pattern, "poly_px": hull.astype(float), "angle_px": 0.0, "spacing_px": sp,
                                 "members": ids, "source": "kresba"})

    def _comp_size_mm(self):
        if hasattr(self, "_csz"):
            return self._csz
        cst = self.vec.get("comp_stats")
        self._csz = {}
        if cst is not None:
            m = np.maximum(cst[:, 2], cst[:, 3]) * self.mmp
            self._csz = {k: float(m[k]) for k in range(len(m))}
            self._csz[0] = 1e9
        return self._csz

    def _region(self, segs, spacing):
        """obrys oblasti šrafy z jejích čar (uzavření mezer ~ rozteč)"""
        sc = 0.25
        lo = segs.reshape(-1, 2).min(0) - spacing * 2
        hi = segs.reshape(-1, 2).max(0) + spacing * 2
        w, h = int((hi[0] - lo[0]) * sc) + 2, int((hi[1] - lo[1]) * sc) + 2
        img = np.zeros((h, w), np.uint8)
        for x0, y0, x1, y1 in segs:
            cv2.line(img, (int((x0 - lo[0]) * sc), int((y0 - lo[1]) * sc)), (int((x1 - lo[0]) * sc), int((y1 - lo[1]) * sc)), 1, 1)
        k = max(3, int(spacing * sc * 1.5) | 1)
        img = cv2.morphologyEx(img, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        cs, _ = cv2.findContours(img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cs:
            return np.array([[x0, y0], [x1, y1]])
        c = max(cs, key=cv2.contourArea)
        c = cv2.approxPolyDP(c, max(1.0, self.px(0.3) * sc), True).reshape(-1, 2)
        return c / sc + lo

    @staticmethod
    def _iou(a, b):
        lo = np.minimum(a.min(0), b.min(0))
        hi = np.maximum(a.max(0), b.max(0))
        sc = 400.0 / max(1.0, float((hi - lo).max()))
        w, h = int((hi[0] - lo[0]) * sc) + 2, int((hi[1] - lo[1]) * sc) + 2
        ma = np.zeros((h, w), np.uint8)
        mb = np.zeros((h, w), np.uint8)
        cv2.fillPoly(ma, [np.round((a - lo) * sc).astype(np.int32)], 1)
        cv2.fillPoly(mb, [np.round((b - lo) * sc).astype(np.int32)], 1)
        u = (ma | mb).sum()
        return float((ma & mb).sum()) / u if u else 0.0

    def hatch_outlines(self):
        """dlouhé čáry podél hranice šrafované oblasti (líce konstrukcí v řezu/detailu) → KRESBA_ZDI"""
        As, Bs = [], []
        for h in self.hatches:
            if "poly_px" not in h or h["pattern"] in ("earth", "insulation_water"):
                continue
            poly = np.asarray(h["poly_px"], float)
            if len(poly) < 3:
                continue
            As.append(poly)
            Bs.append(np.roll(poly, -1, axis=0))
        if not As:
            return
        A, B = np.vstack(As), np.vstack(Bs)
        tol = max(self.px(1.2), 2.0 * float(getattr(getattr(self.map, "r", None), "sig_ai", 0.0) or 0.0))
        for i, a, b, L, d in self._straight_long(min_len_mm=4.0, max_w_mm=max(0.9, 2.5 * self.w_thin), tol_mm=0.5):
            if self.layer[i] is not None:
                continue
            P = self.P[i][::3]
            if (_seg_dist(P, A, B).min(1) < tol).mean() > 0.5:
                self.layer[i] = "KRESBA_ZDI"

    # ---------------------------------------------------------- AI: izolace, oblasti šraf, výšky, texty, razítko
    def ai_insulation(self):
        for ins in self.ai.get("insulation", []) or []:
            pl = np.array(ins.get("polyline") or [], float).reshape(-1, 2)
            if len(pl) < 2:
                continue
            sig = float(getattr(getattr(self.map, "r", None), "sig_ai", 0.0) or 0.0)
            tol = (ins.get("thickness_px") or self.px(1.0)) / 2 + max(self.px(0.6), 2.0 * sig)
            A, B = pl[:-1], pl[1:]
            segs = self._segments()
            for row in segs:
                i = int(row[0])
                if self.layer[i] not in (None, "KRESBA_SKRYTE", "KRESBA_OSTATNI", "KRESBA_IZOLACE_H", "KRESBA_HRANY_NAD"):
                    continue
                P = self.P[i][::2]
                if len(P) == 0 or (_seg_dist(P, A, B).min(1) < tol).mean() < 0.9:
                    continue
                # rovnoběžně s nejbližším úsekem izolace
                dv = row[3:5] - row[1:3]
                k = int(np.argmin(_seg_dist(((row[1:3] + row[3:5]) / 2)[None], A, B)[0]))
                sv = B[k] - A[k]
                c = abs(dv @ sv) / (np.hypot(*dv) * np.hypot(*sv) + 1e-9)
                if c > 0.95 or ins.get("kind") == "thermal":
                    self.layer[i] = "KRESBA_IZOLACE_T" if ins.get("kind") == "thermal" else "KRESBA_IZOLACE_H"

    def ai_hatch_types(self):
        """typ šrafy z AI (hatch_regions) přiřadí změřeným oblastem; oblasti bez kresby převezme od AI"""
        regs = self.ai.get("hatch_regions", []) or []
        used = set()
        for h in self.hatches:
            if "poly_px" not in h:
                continue
            c = np.asarray(h["poly_px"], float).mean(0)
            best = None
            for k, rg in enumerate(regs):
                poly = np.array(rg.get("polygon") or [], float).reshape(-1, 2)
                if len(poly) < 3:
                    continue
                inside = _pip(poly, [c])[0]
                iou = self._iou(poly, np.asarray(h["poly_px"], float)) if inside else 0
                if inside and (best is None or iou > best[0]):
                    best = (iou, k)
            if best is not None:
                rg = regs[best[1]]
                h["ai_pattern"] = rg.get("pattern")
                h["note"] = rg.get("note", "")
                used.add(best[1])
        for k, rg in enumerate(regs):
            if k in used:
                continue
            poly = np.array(rg.get("polygon") or [], float).reshape(-1, 2)
            if len(poly) < 3:
                continue
            self.hatches.append({"pattern": rg.get("pattern") or "other", "ai_pattern": rg.get("pattern"), "poly_px": poly,
                                 "angle_px": -(rg.get("angle_deg") or 0.0) % 180, "spacing_px": rg.get("spacing_px") or self.px(1.5),
                                 "members": [], "source": "ai", "note": rg.get("note", "")})

    def ai_levels(self):
        for lv in self.ai.get("levels", []) or []:
            x, y = lv.get("x"), lv.get("y")
            if x is None or y is None:
                continue
            box = (x - self.px(3), y - self.px(5.5), x + self.px(13), y + self.px(1.2))
            for i in range(len(self.st)):
                if self.layer[i] is not None:
                    continue
                b = self.bb[i]
                if b[0] >= box[0] and b[2] <= box[2] and b[1] >= box[1] and b[3] <= box[3]:
                    small = max(b[2] - b[0], b[3] - b[1]) < self.px(3.5) and b[1] < y - self.px(3)
                    self.layer[i] = "TEXT_KRESBA" if small else "KRESBA_VYSKY"

    def _text_boxes(self):
        boxes = []
        for t in self.ai.get("texts", []) or []:
            h = t.get("height_px") or self.px(2.5)
            w = max(h, len(str(t.get("text", ""))) * h * 0.62)
            boxes.append((t["x"], t["y"], w, h, t.get("angle_deg") or 0))
        for d in self.ai.get("dimensions", []) or []:
            if d.get("text_x") is not None:
                h = self.px(2.6)
                boxes.append((d["text_x"], d["text_y"], max(h, len(str(d.get("value_text", ""))) * h * 0.7), h,
                              90 if abs(d["y2"] - d["y1"]) > abs(d["x2"] - d["x1"]) else 0))
        for r in self.ai.get("rooms", []) or []:
            if r.get("label_x") is not None:
                boxes.append((r["label_x"], r["label_y"] + self.px(1.5), self.px(28), self.px(22), 0))
        for lv in self.ai.get("levels", []) or []:
            if lv.get("x") is not None:
                boxes.append((lv["x"] + self.px(5.5), lv["y"] - self.px(4.4), self.px(12), self.px(3.2), 0))
        return boxes

    def texts(self):
        boxes = self._text_boxes()
        csz = self._comp_size_mm()
        cst = self.vec.get("comp_stats")
        for i, s in enumerate(self.st):
            if self.layer[i] is not None:
                continue
            b = self.bb[i]
            size = max(b[2] - b[0], b[3] - b[1]) * self.mmp
            if size > 8:
                continue
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            in_box = False
            for (x, y, w, h, a) in boxes:
                if a and abs(abs(a) - 90) < 20:
                    w, h = h, w
                if abs(cx - x) <= w * 0.65 + self.px(1) and abs(cy - y) <= h * 0.8 + self.px(1):
                    in_box = True
                    break
            comp = s.get("comp", 0)
            small_comp = False
            if cst is not None and 0 < comp < len(cst):
                cw, ch = cst[comp, 2] * self.mmp, cst[comp, 3] * self.mmp
                small_comp = min(cw, ch) <= 7 and max(cw, ch) <= 90
            if in_box or (small_comp and size <= 6):
                self.layer[i] = "TEXT_KRESBA"

    def title_block(self):
        tb = self.ai.get("title_block_bbox")
        if not tb:
            return
        x0, y0, x1, y1 = tb["x0"] - self.px(2), tb["y0"] - self.px(2), tb["x1"] + self.px(2), tb["y1"] + self.px(2)
        for i in range(len(self.st)):
            if self.layer[i] is not None:
                continue
            b = self.bb[i]
            if b[0] >= x0 and b[2] <= x1 and b[1] >= y0 and b[3] <= y1:
                size = max(b[2] - b[0], b[3] - b[1]) * self.mmp
                self.layer[i] = "TEXT_KRESBA" if size < 7 else "KRESBA_RAZITKO"

    # ---------------------------------------------------------- běh
    def run(self):
        self.title_block()
        self.walls()
        self.zigzags()
        self.hatch_lines()
        self.find_dims()
        self.ai_dims_proximity()
        self.dims_vs_ai()
        self.dashed()
        self.ai_insulation()
        self.hatch_points()
        self.ai_hatch_types()
        self.hatch_outlines()
        self.ai_levels()
        self.texts()
        self.openings()
        self.crossed_boxes()
        from . import zdi
        self.zres = zdi.run(self, self.model)
        self.tags()
        self.by_thickness()
        self.absorb_small()
        for i, s in enumerate(self.st):
            if self.layer[i] is None:
                self.layer[i] = "KRESBA_OSTATNI"
        return self.export()

    # ---------------------------------------------------------- otvory / prostupy a čáry podle tloušťky (pravidla bod 5)
    def crossed_boxes(self):
        """obdélník přeškrtnutý křížem = otvor nebo prostup: dvě úhlopříčky se společným středem + hrany obdélníku"""
        segs = self._segments()
        if len(segs) < 2:
            self.prostupy = []
            return
        # úhlopříčky: přímé tahy s tolerancí 0,5 mm (ruční / rozmazané čáry)
        sl = self._straight_long(min_len_mm=1.0, max_w_mm=10.0, tol_mm=0.6)
        S0 = np.array([(i, a[0], a[1], b[0], b[1], L, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180, self.st[i]["w"])
                       for i, a, b, L, d in sl], float).reshape(-1, 8)
        ang = S0[:, 6]
        diag = np.minimum(ang % 90, 90 - ang % 90) > 12
        D0 = S0[diag]
        # kolineární kusy jedné úhlopříčky (přerušené křížením jiné čáry) → spojit; groups[k] = id tahů
        rows, groups = [list(r) for r in D0], [{int(r[0])} for r in D0]
        for a_ in range(len(D0)):
            for b_ in range(a_ + 1, len(D0)):
                ra, rb = D0[a_], D0[b_]
                if abs(((ra[6] - rb[6]) + 90) % 180 - 90) > 3:
                    continue
                pa = [ra[1:3], ra[3:5]]
                pb = [rb[1:3], rb[3:5]]
                gap, ia, ib = min((np.hypot(*(p - q)), i, j) for i, p in enumerate(pa) for j, q in enumerate(pb))
                if gap > self.px(2.5):
                    continue
                d_ = (ra[3:5] - ra[1:3]) / ra[5]
                if abs((pb[0] - pa[0]) @ np.array([-d_[1], d_[0]])) > self.px(0.5):
                    continue
                p0, p1 = pa[1 - ia], pb[1 - ib]
                L_ = float(np.hypot(*(p1 - p0)))
                rows.append([-1, p0[0], p0[1], p1[0], p1[1], L_, math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])) % 180, (ra[7] + rb[7]) / 2])
                groups.append({int(ra[0]), int(rb[0])})
        D = np.array(rows, float).reshape(-1, 8)
        mid = (D[:, 1:3] + D[:, 3:5]) / 2
        found, used = [], set()
        for k in range(len(D)):
            if k in used:
                continue
            dm = np.hypot(*(mid - mid[k]).T)
            ratio = np.maximum(D[:, 5], D[k, 5]) / np.maximum(1e-9, np.minimum(D[:, 5], D[k, 5]))
            mirror = np.abs(((D[:, 6] + D[k, 6]) % 180 + 90) % 180 - 90)          # θ a 180−θ
            ok = (dm < max(self.px(0.8), 0.06 * D[k, 5])) & (ratio < 1.3) & (mirror < 10) & (np.arange(len(D)) != k) & (D[k, 5] >= self.px(1.5))
            ok &= np.abs(D[:, 6] - D[k, 6]) > 15
            js = [j for j in np.flatnonzero(ok) if j not in used]
            if not js:
                continue
            j = js[0]
            pts = np.vstack([D[k, 1:3], D[k, 3:5], D[j, 1:3], D[j, 3:5]])
            x0, y0 = pts.min(0)
            x1, y1 = pts.max(0)
            ids = set(groups[k]) | set(groups[j])
            # hrany obdélníku (vodorovné/svislé úsečky po obvodu, uvnitř rozsahu obdélníku)
            tol = self.px(0.7)
            sides = {"t": 0.0, "b": 0.0, "l": 0.0, "r": 0.0}
            edge_ids = set()
            for row in segs:
                i = int(row[0])
                if i in ids:
                    continue
                xa, ya, xb, yb = row[1:5]
                on_h = abs(ya - yb) < tol and min(abs(ya - y0), abs(ya - y1)) < tol and min(xa, xb) > x0 - tol and max(xa, xb) < x1 + tol
                on_v = abs(xa - xb) < tol and min(abs(xa - x0), abs(xa - x1)) < tol and min(ya, yb) > y0 - tol and max(ya, yb) < y1 + tol
                if on_h:
                    sides["t" if abs(ya - y0) < abs(ya - y1) else "b"] += abs(xb - xa)
                    edge_ids.add(i)
                elif on_v:
                    sides["l" if abs(xa - x0) < abs(xa - x1) else "r"] += abs(yb - ya)
                    edge_ids.add(i)
            # obvod nakreslený jedním tahem (uzavřená lomená čára s obrysem ≈ obdélník)
            for i, s_ in enumerate(self.st):
                if s_["kind"] != "poly" or i in ids:
                    continue
                bb = self.bb[i]
                if abs(bb[0] - x0) < 2 * tol and abs(bb[1] - y0) < 2 * tol and abs(bb[2] - x1) < 2 * tol and abs(bb[3] - y1) < 2 * tol:
                    edge_ids.add(i)
                    sides = {k_: 1e9 for k_ in sides}
            # aspoň 3 strany obdélníku nakreslené (≥ 60 % délky) – jinak jde o křížovou šrafu apod.
            n_sides = sum(1 for k_, v in sides.items() if v >= 0.6 * ((x1 - x0) if k_ in "tb" else (y1 - y0)))
            if n_sides < 3:
                continue
            used.update((k, j))
            ids |= edge_ids
            # další rovnoběžné úhlopříčky uvnitř = křížová šrafa → sloup (ne prostup)
            inside = ((D[:, 1] > x0 - tol) & (D[:, 3] > x0 - tol) & (D[:, 1] < x1 + tol) & (D[:, 3] < x1 + tol) &
                      (D[:, 2] > y0 - tol) & (D[:, 4] > y0 - tol) & (D[:, 2] < y1 + tol) & (D[:, 4] < y1 + tol))
            n_par = int((inside & (np.abs(((D[:, 6] - D[k, 6]) + 90) % 180 - 90) < 6)).sum()) + \
                int((inside & (np.abs(((D[:, 6] - D[j, 6]) + 90) % 180 - 90) < 6)).sum())
            if n_par >= 6:
                self.columns_px = getattr(self, "columns_px", []) + [{"x0": x0, "y0": y0, "x1": x1, "y1": y1}]
                for i in ids:
                    if self.layer[i] in (None, "KRESBA_OSTATNI", "KRESBA_KOTY", "KRESBA_OTVORY"):
                        self.layer[i] = "KRESBA_ZDI"
                for row in D[inside]:
                    for i in groups[int(np.flatnonzero((D == row).all(1))[0])]:
                        if self.layer[i] in (None, "KRESBA_OSTATNI"):
                            self.layer[i] = "KRESBA_SRAFY"
                continue
            for i in ids:
                if self.layer[i] in (None, "KRESBA_OSTATNI", "KRESBA_KOTY", "KRESBA_ZDI", "KRESBA_OTVORY"):
                    self.layer[i] = "KRESBA_PROSTUPY"
            found.append((x0, y0, x1, y1))
        self.prostupy = found
        self.info["prostupy"] = len(found)

    def tags(self):
        """označení prvků v kroužku / rámečku (F1, ST1, D1…) + odkazová čára → OZNACENI (pravidla bod 7)"""
        txt = [i for i, l in enumerate(self.layer) if l == "TEXT_KRESBA"]
        tc = np.array([((self.bb[i][0] + self.bb[i][2]) / 2, (self.bb[i][1] + self.bb[i][3]) / 2) for i in txt]).reshape(-1, 2)
        frames = []
        for i, s in enumerate(self.st):
            if self.layer[i] not in (None, "KRESBA_OSTATNI", "KRESBA_POHLED"):
                continue
            b = self.bb[i]
            w, h = b[2] - b[0], b[3] - b[1]
            is_circle = s["kind"] == "circle" and self.px(1.8) <= s["r"] <= self.px(7)
            is_rect = s["kind"] == "poly" and s.get("closed") and self.px(2.5) <= max(w, h) <= self.px(25) and min(w, h) >= self.px(2.0) \
                and len(s["v"]) <= 10
            if not (is_circle or is_rect):
                continue
            inside = ((tc[:, 0] > b[0]) & (tc[:, 0] < b[2]) & (tc[:, 1] > b[1]) & (tc[:, 1] < b[3])) if len(tc) else np.zeros(0, bool)
            if inside.sum() >= 1:
                self.layer[i] = "KRESBA_OZNACENI"
                frames.append(b)
        # odkazové čáry: přímý tah začínající na okraji rámečku
        for i, a, b_, L, d in self._straight_long(min_len_mm=2.0, max_w_mm=10.0, tol_mm=0.5):
            if self.layer[i] not in (None, "KRESBA_POHLED", "KRESBA_OSTATNI"):
                continue
            for f in frames:
                for p in (a, b_):
                    if f[0] - self.px(0.8) <= p[0] <= f[2] + self.px(0.8) and f[1] - self.px(0.8) <= p[1] <= f[3] + self.px(0.8):
                        self.layer[i] = "KRESBA_OZNACENI"
        self.info["oznaceni"] = len(frames)

    def absorb_small(self):
        """drobné nezařazené zbytky (< 2,5 mm) převezmou hladinu nejbližšího zařazeného tahu do 1 mm"""
        lab = [i for i, l in enumerate(self.layer) if l is not None]
        if not lab:
            return
        B = self.bb[lab]
        for i, s in enumerate(self.st):
            if self.layer[i] is not None:
                continue
            b = self.bb[i]
            if max(b[2] - b[0], b[3] - b[1]) > self.px(2.5):
                continue
            dx = np.maximum(0, np.maximum(B[:, 0] - b[2], b[0] - B[:, 2]))
            dy = np.maximum(0, np.maximum(B[:, 1] - b[3], b[1] - B[:, 3]))
            dd = np.hypot(dx, dy)
            k = int(np.argmin(dd))
            if dd[k] <= self.px(1.0):
                self.layer[i] = self.layer[lab[k]]

    def by_thickness(self):
        """zbylé přímé čáry podle tloušťky: silné = obrysy konstrukcí v řezu, tenké = hrany v pohledu"""
        thick = max(self.thick_min, 1.6 * self.w_thin)
        for i, a, b, L, d in self._straight_long(min_len_mm=3.0, max_w_mm=10.0, tol_mm=0.5):
            if self.layer[i] is not None:
                continue
            w = self.st[i]["w"] * self.mmp
            if w >= thick and L >= self.px(4.0):
                self.layer[i] = "KRESBA_ZDI"
            elif w <= self.thin_max:
                self.layer[i] = "KRESBA_POHLED"
        # lomené čáry složené jen z vodorovných a svislých úseků (obrysy, rámečky výšek…)
        for i, s in enumerate(self.st):
            if self.layer[i] is not None or s["kind"] != "poly" or len(s["v"]) < 3:
                continue
            v = np.array([p[:2] for p in s["v"]])
            if any(abs(p[2]) > 1e-6 for p in s["v"]):
                continue
            dv = np.diff(v, axis=0)
            L = np.hypot(dv[:, 0], dv[:, 1])
            big = L > self.px(0.8)
            if big.sum() < 2:
                continue
            ang = np.degrees(np.arctan2(dv[big, 1], dv[big, 0])) % 90
            if np.all(np.minimum(ang, 90 - ang) < 6) and L.sum() >= self.px(4):
                w = s["w"] * self.mmp
                self.layer[i] = "KRESBA_ZDI" if w >= thick else "KRESBA_POHLED"

    # ---------------------------------------------------------- převod do mm (entity pro dxfout)
    def export(self):
        M = self.map
        ents = []
        for i, s in enumerate(self.st):
            lay = OUT_LAYER.get(self.layer[i], self.layer[i])
            lw = snap_lw(s["w"] * self.mmp)
            if s["kind"] == "dot":
                c = M.fwd([s["c"]])[0]
                ents.append({"t": "dot", "c": (float(c[0]), float(c[1])), "r": float(s["r"] * M.k), "layer": lay, "lw": 0})
            elif s["kind"] in ("arc", "circle"):
                cx, cy = s["c"]
                kx, ky = M.local_k(cx, cy)
                if abs(kx - ky) * s["r"] > 0.05 * self.S:      # odchylka > 0,05 mm papíru
                    # výrazně nestejné měřítko X/Y → lomená čára
                    P = M.fwd(self.P[i])
                    ents.append({"t": "poly", "v": [(float(x), float(y), 0.0) for x, y in P], "closed": s["kind"] == "circle", "layer": lay, "lw": lw})
                    continue
                c = M.fwd([s["c"]])[0]
                r = float(s["r"] * (kx + ky) / 2)
                if s["kind"] == "circle":
                    ents.append({"t": "circle", "c": (float(c[0]), float(c[1])), "r": r, "layer": lay, "lw": lw})
                else:
                    a0, a1 = s["a0"], s["a1"]
                    # zrcadlení osy y: úhel → −úhel; ARC jde proti směru hodin od start do end
                    if a1 - a0 < 0:
                        sa, ea = -a0, -a1
                    else:
                        sa, ea = -a1, -a0
                    ents.append({"t": "arc", "c": (float(c[0]), float(c[1])), "r": r, "sa": math.degrees(sa) % 360,
                                 "ea": math.degrees(ea) % 360, "layer": lay, "lw": lw})
            else:
                v = s["v"]
                P = M.fwd([(x, y) for x, y, _ in v])
                ents.append({"t": "poly", "v": [(float(P[k, 0]), float(P[k, 1]), -float(v[k][2])) for k in range(len(v))],
                             "closed": bool(s.get("closed")), "layer": lay, "lw": lw})
        for so in self.vec.get("solids", []):
            ents.append({"t": "solid", "rings": [[(float(x), float(y)) for x, y in M.fwd(r)] for r in so["rings"]], "layer": OUT_LAYER["KRESBA_PLOCHY"], "lw": 0})
        hatches = self._hatch_entities()
        cnt = {}
        for e in ents:
            cnt[e["layer"]] = cnt.get(e["layer"], 0) + 1
        self.info["layer_names"] = "docs/pravidla-vykresu.md bod 9"
        self.info.update({"entities": len(ents), "by_layer": cnt, "hatches": len(hatches),
                          "hatch_kinds": sorted({h["pattern"] for h in hatches})})
        from . import zdi
        scan = zdi.export(self, self.zres) if getattr(self, "zres", None) else {"walls": [], "openings": [], "columns": [], "axes": [], "warnings": [], "stats": {}}
        # stěny pokryté zdmi z rekonstrukce (AI) se nekreslí podruhé
        if self.model.get("walls") and scan["walls"]:
            wm, sc = self._wall_mask()
            for g in scan["walls"]:
                keep = []
                for lp in g["loops"]:
                    p = self.map.inv(np.array(lp, float)) * sc
                    m_ = np.zeros_like(wm)
                    cv2.fillPoly(m_, [np.round(p).astype(np.int32)], 1)
                    a = m_.sum()
                    if not (a and (m_ & wm).sum() / a > 0.5):
                        keep.append(lp)
                g["loops"] = keep
                g["labels"] = [lb for lb in g["labels"] if not wm[min(wm.shape[0] - 1, max(0, int(self.map.inv([lb["p"]])[0][1] * sc))),
                                                                   min(wm.shape[1] - 1, max(0, int(self.map.inv([lb["p"]])[0][0] * sc)))]]
            scan["walls"] = [g for g in scan["walls"] if g["loops"]]
        scan["prostupy"] = []
        for (x0, y0, x1, y1) in getattr(self, "prostupy", []):
            q = self.map.fwd([(x0, y0), (x1, y1)])
            scan["prostupy"].append((float(min(q[:, 0])), float(min(q[:, 1])), float(max(q[:, 0])), float(max(q[:, 1]))))
        self.warn.extend(scan["warnings"])
        self.info["zdi"] = scan["stats"]
        self.info["prostupy"] = len(scan["prostupy"])
        self.info["nezarazeno"] = cnt.get("KRESBA_NEZARAZENO", 0)
        return {"entities": ents, "hatches": hatches, "extra_dims": self.extra_dims, "warnings": self.warn, "scan": scan,
                "levels": self._levels(), "insulation": self._insulation(), "stats": self.info}

    def _wall_mask(self):
        """maska zdí z rekonstrukce v px (aby se zdivo nešrafovalo podruhé)"""
        if hasattr(self, "_wm"):
            return self._wm
        H, W = self.shape
        sc = 0.25
        m = np.zeros((int(H * sc) + 1, int(W * sc) + 1), np.uint8)
        for mat, loops in (self.model.get("walls") or {}).items():
            for lp in loops:
                p = self.map.inv(np.array(lp, float)) * sc
                cv2.fillPoly(m, [np.round(p).astype(np.int32)], 1)
        self._wm = (m, sc)
        return self._wm

    def _hatch_entities(self):
        out = []
        wm, sc = self._wall_mask()
        for h in self.hatches:
            if h["pattern"] == "insulation_water" or "poly_px" not in h:
                continue
            poly = np.asarray(h["poly_px"], float)
            if len(poly) < 3:
                continue
            # oblast uvnitř zdí z rekonstrukce → zdivo už je vyšrafované (ZDIVO_SRAFA)
            if wm.any() and h["source"] == "kresba":
                mm_ = np.zeros_like(wm)
                cv2.fillPoly(mm_, [np.round(poly * sc).astype(np.int32)], 1)
                a = mm_.sum()
                if a and (mm_ & wm).sum() / a > 0.6:
                    continue
            pat = h.get("ai_pattern") or {"lines": "brick", "cross": "reinforced_concrete"}.get(h["pattern"], h["pattern"])
            P = self.map.fwd(poly)
            ang_mm = (-h.get("angle_px", 0.0)) % 180
            sp = float(h.get("spacing_px") or self.px(1.5)) * self.map.k
            out.append({"pattern": pat, "kind": h["pattern"], "layer": HATCH_LAYER.get(pat, "SRAFA_OSTATNI"), "boundary": [(float(x), float(y)) for x, y in P],
                        "angle": ang_mm, "spacing": sp, "source": h["source"], "note": h.get("note", ""),
                        "label": PATTERN_CZ.get(pat, pat)})
        return out

    def _levels(self):
        out = []
        for lv in self.ai.get("levels", []) or []:
            if lv.get("x") is None:
                continue
            p = self.map.fwd([(lv["x"], lv["y"])])[0]
            v = lv.get("value_m")
            txt = lv.get("text") or ""
            if v is not None:
                txt = "±0,000" if abs(v) < 5e-4 else (f"{v:+.3f}".replace(".", ","))
            out.append({"p": (float(p[0]), float(p[1])), "text": txt, "value_m": v})
        return out

    def _insulation(self):
        out = []
        for ins in self.ai.get("insulation", []) or []:
            pl = np.array(ins.get("polyline") or [], float).reshape(-1, 2)
            if len(pl) < 2:
                continue
            P = self.map.fwd(pl)
            t = (ins.get("thickness_px") or self.px(1.0)) * self.map.k
            out.append({"kind": ins.get("kind", "other"), "pts": [(float(x), float(y)) for x, y in P], "thickness": float(t),
                        "label": ins.get("label", "")})
        return out


def run(vec, dpi, ai=None, model=None, recon=None, shape=None, ink=None):
    """vec = vectorize.vectorize(...), recon = Reconstructor po run() (převod px→mm). Vrací slovník pro model["vector"]."""
    mapper = Mapper(recon) if recon is not None else None
    c = Classifier(vec, dpi, ai, model, mapper, shape, ink)
    return c.run()


def attach(model, recon, ink, dpi, ai, vec=None, progress=None):
    """
    Úplná kresba do modelu: model["vector"] = entity v mm (stejný převod jako zbytek výkresu),
    šrafy, izolace, výšky, doplněné kóty; upozornění se přidají do model["warnings"].
    Vrací výsledek vektorizace (lze ho znovu použít, závisí jen na skenu).
    """
    if vec is None:
        vec = V.vectorize(ink, dpi, progress=progress)
    res = run(vec, dpi, ai, model, recon, ink.shape, ink)
    model["vector"] = res
    model.setdefault("warnings", []).extend(res["warnings"])
    # kontroly konzistence kót a výšek (pravidla bod 4.4)
    from . import kontrola
    kk = kontrola.check(model, ai)
    model["warnings"].extend(kk)
    res["stats"]["checks"] = len(kk)
    st = model.setdefault("stats", {})
    st["vector_entities"] = res["stats"].get("entities", 0)
    st["vector_hatches"] = res["stats"].get("hatches", 0)
    st["dims_added_from_drawing"] = res["stats"].get("dims_missing_added", 0)
    return vec
