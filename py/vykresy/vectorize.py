"""
Úplná vektorizace kresby ze skenu (vše, co je na papíře → vektory).

1) maska inkoustu (Linework.ink) → plné plochy (silnější než ~0,9 mm) jako obrysy,
   zbytek se ztenčí na kostru (Zhang–Suen, řídce jen na okrajových pixelech)
2) kostra → graf (koncové body, uzly) → tahy; ostruhy po ztenčení se odstraní,
   tahy se přes uzly spojí tam, kde pokračují rovně a mají podobnou tloušťku
3) tah → kružnice / oblouk / lomená čára s oblouky (tolerance ~0,1 mm papíru),
   tloušťka čáry z distanční mapy; drobné skvrny (tečky) jako body s průměrem
4) kontrola úplnosti: co z inkoustu nepokryly tahy, doplní se (nic se neztratí)

Vše v px listu (y dolů). Třídění do hladin a převod na mm dělá classify.py.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def mm2px(mm, dpi):
    return mm / 25.4 * dpi


# ------------------------------------------------------------------ ztenčení
# pořadí sousedů P2..P9: S(ever), SV, V, JV, J, JZ, Z, SZ  (dy, dx)
_NB = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]


def _zs_luts():
    l1 = np.zeros(256, np.uint8)
    l2 = np.zeros(256, np.uint8)
    for c in range(256):
        p = [(c >> i) & 1 for i in range(8)]
        B = sum(p)
        A = sum(1 for i in range(8) if p[i] == 0 and p[(i + 1) % 8] == 1)
        if not (2 <= B <= 6 and A == 1):
            continue
        P2, P4, P6, P8 = p[0], p[2], p[4], p[6]
        if P2 * P4 * P6 == 0 and P4 * P6 * P8 == 0:
            l1[c] = 1
        if P2 * P4 * P8 == 0 and P2 * P6 * P8 == 0:
            l2[c] = 1
    return l1, l2


def _ncomp_lut():
    """počet 8-souvislých skupin mezi sousedy (pro rozpoznání uzlů a nadbytečných rohů)"""
    out = np.zeros(256, np.uint8)
    for c in range(256):
        on = [i for i in range(8) if (c >> i) & 1]
        par = {i: i for i in on}

        def f(i):
            while par[i] != i:
                i = par[i]
            return i
        for a in on:
            for b in on:
                if a < b:
                    da = _NB[a]
                    db = _NB[b]
                    if max(abs(da[0] - db[0]), abs(da[1] - db[1])) == 1:
                        par[f(a)] = f(b)
        out[c] = len({f(i) for i in on})
    return out


_L1, _L2 = _zs_luts()
_NCOMP = _ncomp_lut()


def _codes(flat, idx, offs):
    c = np.zeros(idx.size, np.int32)
    for i, o in enumerate(offs):
        c |= flat[idx + o].astype(np.int32) << i
    return c


def thin(mask: np.ndarray) -> np.ndarray:
    """Zhang–Suen; pracuje jen s okrajovými pixely (rychlé i pro A3 300 DPI). Vrací 0/1 s rámečkem 1 px."""
    pad = np.pad(mask.astype(np.uint8), 1)
    Wp = pad.shape[1]
    flat = pad.ravel()
    offs = np.array([dy * Wp + dx for dy, dx in _NB])
    er = cv2.erode(pad, np.ones((3, 3), np.uint8))
    cand = np.flatnonzero(pad & (1 - er))
    while cand.size:
        removed_any = False
        for lut in (_L1, _L2):
            cand = cand[flat[cand] == 1]
            dele = cand[lut[_codes(flat, cand, offs)] == 1]
            if dele.size == 0:
                continue
            removed_any = True
            flat[dele] = 0
            nb = (dele[:, None] + offs[None, :]).ravel()
            nb = nb[flat[nb] == 1]
            cand = np.union1d(cand[flat[cand] == 1], nb)
        if not removed_any:
            break
    # nadbytečné pixely kostry: soused(é) tvoří jedinou 8-souvislou skupinu a pixel má ≥ 2 sousedy
    # → jeho odstranění nic nerozpojí (schody, „kolínka“). Po třídách (x%2, y%2), aby se nemazali sousedé naráz.
    for _ in range(2):
        changed = False
        idx = np.flatnonzero(flat)
        yy, xx = np.divmod(idx, Wp)
        for cls in ((0, 0), (1, 1), (0, 1), (1, 0)):
            sel = idx[((yy & 1) == cls[0]) & ((xx & 1) == cls[1])]
            sel = sel[flat[sel] == 1]
            c = _codes(flat, sel, offs)
            pc = np.unpackbits(c.astype(np.uint8)[:, None], axis=1).sum(1)
            red = (pc >= 2) & (pc <= 4) & (_NCOMP[c] == 1)
            if red.any():
                flat[sel[red]] = 0
                changed = True
        if not changed:
            break
    return pad


# ------------------------------------------------------------------ graf kostry
def _trace(skel_pad):
    """kostra (s rámečkem) → seznam hran [(uzel0, uzel1, pole indexů pixelů)], souřadnice uzlů"""
    Wp = skel_pad.shape[1]
    flat = skel_pad.ravel()
    offs = np.array([dy * Wp + dx for dy, dx in _NB])
    idx = np.flatnonzero(flat)
    if idx.size == 0:
        return [], {}, Wp
    code = _codes(flat, idx, offs)
    deg = np.unpackbits(code.astype(np.uint8)[:, None], axis=1).sum(1)
    is_node = deg != 2
    # shluky uzlových pixelů = jeden uzel
    node_img = np.zeros_like(skel_pad)
    node_img.ravel()[idx[is_node]] = 1
    n_lab, lab = cv2.connectedComponents(node_img, connectivity=8)
    labf = lab.ravel()
    node_pts = {}
    if n_lab > 1:
        ni = idx[is_node]
        ids = labf[ni]
        yy, xx = np.divmod(ni, Wp)
        cnt = np.bincount(ids, minlength=n_lab)
        sx = np.bincount(ids, xx, minlength=n_lab)
        sy = np.bincount(ids, yy, minlength=n_lab)
        for k in range(1, n_lab):
            if cnt[k]:
                node_pts[k] = (sx[k] / cnt[k] - 1, sy[k] / cnt[k] - 1)
    # sousedé každého pixelu stupně 2 (rychlé procházení v Pythonu)
    nb1 = np.full(idx.size, -1, np.int64)
    nb2 = np.full(idx.size, -1, np.int64)
    d2 = ~is_node
    c2 = code[d2]
    first = np.full(c2.size, -1, np.int64)
    second = np.full(c2.size, -1, np.int64)
    for i in range(8):
        has = ((c2 >> i) & 1) == 1
        put1 = has & (first < 0)
        first[put1] = i
        put2 = has & ~put1 & (second < 0)
        second[put2] = i
    nb1[d2] = idx[d2] + offs[first]
    nb2[d2] = idx[d2] + offs[second]
    pos = {int(p): k for k, p in enumerate(idx.tolist())} if idx.size < 0 else None  # noqa: F841 (nepoužito)
    # mapování pixel → (soused1, soused2) přes slovník jen pro pixely stupně 2
    n1 = dict(zip(idx[d2].tolist(), nb1[d2].tolist()))
    n2 = dict(zip(idx[d2].tolist(), nb2[d2].tolist()))
    nodeset = set(idx[is_node].tolist())
    visited = set()
    edges = []
    ofl = offs.tolist()
    for p in idx[is_node].tolist():
        lp = int(labf[p])
        for o in ofl:
            q = p + o
            if not flat[q]:
                continue
            if q in nodeset:
                lq = int(labf[q])
                if lq != lp and p < q:
                    edges.append((lp, lq, [p, q]))
                continue
            if q in visited:
                continue
            path = [p, q]
            visited.add(q)
            prev, cur = p, q
            while True:
                a, b = n1[cur], n2[cur]
                nxt = b if a == prev else a
                if nxt in nodeset:
                    path.append(nxt)
                    edges.append((lp, int(labf[nxt]), path))
                    break
                if nxt in visited:          # nemělo by nastat
                    edges.append((lp, -1, path))
                    break
                visited.add(nxt)
                path.append(nxt)
                prev, cur = cur, nxt
    # uzavřené smyčky bez uzlu (kružnice, ovály)
    for p in idx[d2].tolist():
        if p in visited:
            continue
        path = [p]
        visited.add(p)
        prev, cur = None, p
        while True:
            a, b = n1[cur], n2[cur]
            nxt = a if a != prev else b
            if prev is None:
                nxt = a
            if nxt == p or nxt in visited:
                path.append(p)
                break
            visited.add(nxt)
            path.append(nxt)
            prev, cur = cur, nxt
        edges.append((0, 0, path))
    return edges, node_pts, Wp


# ------------------------------------------------------------------ geometrie tahů
def _fit_circle(pts):
    x, y = pts[:, 0], pts[:, 1]
    A = np.stack([x, y, np.ones_like(x)], 1)
    b = x * x + y * y
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    cx, cy = sol[0] / 2, sol[1] / 2
    r2 = sol[2] + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    res = np.abs(np.hypot(x - cx, y - cy) - r)
    return cx, cy, r, float(res.max())


def _sweep(pts, cx, cy):
    a = np.unwrap(np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx))
    return float(a[0]), float(a[-1])


def _bulge_pieces(dense, eps, rmax):
    """lomená čára → vrcholy s vydutím (bulge) pro oblouky; DP s tolerancí eps"""
    n = len(dense)
    if n < 3:
        return [(float(dense[0][0]), float(dense[0][1]), 0.0), (float(dense[-1][0]), float(dense[-1][1]), 0.0)]
    ap = cv2.approxPolyDP(dense.astype(np.float32).reshape(-1, 1, 2), eps, False).reshape(-1, 2)
    # indexy DP vrcholů v husté čáře
    d = np.hypot(dense[:, None, 0] - ap[None, :, 0], dense[:, None, 1] - ap[None, :, 1]) if n * len(ap) < 4e6 else None
    if d is None or len(ap) < 4:
        return [(float(x), float(y), 0.0) for x, y in ap]
    vi = [0]
    for k in range(1, len(ap)):
        j = vi[-1] + int(np.argmin(d[vi[-1]:, k]))
        vi.append(j)
    vi[-1] = n - 1
    out = []
    i = 0
    m = len(vi)
    while i < m - 1:
        best = None
        j = i + 3
        while j < m:
            seg = dense[vi[i]:vi[j] + 1]
            f = _fit_circle(seg)
            if f is None or f[3] > eps or f[2] > rmax:
                break
            cx, cy, r, _ = f
            chord = math.hypot(seg[-1, 0] - seg[0, 0], seg[-1, 1] - seg[0, 1])
            a0, a1 = _sweep(seg, cx, cy)
            sw = a1 - a0
            if abs(sw) > math.radians(350) or chord * chord / (8 * r) < 3 * eps:
                break
            if abs(sw) < math.radians(25):          # mírně zvlněná ruční čára není oblouk
                j += 1
                continue
            best = (j, sw)
            j += 1
        if best is not None:
            j, sw = best
            # bulge = tan(úhel/4); v px (y dolů) kladný úhel = po směru hodin → znaménko řeší převod na mm
            out.append((float(dense[vi[i], 0]), float(dense[vi[i], 1]), math.tan(sw / 4)))
            i = j
        else:
            out.append((float(dense[vi[i], 0]), float(dense[vi[i], 1]), 0.0))
            i += 1
    out.append((float(dense[-1, 0]), float(dense[-1, 1]), 0.0))
    return out


def _poly_from_bulge(verts, closed=False, step_px=2.0):
    """vrcholy s bulge → hustá čára (pro rastrování a měření)"""
    pts = []
    n = len(verts)
    rng = range(n if closed else n - 1)
    for k in rng:
        x0, y0, b = verts[k]
        x1, y1, _ = verts[(k + 1) % n]
        if abs(b) < 1e-9:
            pts.append((x0, y0))
            continue
        sw = 4 * math.atan(b)
        c = math.hypot(x1 - x0, y1 - y0)
        r = c / (2 * math.sin(abs(sw) / 2))
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        h = r * math.cos(sw / 2)
        ux, uy = (x1 - x0) / c, (y1 - y0) / c
        # střed: v px (y dolů) kladný sw = po směru hodin vizuálně = kladný směr úhlů atan2
        cx, cy = mx - uy * h * (1 if sw > 0 else -1) * (1 if r > 0 else 1), my + ux * h * (1 if sw > 0 else -1)
        a0 = math.atan2(y0 - cy, x0 - cx)
        m = max(2, int(abs(sw) * r / step_px))
        for t in range(m):
            a = a0 + sw * t / m
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(tuple(verts[0][:2]) if closed else tuple(verts[-1][:2]))
    return np.array(pts, np.float64)


# ------------------------------------------------------------------ hlavní funkce
def vectorize(ink: np.ndarray, dpi: float, eps_mm: float = 0.1, progress=None, _debug=None) -> dict:
    """
    ink: maska 0/1 (Linework.ink). Vrací {"strokes": [...], "solids": [...], "stats": {...}}.
    Tah: {"kind": "poly"|"circle"|"arc"|"dot", "v": [(x,y,bulge)…] (poly), "closed", "w" (px),
          "c": (cx,cy), "r", "a0","a1" (arc/circle, rad v px – y dolů), "comp": číslo souvislé skupiny inkoustu}
    """
    rep = progress or (lambda *a: None)
    H, W = ink.shape
    eps = mm2px(eps_mm, dpi)
    ink = (ink > 0).astype(np.uint8)
    # ---- plné plochy (silnější než ~0,9 mm): obrysy, ne kostra
    rs = max(2, int(round(mm2px(0.55, dpi))))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rs + 1, 2 * rs + 1))
    solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, ker)
    solids = []
    pre_strokes = []
    if solid.any():
        n, lab, st, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
        keep = st[:, cv2.CC_STAT_AREA] >= (2 * rs + 1) ** 2 * 1.5
        keep[0] = False
        solid = keep[lab].astype(np.uint8)
        cs, hier = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is not None:
            for k, c in enumerate(cs):
                if hier[0][k][3] >= 0:
                    continue
                ch = hier[0][k][2]
                if ch < 0:
                    # protáhlá plná plocha = silná čára (např. hydroizolace fixem) → úsečka s tloušťkou
                    (rcx, rcy), (rw, rh), ang = cv2.minAreaRect(c)
                    area = cv2.contourArea(c)
                    if min(rw, rh) > 0 and max(rw, rh) / min(rw, rh) > 2.5 and area > 0.8 * rw * rh:
                        a = math.radians(ang if rw >= rh else ang + 90)
                        L, t = max(rw, rh), min(rw, rh)
                        dx, dy = math.cos(a) * (L - t) / 2, math.sin(a) * (L - t) / 2
                        pre_strokes.append({"kind": "poly", "v": [(rcx - dx, rcy - dy, 0.0), (rcx + dx, rcy + dy, 0.0)],
                                            "closed": False, "w": float(t), "len": float(L), "from_solid": True})
                        continue
                rings = [cv2.approxPolyDP(c, eps, True).reshape(-1, 2).astype(float)]
                while ch >= 0:
                    rings.append(cv2.approxPolyDP(cs[ch], eps, True).reshape(-1, 2).astype(float))
                    ch = hier[0][ch][0]
                solids.append({"rings": [r for r in rings if len(r) >= 3]})
    thin_ink = ink & (1 - solid)
    rep("vectorize", 1, 5, "Ztenčuji čáry…")
    # ---- souvislé skupiny inkoustu (pro třídění: písmena, tečky…)
    n_comp, comp, cst, _ = cv2.connectedComponentsWithStats(thin_ink, connectivity=8)
    # ---- tečky a drobné skvrny: skupina menší než ~0,9 mm → bod
    dot_max = mm2px(0.9, dpi)
    bw, bh = cst[:, cv2.CC_STAT_WIDTH], cst[:, cv2.CC_STAT_HEIGHT]
    is_dot = (np.maximum(bw, bh) <= dot_max) & (cst[:, cv2.CC_STAT_AREA] >= 0.5 * bw * bh)
    is_dot[0] = False
    strokes = []
    for st in pre_strokes:
        x, y = int(np.clip(st["v"][0][0], 0, W - 1)), int(np.clip(st["v"][0][1], 0, H - 1))
        st["comp"] = 0
        strokes.append(st)
    if is_dot.any():
        ids = np.flatnonzero(is_dot)
        m = cv2.moments  # noqa: F841
        for k in ids:
            x, y, w, h, a = cst[k]
            sub = comp[y:y + h, x:x + w] == k
            yy, xx = np.nonzero(sub)
            strokes.append({"kind": "dot", "c": (float(xx.mean() + x), float(yy.mean() + y)),
                            "r": max(0.7, math.sqrt(a / math.pi)), "w": 2 * max(0.7, math.sqrt(a / math.pi)), "comp": int(k)})
        thin_ink = thin_ink & (1 - is_dot[comp].astype(np.uint8))
    skel = thin(thin_ink)
    dt = cv2.distanceTransform(np.pad(thin_ink, 1), cv2.DIST_L2, 3)
    rep("vectorize", 2, 5, "Sleduji tahy…")
    edges, node_pts, Wp = _trace(skel)
    dtf = dt.ravel()
    compf = np.pad(comp, 1).ravel()

    # ---- odstranění ostruh (krátké větve od uzlu ke koncovému bodu)
    deg = {}
    for a, b, _ in edges:
        if a > 0:
            deg[a] = deg.get(a, 0) + 1
        if b > 0:
            deg[b] = deg.get(b, 0) + 1
    keep_e = []
    for a, b, path in edges:
        if a > 0 and b > 0 and a != b and (deg.get(a, 0) == 1) != (deg.get(b, 0) == 1):
            junc = b if deg.get(a, 0) == 1 else a
            if deg.get(junc, 0) >= 3:
                pj, pe = (path[-1], path[0]) if junc == b else (path[0], path[-1])
                # ostruha po ztenčení: celý konec leží uvnitř tloušťky čáry v uzlu
                yj, xj = divmod(pj, Wp)
                ye, xe = divmod(pe, Wp)
                if math.hypot(xe - xj, ye - yj) + float(dtf[pe]) <= 1.2 * float(dtf[pj]) + 1.0:
                    deg[junc] -= 1
                    continue
        keep_e.append((a, b, path))
    edges = keep_e

    # ---- dvě blízké křižovatky spojené krátkou hranou (křížení tenkých čar dá dvě „Y“) = jeden uzel
    deg = {}
    for a, b, _ in edges:
        for nd in (a, b):
            if nd > 0:
                deg[nd] = deg.get(nd, 0) + 1
    par = {}

    def root(x):
        while par.get(x, x) != x:
            x = par[x]
        return x
    short = []
    merged = set()
    cands = []
    for k, (a, b, path) in enumerate(edges):
        if a > 0 and b > 0 and a != b and deg.get(a, 0) == 3 and deg.get(b, 0) == 3:
            lim = max(3.0, 1.2 * max(float(dtf[path[0]]), float(dtf[path[-1]])))
            if len(path) <= lim:
                cands.append((len(path), k, a, b))
    for _, k, a, b in sorted(cands):
        if a in merged or b in merged:            # jen dvojice, žádné řetězení přes celou šrafu
            continue
        merged.update((a, b))
        par[a] = b
        short.append(k)
    if short:
        drop = set(short)
        groups = {}
        for nd in list(node_pts):
            groups.setdefault(root(nd), []).append(nd)
        for r_, mem in groups.items():
            if len(mem) > 1:
                node_pts[r_] = tuple(np.mean([node_pts[m] for m in mem], axis=0))
        edges = [(root(a) if a > 0 else a, root(b) if b > 0 else b, path) for k, (a, b, path) in enumerate(edges) if k not in drop]

    # ---- spojení hran přes uzly (rovné pokračování, podobná tloušťka)
    def coords(path):
        yy, xx = np.divmod(np.asarray(path, np.int64), Wp)
        return np.stack([xx - 1, yy - 1], 1).astype(np.float64)

    E = []
    for a, b, path in edges:
        P = coords(path)
        w = float(np.median(dtf[np.asarray(path)])) * 2 - 1
        E.append({"a": a, "b": b, "P": P, "w": max(1.0, w), "path": path})
    inc = {}
    for i, e in enumerate(E):
        if e["a"] > 0 and not (e["a"] == e["b"] and e["a"] == 0):
            inc.setdefault(e["a"], []).append((i, 0))
        if e["b"] > 0:
            inc.setdefault(e["b"], []).append((i, 1))

    def direction(e, end):
        P = e["P"]
        L = max(3.0, min(len(P) - 1, 2.5 * e["w"] + 6))
        k = int(min(len(P) - 1, L))
        if end == 0:
            v = P[k] - P[0]
        else:
            v = P[-1 - k] - P[-1]
        n = math.hypot(*v) or 1.0
        return v / n

    pair = {}
    for nd, lst in inc.items():
        if len(lst) < 2:
            continue
        if len(lst) == 2:
            (i, ei), (j, ej) = lst
            if i != j:
                pair[(i, ei)] = (j, ej)
                pair[(j, ej)] = (i, ei)
            continue
        dirs = [direction(E[i], ei) for i, ei in lst]
        cands = []
        for p in range(len(lst)):
            for q in range(p + 1, len(lst)):
                if lst[p][0] == lst[q][0]:
                    continue
                cosang = float(np.dot(dirs[p], dirs[q]))
                wa, wb = E[lst[p][0]]["w"], E[lst[q][0]]["w"]
                if cosang < -0.87 and max(wa, wb) <= 1.8 * min(wa, wb) + 1:
                    cands.append((cosang, p, q))
        used = set()
        for _, p, q in sorted(cands):
            if p in used or q in used:
                continue
            used.add(p)
            used.add(q)
            pair[lst[p]] = lst[q]
            pair[lst[q]] = lst[p]

    done = [False] * len(E)
    chains = []

    def walk(i, ei):
        """od hrany i (vstup koncem ei) → řetěz [(hrana, obráceně)]"""
        seq = []
        cur, cend = i, ei
        while True:
            seq.append((cur, cend == 1))
            done[cur] = True
            out_end = 1 - cend
            nxt = pair.get((cur, out_end))
            if nxt is None or done[nxt[0]]:
                return seq, (nxt is not None and nxt[0] == i)
            cur, cend = nxt
    # začít od volných konců
    for i, e in enumerate(E):
        if done[i]:
            continue
        if (i, 0) not in pair:
            chains.append(walk(i, 0))
        elif (i, 1) not in pair:
            chains.append(walk(i, 1))
    for i in range(len(E)):
        if not done[i]:
            chains.append(walk(i, 0))
    rep("vectorize", 3, 5, "Převádím tahy na čáry a oblouky…")

    rmax = mm2px(200, dpi)

    def jinfo(i, end):
        """(je uzel křižovatka, bod uzlu, poloměr čáry v uzlu) pro konec hrany"""
        e = E[i]
        nd = e["a"] if end == 0 else e["b"]
        if nd <= 0 or len(inc.get(nd, ())) < 3:
            return None
        pix = e["path"][0] if end == 0 else e["path"][-1]
        return np.array(node_pts.get(nd, coords([pix])[0])), float(dtf[pix])

    def trim(P, j, at_start):
        """odřízne kus hrany uvnitř křižovatky (háčky kostry v uzlu)"""
        if j is None or len(P) < 4:
            return P
        c, r = j
        d = np.hypot(P[:, 0] - c[0], P[:, 1] - c[1])
        lim = r + 1.0
        if at_start:
            k = 0
            while k < len(P) - 2 and d[k] < lim:
                k += 1
            return P[k:]
        k = len(P)
        while k > 2 and d[k - 1] < lim:
            k -= 1
        return P[:k]

    for seq, closed in chains:
        parts = []
        ws, lens, paths = [], [], []
        end_j = [None, None]
        for n_, (i, rev) in enumerate(seq):
            P = E[i]["P"][::-1] if rev else E[i]["P"]
            js = jinfo(i, 1 if rev else 0)          # začátek P
            je = jinfo(i, 0 if rev else 1)          # konec P
            P = trim(trim(P, js, True), je, False)
            if n_ == 0:
                end_j[0] = js
            if n_ == len(seq) - 1:
                end_j[1] = je
            parts.append(P)
            ws.append(E[i]["w"])
            lens.append(len(P))
            paths.append(E[i]["path"])
        dense = np.concatenate(parts, 0)
        w = float(np.average(ws, weights=lens))
        allp = np.concatenate([np.asarray(p) for p in paths])
        cid = int(np.bincount(compf[allp]).argmax())
        is_closed = closed or (len(dense) > 3 and np.hypot(*(dense[0] - dense[-1])) < 1.5)
        if len(dense) < 2:
            continue
        # konce: u křižovatky prodloužit rovně ke středu uzlu, u volného konce o poloměr čáry
        if not is_closed:
            for end in (0, 1):
                P = dense if end == 1 else dense[::-1]
                k = min(len(P) - 1, max(4, int(2 * w)))
                v = P[-1] - P[-1 - k]
                n = math.hypot(*v)
                if n <= 0:
                    continue
                u = v / n
                j = end_j[end]
                if j is not None:
                    ext = float((j[0] - P[-1]) @ u)
                    ext = min(max(0.0, ext), j[1] + 3.0)
                else:
                    r_end = float(dt[int(round(P[-1][1])) + 1, int(round(P[-1][0])) + 1])
                    ext = max(0.0, r_end - 0.5)
                if ext > 0.2:
                    newp = P[-1] + u * ext
                    dense = np.vstack([dense, newp]) if end == 1 else np.vstack([newp, dense])
        # celá kružnice / oblouk?
        L = float(np.hypot(*np.diff(dense, axis=0).T).sum())
        st = None
        if L > mm2px(1.5, dpi) and len(dense) >= 8:
            f = _fit_circle(dense)
            if f is not None and f[3] <= max(eps, 0.15 * w) and f[2] < rmax:
                cx, cy, r, _ = f
                a0, a1 = _sweep(dense, cx, cy)
                chord = math.hypot(*(dense[-1] - dense[0]))
                if is_closed and abs(a1 - a0) > math.radians(300):
                    st = {"kind": "circle", "c": (cx, cy), "r": r, "a0": 0.0, "a1": 2 * math.pi}
                elif (not is_closed) and chord * chord / (8 * r) > 3 * eps and abs(a1 - a0) > math.radians(15):
                    st = {"kind": "arc", "c": (cx, cy), "r": r, "a0": a0, "a1": a1}
        if st is None:
            v = _bulge_pieces(dense if not is_closed else dense[:-1] if len(dense) > 3 else dense, eps, rmax)
            st = {"kind": "poly", "v": v, "closed": bool(is_closed)}
        st["w"] = w
        st["comp"] = cid
        st["len"] = L
        strokes.append(st)
    if _debug is not None:
        _debug.update(E=E, pair=pair, chains=chains, inc=inc, node_pts=node_pts)
    rep("vectorize", 4, 5, "Kontroluji úplnost…")
    stats = {"strokes": len(strokes), "solids": len(solids), "edges": len(E), "components": int(n_comp - 1)}
    return {"strokes": strokes, "solids": solids, "stats": stats, "shape": (H, W), "dpi": dpi,
            "comp": comp, "comp_stats": cst}


# ------------------------------------------------------------------ rastrování (kontrola, metriky)
def stroke_points(st, step_px=2.0):
    """hustá čára tahu v px"""
    k = st["kind"]
    if k == "poly":
        return _poly_from_bulge(st["v"], st.get("closed", False), step_px)
    if k in ("arc", "circle"):
        cx, cy = st["c"]
        r = st["r"]
        a0, a1 = st["a0"], st["a1"]
        m = max(8, int(abs(a1 - a0) * r / step_px))
        t = np.linspace(a0, a1, m + 1)
        return np.stack([cx + r * np.cos(t), cy + r * np.sin(t)], 1)
    if k == "dot":
        return np.array([st["c"]])
    return np.zeros((0, 2))


def rasterize(strokes, solids, shape, scale=1.0, width_add=0.0):
    """vykreslí tahy (s tloušťkou) do masky 0/1"""
    H, W = shape
    out = np.zeros((int(round(H * scale)), int(round(W * scale))), np.uint8)
    for st in strokes:
        w = max(1, int(round((st["w"] + width_add) * scale)))
        if st["kind"] == "dot":
            cx, cy = st["c"]
            cv2.circle(out, (int(round(cx * scale * 4)), int(round(cy * scale * 4))), max(1, int(round((st["r"] + width_add / 2) * scale * 4))), 1, -1, shift=2)
            continue
        P = stroke_points(st)
        if len(P) < 2:
            continue
        cv2.polylines(out, [np.round(P * scale * 4).astype(np.int32)], bool(st.get("closed")), 1, w, cv2.LINE_8, shift=2)
    for so in solids:
        cv2.fillPoly(out, [np.round(r * scale * 4).astype(np.int32) for r in so["rings"]], 1, cv2.LINE_8, shift=2)
    return out
