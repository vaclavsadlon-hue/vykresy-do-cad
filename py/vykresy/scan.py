"""
Skenování výkresu fotoaparátem telefonu.

- detect_page     najde list papíru na fotce (4 rohy)
- rectify         srovná perspektivu → "sken" v přesném měřítku papíru (známé DPI)
- Tracker         během průjezdu telefonem určuje, kam kamera míří (poloha na listu),
                  rychlost pohybu a ostrost – podle toho appka radí "zpomalte" atd.
- composite       složí ostré detailní snímky do jednoho skenu ve vysokém rozlišení;
                  každý snímek se lícuje přímo na přehledový snímek, takže se chyby
                  nesčítají (žádný "drift" jako u běžného panoramatu)
"""
from __future__ import annotations

import math

import cv2
import numpy as np

PAPER_SIZES = {  # mm, na výšku
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "A2": (420.0, 594.0),
    "A1": (594.0, 841.0),
    "A0": (841.0, 1189.0),
}


# ---------------------------------------------------------------- pomocné
def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def order_quad(pts: np.ndarray) -> np.ndarray:
    """seřadí 4 body: levý horní, pravý horní, pravý dolní, levý dolní"""
    pts = np.asarray(pts, np.float64).reshape(4, 2)
    c = pts.mean(0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]                   # od -pi: levý horní je první po seřazení podle úhlu
    s = pts.sum(1)
    start = int(np.argmin(s))
    return np.roll(pts, -start, axis=0)


def _line_intersection(l1, l2):
    (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = l1, l2
    A = np.array([[vx1, -vx2], [vy1, -vy2]], np.float64)
    if abs(np.linalg.det(A)) < 1e-9:
        return None
    t = np.linalg.solve(A, np.array([x2 - x1, y2 - y1], np.float64))
    return np.array([x1 + vx1 * t[0], y1 + vy1 * t[0]])


def _refine_quad(contour: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """přesné rohy: proložení přímek body obrysu u každé strany a jejich průsečíky"""
    pts = contour.reshape(-1, 2).astype(np.float64)
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        ab = b - a
        L = np.linalg.norm(ab)
        if L < 5:
            return quad
        u = ab / L
        n = np.array([-u[1], u[0]])
        rel = pts - a
        t = rel @ u
        d = np.abs(rel @ n)
        sel = pts[(t > 0.1 * L) & (t < 0.9 * L) & (d < max(4.0, 0.02 * L))]
        if len(sel) < 8:
            return quad
        vx, vy, x0, y0 = cv2.fitLine(sel.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((vx, vy, x0, y0))
    out = []
    for i in range(4):
        p = _line_intersection(lines[(i - 1) % 4], lines[i])
        if p is None:
            return quad
        out.append(p)
    out = np.array(out)
    if np.max(np.linalg.norm(out - quad, axis=1)) > 0.08 * np.linalg.norm(quad[2] - quad[0]):
        return quad
    return out


def _quad_from_contour(cnt):
    peri = cv2.arcLength(cnt, True)
    hull = cv2.convexHull(cnt)
    for eps in (0.01, 0.02, 0.03, 0.05, 0.08):
        ap = cv2.approxPolyDP(hull, eps * peri, True)
        if len(ap) == 4:
            return ap.reshape(4, 2).astype(np.float64)
    rect = cv2.minAreaRect(cnt)
    return cv2.boxPoints(rect).astype(np.float64)


# ---------------------------------------------------------------- detekce listu
def detect_page(img: np.ndarray, max_side: int = 1000) -> dict:
    """
    Najde list papíru. Vrací {"quad": [[x,y]×4] v px vstupu, "confidence": 0..1, "found": bool}.
    Když list nenajde, vrátí celé snímek (uživatel rohy doladí ručně).
    """
    gray = to_gray(img)
    H, W = gray.shape
    s = min(1.0, max_side / max(H, W))
    small = cv2.resize(gray, (int(W * s), int(H * s)), interpolation=cv2.INTER_AREA) if s < 1 else gray.copy()
    h, w = small.shape
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    cands = []

    # A) papír je světlý – práh + největší světlá oblast
    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
        cands.append(("bright", c))

    # B) hrany
    v = np.median(blur)
    edges = cv2.Canny(blur, int(max(10, 0.5 * v)), int(min(255, 1.3 * v)))
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    cnts, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
        cands.append(("edge", c))

    best, best_score = None, 0.0
    for kind, c in cands:
        area = cv2.contourArea(c)
        if area < 0.12 * w * h:
            continue
        q = order_quad(_quad_from_contour(c))
        qa = cv2.contourArea(q.astype(np.float32))
        if qa <= 0 or not cv2.isContourConvex(q.astype(np.float32)):
            continue
        fill = area / qa                           # jak dobře obrys odpovídá čtyřúhelníku
        touches = np.sum((q[:, 0] < 2) | (q[:, 1] < 2) | (q[:, 0] > w - 3) | (q[:, 1] > h - 3))
        score = (qa / (w * h)) * min(1.0, fill) * (0.6 if touches >= 2 else 1.0)
        if score > best_score:
            best_score, best = score, (q, c)

    if best is None:
        quad = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], np.float64)
        return {"quad": quad.tolist(), "confidence": 0.0, "found": False}
    q, c = best
    q = _refine_quad(c, q)
    quad = refine_edges_fullres(gray, q / s)
    return {"quad": quad.tolist(), "confidence": float(min(1.0, best_score * 1.5)), "found": True}


def refine_edges_fullres(gray: np.ndarray, quad: np.ndarray, n_samples: int = 80) -> np.ndarray:
    """
    Zpřesní rohy v plném rozlišení: podél každé strany najde v kolmém profilu
    nejstrmější přechod papír/podklad (subpixelově), proloží přímku a spočte průsečíky.
    """
    quad = np.asarray(quad, np.float64)
    g = cv2.GaussianBlur(gray, (0, 0), 1.2).astype(np.float32)
    H, W = g.shape
    center = quad.mean(0)
    diag = np.linalg.norm(quad[2] - quad[0])
    R = max(6.0, 0.012 * diag)
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        u = (b - a) / max(1e-9, np.linalg.norm(b - a))
        n = np.array([-u[1], u[0]])
        if np.dot(center - (a + b) / 2, n) < 0:
            n = -n                                   # normála míří dovnitř listu
        offs = np.arange(-R, R + 0.5, 0.5)
        pts = []
        for t in np.linspace(0.08, 0.92, n_samples):
            p = a + (b - a) * t
            xs = (p[0] + n[0] * offs).astype(np.float32)
            ys = (p[1] + n[1] * offs).astype(np.float32)
            if xs.min() < 1 or ys.min() < 1 or xs.max() > W - 2 or ys.max() > H - 2:
                continue
            prof = cv2.remap(g, xs.reshape(1, -1), ys.reshape(1, -1), cv2.INTER_LINEAR).ravel()
            d = np.diff(prof)                        # dovnitř = světlejší papír → kladný skok
            k = int(np.argmax(d))
            if d[k] < 4 or k == 0 or k >= len(d) - 1:
                continue
            # parabolické zpřesnění vrcholu
            den = d[k - 1] - 2 * d[k] + d[k + 1]
            sub = 0.5 * (d[k - 1] - d[k + 1]) / den if abs(den) > 1e-6 else 0.0
            o = (offs[k] + offs[k + 1]) / 2 + sub * 0.5
            pts.append(p + n * o)
        if len(pts) < 10:
            return quad
        pts = np.array(pts, np.float32)
        line = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        # druhé kolo bez odlehlých bodů
        vx, vy, x0, y0 = line
        dist = np.abs((pts[:, 0] - x0) * vy - (pts[:, 1] - y0) * vx)
        keep = pts[dist < max(1.5, np.percentile(dist, 80))]
        if len(keep) >= 8:
            line = cv2.fitLine(keep, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        lines.append(tuple(line))
    out = []
    for i in range(4):
        p = _line_intersection(lines[(i - 1) % 4], lines[i])
        if p is None:
            return quad
        out.append(p)
    out = np.array(out)
    if np.max(np.linalg.norm(out - quad, axis=1)) > 3 * R:
        return quad
    return out


# ---------------------------------------------------------------- srovnání perspektivy
def paper_size_for(quad, paper: str = "A3", custom_mm=None):
    """rozměr papíru (šířka, výška v mm) natočený podle tvaru čtyřúhelníku"""
    pw, ph = custom_mm if custom_mm else PAPER_SIZES.get(paper, PAPER_SIZES["A3"])
    q = np.asarray(quad, np.float64)
    wq = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    hq = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    if wq >= hq:
        pw, ph = max(pw, ph), min(pw, ph)
    else:
        pw, ph = min(pw, ph), max(pw, ph)
    return pw, ph, wq, hq


def rectify(img: np.ndarray, quad, paper: str = "A3", custom_mm=None, dpi: float | None = None,
            max_dpi: float = 400.0, max_px: int = 7000) -> dict:
    """
    Srovná list do pravoúhlého obrázku v měřítku papíru.
    Vrací {"image": ndarray (šedotón), "dpi": float, "paper_mm": [w, h]}.
    """
    pw, ph, wq, hq = paper_size_for(quad, paper, custom_mm)
    native_dpi = min(wq / pw, hq / ph) * 25.4
    if dpi is None:
        dpi = min(max_dpi, native_dpi * 1.15)      # mírné převzorkování – nepřidá detail, ale nic neztratí
    dpi = min(dpi, max_px / (max(pw, ph) / 25.4))
    ow, oh = int(round(pw / 25.4 * dpi)), int(round(ph / 25.4 * dpi))
    src = np.asarray(quad, np.float32)
    dst = np.float32([[0, 0], [ow - 1, 0], [ow - 1, oh - 1], [0, oh - 1]])
    M = cv2.getPerspectiveTransform(src, dst)
    gray = to_gray(img)
    out = cv2.warpPerspective(gray, M, (ow, oh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return {"image": out, "dpi": float(dpi), "native_dpi": float(native_dpi), "paper_mm": [pw, ph], "M": M}


# ---------------------------------------------------------------- kvalita snímku
def sharpness(gray: np.ndarray) -> float:
    """rozptyl Laplaciánu – vyšší = ostřejší (závisí ale i na množství kresby)"""
    return float(cv2.Laplacian(gray, cv2.CV_32F, ksize=3).var())


def content_amount(gray: np.ndarray) -> float:
    """podíl pixelů se silnou hranou – kolik kresby je v záběru (0..1)"""
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    return float((mag > 60).mean())


def edge_sharpness(gray: np.ndarray) -> float:
    """
    Ostrost nezávislá na množství kresby: poměr nejsilnějších odezev Laplaciánu
    a gradientu. Rozmazání (pohyb, neostření) snižuje Laplacián víc než gradient.
    """
    g = gray.astype(np.float32)
    # rozmazání pohybem je směrové – měříme zvlášť ve 4 směrech a bereme nejhorší
    kernels = {
        "x": (np.array([[-1, 0, 1]], np.float32), np.array([[1, -2, 1]], np.float32)),
        "y": (np.array([[-1], [0], [1]], np.float32), np.array([[1], [-2], [1]], np.float32)),
        "d1": (np.array([[-1, 0, 0], [0, 0, 0], [0, 0, 1]], np.float32), np.array([[1, 0, 0], [0, -2, 0], [0, 0, 1]], np.float32)),
        "d2": (np.array([[0, 0, -1], [0, 0, 0], [1, 0, 0]], np.float32), np.array([[0, 0, 1], [0, -2, 0], [1, 0, 0]], np.float32)),
    }
    ratios = []
    for k1, k2 in kernels.values():
        d1 = np.abs(cv2.filter2D(g, cv2.CV_32F, k1))
        d2 = np.abs(cv2.filter2D(g, cv2.CV_32F, k2))
        thr = np.percentile(d1, 99.5)
        if thr < 30:
            continue
        m = d1 >= thr
        ratios.append(np.mean(d2[m]) / (np.mean(d1[m]) + 1e-6))
    if len(ratios) < 2:
        return float("nan")                          # skoro prázdný papír – nelze posoudit
    return float(min(ratios))


def _clahe(gray):
    return cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)


def _orb(n):
    return cv2.ORB_create(nfeatures=n, scaleFactor=1.2, nlevels=8, edgeThreshold=15, patchSize=31, fastThreshold=8)


def _detect_grid(gray, n_total, grid=(6, 4)):
    """rovnoměrné rozložení bodů po celé ploše (jinak by se nahromadily jen u textů)"""
    orb = _orb(max(50, n_total // (grid[0] * grid[1]) * 2))
    h, w = gray.shape
    kps = []
    for gy in range(grid[1]):
        for gx in range(grid[0]):
            x0, x1 = gx * w // grid[0], (gx + 1) * w // grid[0]
            y0, y1 = gy * h // grid[1], (gy + 1) * h // grid[1]
            m = np.zeros_like(gray)
            m[y0:y1, x0:x1] = 255
            k = orb.detect(gray, m)
            k = sorted(k, key=lambda p: -p.response)[: n_total // (grid[0] * grid[1])]
            kps.extend(k)
    kps, des = _orb(n_total).compute(gray, kps)
    return kps, des


# ---------------------------------------------------------------- sledování polohy při průjezdu
class Tracker:
    """
    Referencí je srovnaný přehledový snímek listu. Každý snímek z kamery se na něj
    lícuje (ORB + RANSAC homografie) → víme, kterou část listu kamera vidí.
    """

    def __init__(self, reference_gray: np.ndarray, paper_mm, ref_width: int = 1600, n_features: int = 5000):
        h, w = reference_gray.shape
        self.ref_scale = ref_width / w
        self.ref = cv2.resize(reference_gray, (ref_width, int(round(h * self.ref_scale))), interpolation=cv2.INTER_AREA)
        self.paper_mm = paper_mm
        self.px_per_mm = self.ref.shape[1] / paper_mm[0]
        self.kp, self.des = _detect_grid(_clahe(self.ref), n_features, grid=(8, 6))
        self.kp_xy = np.array([k.pt for k in self.kp], np.float32) if self.kp else np.zeros((0, 2), np.float32)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self.last = None             # (čas, střed v mm)
        self.coverage = np.zeros((30, 42), np.float32)   # mřížka pokrytí listu (cca 1 cm)
        self.sharp_hist = []

    def locate(self, frame_gray: np.ndarray, t: float, prior_H: np.ndarray | None = None) -> dict:
        """
        frame_gray: zmenšený snímek z kamery (např. 640 px na šířku).
        Vrací polohu snímku na listu, rychlost (mm/s), ostrost a doporučení pro uživatele.
        """
        fh, fw = frame_gray.shape
        content = content_amount(frame_gray)
        sh = edge_sharpness(frame_gray)
        if not math.isnan(sh):
            self.sharp_hist = (self.sharp_hist + [sh])[-40:]
        sharp_ref = max(np.percentile(self.sharp_hist, 90), 1e-6) if self.sharp_hist else 1.0
        sharp_rel = 1.0 if math.isnan(sh) else float(min(1.5, sh / sharp_ref))
        res = {"ok": False, "sharpness": sh, "sharp_rel": sharp_rel, "content": content, "advice": "", "level": "warn", "H": None}

        if content < 0.004:
            res["advice"] = "Prázdný papír – pokračujte ke kresbě (tady není co snímat)"
            res["level"] = "info"
            return res
        kp, des = _orb(1500).detectAndCompute(_clahe(frame_gray), None)
        if des is None or len(kp) < 15 or self.des is None:
            res["advice"] = "Málo kresby v záběru – oddalte telefon nebo najeďte na kresbu"
            return res
        ref_des, ref_xy = self.des, self.kp_xy
        idx = None
        if prior_H is not None:
            # hledáme jen kolem očekávané polohy → rychlejší a spolehlivější
            corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[fw, 0]], [[fw, fh]], [[0, fh]]]), prior_H).reshape(4, 2)
            c = corners.mean(0)
            r = np.max(np.linalg.norm(corners - c, axis=1)) * 1.6
            idx = np.where(np.linalg.norm(ref_xy - c, axis=1) < r)[0]
            if len(idx) > 60:
                ref_des = self.des[idx]
            else:
                idx = None
        knn = self.matcher.knnMatch(des, ref_des, k=2)
        good = [m[0] for m in knn if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
        if len(good) < 12:
            res["advice"] = "Ztráta polohy – pohybujte pomaleji nebo telefon oddalte"
            return res
        src = np.float32([kp[m.queryIdx].pt for m in good])
        ridx = [m.trainIdx if idx is None else idx[m.trainIdx] for m in good]
        dst = self.kp_xy[ridx]
        H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0, maxIters=2000, confidence=0.995)
        if H is None:
            res["advice"] = "Ztráta polohy – pohybujte pomaleji"
            return res
        n_in = int(inl.sum())
        corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[fw, 0]], [[fw, fh]], [[0, fh]]]), H).reshape(4, 2)
        area = cv2.contourArea(corners)
        if n_in < 12 or n_in < 0.2 * len(good) or not cv2.isContourConvex(corners) or area <= 0:
            res["advice"] = "Ztráta polohy – pohybujte pomaleji"
            return res

        mm = corners / self.px_per_mm
        center = mm.mean(0)
        foot_w = (np.linalg.norm(mm[1] - mm[0]) + np.linalg.norm(mm[2] - mm[3])) / 2
        speed = 0.0
        if self.last is not None and t > self.last[0]:
            speed = float(np.linalg.norm(center - self.last[1]) / (t - self.last[0]))
        self.last = (t, center)
        rel_speed = speed / max(foot_w, 1.0)          # šířek záběru za sekundu
        frac_sheet = (area / self.px_per_mm ** 2) / (self.paper_mm[0] * self.paper_mm[1])

        advice, level = "Dobře – pokračujte", "ok"
        if frac_sheet > 0.45:
            advice, level = "Přibližte telefon k výkresu", "warn"
        elif frac_sheet < 0.04:
            advice, level = "Oddalte telefon", "warn"
        if rel_speed > 0.6:
            advice, level = "Zpomalte!", "bad"
        elif rel_speed > 0.35:
            advice, level = "Trochu pomaleji", "warn"
        if res["sharp_rel"] < 0.75:
            advice, level = "Rozmazané – držte telefon klidně", "bad"

        # pokrytí listu
        gh, gw = self.coverage.shape
        poly = (mm / np.array([self.paper_mm[0] / gw, self.paper_mm[1] / gh])).astype(np.int32)
        cov = np.zeros_like(self.coverage, np.uint8)
        cv2.fillConvexPoly(cov, poly, 1)
        new_frac = float(((cov > 0) & (self.coverage < 0.5)).sum() / max(1, cov.sum()))

        res.update({
            "ok": True, "H": H.tolist(), "inliers": n_in, "corners_mm": mm.tolist(), "center_mm": center.tolist(),
            "footprint_mm": float(foot_w), "speed_mm_s": speed, "rel_speed": float(rel_speed),
            "frac_sheet": float(frac_sheet), "new_area": new_frac, "advice": advice, "level": level,
        })
        return res

    def mark_covered(self, corners_mm, weight=1.0):
        gh, gw = self.coverage.shape
        poly = (np.asarray(corners_mm) / np.array([self.paper_mm[0] / gw, self.paper_mm[1] / gh])).astype(np.int32)
        cov = np.zeros_like(self.coverage, np.uint8)
        cv2.fillConvexPoly(cov, poly, 1)
        self.coverage = np.maximum(self.coverage, cov.astype(np.float32) * weight)

    def coverage_fraction(self, content_mask: np.ndarray | None = None) -> float:
        c = self.coverage > 0.5
        if content_mask is not None:
            return float((c & content_mask).sum() / max(1, content_mask.sum()))
        return float(c.mean())

    def content_mask(self) -> np.ndarray:
        """kde na listu je kresba (prázdný papír není třeba snímat zblízka)"""
        gh, gw = self.coverage.shape
        g = cv2.resize(_clahe(self.ref), (gw * 8, gh * 8), interpolation=cv2.INTER_AREA)
        ink = (cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 12) > 0).astype(np.float32)
        cell = cv2.resize(ink, (gw, gh), interpolation=cv2.INTER_AREA)
        return cell > 0.01

    def should_capture(self, loc: dict, min_new: float = 0.3) -> bool:
        return bool(loc.get("ok") and loc.get("sharp_rel", 0) >= 0.85 and loc.get("rel_speed", 9) < 0.35
                    and loc.get("new_area", 0) >= min_new and 0.03 < loc.get("frac_sheet", 0) < 0.5)


# ---------------------------------------------------------------- skládání detailních snímků
def _flatfield(gray: np.ndarray, valid: np.ndarray | None = None, win_px: float = 70.0, level: float = 245.0) -> np.ndarray:
    """
    Vyrovná osvětlení: obraz se vydělí odhadem jasu papíru (lokální maximum + vyhlazení).
    Každý snímek z průjezdu má jinou expozici, vinětaci a stín – bez vyrovnání by ve
    složeném skenu vznikly schody jasu, které detekce čar čte jako dlouhé čáry.
    valid: maska platných pixelů (mimo snímek se jas neodhaduje).
    """
    h, w = gray.shape
    f = 4
    sw, sh = max(1, w // f), max(1, h // f)
    small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32)
    if valid is not None:
        vm = cv2.resize(valid.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST) > 0
        small[~vm] = 0
    k = max(5, int(win_px / f) | 1)
    bg = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    m = (bg > 10).astype(np.float32)
    num = cv2.GaussianBlur(bg * m, (0, 0), k / 2)
    den = cv2.GaussianBlur(m, (0, 0), k / 2)
    bg = num / np.maximum(den, 1e-3)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    out = gray.astype(np.float32) / np.maximum(bg, 20.0) * level
    return np.clip(out, 0, 255).astype(np.uint8)


def _footprint_scale(H_full, w, h):
    """kolik px reference připadá na 1 px snímku (z homografie)"""
    c = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), H_full).reshape(4, 2)
    return math.sqrt(max(cv2.contourArea(c), 1.0) / (w * h))


def _ncc(a, b, m):
    a = a[m].astype(np.float32)
    b = b[m].astype(np.float32)
    if a.size < 100 or a.std() < 3 or b.std() < 3:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def _register_to_ref(kf_gray, tracker: Tracker, H_hint_small=None, small_scale=1.0, work_width=None):
    """
    Přesná homografie detailní snímek (plné rozlišení) → reference trackeru.
    1) snímek zmenšíme na měřítko reference a napasujeme body (ORB + RANSAC)
    2) zpřesníme intenzitním lícováním (ECC) na dvojnásobném rozlišení reference
    3) ověříme shodu obsahu (korelace) – špatně napasovaný snímek se nepoužije
    """
    h, w = kf_gray.shape
    if work_width is None:
        if H_hint_small is not None:
            Hh_full = np.asarray(H_hint_small, np.float64) @ np.diag([small_scale, small_scale, 1.0])
            ratio = _footprint_scale(Hh_full, w, h)        # px reference / px snímku
            work_width = int(np.clip(w * ratio * 1.3, 500, 1600))
        else:
            work_width = 1200
    H1, n_in = _register_orb(kf_gray, tracker, H_hint_small, small_scale, work_width)
    if H1 is None:
        return None, 0
    # ECC zpřesnění: reference zvětšená 2×, snímek převzorkovaný do stejného prostoru
    try:
        up = 2.0
        S = np.diag([up, up, 1.0])
        Hs = S @ H1
        c = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), Hs).reshape(4, 2)
        x0, y0 = np.maximum(np.floor(c.min(0)).astype(int), 0)
        ref_up_w, ref_up_h = int(tracker.ref.shape[1] * up), int(tracker.ref.shape[0] * up)
        x1, y1 = min(ref_up_w, int(np.ceil(c[:, 0].max()))), min(ref_up_h, int(np.ceil(c[:, 1].max())))
        if x1 - x0 > 60 and y1 - y0 > 60:
            T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64)
            ref_crop = cv2.resize(tracker.ref, (ref_up_w, ref_up_h), interpolation=cv2.INTER_CUBIC)[y0:y1, x0:x1]
            kf_w = cv2.warpPerspective(kf_gray, T @ Hs, (x1 - x0, y1 - y0), flags=cv2.INTER_AREA)
            mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), T @ Hs, (x1 - x0, y1 - y0), flags=cv2.INTER_NEAREST)
            mask = cv2.erode(mask, np.ones((9, 9), np.uint8))
            a = cv2.GaussianBlur(ref_crop, (0, 0), 1.0).astype(np.float32)
            b = cv2.GaussianBlur(kf_w, (0, 0), 1.0).astype(np.float32)
            ncc0 = _ncc(a, b, mask > 0)
            warp = np.eye(3, dtype=np.float32)
            crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
            _, warp = cv2.findTransformECC(a, b, warp, cv2.MOTION_HOMOGRAPHY, crit, mask, 5)
            # warp: souřadnice v ref_crop → souřadnice v kf_w; chceme kf → ref
            Hcorr = np.linalg.inv(warp.astype(np.float64))
            H2 = np.linalg.inv(S) @ np.linalg.inv(T) @ Hcorr @ T @ Hs
            kf_w2 = cv2.warpPerspective(kf_gray, T @ S @ H2, (x1 - x0, y1 - y0), flags=cv2.INTER_AREA)
            ncc1 = _ncc(a, cv2.GaussianBlur(kf_w2, (0, 0), 1.0).astype(np.float32), mask > 0)
            if ncc1 >= ncc0 and np.max(np.abs(Hcorr[:2, 2])) < 25:
                H1 = H2
                ncc0 = ncc1
            if ncc0 < 0.35:
                return None, 0
    except cv2.error:
        pass
    return H1, n_in


def _register_orb(kf_gray, tracker: Tracker, H_hint_small=None, small_scale=1.0, work_width=1400):
    h, w = kf_gray.shape
    s = work_width / w
    small = cv2.resize(kf_gray, (work_width, int(round(h * s))), interpolation=cv2.INTER_AREA)
    kp, des = _detect_grid(_clahe(small), 3000, grid=(6, 4))
    if des is None or len(kp) < 20:
        return None, 0
    ref_des, ref_xy, idx = tracker.des, tracker.kp_xy, None
    if H_hint_small is not None:
        Hh = np.asarray(H_hint_small, np.float64) @ np.diag([small_scale / s, small_scale / s, 1.0])
        corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[small.shape[1], 0]], [[small.shape[1], small.shape[0]]], [[0, small.shape[0]]]]), Hh).reshape(4, 2)
        c = corners.mean(0)
        r = np.max(np.linalg.norm(corners - c, axis=1)) * 1.5
        idx = np.where(np.linalg.norm(ref_xy - c, axis=1) < r)[0]
        if len(idx) > 80:
            ref_des = tracker.des[idx]
        else:
            idx = None
    knn = tracker.matcher.knnMatch(des, ref_des, k=2)
    good = [m[0] for m in knn if len(m) == 2 and m[0].distance < 0.78 * m[1].distance]
    if len(good) < 15:
        return None, 0
    src = np.float32([kp[m.queryIdx].pt for m in good])
    ridx = [m.trainIdx if idx is None else idx[m.trainIdx] for m in good]
    dst = tracker.kp_xy[ridx]
    H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 2.5, maxIters=4000, confidence=0.999)
    if H is None or inl.sum() < 15:
        return None, 0
    # zpřesnění jen na inlierech (metoda nejmenších čtverců)
    m = inl.ravel() > 0
    H2, _ = cv2.findHomography(src[m], dst[m], 0)
    if H2 is not None:
        H = H2
    return H @ np.diag([s, s, 1.0]), int(inl.sum())     # plné rozlišení snímku → px reference


def composite(reference_gray: np.ndarray, ref_dpi: float, paper_mm, keyframes: list, tracker: Tracker | None = None,
              out_dpi: float = 300.0, max_px: int = 7000) -> dict:
    """
    reference_gray: srovnaný přehledový snímek (celý list).
    keyframes: [{"image": ndarray, "H_small": 3×3 (snímek zmenšený → ref trackeru) nebo None, "small_scale": float}]
    Vrací {"image": složený sken (šedotón), "dpi", "coverage": podíl listu pokrytý detaily, "report": [...]}.
    """
    out_dpi = min(out_dpi, max_px / (max(paper_mm) / 25.4))
    ow, oh = int(round(paper_mm[0] / 25.4 * out_dpi)), int(round(paper_mm[1] / 25.4 * out_dpi))
    if tracker is None:
        tracker = Tracker(reference_gray, paper_mm)
    # základ: zvětšený přehled (aby nezůstala díra tam, kde detail chybí); jas papíru se
    # u přehledu i u každého detailu vyrovná na stejnou úroveň (žádné schody jasu na švech)
    win = 6.0 / 25.4 * out_dpi
    base = _flatfield(cv2.resize(reference_gray, (ow, oh), interpolation=cv2.INTER_CUBIC), None, win)
    out = base.copy()
    best_w = np.zeros((oh, ow), np.float32)
    ref_to_out = np.diag([ow / tracker.ref.shape[1], oh / tracker.ref.shape[0], 1.0])
    report = []

    for i, kf in enumerate(keyframes):
        img = to_gray(kf["image"])
        H, n_in = _register_to_ref(img, tracker, kf.get("H_small"), kf.get("small_scale", 1.0))
        if H is None:
            report.append({"index": i, "used": False, "reason": "nepodařilo se napasovat"})
            continue
        Ho = ref_to_out @ H
        h, w = img.shape
        corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), Ho).reshape(4, 2)
        x0, y0 = np.floor(corners.min(0)).astype(int)
        x1, y1 = np.ceil(corners.max(0)).astype(int)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(ow, x1), min(oh, y1)
        if x1 - x0 < 20 or y1 - y0 < 20:
            report.append({"index": i, "used": False, "reason": "mimo list"})
            continue
        T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64) @ Ho
        warped = cv2.warpPerspective(img, T, (x1 - x0, y1 - y0), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        valid = cv2.warpPerspective(np.full((h, w), 255, np.uint8), T, (x1 - x0, y1 - y0), flags=cv2.INTER_NEAREST, borderValue=0)
        valid = cv2.erode(valid, np.ones((5, 5), np.uint8)) > 0       # okraj snímku je po převzorkování ztmavlý
        # váha: vzdálenost od okraje snímku (prolnutí) × ostrost
        wt_small = np.zeros((h // 8, w // 8), np.float32)
        yy, xx = np.mgrid[0:h // 8, 0:w // 8]
        wt_small[:] = np.minimum(np.minimum(xx, w // 8 - 1 - xx), np.minimum(yy, h // 8 - 1 - yy)).astype(np.float32)
        wt_small = np.clip(wt_small / (min(h, w) / 8 * 0.25), 0, 1)
        Ts = T @ np.diag([8.0, 8.0, 1.0])
        wt = cv2.warpPerspective(wt_small, Ts, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=0)
        sh = sharpness(cv2.resize(img, (w // 2, h // 2)))
        wt *= min(1.0, sh / 150.0) * 0.5 + 0.5
        wt[~valid] = 0
        if valid.sum() < 100:
            report.append({"index": i, "used": False, "reason": "mimo list"})
            continue
        # vyrovnání jasu: vinětace, stín a expozice snímku se vydělí odhadem jasu papíru
        warped = _flatfield(warped, valid, win)
        region_w = best_w[y0:y1, x0:x1]
        upd = wt > region_w
        out[y0:y1, x0:x1][upd] = warped[upd]
        region_w[upd] = wt[upd]
        report.append({"index": i, "used": True, "inliers": n_in})

    coverage = float((best_w > 0.05).mean())
    return {"image": out, "dpi": float(out_dpi), "paper_mm": list(paper_mm), "coverage": coverage, "report": report,
            "detail_mask": (best_w > 0.05)}
