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
import time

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
def detect_page(img: np.ndarray, max_side: int = 1000, lens_correction: bool = True) -> dict:
    """
    Najde list papíru. Vrací {"quad": [[x,y]×4] v px vstupu, "confidence": 0..1, "found": bool,
    "lens": odhad zkreslení objektivu z okrajů listu (k1 = 0, když se nepoužije)}.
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
    quad, edge_pts = refine_edges_fullres(gray, q / s, return_points=True)
    lens = {"k1": 0.0, "applied": False}
    if lens_correction and edge_pts is not None and all(len(p) >= 20 for p in edge_pts):
        lens = estimate_lens_k1(edge_pts, gray.shape)
        if lens["applied"]:
            cc, RR = np.array(lens["c"]), lens["R"]
            qu = _quad_from_edges([lens_undistort(p, lens["k1"], cc, RR) for p in edge_pts])
            if qu is not None:
                quad = lens_distort(qu, lens["k1"], cc, RR)   # rohy na fotce (průsečík prohnutých stran)
            else:
                lens = {"k1": 0.0, "applied": False}
    # list uříznutý okrajem fotky: rohy leží na okraji → srovnání podle formátu papíru by bylo zkreslené
    m = 0.004 * max(H, W)
    partial = bool(np.sum((quad[:, 0] < m) | (quad[:, 1] < m) | (quad[:, 0] > W - 1 - m) | (quad[:, 1] > H - 1 - m)) >= 1)
    return {"quad": quad.tolist(), "confidence": float(min(1.0, best_score * 1.5)), "found": True, "partial": partial,
            "lens": lens}


def refine_edges_fullres(gray: np.ndarray, quad: np.ndarray, n_samples: int = 80, return_points: bool = False):
    """
    Zpřesní rohy v plném rozlišení: podél každé strany najde v kolmém profilu
    nejstrmější přechod papír/podklad (subpixelově), proloží přímku a spočte průsečíky.
    return_points: vrátí i body okrajů [(N,2)×4] (pro odhad zkreslení objektivu) a šířky přechodů
    """
    quad = np.asarray(quad, np.float64)
    g = cv2.GaussianBlur(gray, (0, 0), 1.2).astype(np.float32)
    H, W = g.shape
    center = quad.mean(0)
    diag = np.linalg.norm(quad[2] - quad[0])
    R = max(6.0, 0.012 * diag)
    lines = []
    edge_pts = []
    fail = (quad, None) if return_points else quad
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
            return fail
        pts = np.array(pts, np.float32)
        line = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        # druhé kolo bez odlehlých bodů
        vx, vy, x0, y0 = line
        dist = np.abs((pts[:, 0] - x0) * vy - (pts[:, 1] - y0) * vx)
        # pro odhad zkreslení se zahodí jen hrubé chyby (prohnutí strany je u zkreslení skutečné)
        edge_pts.append(pts[dist < max(4.0, 4 * np.median(dist) + 1.0)].astype(np.float64))
        keep = pts[dist < max(1.5, np.percentile(dist, 80))]
        if len(keep) >= 8:
            line = cv2.fitLine(keep, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        lines.append(tuple(line))
    out = []
    for i in range(4):
        p = _line_intersection(lines[(i - 1) % 4], lines[i])
        if p is None:
            return fail
        out.append(p)
    out = np.array(out)
    if np.max(np.linalg.norm(out - quad, axis=1)) > 3 * R:
        return fail
    return (out, edge_pts) if return_points else out


# ---------------------------------------------------------------- zkreslení objektivu
# Model s jedním koeficientem (radiální, střed = střed fotky):
#   bod na fotce  x_d = c + (x_u − c)·(1 + k1·r²),  r = |x_u − c| / (polovina úhlopříčky fotky)
# k1 < 0 soudkovitost, k1 > 0 poduškovitost. Telefony zkreslení hlavního fotoaparátu většinou
# opraví už v ISP, zbytek (~0,1–1 % v rohu) ale u A3 dělá prohnutí stran o 1–3 mm. Odhaduje se
# z rovných okrajů listu: k1 je takové, aby po opravě ležely body každé strany na přímce.
def lens_distort(pts, k1, c, R):
    """bez zkreslení → na fotce"""
    p = np.asarray(pts, np.float64)
    d = (p - c) / R
    return c + (p - c) * (1.0 + k1 * (d ** 2).sum(-1, keepdims=True))


def lens_undistort(pts, k1, c, R, iters=8):
    """na fotce → bez zkreslení (pevný bod, pro |k1| ≤ 0,1 konverguje za pár kroků)"""
    p = np.asarray(pts, np.float64)
    u = p.copy()
    for _ in range(iters):
        d = (u - c) / R
        u = c + (p - c) / (1.0 + k1 * (d ** 2).sum(-1, keepdims=True))
    return u


def _line_rms(pts):
    """RMS kolmých odchylek bodů od nejlépe proložené přímky (px)"""
    q = pts - pts.mean(0)
    s = np.linalg.svd(q, compute_uv=False)
    return float(s[-1] / math.sqrt(max(1, len(pts))))


def estimate_lens_k1(edge_pts, shape, k_max=0.08):
    """
    Odhad k1 z bodů 4 okrajů listu. Vrací {"k1", "rms0", "rms1", "edges_better", "applied"}.
    Použije se jen tehdy, když oprava narovná okraje výrazně a konzistentně (≥ 3 strany ze 4) –
    zvlněný nebo natržený okraj papíru (jen jedna strana prohnutá) zkreslení objektivu nepředstírá.
    """
    H, W = shape[:2]
    c = np.array([W / 2.0, H / 2.0])
    R = math.hypot(W, H) / 2.0

    def per_edge(k):
        return [_line_rms(lens_undistort(p, k, c, R)) for p in edge_pts]

    def cost(k):
        return float(sum(r ** 2 * len(p) for r, p in zip(per_edge(k), edge_pts)))

    ks = np.linspace(-k_max, k_max, 33)
    cs = [cost(k) for k in ks]
    i = int(np.argmin(cs))
    a, b = ks[max(0, i - 1)], ks[min(len(ks) - 1, i + 1)]
    g = (math.sqrt(5) - 1) / 2
    x1, x2 = b - g * (b - a), a + g * (b - a)
    f1, f2 = cost(x1), cost(x2)
    for _ in range(30):                        # zlatý řez
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = b - g * (b - a); f1 = cost(x1)
        else:
            a, x1, f1 = x1, x2, f2
            x2 = a + g * (b - a); f2 = cost(x2)
    k = float((a + b) / 2)
    e0, e1 = per_edge(0.0), per_edge(k)
    n = sum(len(p) for p in edge_pts)
    rms0 = math.sqrt(sum(r ** 2 * len(p) for r, p in zip(e0, edge_pts)) / n)
    rms1 = math.sqrt(sum(r ** 2 * len(p) for r, p in zip(e1, edge_pts)) / n)
    better = int(sum(1 for r0, r1 in zip(e0, e1) if r1 < 0.8 * r0 or r0 < 0.4))
    applied = bool(rms0 > 0.5 and rms1 < 0.6 * rms0 and better >= 3 and abs(k) < 0.98 * k_max)
    return {"k1": round(k, 5) if applied else 0.0, "k1_fit": round(k, 5), "rms0": round(rms0, 2), "rms1": round(rms1, 2),
            "edges_better": better, "applied": applied, "c": c.tolist(), "R": R}


def _quad_from_edges(edge_pts):
    lines = [tuple(cv2.fitLine(p.astype(np.float32), cv2.DIST_L2, 0, 0.01, 0.01).ravel()) for p in edge_pts]
    out = []
    for i in range(4):
        p = _line_intersection(lines[(i - 1) % 4], lines[i])
        if p is None:
            return None
        out.append(p)
    return np.array(out)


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
            max_dpi: float = 400.0, max_px: int = 7000, lens: dict | None = None) -> dict:
    """
    Srovná list do pravoúhlého obrázku v měřítku papíru.
    lens: odhad zkreslení objektivu z detect_page (k1 ≠ 0 → srovnání i s opravou zkreslení;
    quad zůstává v souřadnicích fotky).
    Vrací {"image": ndarray (šedotón), "dpi": float, "paper_mm": [w, h]}.
    """
    k1 = float(lens.get("k1", 0.0)) if lens else 0.0
    gray = to_gray(img)
    q = np.asarray(quad, np.float64)
    if k1:
        H0, W0 = gray.shape
        c = np.array(lens.get("c") or [W0 / 2.0, H0 / 2.0], np.float64)
        R = float(lens.get("R") or math.hypot(W0, H0) / 2.0)
        q = lens_undistort(q, k1, c, R)
    pw, ph, wq, hq = paper_size_for(q, paper, custom_mm)
    native_dpi = min(wq / pw, hq / ph) * 25.4
    if dpi is None:
        dpi = min(max_dpi, native_dpi * 1.15)      # mírné převzorkování – nepřidá detail, ale nic neztratí
    dpi = min(dpi, max_px / (max(pw, ph) / 25.4))
    ow, oh = int(round(pw / 25.4 * dpi)), int(round(ph / 25.4 * dpi))
    src = np.asarray(q, np.float32)
    dst = np.float32([[0, 0], [ow - 1, 0], [ow - 1, oh - 1], [0, oh - 1]])
    M = cv2.getPerspectiveTransform(src, dst)
    if not k1:
        out = cv2.warpPerspective(gray, M, (ow, oh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    else:
        # výstup → (homografie) bez zkreslení → (model objektivu) fotka; po pásech (paměť v Pyodide)
        Mi = np.linalg.inv(M)
        out = np.empty((oh, ow), np.uint8)
        xs = np.arange(ow, dtype=np.float64)
        step = max(16, int(2_000_000 // max(1, ow)))
        for y0 in range(0, oh, step):
            y1 = min(oh, y0 + step)
            yy = np.repeat(np.arange(y0, y1, dtype=np.float64)[:, None], ow, 1)
            xx = np.repeat(xs[None, :], y1 - y0, 0)
            den = Mi[2, 0] * xx + Mi[2, 1] * yy + Mi[2, 2]
            ux = (Mi[0, 0] * xx + Mi[0, 1] * yy + Mi[0, 2]) / den
            uy = (Mi[1, 0] * xx + Mi[1, 1] * yy + Mi[1, 2]) / den
            dx, dy = (ux - c[0]) / R, (uy - c[1]) / R
            f = 1.0 + k1 * (dx * dx + dy * dy)
            mx = (c[0] + (ux - c[0]) * f).astype(np.float32)
            my = (c[1] + (uy - c[1]) * f).astype(np.float32)
            out[y0:y1] = cv2.remap(gray, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return {"image": out, "dpi": float(dpi), "native_dpi": float(native_dpi), "paper_mm": [pw, ph], "M": M, "lens_k1": k1}


# ---------------------------------------------------------------- kvalita snímku
def normalize_contrast(gray: np.ndarray, win: int | None = None) -> np.ndarray:
    """
    Vyrovná osvětlení a roztáhne kontrast kresby: obraz se vydělí odhadem jasu papíru
    (lokální maximum + vyhlazení), „inkoust“ = 1 − obraz/papír se zesílí tak, aby
    nejtmavší čáry byly skoro černé. Slabá tužka na zažloutlém papíře ve stínu tak
    vypadá jako kontrastní kresba – na tom stojí detekce kresby, ostrost i hledání bodů.
    """
    h, w = gray.shape
    if win is None:
        win = max(15, int(min(h, w) / 25))
    f = 4 if min(h, w) >= 200 else 1
    sm = cv2.resize(gray, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA) if f > 1 else gray
    k = max(3, (win // f) | 1)
    bg = cv2.dilate(sm, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.blur(bg, (k, k))
    if f > 1:
        bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    g = cv2.GaussianBlur(gray, (0, 0), 0.7) if min(h, w) >= 200 else gray     # šum snímače
    bgf = bg.astype(np.float32)
    ink = 1.0 - g.astype(np.float32) / np.maximum(bgf, 8.0)
    # statistiky jen z papíru: stůl/okolí listu je tmavší a zesílení by určil on (tužka by zmizela)
    paper = (bgf > 0.45 * float(np.percentile(bgf[::4, ::4], 90)))[::3, ::3]
    sample = ink[::3, ::3][paper]
    if sample.size < 100:
        sample = ink[::3, ::3].ravel()
    # práh šumu papíru: medián + 3σ (σ z dolní poloviny rozdělení, kde je jen papír)
    p16, p50 = np.percentile(sample, (16, 50))
    floor = p50 + 3.0 * max(0.004, p50 - p16)
    ink -= floor
    np.clip(ink, 0, 1, out=ink)
    top = float(np.percentile(np.clip(sample - floor, 0, 0.6), 99.7))
    gain = 230.0 / max(0.08, top)               # prázdný papír: zbytek šumu se nezesílí do „kresby“
    return np.clip(255.0 - ink * gain, 0, 255).astype(np.uint8)


def sharpness(gray: np.ndarray) -> float:
    """rozptyl Laplaciánu – vyšší = ostřejší (závisí ale i na množství kresby)"""
    return float(cv2.Laplacian(gray, cv2.CV_32F, ksize=3).var())


def content_amount(gray: np.ndarray) -> float:
    """podíl pixelů se silnou hranou – kolik kresby je v záběru (0..1); vstup s vyrovnaným kontrastem"""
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


LINE_S0_MM = 0.25          # vlastní „šířka“ (σ) nejtenčích čar tužkou vč. pixelu – odečte se od změřené


def line_blur(gray: np.ndarray, ppmm: float, pct: float = 99.5, quant: float = 0.5) -> dict:
    """
    Rozmazání podle šířky čar (prostor měřítek): odezva druhé derivace ve směru θ normovaná σ²
    má u čáry s gaussovským profilem šířky s maximum při σ = s·√2. Měří se ve 4 směrech
    (rozmazání pohybem je směrové) na nejsilnějších čarách výřezu; od změřené šířky se odečte
    vlastní šířka tenké čáry (LINE_S0_MM). Výřez se předem zmenší na ~10 px/mm.
    Vrací {"s_mm": [4 směry], "blur_mm": nejhorší směr, "blur_med_mm", "aniso": max/min}; prázdné → blur_mm = nan.
    """
    g = gray
    f = 1.0
    if ppmm > 10.5:
        f = 10.0 / ppmm
        g = cv2.resize(g, (max(8, int(g.shape[1] * f)), max(8, int(g.shape[0] * f))), interpolation=cv2.INTER_AREA)
    pm = ppmm * f
    ink = 255.0 - g.astype(np.float32)
    scales = 0.6 * 2.0 ** (np.arange(0, 18) / 4.0)
    ks = {0: np.array([[1, -2, 1]], np.float32), 90: np.array([[1], [-2], [1]], np.float32),
          45: np.array([[1, 0, 0], [0, -2, 0], [0, 0, 1]], np.float32) / 2,
          135: np.array([[0, 0, 1], [0, -2, 0], [1, 0, 0]], np.float32) / 2}
    blurred = [cv2.GaussianBlur(ink, (0, 0), s) for s in scales]
    ls = np.log(scales)
    s_mm = []
    for k in ks.values():
        R = np.stack([s * s * np.maximum(-cv2.filter2D(b, -1, k), 0) for s, b in zip(scales, blurred)])
        Rm = R.max(0)
        thr = float(np.percentile(Rm, pct))
        if thr < 4.0 * float(np.median(Rm)) + 0.5:
            continue
        m = Rm >= thr
        Rv = R[:, m]
        i = np.clip(Rv.argmax(0), 1, len(scales) - 2)
        cols = np.arange(Rv.shape[1])
        a, b, c = Rv[i - 1, cols], Rv[i, cols], Rv[i + 1, cols]
        d = a - 2 * b + c
        off = np.clip(np.where(np.abs(d) > 1e-6, 0.5 * (a - c) / np.where(np.abs(d) > 1e-6, d, 1), 0), -0.5, 0.5)
        sel = float(np.exp(np.quantile(ls[i] + off * (ls[1] - ls[0]), quant)))
        s_mm.append(sel / math.sqrt(2) / pm)
    if len(s_mm) < 2:
        return {"s_mm": s_mm, "blur_mm": float("nan"), "blur_med_mm": float("nan"), "aniso": float("nan")}
    bl = [math.sqrt(max(s * s - LINE_S0_MM ** 2, 0.0)) for s in s_mm]
    return {"s_mm": [round(s, 3) for s in s_mm], "blur_mm": float(max(bl)), "blur_med_mm": float(np.median(bl)),
            "aniso": float(max(s_mm) / max(min(s_mm), 1e-6))}


def _cz(v, n=2):
    """číslo s desetinnou čárkou"""
    return f"{v:.{n}f}".replace(".", ",")


# hranice kvality fotky (ověřeno na syntetických datech, viz docs/vyvoj/2026-12-09_22_sken-nejlepsi.md)
Q_MIN_DPI = 150.0          # pod tím se 0,25 mm čára rozpadá do 1–2 px
Q_WARN_BLUR_MM = 0.18      # σ rozmazání v mm papíru (po odečtení vlastní šířky čáry)
Q_BAD_BLUR_MM = 0.28
Q_BAD_DPI = 100.0
Q_LIGHT_RATIO = 0.30       # nejtmavší / nejsvětlejší místo papíru (stín do ~65 % vyrovnání zvládne bez ztráty přesnosti)
Q_GLARE_FRAC = 0.004       # podíl přepálených pixelů papíru


def photo_quality(gray: np.ndarray, quad, paper: str = "A3", lens: dict | None = None, partial: bool = False) -> dict:
    """
    Kontrola fotky listu před srovnáním: rozlišení (DPI v nejhorším místě), rozmazání v 9 místech
    listu (σ v mm papíru), nerovnoměrné světlo / stín, odlesky, šikmý pohled. Vrací čísla a seznam
    problémů česky ("issues": [{"level": "bad"|"warn", "text": …}]) – appka podle nich nabídne
    vyfotit znovu.
    """
    t0 = time.perf_counter()
    gray = to_gray(gray)
    Hh, Ww = gray.shape
    q = np.asarray(quad, np.float64)
    if lens and lens.get("k1"):
        qu = lens_undistort(q, lens["k1"], np.array(lens["c"]), lens["R"])
    else:
        qu = q
    pw, ph, wq, hq = paper_size_for(qu, paper)
    Hm = cv2.getPerspectiveTransform(np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]]), np.asarray(qu, np.float32))

    def local_ppmm(u, v):
        p = np.float32([[[u, v]], [[u + 1, v]], [[u, v + 1]]])
        r = cv2.perspectiveTransform(p, Hm).reshape(3, 2)
        return math.sqrt(abs(np.cross(r[1] - r[0], r[2] - r[0])))

    dpis = [local_ppmm(fx * pw, fy * ph) * 25.4 for fy in (0.03, 0.5, 0.97) for fx in (0.03, 0.5, 0.97)]
    blur = []
    for fx, fy in ((0.5, 0.5), (0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)):
        u, v = fx * pw, fy * ph
        ppmm = local_ppmm(u, v)
        cx, cy = cv2.perspectiveTransform(np.float32([[[u, v]]]), Hm).ravel()
        r = int(20 * ppmm)                                 # výřez ~40 mm
        x0, y0, x1, y1 = max(0, int(cx) - r), max(0, int(cy) - r), min(Ww, int(cx) + r), min(Hh, int(cy) + r)
        if x1 - x0 < 40 or y1 - y0 < 40:
            continue
        b = line_blur(gray[y0:y1, x0:x1], ppmm)
        if not math.isnan(b["blur_mm"]):
            blur.append((b["blur_mm"], b["blur_med_mm"], fx, fy, b["aniso"]))
    # světlo: jas papíru (lokální maximum potlačí kresbu) uvnitř listu
    f = max(1, int(max(Hh, Ww) / 800))
    sm = cv2.resize(gray, (Ww // f, Hh // f), interpolation=cv2.INTER_AREA)
    mask = np.zeros(sm.shape, np.uint8)
    cv2.fillConvexPoly(mask, (q / f).astype(np.int32), 1)
    mask = cv2.erode(mask, np.ones((15, 15), np.uint8)) > 0
    bg = cv2.dilate(sm, np.ones((9, 9), np.uint8))
    out = {"dpi_min": round(min(dpis)), "dpi_max": round(max(dpis)), "blur_mm": None, "blur_med_mm": None,
           "light_ratio": None, "paper_level": None, "glare": 0.0, "lens_k1": float(lens.get("k1", 0.0)) if lens else 0.0}
    if mask.sum() > 200:
        p5, p50, p95 = np.percentile(bg[mask], (5, 50, 95))
        out["light_ratio"] = round(float(p5 / max(p95, 1.0)), 2)
        out["paper_level"] = int(p50)
        full_mask = cv2.resize(mask.astype(np.uint8), (Ww, Hh), interpolation=cv2.INTER_NEAREST) > 0
        out["glare"] = round(float((gray[::2, ::2][full_mask[::2, ::2]] >= 252).mean()), 4)
    if blur:
        worst = max(blur, key=lambda b: b[0])
        out["blur_mm"] = round(float(np.median([b[0] for b in blur])), 3)       # typické místo listu (nejhorší směr)
        out["blur_worst_mm"] = round(worst[0], 3)                               # nejhorší místo (hloubka ostrosti)
        out["blur_med_mm"] = round(float(np.median([b[1] for b in blur])), 3)
        out["blur_where"] = [round(worst[2], 1), round(worst[3], 1)]
        out["motion"] = round(float(np.median([b[4] for b in blur])), 2)     # >1,35 → rozmazání pohybem
    iss = []
    if partial:
        # rohy mimo fotku → měřítko (DPI, mm rozmazání) je odhad z uříznutého listu; hlásí se jen to podstatné
        iss.append({"level": "bad", "text": "List není celý v záběru – musí být vidět všechny 4 rohy, jinak bude sken zkreslený."})
        out["issues"], out["ok"], out["ms"] = iss, False, int((time.perf_counter() - t0) * 1000)
        return out
    if out["dpi_min"] < Q_MIN_DPI:
        iss.append({"level": "bad" if out["dpi_min"] < Q_BAD_DPI else "warn", "text": f"Nízké rozlišení: {out['dpi_min']} DPI v nejhorším místě (potřeba ≥ {Q_MIN_DPI:.0f}). "
                                             "Přibližte telefon, nebo použijte Detailní sken z více fotek."})
    if out["blur_mm"] is not None:
        if out["blur_mm"] > Q_BAD_BLUR_MM:
            iss.append({"level": "bad", "text": f"Rozmazané: {_cz(out['blur_mm'], 2)} mm (ostré je < {_cz(Q_WARN_BLUR_MM, 2)} mm). "
                                                "Vyfoťte znovu – držte telefon klidně, ťukněte na kresbu pro zaostření."})
        elif out["blur_mm"] > Q_WARN_BLUR_MM:
            iss.append({"level": "warn", "text": f"Mírně rozmazané: {_cz(out['blur_mm'], 2)} mm. Ostřejší fotka zlepší přesnost."})
        if out["blur_mm"] > Q_WARN_BLUR_MM and out.get("motion", 1) > 1.35:
            iss[-1]["text"] += " Rozmazání je směrové – telefon se při focení pohnul (opřete lokty, držte 1 s po cvaknutí)."
    if out["light_ratio"] is not None and out["light_ratio"] < Q_LIGHT_RATIO:
        iss.append({"level": "warn", "text": f"Nerovnoměrné světlo nebo stín (nejtmavší místo {round(out['light_ratio'] * 100)} % nejsvětlejšího). "
                                             "Svítí-li lampa z boku, otočte list nebo stoupněte, aby stín telefonu nepadal na výkres."})
    if out["paper_level"] is not None and out["paper_level"] < 90:
        iss.append({"level": "warn", "text": "Málo světla – rozsviťte, jinak fotka šumí."})
    if out["glare"] > Q_GLARE_FRAC:
        iss.append({"level": "warn", "text": f"Odlesk ({_cz(out['glare'] * 100, 1)} % papíru přepáleno). Nefoťte s bleskem a nakloňte světlo – lesklá tužka v odlesku mizí."})
    if max(dpis) > 1.6 * min(dpis):
        iss.append({"level": "warn", "text": "Fotka je hodně šikmo – vzdálená část listu má o "
                                             f"{round((1 - min(dpis) / max(dpis)) * 100)} % menší rozlišení. Držte telefon kolmo nad středem listu."})
    out["issues"] = iss
    out["ok"] = not any(i["level"] == "bad" for i in iss)
    out["ms"] = int((time.perf_counter() - t0) * 1000)
    return out


def part_quality(gray: np.ndarray, ppmm: float) -> dict:
    """kontrola ostrosti fotky části listu (Detailní sken z více fotek); ppmm = px fotky na mm papíru"""
    gray = to_gray(gray)
    h, w = gray.shape
    r = int(20 * ppmm)
    blur = []
    for fx, fy in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)):
        cx, cy = int(fx * w), int(fy * h)
        x0, y0, x1, y1 = max(0, cx - r), max(0, cy - r), min(w, cx + r), min(h, cy + r)
        b = line_blur(gray[y0:y1, x0:x1], ppmm)
        if not math.isnan(b["blur_mm"]):
            blur.append((b["blur_mm"], b["aniso"]))
    out = {"blur_mm": None, "motion": None, "issues": []}
    if blur:
        out["blur_mm"] = round(float(np.median([b[0] for b in blur])), 3)
        out["motion"] = round(float(np.median([b[1] for b in blur])), 2)
        if out["blur_mm"] > Q_BAD_BLUR_MM:
            out["issues"].append({"level": "bad", "text": f"rozmazané {_cz(out['blur_mm'], 2)} mm – vyfoťte znovu"})
        elif out["blur_mm"] > Q_WARN_BLUR_MM:
            out["issues"].append({"level": "warn", "text": f"mírně rozmazané {_cz(out['blur_mm'], 2)} mm"})
    out["ok"] = not any(i["level"] == "bad" for i in out["issues"])
    return out


def _clahe(gray):
    return cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)


def _orb(n):
    return cv2.ORB_create(nfeatures=n, scaleFactor=1.2, nlevels=8, edgeThreshold=15, patchSize=31, fastThreshold=8)


def _sift(n):
    return cv2.SIFT_create(nfeatures=n, contrastThreshold=0.02)


def _bucket(kps, shape, n_total, grid):
    """rovnoměrné rozložení bodů po ploše (jinak by se nahromadily jen u textů)"""
    h, w = shape
    per = max(1, n_total // (grid[0] * grid[1]))
    cells = {}
    for k in kps:
        c = (min(grid[1] - 1, int(k.pt[1] * grid[1] / h)), min(grid[0] - 1, int(k.pt[0] * grid[0] / w)))
        cells.setdefault(c, []).append(k)
    out = []
    for lst in cells.values():
        lst.sort(key=lambda p: -p.response)
        out.extend(lst[:per])
    return out


def _detect_grid(gray, n_total, grid=(6, 4)):
    """ORB body rozložené po mřížce (jedna detekce, pak výběr nejsilnějších v každé buňce)"""
    kps = _orb(n_total * 4).detect(gray, None)
    kps = _bucket(kps, gray.shape, n_total, grid)
    kps, des = _orb(n_total).compute(gray, kps)
    return kps, des


def _detect_sift(gray, n_total, grid=(6, 4)):
    kps = _sift(n_total * 3).detect(gray, None)
    kps = _bucket(kps, gray.shape, n_total, grid)
    kps, des = _sift(n_total).compute(gray, kps)
    return kps, des


# ---------------------------------------------------------------- sledování polohy při průjezdu
class Tracker:
    """
    Referencí je srovnaný přehledový snímek listu. Každý snímek z kamery se na něj
    lícuje (ORB + RANSAC homografie) → víme, kterou část listu kamera vidí.
    Snímky i reference mají vyrovnaný kontrast (normalize_contrast) – slabá tužka.
    """

    def __init__(self, reference_gray: np.ndarray, paper_mm, ref_width: int = 1600, n_features: int = 5000):
        h, w = reference_gray.shape
        self.ref_full = reference_gray
        self.ref_scale = ref_width / w
        self.ref = cv2.resize(reference_gray, (ref_width, int(round(h * self.ref_scale))),
                              interpolation=cv2.INTER_AREA if ref_width < w else cv2.INTER_CUBIC)
        self.ref_n = normalize_contrast(self.ref)
        self.paper_mm = paper_mm
        self.px_per_mm = self.ref.shape[1] / paper_mm[0]
        self.kp, self.des = _detect_grid(self.ref_n, n_features, grid=(8, 6))
        self.kp_xy = np.array([k.pt for k in self.kp], np.float32) if self.kp else np.zeros((0, 2), np.float32)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self._sift = None
        self._hi = {}
        self.last = None             # (čas, střed v mm)
        self.coverage = np.zeros((30, 42), np.float32)   # mřížka pokrytí listu (cca 1 cm)
        self.sharp_hist = []

    def sift_ref(self):
        """SIFT body reference (pomalejší, ale nezávislé na měřítku) – pro fotky bez nápovědy polohy"""
        if self._sift is None:
            kp, des = _detect_sift(self.ref_n, 6000, grid=(8, 6))
            xy = np.array([k.pt for k in kp], np.float32) if kp else np.zeros((0, 2), np.float32)
            self._sift = (xy, des)
        return self._sift

    def ref_hi(self, up: float) -> np.ndarray:
        """reference v up× rozlišení (z plného přehledu, je-li k dispozici) s vyrovnaným kontrastem"""
        key = round(up, 3)
        if key not in self._hi:
            W, H = int(round(self.ref.shape[1] * up)), int(round(self.ref.shape[0] * up))
            src = self.ref_full
            interp = cv2.INTER_AREA if src.shape[1] > W else cv2.INTER_CUBIC
            self._hi = {key: normalize_contrast(cv2.resize(src, (W, H), interpolation=interp))}
        return self._hi[key]

    def locate(self, frame_gray: np.ndarray, t: float, prior_H: np.ndarray | None = None) -> dict:
        """
        frame_gray: zmenšený snímek z kamery (např. 640 px na šířku).
        Vrací polohu snímku na listu, rychlost (mm/s), ostrost, doporučení a diagnostiku (počty bodů, časy).
        """
        t0 = time.perf_counter()
        fh, fw = frame_gray.shape
        fn = normalize_contrast(frame_gray)
        content = content_amount(fn)
        sh = edge_sharpness(fn)
        if not math.isnan(sh) and content > 0.02:      # řídká kresba dává zkreslenou ostrost
            self.sharp_hist = (self.sharp_hist + [sh])[-40:]
        sharp_ref = max(np.percentile(self.sharp_hist, 75), 1e-6) if len(self.sharp_hist) >= 3 else (sh if not math.isnan(sh) else 1.0)
        sharp_rel = 1.0 if math.isnan(sh) else float(min(1.5, sh / sharp_ref))
        res = {"ok": False, "sharpness": sh, "sharp_rel": sharp_rel, "content": content, "advice": "", "level": "warn",
               "H": None, "n_kp": 0, "n_good": 0, "inliers": 0, "ms_prep": 0, "ms_match": 0}
        t1 = time.perf_counter()
        res["ms_prep"] = int((t1 - t0) * 1000)
        if content < 0.005:
            res["advice"] = "Prázdný papír – najeďte na kresbu"
            res["level"] = "info"
            res["why"] = "blank"
            return res
        kp, des = _detect_grid(fn, 1500, grid=(4, 3))
        res["n_kp"] = len(kp)
        if des is None or len(kp) < 15 or self.des is None:
            res["advice"] = "Málo kresby v záběru – oddalte telefon"
            res["why"] = "few_kp"
            return res
        ref_des, ref_xy = self.des, self.kp_xy
        idx = None
        if prior_H is not None:
            # hledáme jen kolem očekávané polohy → rychlejší a spolehlivější
            corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[fw, 0]], [[fw, fh]], [[0, fh]]]), prior_H).reshape(4, 2)
            c = corners.mean(0)
            r = np.max(np.linalg.norm(corners - c, axis=1)) * 1.8
            idx = np.where(np.linalg.norm(ref_xy - c, axis=1) < r)[0]
            if len(idx) > 60:
                ref_des = self.des[idx]
            else:
                idx = None
        H, n_in, n_good = self._match(kp, des, ref_des, idx)
        if H is None and idx is not None:            # s nápovědou nevyšlo → celý list
            H, n_in, n_good = self._match(kp, des, self.des, None)
        res["n_good"], res["inliers"] = n_good, n_in
        res["ms_match"] = int((time.perf_counter() - t1) * 1000)
        if H is None:
            res["advice"] = "Ztráta polohy – oddalte telefon nebo zpomalte"
            res["why"] = "no_match"
            return res
        corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[fw, 0]], [[fw, fh]], [[0, fh]]]), H).reshape(4, 2)
        area = cv2.contourArea(corners)
        mm = corners / self.px_per_mm
        center = mm.mean(0)
        frac_sheet = (area / self.px_per_mm ** 2) / (self.paper_mm[0] * self.paper_mm[1])
        if (not cv2.isContourConvex(corners) or area <= 0 or frac_sheet > 1.2 or frac_sheet < 0.005
                or np.any(center < -20) or center[0] > self.paper_mm[0] + 20 or center[1] > self.paper_mm[1] + 20):
            res["advice"] = "Ztráta polohy – oddalte telefon nebo zpomalte"
            res["why"] = "bad_geometry"
            return res

        foot_w = (np.linalg.norm(mm[1] - mm[0]) + np.linalg.norm(mm[2] - mm[3])) / 2
        speed = 0.0
        if self.last is not None and t > self.last[0]:
            speed = float(np.linalg.norm(center - self.last[1]) / (t - self.last[0]))
        self.last = (t, center)
        rel_speed = speed / max(foot_w, 1.0)          # šířek záběru za sekundu

        advice, level = "Dobře – pokračujte", "ok"
        if frac_sheet > 0.45:
            advice, level = "Přibližte telefon k výkresu", "warn"
        elif frac_sheet < 0.04:
            advice, level = "Oddalte telefon", "warn"
        if rel_speed > 0.6:
            advice, level = "Zpomalte!", "bad"
        elif rel_speed > 0.35:
            advice, level = "Trochu pomaleji", "warn"
        if res["sharp_rel"] < 0.7:
            advice, level = "Rozmazané – držte telefon klidně", "bad"

        # pokrytí listu
        gh, gw = self.coverage.shape
        poly = (mm / np.array([self.paper_mm[0] / gw, self.paper_mm[1] / gh])).astype(np.int32)
        cov = np.zeros_like(self.coverage, np.uint8)
        cv2.fillConvexPoly(cov, poly, 1)
        new_frac = float(((cov > 0) & (self.coverage < 0.5)).sum() / max(1, cov.sum()))

        res.update({
            "ok": True, "H": H.tolist(), "corners_mm": mm.tolist(), "center_mm": center.tolist(),
            "footprint_mm": float(foot_w), "speed_mm_s": speed, "rel_speed": float(rel_speed),
            "frac_sheet": float(frac_sheet), "new_area": new_frac, "advice": advice, "level": level,
        })
        return res

    def _match(self, kp, des, ref_des, idx, ratio=0.82):
        knn = self.matcher.knnMatch(des, ref_des, k=2)
        good = [m[0] for m in knn if len(m) == 2 and m[0].distance < ratio * m[1].distance]
        if len(good) < 12:
            return None, 0, len(good)
        src = np.float32([kp[m.queryIdx].pt for m in good])
        ridx = [m.trainIdx if idx is None else idx[m.trainIdx] for m in good]
        dst = self.kp_xy[ridx]
        H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0, maxIters=2000, confidence=0.995)
        if H is None:
            return None, 0, len(good)
        n_in = int(inl.sum())
        if n_in < 12 or n_in < 0.15 * len(good):
            return None, n_in, len(good)
        return H, n_in, len(good)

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
        g = cv2.resize(self.ref_n, (gw * 8, gh * 8), interpolation=cv2.INTER_AREA)
        ink = (g < 150).astype(np.float32)
        cell = cv2.resize(ink, (gw, gh), interpolation=cv2.INTER_AREA)
        return cell > 0.01

    def should_capture(self, loc: dict, min_new: float = 0.3, motion: float | None = None) -> bool:
        """motion: rychlost změřená v prohlížeči (šířek záběru za s) – přesnější než rozdíl dvou poloh"""
        sp = loc.get("rel_speed", 9) if motion is None else motion
        return bool(loc.get("ok") and loc.get("sharp_rel", 0) >= 0.8 and sp < 0.35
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


def hint_from_rect(rect_mm, img_shape, tracker: "Tracker"):
    """přibližná homografie fotka → ref z plánované oblasti listu [x0, y0, x1, y1] mm (bez natočení)"""
    h, w = img_shape
    x0, y0, x1, y1 = [float(v) * tracker.px_per_mm for v in rect_mm]
    s = math.sqrt(((x1 - x0) * (y1 - y0)) / (w * h))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return np.array([[s, 0, cx - s * w / 2], [0, s, cy - s * h / 2], [0, 0, 1]], np.float64)


def _register_to_ref(kf_gray, tracker: Tracker, H_hint_small=None, small_scale=1.0, work_width=None, stats=None,
                     hint_rect_mm=None):
    """
    Přesná homografie detailní snímek (plné rozlišení) → reference trackeru.
    Kandidáti postupně, první ověřený vyhrává:
      a) ORB na snímku zmenšeném na měřítko reference kolem nápovědy polohy (průjezd / plán fotek)
      b) SIFT (nezávislý na měřítku) v oblasti nápovědy, pak zpřesnění ORB
      c) SIFT po celém listu, pak ORB
    Každý kandidát se zpřesní intenzitním lícováním (ECC) na 2× rozlišení reference a ověří
    korelací obsahu – špatně napasovaný snímek se nepoužije.
    stats: volitelný dict, doplní se diagnostika (metoda, body, korelace, čas)
    hint_rect_mm: přibližná oblast listu na fotce (z navádění) – hledá se jen kolem ní
    """
    t0 = time.perf_counter()
    st = stats if stats is not None else {}
    h, w = kf_gray.shape
    kf_n = normalize_contrast(kf_gray)

    def ww_for(Hfull):
        ratio = _footprint_scale(Hfull, w, h)        # px reference / px snímku
        return int(np.clip(w * ratio * 1.3, 500, 1600))

    def candidates():
        region = None
        if H_hint_small is not None:
            Hh_full = np.asarray(H_hint_small, np.float64) @ np.diag([small_scale, small_scale, 1.0])
            yield "orb", _register_orb(kf_n, tracker, H_hint_small, small_scale, work_width or ww_for(Hh_full))
        elif hint_rect_mm is not None:
            Hr = hint_from_rect(hint_rect_mm, (h, w), tracker)
            cr = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), Hr).reshape(4, 2)
            region = (cr.mean(0), float(np.max(np.linalg.norm(cr - cr.mean(0), axis=1))) * 1.6)
            yield "orb-plán", _register_orb(kf_n, tracker, Hr, 1.0, ww_for(Hr), radius_mult=1.6)
        for name, reg in (("sift-plán", region), ("sift", None)):
            if name == "sift-plán" and reg is None:
                continue
            H0, n0 = _register_sift(kf_n, tracker, region=reg)
            if H0 is None:
                continue
            H2, n2 = _register_orb(kf_n, tracker, H0, 1.0, ww_for(H0))
            if H2 is not None and n2 >= 0.5 * n0:
                yield name + "+orb", (H2, n2)
            yield name, (H0, n0)

    tried = []
    for method, (H1, n_in) in candidates():
        if H1 is None:
            tried.append(f"{method}:0")
            continue
        H2, ncc, ecc = _refine_ecc(kf_n, tracker, H1)
        tried.append(f"{method}:{n_in}/{ncc:.2f}")
        if ncc >= 0.3:
            st.update({"method": method, "inliers": int(n_in), "ncc": round(ncc, 3), "ecc": ecc, "tried": tried,
                       "ms": int((time.perf_counter() - t0) * 1000)})
            return H2, n_in
    st.update({"method": "", "inliers": 0, "tried": tried, "ms": int((time.perf_counter() - t0) * 1000),
               "reason": "nepodařilo se napasovat" if not tried or all(t.endswith(":0") for t in tried) else "nízká shoda obsahu"})
    return None, 0


def _refine_ecc(kf_n, tracker: Tracker, H1, up=2.0):
    """ECC zpřesnění: nejdřív hrubě (1× reference, víc rozostřené – dosah ~1 mm), pak jemně (2×).
    Vrací (H, korelace v jemném kroku, použito_ECC)."""
    Hc, ncc_c, ecc_c = _ecc_level(kf_n, tracker, H1, 1.0, 2.0, iters=40)
    if ncc_c < 0.08:
        return H1, ncc_c, False
    H2, ncc2, ecc2 = _ecc_level(kf_n, tracker, Hc, up, 1.2, iters=25)
    return H2, ncc2, (ecc_c or ecc2)


def _ecc_level(kf_n, tracker: Tracker, H1, up, sigma, iters=40):
    """jeden krok ECC v rozlišení up× reference s rozostřením sigma"""
    S = np.diag([up, up, 1.0])
    # snímek nejdřív zmenšit na měřítko lícování (warpPerspective neumí INTER_AREA → tenké čáry by zmizely)
    r = _footprint_scale(S @ H1, kf_n.shape[1], kf_n.shape[0])
    D = np.eye(3)
    if r < 0.7:
        f = r * 1.25
        kf_n = cv2.resize(kf_n, (max(8, int(kf_n.shape[1] * f)), max(8, int(kf_n.shape[0] * f))), interpolation=cv2.INTER_AREA)
        D = np.diag([1 / f, 1 / f, 1.0])                 # px zmenšeného snímku → px plného
    h, w = kf_n.shape
    H1s = H1 @ D
    Hs = S @ H1s
    c = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), Hs).reshape(4, 2)
    if not np.all(np.isfinite(c)) or not cv2.isContourConvex(c.astype(np.float32)):
        return H1, 0.0, False
    ref_hi = tracker.ref_hi(up)
    ref_up_h, ref_up_w = ref_hi.shape
    x0, y0 = np.maximum(np.floor(c.min(0)).astype(int), 0)
    x1, y1 = min(ref_up_w, int(np.ceil(c[:, 0].max()))), min(ref_up_h, int(np.ceil(c[:, 1].max())))
    if x1 - x0 <= 60 or y1 - y0 <= 60:
        return H1, 0.0, False
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64)
    ref_crop = ref_hi[y0:y1, x0:x1]
    kf_w = cv2.warpPerspective(kf_n, T @ Hs, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=255)
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), T @ Hs, (x1 - x0, y1 - y0), flags=cv2.INTER_NEAREST)
    mask = cv2.erode(mask, np.ones((9, 9), np.uint8))
    a = cv2.GaussianBlur(ref_crop, (0, 0), sigma).astype(np.float32)
    b = cv2.GaussianBlur(kf_w, (0, 0), sigma).astype(np.float32)
    ncc0 = _ncc(a, b, mask > 0)
    if ncc0 < 0.08:
        return H1, ncc0, False                  # zjevně špatně – ECC nemá smysl
    try:
        warp = np.eye(3, dtype=np.float32)
        crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iters, 1e-4)
        _, warp = cv2.findTransformECC(a, b, warp, cv2.MOTION_HOMOGRAPHY, crit, mask, 1)
    except cv2.error:
        return H1, ncc0, False
    # warp: souřadnice v ref_crop → souřadnice v kf_w; chceme kf → ref
    Hcorr = np.linalg.inv(warp.astype(np.float64))
    H2s = np.linalg.inv(S) @ np.linalg.inv(T) @ Hcorr @ T @ Hs
    kf_w2 = cv2.warpPerspective(kf_n, T @ S @ H2s, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=255)
    ncc1 = _ncc(a, cv2.GaussianBlur(kf_w2, (0, 0), sigma).astype(np.float32), mask > 0)
    if ncc1 >= ncc0 and np.max(np.abs(Hcorr[:2, 2])) < 12 * up:
        return H2s @ np.linalg.inv(D), ncc1, True
    return H1, ncc0, False


def _lsq_refine(src, dst, inl):
    m = inl.ravel() > 0
    H2, _ = cv2.findHomography(src[m], dst[m], 0)
    return H2


def _register_orb(kf_n, tracker: Tracker, H_hint_small=None, small_scale=1.0, work_width=1400, radius_mult=1.5):
    """kf_n: snímek s vyrovnaným kontrastem (plné rozlišení)"""
    h, w = kf_n.shape
    s = work_width / w
    small = cv2.resize(kf_n, (work_width, int(round(h * s))), interpolation=cv2.INTER_AREA)
    kp, des = _detect_grid(small, 3000, grid=(6, 4))
    if des is None or len(kp) < 20:
        return None, 0
    ref_des, ref_xy, idx = tracker.des, tracker.kp_xy, None
    if H_hint_small is not None:
        Hh = np.asarray(H_hint_small, np.float64) @ np.diag([small_scale / s, small_scale / s, 1.0])
        corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[small.shape[1], 0]], [[small.shape[1], small.shape[0]]], [[0, small.shape[0]]]]), Hh).reshape(4, 2)
        c = corners.mean(0)
        r = np.max(np.linalg.norm(corners - c, axis=1)) * radius_mult
        idx = np.where(np.linalg.norm(ref_xy - c, axis=1) < r)[0]
        if len(idx) > 80:
            ref_des = tracker.des[idx]
        else:
            idx = None
    knn = tracker.matcher.knnMatch(des, ref_des, k=2)
    good = [m[0] for m in knn if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
    if len(good) < 15:
        return None, 0
    src = np.float32([kp[m.queryIdx].pt for m in good])
    ridx = [m.trainIdx if idx is None else idx[m.trainIdx] for m in good]
    dst = tracker.kp_xy[ridx]
    H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 2.5, maxIters=4000, confidence=0.999)
    if H is None or inl.sum() < 15:
        return None, 0
    H2 = _lsq_refine(src, dst, inl)            # zpřesnění jen na inlierech (metoda nejmenších čtverců)
    if H2 is not None:
        H = H2
    return H @ np.diag([s, s, 1.0]), int(inl.sum())     # plné rozlišení snímku → px reference


def _register_sift(kf_n, tracker: Tracker, work_width=1400, region=None):
    """hrubé napasování bez přesné nápovědy (fotka detailu): SIFT je nezávislý na měřítku.
    region: (střed, poloměr) v px reference – body reference jen v této oblasti"""
    h, w = kf_n.shape
    s = min(1.0, work_width / w)
    small = cv2.resize(kf_n, (int(round(w * s)), int(round(h * s))), interpolation=cv2.INTER_AREA)
    kp, des = _detect_sift(small, 4000, grid=(6, 4))
    ref_xy, ref_des = tracker.sift_ref()
    if region is not None and ref_des is not None:
        sel = np.where(np.linalg.norm(ref_xy - np.asarray(region[0], np.float32), axis=1) < region[1])[0]
        if len(sel) >= 30:
            ref_xy, ref_des = ref_xy[sel], ref_des[sel]
    if des is None or len(kp) < 20 or ref_des is None or len(ref_xy) < 20:
        return None, 0
    knn = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des, ref_des, k=2)
    good = [m[0] for m in knn if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
    if len(good) < 15:
        return None, 0
    src = np.float32([kp[m.queryIdx].pt for m in good])
    dst = ref_xy[[m.trainIdx for m in good]]
    H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0, maxIters=5000, confidence=0.999)
    if H is None or inl.sum() < 15:
        return None, 0
    H2 = _lsq_refine(src, dst, inl)
    if H2 is not None:
        H = H2
    return H @ np.diag([s, s, 1.0]), int(inl.sum())


def _local_align(warped, valid, ref_work, f, px_per_mm, tile_mm=15.0, max_mm=3.0):
    """
    Lokální doladění napasovaného snímku (zvlněný papír, zkreslení objektivu – jedna homografie
    nestačí a na švech by vznikly zdvojené čáry): v dlaždicích ~22 mm se fázovou korelací změří
    zbytkový posun proti přehledu, pole posunů se vyhladí a snímek se podle něj převzorkuje.
    warped/valid: výřez snímku v rozlišení výstupu; ref_work: přehled (vyrovnaný kontrast) ve
    stejném výřezu, ale v měřítku f (≤ 1); px_per_mm: px výstupu na mm.
    Vrací (warped, valid, statistika).
    """
    H, W = warped.shape
    hw, ww = ref_work.shape
    det = cv2.resize(normalize_contrast(warped), (ww, hw), interpolation=cv2.INTER_AREA) if f < 1 else normalize_contrast(warped)
    vw = cv2.resize(valid.astype(np.uint8), (ww, hw), interpolation=cv2.INTER_NEAREST) > 0
    t = max(32, int(tile_mm * px_per_mm * f) // 2 * 2)
    step = t // 2
    win = cv2.createHanningWindow((t, t), cv2.CV_32F)
    gy, gx = max(1, (hw - t) // step + 1), max(1, (ww - t) // step + 1)
    dx = np.zeros((gy, gx), np.float32); dy = np.zeros_like(dx); wgt = np.zeros_like(dx)
    lim = max_mm * px_per_mm * f
    for i in range(gy):
        for j in range(gx):
            y, x = i * step, j * step
            if y + t > hw or x + t > ww or not vw[y:y + t, x:x + t].all():
                continue
            a = ref_work[y:y + t, x:x + t].astype(np.float32)
            b = det[y:y + t, x:x + t].astype(np.float32)
            if a.std() < 12 or b.std() < 12:
                continue
            (sx, sy), resp = cv2.phaseCorrelate(a, b, win)
            if resp < 0.12 or abs(sx) > lim or abs(sy) > lim:
                continue
            dx[i, j], dy[i, j], wgt[i, j] = sx, sy, resp
    n = int((wgt > 0).sum())
    if n < 3:
        return warped, valid, {"tiles": n}
    # odlehlé dlaždice pryč: porovnání s mediánem sousedů (pole je hladké, ale ne konstantní –
    # zvlnění papíru dává na kraji listu klidně 1,5 mm, uprostřed 0,2 mm)
    tol = 0.4 * px_per_mm * f
    bad = []
    for i in range(gy):
        for j in range(gx):
            if wgt[i, j] <= 0:
                continue
            sl = (slice(max(0, i - 1), i + 2), slice(max(0, j - 1), j + 2))
            m = wgt[sl] > 0
            if m.sum() < 3:
                continue
            nx, ny = np.median(dx[sl][m]), np.median(dy[sl][m])
            if math.hypot(dx[i, j] - nx, dy[i, j] - ny) > tol:
                bad.append((i, j))
    for i, j in bad:
        wgt[i, j] = 0
    n = int((wgt > 0).sum())
    if n < 3:
        return warped, valid, {"tiles": n}
    sig = 0.7
    num_x = cv2.GaussianBlur(dx * wgt, (0, 0), sig); num_y = cv2.GaussianBlur(dy * wgt, (0, 0), sig)
    den = cv2.GaussianBlur(wgt, (0, 0), sig)
    mean_x, mean_y = float((dx * wgt).sum() / wgt.sum()), float((dy * wgt).sum() / wgt.sum())
    # kde dlaždice chybí, tlačí se k průměru (žádná divoká extrapolace)
    k = 0.15
    fx = (num_x + k * mean_x) / (den + k); fy = (num_y + k * mean_y) / (den + k)
    # pole v px výstupu: středy dlaždic → celý výřez
    big_x = cv2.resize(fx, (W, H), interpolation=cv2.INTER_LINEAR) / f
    big_y = cv2.resize(fy, (W, H), interpolation=cv2.INTER_LINEAR) / f
    # posun středů dlaždic proti okraji (resize zarovnává rohy mřížky na rohy obrazu – stačí pro hladké pole)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mx, my = (xx + big_x).astype(np.float32), (yy + big_y).astype(np.float32)
    out = cv2.remap(warped, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    vout = cv2.remap(valid.astype(np.uint8), mx, my, cv2.INTER_NEAREST, borderValue=0) > 0
    mag = np.hypot(dx[wgt > 0], dy[wgt > 0]) / (px_per_mm * f)
    return out, vout, {"tiles": n, "shift_med_mm": round(float(np.median(mag)), 3), "shift_max_mm": round(float(mag.max()), 3)}


def composite(reference_gray: np.ndarray, ref_dpi: float, paper_mm, keyframes: list, tracker: Tracker | None = None,
              out_dpi: float = 300.0, max_px: int = 7000, progress=None, local: bool = True) -> dict:
    """
    reference_gray: srovnaný přehledový snímek (celý list).
    keyframes: [{"image": ndarray, "H_small": 3×3 (snímek zmenšený → ref trackeru) nebo None, "small_scale": float,
                 "H_ref": 3×3 (plné rozlišení snímku → ref trackeru), je-li už napasovaný – pak se nelícuje znovu}]
    progress: volitelně progress(hotovo, celkem) před každým snímkem
    local: lokální doladění každého snímku na přehled (_local_align) – proti zdvojeným čarám na švech
    Vrací {"image": složený sken (šedotón), "dpi", "coverage": podíl listu pokrytý detaily, "report": [...]}.
    """
    out_dpi = min(out_dpi, max_px / (max(paper_mm) / 25.4))
    ow, oh = int(round(paper_mm[0] / 25.4 * out_dpi)), int(round(paper_mm[1] / 25.4 * out_dpi))
    if tracker is None:
        tracker = Tracker(reference_gray, paper_mm)
    # základ: zvětšený přehled (aby nezůstala díra tam, kde detail chybí); jas papíru se
    # u přehledu i u každého detailu vyrovná na stejnou úroveň (žádné schody jasu na švech)
    win = 6.0 / 25.4 * out_dpi
    out = _flatfield(cv2.resize(reference_gray, (ow, oh), interpolation=cv2.INTER_CUBIC), None, win)
    best_w = np.zeros((oh, ow), np.uint8)          # váha 0..255 (uint8 – při 600 DPI by float32 zabral 280 MB)
    ref_to_out = np.diag([ow / tracker.ref.shape[1], oh / tracker.ref.shape[0], 1.0])
    ref_work, fw = None, 1.0
    if local and keyframes:
        rh, rw = reference_gray.shape
        fw = min(1.0, rw / ow)
        ref_work = normalize_contrast(cv2.resize(reference_gray, (max(8, int(round(ow * fw))), max(8, int(round(oh * fw)))),
                                                 interpolation=cv2.INTER_AREA if rw > ow * fw else cv2.INTER_CUBIC))
    report = []

    for i, kf in enumerate(keyframes):
        if progress is not None:
            progress(i + 1, len(keyframes))
        img = to_gray(kf["image"])
        st = {}
        if kf.get("H_ref") is not None:
            H, n_in = np.asarray(kf["H_ref"], np.float64), int(kf.get("inliers", 0))
        else:
            H, n_in = _register_to_ref(img, tracker, kf.get("H_small"), kf.get("small_scale", 1.0), stats=st)
        if H is None:
            report.append({"index": i, "used": False, "reason": st.get("reason", "nepodařilo se napasovat"), **st})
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
        wt = np.clip(wt * 255, 0, 255).astype(np.uint8)
        if valid.sum() < 100:
            report.append({"index": i, "used": False, "reason": "mimo list"})
            continue
        if ref_work is not None:
            ya, yb, xa, xb = int(round(y0 * fw)), int(round(y1 * fw)), int(round(x0 * fw)), int(round(x1 * fw))
            rc = ref_work[ya:yb, xa:xb]
            if rc.shape[0] > 40 and rc.shape[1] > 40:
                warped, valid2, lst = _local_align(warped, valid, rc, rc.shape[1] / max(1, x1 - x0), out_dpi / 25.4)
                st["local"] = lst
                if lst.get("tiles", 0) >= 3:
                    wt[~valid2] = 0
                    valid = valid2
        # vyrovnání jasu: vinětace, stín a expozice snímku se vydělí odhadem jasu papíru
        warped = _flatfield(warped, valid, win)
        region_w = best_w[y0:y1, x0:x1]
        upd = wt > region_w
        out[y0:y1, x0:x1][upd] = warped[upd]
        region_w[upd] = wt[upd]
        report.append({"index": i, "used": True, "inliers": n_in, **st})

    coverage = float((best_w > 13).mean())
    return {"image": out, "dpi": float(out_dpi), "paper_mm": list(paper_mm), "coverage": coverage, "report": report,
            "detail_mask": (best_w > 13)}


# ---------------------------------------------------------------- dorovnání listu podle čar kresby (zápis 25)
def _long_lines(gray: np.ndarray, dpi: float, work_px: int = 1800):
    """dlouhé přímé čáry kresby (Hough na zmenšeném obraze) → [(x1, y1, x2, y2, délka)] v px listu"""
    from .linework import binarize, normalize
    H, W = gray.shape
    f = min(1.0, work_px / max(H, W))
    small = cv2.resize(gray, (max(1, int(W * f)), max(1, int(H * f))), interpolation=cv2.INTER_AREA) if f < 1 else gray
    ink = binarize(normalize(small, dpi * f), dpi * f) * 255
    min_len = int(40 / 25.4 * dpi * f)                      # aspoň 4 cm papíru
    L = cv2.HoughLinesP(ink.astype(np.uint8), 1, np.pi / 1800, max(50, min_len // 2), minLineLength=min_len,
                        maxLineGap=max(2, int(0.8 / 25.4 * dpi * f)))
    if L is None:
        return []
    return [(x1 / f, y1 / f, x2 / f, y2 / f, math.hypot(x2 - x1, y2 - y1) / f) for x1, y1, x2, y2 in L[:, 0]]


def straighten(gray: np.ndarray, dpi: float, max_deg: float = 6.0, min_deg: float = 0.08) -> dict:
    """
    Dorovná list tak, aby vodorovné a svislé čáry kresby byly přesně vodorovné a svislé.
    Řeší pootočení i zbytkovou perspektivu (list vyfocený jen zčásti – rohy odhadnuté, zápis 25).
    Homografie blízká identitě se najde nejmenšími čtverci: odchylky směru všech dlouhých čar
    od vodorovné/svislé. Plocha mimo papír (stůl, černý okraj fotky) se vybělí.
    Vrací {"image", "H" (3×3, původní px → nové px), "deg_before", "deg_after", "n_lines", "applied", "masked_pct"}.
    """
    H_, W_ = gray.shape
    lines = _long_lines(gray, dpi)
    fam = []
    for x1, y1, x2, y2, L in lines:
        a = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        if a < max_deg or a > 180 - max_deg:
            fam.append((x1, y1, x2, y2, L, 0))
        elif abs(a - 90) < max_deg:
            fam.append((x1, y1, x2, y2, L, 1))
    out = {"image": gray, "H": np.eye(3).tolist(), "deg_before": 0.0, "deg_after": 0.0, "n_lines": len(fam), "applied": False, "masked_pct": 0.0}
    if len(fam) < 6 or len({f[5] for f in fam}) < 2:
        return out
    F = np.array(fam, np.float64)
    c = np.array([W_ / 2.0, H_ / 2.0])
    s = max(W_, H_) / 2.0
    P1 = (F[:, 0:2] - c) / s
    P2 = (F[:, 2:4] - c) / s
    wts = np.sqrt(F[:, 4] / F[:, 4].max())
    isv = F[:, 5] == 1

    def Hm(p):
        a, b, g, h = p
        return np.array([[1.0, a, 0.0], [b, 1.0, 0.0], [g, h, 1.0]])

    def warp(Hh, P):
        q = np.c_[P, np.ones(len(P))] @ Hh.T
        return q[:, :2] / q[:, 2:3]

    def resid(p):
        Hh = Hm(p)
        A, B = warp(Hh, P1), warp(Hh, P2)
        d = B - A
        n = np.hypot(d[:, 0], d[:, 1]) + 1e-12
        r = np.where(isv, d[:, 0] / n, d[:, 1] / n)        # sinus odchylky od svislé / vodorovné
        return r

    def deg_of(r):
        return float(np.degrees(np.arcsin(np.clip(np.percentile(np.abs(r), 90), 0, 1))))

    p = np.zeros(4)
    r0 = resid(p)
    out["deg_before"] = deg_of(r0)
    if out["deg_before"] < min_deg:
        out["deg_after"] = out["deg_before"]
        return out
    keep = np.ones(len(F), bool)
    for it in range(25):                       # Gauss–Newton s robustním vyřazením odlehlých čar (šrafy pod úhlem ~0°)
        r = resid(p)
        J = np.empty((len(F), 4))
        for k in range(4):
            dp = np.zeros(4)
            dp[k] = 1e-6
            J[:, k] = (resid(p + dp) - r) / 1e-6
        Wk = wts * keep
        step, *_ = np.linalg.lstsq(J * Wk[:, None], -r * Wk, rcond=None)
        p = p + step
        if it in (4, 9, 14):
            rr = np.abs(resid(p))
            thr = max(np.radians(0.25), 3.0 * float(np.median(rr[keep])))
            keep = rr < thr
        if np.abs(step).max() < 1e-9:
            break
    out["deg_after"] = deg_of(resid(p)[keep])
    # homografie v px: T⁻¹ · Hm · T, posunutá tak, aby střed listu zůstal na místě
    T = np.array([[1 / s, 0, -c[0] / s], [0, 1 / s, -c[1] / s], [0, 0, 1.0]])
    Hp = np.linalg.inv(T) @ Hm(p) @ T
    cc = Hp @ np.array([c[0], c[1], 1.0])
    cc = cc[:2] / cc[2]
    Hp = np.array([[1, 0, c[0] - cc[0]], [0, 1, c[1] - cc[1]], [0, 0, 1.0]]) @ Hp
    paper = float(np.percentile(gray, 90))
    img = cv2.warpPerspective(gray, Hp, (W_, H_), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=paper)
    img, frac = whiten_outside(img, dpi, paper)
    out.update(image=img, H=Hp.tolist(), applied=True, masked_pct=round(frac * 100, 2))
    return out


def whiten_outside(gray: np.ndarray, dpi: float, paper: float | None = None):
    """tmavé plochy mimo papír (stůl, černý okraj fotky), které se dotýkají okraje obrázku → barva papíru"""
    H, W = gray.shape
    if paper is None:
        paper = float(np.percentile(gray, 90))
    f = min(1.0, 600 / max(H, W))
    sm = cv2.resize(gray, (max(1, int(W * f)), max(1, int(H * f))), interpolation=cv2.INTER_AREA)
    k = max(3, int(4 / 25.4 * dpi * f) | 1)                 # vyhlazení ~4 mm: čáry kresby zmizí, plochy zůstanou
    sm = cv2.blur(sm, (k, k))
    dark = (sm < 0.72 * paper).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=4)
    h, w = dark.shape
    mask = np.zeros_like(dark)
    for i in range(1, n):
        x, y, ww, hh, area = st[i]
        touches = x == 0 or y == 0 or x + ww >= w or y + hh >= h
        if touches and area >= 0.002 * h * w:
            mask[lab == i] = 1
    if not mask.any():
        return gray, 0.0
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    big = cv2.resize(mask, (W, H), interpolation=cv2.INTER_NEAREST).astype(bool)
    out = gray.copy()
    out[big] = int(paper)
    return out, float(big.mean())
