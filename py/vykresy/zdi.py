"""
Zdi, otvory, sloupy a osy z kresby ze skenu (docs/pravidla-vykresu.md, body 3 a 8).

Pracuje nad roztříděnými tahy (classify.Classifier, px listu) a vrací čisté prvky v px:
  - zeď = dva rovnoběžné líce (vodorovné/svislé), mezi nimi šrafa / osa / nic; tloušťka z kót (AI) nebo
    zaokrouhlená na typickou hodnotu („nekótováno“), rohy a napojení uzavřené prodloužením k líci sousední zdi,
    stejný materiál se v DXF sloučí (sjednocení obdélníků), různý zůstane oddělený rozhraním
  - otvor = mezera mezi dvěma zdmi se stejnými líci: dveře (oblouk v mezeře), okno (čáry podél zdi v mezeře), jinak otvor
  - sloup = malá křížově šrafovaná oblast
  - osa (čerchovaná z kresby) se spáruje se zdí/sloupem a umístí do středu mezi líci, pokud ji kóty neurčují jinak;
    osa kreslená mimo střed bez kóty → upozornění do KONTROLA
"""
from __future__ import annotations

import math

import cv2
import numpy as np

class Deskew:
    """drobný sklon / zkosení listu (fotka): vodorovné čáry mají úhel th, svislé odchylku tv od 90°.
    Ve vyrovnaných souřadnicích jsou zdi přesně vodorovné/svislé."""

    def __init__(self, c):
        hs, vs = [], []
        for i, a, b, L, d in c._straight_long(min_len_mm=15.0, max_w_mm=10.0, tol_mm=0.4):
            ang = math.degrees(math.atan2(d[1], d[0]))
            ang = (ang + 90) % 180 - 90                    # −90..90
            if abs(ang) < 4:
                hs += [ang] * int(L)
            elif abs(abs(ang) - 90) < 4:
                vs += [(ang - 90 if ang > 0 else ang + 90)] * int(L)
        th = math.radians(float(np.median(hs))) if hs else 0.0
        tv = math.radians(float(np.median(vs))) if vs else 0.0
        # x' = x − tan(tv)·y (svislé čáry svislé),  y' = y − tan(th)·x (vodorovné vodorovné)
        self.M = np.array([[1.0, -math.tan(tv)], [-math.tan(th), 1.0]])
        self.Mi = np.linalg.inv(self.M)
        self.th, self.tv = math.degrees(th), math.degrees(tv)

    def S(self, P):
        return np.asarray(P, float).reshape(-1, 2) @ self.M.T

    def Si(self, Q):
        return np.asarray(Q, float).reshape(-1, 2) @ self.Mi.T


TYPICAL = [65, 80, 100, 115, 125, 140, 150, 175, 200, 240, 250, 290, 300, 365, 375, 400, 440, 450, 500, 600]
FACE_OK = (None, "KRESBA_ZDI", "KRESBA_OTVORY", "KRESBA_POHLED", "KRESBA_HRANY_NAD", "KRESBA_KOTY")


def _face_lines(c):
    """líce: přímé vodorovné/svislé tahy spojené do souvislých čar → [{o, pos, t0, t1, w, ids}] (px)"""
    rows = []
    D = c._dsk
    # přímé úseky lomených čar (dlouhé čáry z fotky jsou mírně prohnuté – celé by neprošly testem přímosti)
    for r in c._segments_exploded():
        i = int(r[0])
        if c.layer[i] not in FACE_OK or r[5] < c.px(1.5):
            continue
        a, b = D.S([r[1:3], r[3:5]])
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
        if min(ang, 180 - ang) < 3:
            rows.append(("h", (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0]), c.st[i]["w"], i))
        elif abs(ang - 90) < 3:
            rows.append(("v", (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1]), c.st[i]["w"], i))
    lines = []
    for o in ("h", "v"):
        rs = sorted([r for r in rows if r[0] == o], key=lambda r: r[1])
        clusters = []
        for r in rs:
            if clusters and r[1] - clusters[-1][-1][1] <= c.px(0.5) + r[4] / 2:
                clusters[-1].append(r)
            else:
                clusters.append([r])
        for cl in clusters:
            cl.sort(key=lambda r: r[2])
            cur = None
            for r in cl:
                if cur and r[2] - cur["t1"] <= c.px(1.2):
                    cur["t1"] = max(cur["t1"], r[3])
                    cur["ids"].append(r[5])
                    cur["koty"] = cur["koty"] or c.layer[r[5]] == "KRESBA_KOTY"
                    cur["pw"].append((r[1], r[3] - r[2], r[4]))
                else:
                    cur = {"o": o, "t0": r[2], "t1": r[3], "ids": [r[5]], "pw": [(r[1], r[3] - r[2], r[4])], "koty": False}
                    lines.append(cur)
    for ln in lines:
        wsum = sum(p[1] for p in ln["pw"]) or 1.0
        ln["pos"] = sum(p[0] * p[1] for p in ln["pw"]) / wsum
        ln["w"] = sum(p[2] * p[1] for p in ln["pw"]) / wsum
        ln["L"] = ln["t1"] - ln["t0"]
        # líc „z kót“ jen když kóty tvoří většinu jeho délky (jeden špatně zařazený kousek nevadí)
        kl = sum(p[1] for p, i in zip(ln["pw"], ln["ids"]) if c.layer[i] == "KRESBA_KOTY")
        ln["koty"] = kl > 0.5 * wsum
    return [ln for ln in lines if ln["L"] >= c.px(3.0)]


def _band_content(c, o, c0, c1, t0, t1):
    """co je mezi líci: šrafa (typ), osa, nic"""
    kinds = {}
    D = c._dsk
    for h in c.hatches:
        if "poly_px" not in h or h.get("source") != "kresba":
            continue
        p = D.S(np.asarray(h["poly_px"], float).mean(0))[0]
        along, across = (p[0], p[1]) if o == "h" else (p[1], p[0])
        if t0 <= along <= t1 and c0 <= across <= c1:
            kinds[h["pattern"]] = kinds.get(h["pattern"], 0) + len(h.get("members", []))
    hatch = max(kinds, key=kinds.get) if kinds else None
    n_srafa = n_axis = 0
    for i, lay in enumerate(c.layer):
        if lay not in ("KRESBA_SRAFY", "KRESBA_OSY", "KRESBA_SKRYTE", "KRESBA_HRANY_NAD"):
            continue
        b = c.bb[i]
        cx, cy = c._dsk.S(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))[0]
        along, across = (cx, cy) if o == "h" else (cy, cx)
        if t0 <= along <= t1 and c0 + 1 < across < c1 - 1:
            if lay == "KRESBA_SRAFY":
                n_srafa += 1
            else:
                # osa/čárkovaná čára PODÉL zdi (ne čára, která pás jen kříží)
                bw, bh = b[2] - b[0], b[3] - b[1]
                if (bw > 2 * bh) if o == "h" else (bh > 2 * bw):
                    n_axis += 1
    if hatch is None and n_srafa >= 4:
        hatch = "lines"
    return hatch, n_srafa, n_axis


def _face_rows(c):
    """všechny přímé vodorovné/svislé kusy líců ve vyrovnaných souřadnicích (bez spojování): (o, pos, t0, t1, w, i)"""
    rows = []
    D = c._dsk
    for r in c._segments_exploded():
        i = int(r[0])
        if c.layer[i] not in FACE_OK + ("KRESBA_SRAFY",) or r[5] < c.px(1.5):
            continue
        a, b = D.S([r[1:3], r[3:5]])
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
        if min(ang, 180 - ang) < 3:
            rows.append(("h", (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0]), c.st[i]["w"], i))
        elif abs(ang - 90) < 3:
            rows.append(("v", (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1]), c.st[i]["w"], i))
    return rows


def _hatch_walls(c, faces):
    """zeď = šrafa mezi dvěma líci (pravidla bod 8): tahy šrafy se slijí do pásu (raster), pás → obdélník,
    k jeho podélným okrajům se přichytí nejbližší líce (i přerušené popisy a kótami)"""
    D = c._dsk
    H, W = c.shape
    sc = 0.25
    pad = 200
    # krátké šikmé přímé tahy (šrafa) – i ty, které třídění zařadilo jinam (kromě textu a kót)
    ids, dirs = [], []
    for i, a, b, L, d in c._straight_long(min_len_mm=0.8, max_w_mm=max(0.9, 2 * c.w_thin), tol_mm=0.3):
        if c.layer[i] in ("TEXT_KRESBA", "KRESBA_KOTY", "KRESBA_OSY") or L > c.px(12):
            continue
        ang = math.degrees(math.atan2(d[1], d[0])) % 180
        if 20 < ang < 70:
            ids.append(i)
            dirs.append(0)
        elif 110 < ang < 160:
            ids.append(i)
            dirs.append(1)
    ids += [i for i, l in enumerate(c.layer) if l == "KRESBA_SRAFY" and c.st[i]["kind"] == "poly" and i not in set(ids)]
    dirs += [2] * (len(ids) - len(dirs))
    if not ids:
        return [], set()
    m = np.zeros((int((H + 2 * pad) * sc), int((W + 2 * pad) * sc)), np.uint8)
    md = [np.zeros_like(m), np.zeros_like(m)]
    for i, dr in zip(ids, dirs):
        q = np.round((D.S(c.P[i]) + pad) * sc * 4).astype(np.int32)
        cv2.polylines(m, [q], False, 1, 1, cv2.LINE_8, shift=2)
        if dr < 2:
            cv2.polylines(md[dr], [q], False, 1, 1, cv2.LINE_8, shift=2)
    k = max(3, int(c.px(2.2) * sc) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    rows = _face_rows(c)
    walls = []
    used_faces = set()
    blobs = []
    # sloupy: kompaktní samostatné šrafované plochy
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    for kk in range(1, n):
        x, y, w, h, area = st[kk]
        bw, bh = w / sc, h / sc
        if area < 0.45 * w * h or max(bw, bh) / max(1e-9, min(bw, bh)) >= 2.5 or not (c.px(2.5) <= max(bw, bh) <= c.px(25)):
            continue
        sub = lab[y:y + h, x:x + w] == kk
        n0, n1 = int((md[0][y:y + h, x:x + w] & sub).sum()), int((md[1][y:y + h, x:x + w] & sub).sum())
        if min(n0, n1) > 0.3 * max(n0, n1):
            c.columns_px = getattr(c, "columns_px", []) + [{"x0": x / sc - pad, "y0": y / sc - pad, "x1": (x + w) / sc - pad,
                                                            "y1": (y + h) / sc - pad, "deskewed": True}]
    # pásy zdí: otevření dlouhým vodorovným / svislým prvkem rozdělí prstenec zdí na jednotlivé zdi
    kl = max(5, int(c.px(12) * sc))
    for o, ker in (("h", (kl, 1)), ("v", (1, kl))):
        mo = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, ker))
        n, lab, st, _ = cv2.connectedComponentsWithStats(mo, connectivity=8)
        for kk in range(1, n):
            x, y, w, h, area = st[kk]
            thick = (h if o == "h" else w) / sc
            if area < 0.45 * w * h or thick > c.px(25) or thick < c.px(0.8):
                continue
            sub = lab[y:y + h, x:x + w] == kk
            n0, n1 = int((md[0][y:y + h, x:x + w] & sub).sum()), int((md[1][y:y + h, x:x + w] & sub).sum())
            blobs.append({"o": o, "x0": x / sc - pad, "y0": y / sc - pad, "x1": (x + w) / sc - pad, "y1": (y + h) / sc - pad,
                          "n0": n0, "n1": n1})
    # kusy jednoho šrafovaného pásu přerušené textem / kótou → spojit (stejný pás napříč, mezera ≤ 15 mm)
    changed = True
    while changed:
        changed = False
        for i in range(len(blobs)):
            for j in range(i + 1, len(blobs)):
                A, B = blobs[i], blobs[j]
                if A["o"] != B["o"]:
                    continue
                for o in (A["o"],):
                    a0, a1, b0, b1 = ("y0", "y1", "x0", "x1") if o == "h" else ("x0", "x1", "y0", "y1")
                    ov = min(A[a1], B[a1]) - max(A[a0], B[a0])
                    th = max(A[a1] - A[a0], B[a1] - B[a0])
                    gap = max(A[b0], B[b0]) - min(A[b1], B[b1])
                    if ov > 0.7 * th and gap <= c.px(15) and th <= c.px(25):
                        # šrafa stejného druhu (směry čar)
                        da = "x" if A["n0"] > 2 * A["n1"] else "y" if A["n1"] > 2 * A["n0"] else "k"
                        db = "x" if B["n0"] > 2 * B["n1"] else "y" if B["n1"] > 2 * B["n0"] else "k"
                        if da != db and "k" not in (da, db):
                            continue
                        if gap > c.px(0.5):
                            L_, R_ = (A, B) if A[b0] < B[b0] else (B, A)
                            if _has_jambs(c, rows, o, max(A[a0], B[a0]), min(A[a1], B[a1]), L_[b1], R_[b0]):
                                continue                 # mezera s ostěním = otvor
                        blobs[i] = {"o": A["o"], "x0": min(A["x0"], B["x0"]), "y0": min(A["y0"], B["y0"]), "x1": max(A["x1"], B["x1"]),
                                    "y1": max(A["y1"], B["y1"]), "n0": A["n0"] + B["n0"], "n1": A["n1"] + B["n1"]}
                        blobs.pop(j)
                        changed = True
                        break
                if changed:
                    break
            if changed:
                break
    for B in blobs:
        x0, y0, x1, y1 = B["x0"], B["y0"], B["x1"], B["y1"]
        bw, bh = x1 - x0, y1 - y0
        cross = min(B["n0"], B["n1"]) > 0.3 * max(B["n0"], B["n1"])
        o = B["o"]
        if (bw if o == "h" else bh) < max(c.px(8), 2.5 * (bh if o == "h" else bw)):
            continue
        a0, a1 = (x0, x1) if o == "h" else (y0, y1)
        b0, b1 = (y0, y1) if o == "h" else (x0, x1)
        if not (c.px(0.8) <= b1 - b0 <= c.px(25)):
            continue

        def snap(edge, outward):
            """vážená poloha líců u okraje pásu (směrem ven do 1,5 mm, dovnitř 0,8 mm)"""
            sel, wsum = [], 0.0
            for r in rows:
                if r[0] != o:
                    continue
                ov = min(r[3], a1) - max(r[2], a0)
                if ov <= 0:
                    continue
                dpos = (r[1] - edge) * outward
                if -c.px(0.8) <= dpos <= c.px(1.5):
                    sel.append((r[1], ov, r[5]))
                    wsum += ov
            if wsum < 0.25 * (a1 - a0):
                return edge, []
            return sum(p * w_ for p, w_, _ in sel) / wsum, [i for _, _, i in sel]
        c0, f0 = snap(b0, -1)
        c1, f1 = snap(b1, +1)
        used_faces.update(f0 + f1)
        walls.append({"o": o, "c0": c0, "c1": c1, "t0": a0, "t1": a1, "hatch": "cross" if cross else "lines", "nosna": True,
                      "faces": f0 + f1, "axis_inside": 0, "src": "srafa"})
    # líce použité šrafovanými zdmi vyřadit z párování
    used = {k for k, F in enumerate(faces) if set(F["ids"]) & used_faces}
    return walls, used


def find_walls(c):
    faces = _face_lines(c)
    walls, used = _hatch_walls(c, faces)
    pairs = []
    for i, A in enumerate(faces):
        for j in range(i + 1, len(faces)):
            B = faces[j]
            if A["o"] != B["o"]:
                continue
            dpos = abs(A["pos"] - B["pos"])
            if not (c.px(0.8) <= dpos <= c.px(15)):
                continue
            ov = min(A["t1"], B["t1"]) - max(A["t0"], B["t0"])
            if ov < max(c.px(3.0), 0.5 * min(A["L"], B["L"])):
                continue
            pairs.append((dpos, i, j, ov))
    pairs.sort(key=lambda p: (-p[3], p[0]))          # nejdelší společný úsek líců první (ne nejbližší krátké kusy)
    for dpos, i, j, ov in pairs:
        if i in used or j in used:
            continue
        A, B = faces[i], faces[j]
        lo, hi = sorted((A, B), key=lambda f: f["pos"])
        # mezi líci nesmí ležet další líc, který se s nimi překrývá (to by byla užší zeď)
        blocked = False
        for k, F in enumerate(faces):
            if k in (i, j) or F["o"] != A["o"]:
                continue
            if lo["pos"] + c.px(0.3) < F["pos"] < hi["pos"] - c.px(0.3) and F["L"] >= 0.3 * min(A["L"], B["L"]):
                if min(F["t1"], A["t1"], B["t1"]) - max(F["t0"], A["t0"], B["t0"]) > 0.5 * F["L"]:
                    blocked = True
                    break
        if blocked:
            continue
        t0, t1 = max(A["t0"], B["t0"]), min(A["t1"], B["t1"])
        hatch, n_srafa, n_axis = _band_content(c, A["o"], lo["pos"], hi["pos"], t0, t1)
        thick_faces = min(A["w"], B["w"]) * c.mmp >= max(c.thick_min, 1.6 * c.w_thin)
        if (A.get("koty") and B.get("koty")) or ((A.get("koty") or B.get("koty")) and not hatch and n_axis < 3):
            continue                                     # čára zařazená do kót jako líc jen u zdi se šrafou nebo osou
        if hatch is None and n_axis == 0 and not thick_faces and dpos > c.px(6):
            continue                                     # dvě vzdálené tenké rovnoběžky bez výplně nejsou zeď
        # dvojice líců uvnitř už nalezené šrafované zdi není další zeď
        if any(W["o"] == A["o"] and min(W["c1"], hi["pos"]) - max(W["c0"], lo["pos"]) > 0.3 * (hi["pos"] - lo["pos"])
               and min(W["t1"], t1) - max(W["t0"], t0) > 0.3 * (t1 - t0) for W in walls):
            continue
        used.update((i, j))
        walls.append({"o": A["o"], "c0": lo["pos"], "c1": hi["pos"], "t0": t0, "t1": t1, "hatch": hatch,
                      "nosna": bool(hatch) or thick_faces, "faces": A["ids"] + B["ids"], "axis_inside": n_axis})
    walls = _merge_walls(c, walls)
    # krátké kusy nejsou zdi (zeď je delší než 2,5× tloušťka a aspoň 8 mm na papíře)
    walls = [W for W in walls if (W["t1"] - W["t0"]) >= max(c.px(8), 2.5 * (W["c1"] - W["c0"]))]
    return walls, faces


def _jamb_rows(c):
    """krátké kousky čar pro ostění (≥ 0,5 mm, do 15° od osy, kromě textu) – ve vyrovnaných souřadnicích"""
    if getattr(c, "_jr", None) is not None:
        return c._jr
    rows = []
    D = c._dsk
    for r in c._segments_exploded():
        i = int(r[0])
        if c.layer[i] in ("TEXT_KRESBA",) or r[5] < c.px(0.5):
            continue
        a, b = D.S([r[1:3], r[3:5]])
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
        if min(ang, 180 - ang) < 15:
            rows.append(("h", (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0]), 0, i))
        elif abs(ang - 90) < 15:
            rows.append(("v", (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1]), 0, i))
    c._jr = rows
    return rows


def _has_jambs(c, rows, o, c0, c1, g0, g1):
    """ostění na obou koncích mezery g0..g1 (kolmá čára přes ≥ 60 % tloušťky zdi)"""
    po = "v" if o == "h" else "h"
    rows = _jamb_rows(c)

    def jamb(t):
        cov = 0.0
        for r in rows:
            if r[0] == po and abs(r[1] - t) < c.px(1.0):
                cov += max(0.0, min(r[3], c1) - max(r[2], c0))
        return cov >= 0.6 * (c1 - c0)
    return jamb(g0) and jamb(g1)


def _merge_walls(c, walls):
    """zdi se stejnou orientací, které se překrývají napříč (> 50 %) a podél se překrývají nebo dotýkají → jedna zeď"""
    rows = _face_rows(c)
    changed = True
    while changed:
        changed = False
        for i in range(len(walls)):
            for j in range(i + 1, len(walls)):
                A, B = walls[i], walls[j]
                if A["o"] != B["o"]:
                    continue
                ov_c = min(A["c1"], B["c1"]) - max(A["c0"], B["c0"])
                if ov_c < 0.3 * min(A["c1"] - A["c0"], B["c1"] - B["c0"]):
                    continue
                # šrafovaná zeď přerušená textem/kótou se spojí přes mezeru do 15 mm, ostatní jen když se dotýkají
                gap_ok = c.px(15) if (A.get("src") == "srafa" and B.get("src") == "srafa") else c.px(0.5)
                gap = max(A["t0"], B["t0"]) - min(A["t1"], B["t1"])
                if gap > gap_ok:
                    continue
                if gap > c.px(0.5):
                    L_, R_ = (A, B) if A["t0"] < B["t0"] else (B, A)
                    if _has_jambs(c, rows, A["o"], min(A["c0"], B["c0"]), max(A["c1"], B["c1"]), L_["t1"], R_["t0"]):
                        continue                         # mezera s ostěním = otvor, nespojovat
                la, lb = A["t1"] - A["t0"], B["t1"] - B["t0"]
                keep = A if (A.get("src") == "srafa") >= (B.get("src") == "srafa") and la >= lb else B
                walls[i] = dict(keep, t0=min(A["t0"], B["t0"]), t1=max(A["t1"], B["t1"]), faces=A["faces"] + B["faces"],
                                hatch=A["hatch"] or B["hatch"], nosna=A["nosna"] or B["nosna"])
                walls.pop(j)
                changed = True
                break
            if changed:
                break
    return walls


def _openings(c, walls):
    """mezera mezi dvěma zdmi se stejnými líci → otvor (dveře / okno / otvor)"""
    ops = []
    rows = _face_rows(c)
    arcs = [(i, s) for i, s in enumerate(c.st) if s["kind"] == "arc"]
    for a in range(len(walls)):
        for b in range(len(walls)):
            A, B = walls[a], walls[b]
            if a == b or A["o"] != B["o"] or abs(A["c0"] - B["c0"]) > c.px(0.6) or abs(A["c1"] - B["c1"]) > c.px(0.6):
                continue
            gap = B["t0"] - A["t1"]
            if not (c.px(2.0) <= gap <= c.px(60)):
                continue
            # nejbližší zeď za A v téže linii
            if any(W is not A and W is not B and W["o"] == A["o"] and abs(W["c0"] - A["c0"]) < c.px(0.6) and A["t1"] < W["t0"] < B["t0"]
                   for W in walls):
                continue
            c0, c1 = min(A["c0"], B["c0"]), max(A["c1"], B["c1"])
            g0, g1 = A["t1"], B["t0"]
            width = g1 - g0
            # ostění: kolmá čára přes tloušťku zdi na obou koncích mezery
            po = "v" if A["o"] == "h" else "h"

            if not _has_jambs(c, rows, A["o"], c0, c1, g0, g1):
                continue
            kind, hinge, arc = "otvor", None, None
            for i, s in arcs:
                cx, cy = s["c"]
                along, across = (cx, cy) if A["o"] == "h" else (cy, cx)
                if abs(s["r"] - width) < 0.25 * width and min(abs(along - g0), abs(along - g1)) < c.px(1.5) and c0 - c.px(2) <= across <= c1 + c.px(2):
                    kind, hinge, arc = "door", (cx, cy), s
                    break
            if kind == "otvor":
                n_par = 0
                for i, lay in enumerate(c.layer):
                    b_ = c.bb[i]
                    if A["o"] == "h":
                        inside = b_[0] >= g0 - c.px(0.5) and b_[2] <= g1 + c.px(0.5) and b_[1] >= c0 - c.px(0.5) and b_[3] <= c1 + c.px(0.5)
                        par = (b_[2] - b_[0]) > 0.6 * width
                    else:
                        inside = b_[1] >= g0 - c.px(0.5) and b_[3] <= g1 + c.px(0.5) and b_[0] >= c0 - c.px(0.5) and b_[2] <= c1 + c.px(0.5)
                        par = (b_[3] - b_[1]) > 0.6 * width
                    if inside and par:
                        n_par += 1
                if n_par >= 2:
                    kind = "window"
            ops.append({"o": A["o"], "c0": c0, "c1": c1, "g0": g0, "g1": g1, "kind": kind, "hinge": hinge, "arc": arc})
    return ops


def _close_corners(c, walls):
    """konce zdí prodloužit k líci kolmé zdi (rohy a napojení bez mezer a přesahů)"""
    tol = c.px(1.5)
    for W in walls:
        for end in ("t0", "t1"):
            e = W[end]
            best = None
            for V in walls:
                if V is W or V["o"] == W["o"]:
                    continue
                # V: líce V.c0..c1 jsou napříč W (podél osy W), rozsah V.t0..t1 jde přes pás W
                if not (V["c0"] - tol <= e <= V["c1"] + tol):
                    continue
                if V["t1"] < W["c0"] - tol or V["t0"] > W["c1"] + tol:
                    continue
                same = (V["hatch"] == W["hatch"]) and (V["nosna"] == W["nosna"])
                # stejný materiál: až k vnějšímu líci (sloučí se), jiný: k bližšímu líci (rozhraní)
                if end == "t0":
                    target = V["c0"] if same else V["c1"]
                else:
                    target = V["c1"] if same else V["c0"]
                d = abs(target - e)
                if best is None or d < best[0]:
                    best = (d, target, V)
            if best is not None:
                W[end] = best[1]
                W.setdefault("joins", []).append(end)
    return walls


def _round_thickness(c, W, model_dims):
    """tloušťka z kót (AI) nebo zaokrouhlená na typickou hodnotu → (tloušťka mm modelu, kótováno?)"""
    k = c.map.k
    meas = (W["c1"] - W["c0"]) * k
    for d in model_dims or []:
        if d.get("type") != "linear" or not d.get("value"):
            continue
        p = c.map.inv([d["p1"], d["p2"]])
        if W["o"] == "h" and d.get("angle") == 90:
            a, b = sorted(p[:, 1])
            if abs(a - W["c0"]) < c.px(0.6) and abs(b - W["c1"]) < c.px(0.6):
                return float(d["value"]), True
        if W["o"] == "v" and d.get("angle") == 0:
            a, b = sorted(p[:, 0])
            if abs(a - W["c0"]) < c.px(0.6) and abs(b - W["c1"]) < c.px(0.6):
                return float(d["value"]), True
    t = min(TYPICAL, key=lambda v: abs(v - meas))
    if abs(t - meas) > 0.25 * meas:
        t = round(meas / 5) * 5
    return float(t), False


def _columns(c):
    cols = []
    for C in getattr(c, "columns_px", []):
        C = dict(C)
        if not C.get("deskewed"):
            q = c._dsk.S([(C["x0"], C["y0"]), (C["x1"], C["y1"])])
            C["x0"], C["y0"], C["x1"], C["y1"] = q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()
        # stejný sloup dvakrát (křížek + šrafa) → jednou
        if any(abs(C["x0"] - E["x0"]) < c.px(2) and abs(C["y0"] - E["y0"]) < c.px(2) for E in cols):
            continue
        cols.append(C)
    for h in c.hatches:
        if h.get("source") != "kresba" or h["pattern"] not in ("cross",) or "poly_px" not in h:
            continue
        p = c._dsk.S(np.asarray(h["poly_px"], float))
        x0, y0 = p.min(0)
        x1, y1 = p.max(0)
        w, hh = x1 - x0, y1 - y0
        if max(w, hh) <= c.px(25) and max(w, hh) / max(1e-9, min(w, hh)) <= 2.5:
            cols.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "ids": h["members"]})
    return cols


def _axes(c, walls, cols):
    """osy z kresby: spárovat se zdí/sloupem, poloha = střed mezi líci, pokud ji neurčuje kóta"""
    out = []
    marks = []                                       # polohy kótovacích značek (pro „okótovanou“ osu)
    for f in getattr(c, "dims_found", []):
        for p in f["pos"]:
            marks.append(f["a"] + f["d"] * p)
    marks = c._dsk.S(np.array(marks).reshape(-1, 2)) if marks else np.zeros((0, 2))
    for p0, p1 in getattr(c, "axes", []):
        p0, p1 = c._dsk.S([p0, p1])
        d = p1 - p0
        L = float(np.hypot(*d))
        if L < c.px(15):
            continue                                     # osa = delší čerchovaná čára
        ang = math.degrees(math.atan2(d[1], d[0])) % 180
        if min(ang, 180 - ang) < 3:
            o, pos, t0, t1 = "h", (p0[1] + p1[1]) / 2, min(p0[0], p1[0]), max(p0[0], p1[0])
        elif abs(ang - 90) < 3:
            o, pos, t0, t1 = "v", (p0[0] + p1[0]) / 2, min(p0[1], p1[1]), max(p0[1], p1[1])
        else:
            out.append({"o": "d", "p0": p0, "p1": p1, "pos": None, "dev": None, "wall": None, "kotovana": False})
            continue
        best = None
        for W in walls:
            # osa leží ve zdi, nebo k ní vede (konec osy do 15 mm od zdi – osa nad budovou s kroužkem)
            if W["o"] != o or min(W["t1"], t1) - max(W["t0"], t0) < -c.px(15):
                continue
            th = W["c1"] - W["c0"]
            if W["c0"] <= pos <= W["c1"]:
                dev = pos - (W["c0"] + W["c1"]) / 2
                if best is None or abs(dev) < abs(best[0]):
                    best = (dev, W, th)
        for C in cols:
            a0, a1 = (C["y0"], C["y1"]) if o == "h" else (C["x0"], C["x1"])
            b0, b1 = (C["x0"], C["x1"]) if o == "h" else (C["y0"], C["y1"])
            if a0 <= pos <= a1 and min(b1, t1) - max(b0, t0) > -c.px(30):
                dev = pos - (a0 + a1) / 2
                if best is None or abs(dev) < abs(best[0]):
                    best = (dev, {"c0": a0, "c1": a1, "o": o, "column": True}, a1 - a0)
        kot = False
        if len(marks):
            q = marks[:, 1] if o == "h" else marks[:, 0]
            kot = bool((np.abs(q - pos) < c.px(0.4)).any())
        if best is None:
            out.append({"o": o, "p0": p0, "p1": p1, "pos": pos, "t0": t0, "t1": t1, "dev": None, "wall": None, "kotovana": kot})
            continue
        dev, W, th = best
        center = (W["c0"] + W["c1"]) / 2
        new_pos = pos if (kot and abs(dev) > c.px(0.15)) else center
        out.append({"o": o, "pos": new_pos, "drawn": pos, "t0": t0, "t1": t1, "dev": dev, "wall": W, "kotovana": kot,
                    "thick": th, "column": bool(W.get("column"))})
    return out


def run(c, model=None):
    """vrací slovník prvků v px; mění c.layer (kresba stěn, otvorů, os)"""
    c._dsk = Deskew(c)
    c._jr = None
    walls, faces = find_walls(c)
    ops = _openings(c, walls)
    walls = _close_corners(c, walls)
    cols = _columns(c)
    axes = _axes(c, walls, cols)
    mdims = (model or {}).get("dims") or []
    for W in walls:
        W["thick_mm"], W["kotovano"] = _round_thickness(c, W, mdims)
        for i in W["faces"]:
            if c.layer[i] in (None, "KRESBA_POHLED", "KRESBA_HRANY_NAD", "KRESBA_KOTY"):
                c.layer[i] = "KRESBA_ZDI"
    # tahy uvnitř zdí (zbytky šrafy, kousky líců) a v otvorech
    for i in range(len(c.st)):
        if c.layer[i] is not None:
            continue
        b = c.bb[i]
        cx, cy = c._dsk.S(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))[0]
        for W in walls:
            along, across = (cx, cy) if W["o"] == "h" else (cy, cx)
            if W["t0"] - c.px(0.5) <= along <= W["t1"] + c.px(0.5) and W["c0"] - c.px(0.4) <= across <= W["c1"] + c.px(0.4):
                c.layer[i] = "KRESBA_SRAFY" if W["hatch"] else "KRESBA_ZDI"
                break
        else:
            for O in ops:
                along, across = (cx, cy) if O["o"] == "h" else (cy, cx)
                if O["g0"] - c.px(0.5) <= along <= O["g1"] + c.px(0.5) and O["c0"] - c.px(1) <= across <= O["c1"] + c.px(1):
                    c.layer[i] = "KRESBA_OTVORY"
                    break
    for O in ops:
        if O.get("arc") is not None:
            for i, s in enumerate(c.st):
                if s is O["arc"]:
                    c.layer[i] = "KRESBA_OTVORY"
    return {"walls": walls, "openings": ops, "columns": cols, "axes": axes, "faces": len(faces)}


# ------------------------------------------------------------------ převod do mm (pro dxfout)
def _corners_px(c, o, c0, c1, t0, t1):
    """obdélník ve vyrovnaných souřadnicích → 4 rohy v px listu"""
    if o == "h":
        q = [(t0, c0), (t1, c0), (t1, c1), (t0, c1)]
    else:
        q = [(c0, t0), (c1, t0), (c1, t1), (c0, t1)]
    return c._dsk.Si(q)


def _rect_mm(c, o, c0, c1, t0, t1):
    q = c.map.fwd(_corners_px(c, o, c0, c1, t0, t1))
    x0, x1 = q[:, 0].min(), q[:, 0].max()
    y0, y1 = q[:, 1].min(), q[:, 1].max()
    return x0, y0, x1, y1


def export(c, res):
    """zdi (sjednocené podle materiálu), otvory, sloupy, osy v mm modelu + upozornění"""
    k = c.map.k
    out = {"walls": [], "openings": [], "columns": [], "axes": [], "warnings": [], "stats": {}}
    groups = {}
    for W in res["walls"]:
        # líce podle tloušťky z kót / zaokrouhlené, souměrně kolem osy (ve vyrovnaných souřadnicích px)
        center = (W["c0"] + W["c1"]) / 2
        half = W["thick_mm"] / k / 2
        if W["o"] == "h":
            rect = (W["t0"], center - half, W["t1"], center + half)
        else:
            rect = (center - half, W["t0"], center + half, W["t1"])
        key = ("ZDIVO_NOSNE" if W["nosna"] else "ZDIVO_PRICKY", W["hatch"] or "")
        groups.setdefault(key, []).append((rect, W))
    for (layer, hatch), items in groups.items():
        loops = _union_loops([r for r, _ in items], 1.0)
        loops = [[tuple(p) for p in c.map.fwd(c._dsk.Si(lp))] for lp in loops]
        labels = []
        for r, W in items:
            if W["kotovano"]:
                continue
            p = c.map.fwd(c._dsk.Si([((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)]))[0]
            labels.append({"p": (float(p[0]), float(p[1])), "text": f"{W['thick_mm']:.0f} nekótováno", "rot": 0 if W["o"] == "h" else 90})
        out["walls"].append({"layer": layer, "material": hatch, "loops": loops,
                             "thick": sorted({W["thick_mm"] for _, W in items}), "labels": labels})
    for O in res["openings"]:
        r = _rect_mm(c, O["o"], O["c0"], O["c1"], O["g0"], O["g1"])
        O["corners_mm"] = [tuple(p) for p in c.map.fwd(_corners_px(c, O["o"], O["c0"], O["c1"], O["g0"], O["g1"]))]
        hinge = None
        if O.get("hinge") is not None:
            hinge = tuple(c.map.fwd([O["hinge"]])[0])        # pant je v px listu (střed oblouku)
        out["openings"].append({"rect": r, "corners": O["corners_mm"], "wall_o": O["o"], "kind": O["kind"], "hinge": hinge,
                                "width": (r[2] - r[0]) if O["o"] == "h" else (r[3] - r[1])})
    for C in res["columns"]:
        q = c.map.fwd(c._dsk.Si([(C["x0"], C["y0"]), (C["x1"], C["y0"]), (C["x1"], C["y1"]), (C["x0"], C["y1"])]))
        out["columns"].append([tuple(p) for p in q])
    devs = []
    for A in res["axes"]:
        if A["o"] == "d" or A.get("pos") is None:
            continue
        ext = 3.0 / c.mmp                                   # osa přesahuje o 3 mm papíru
        if A["o"] == "h":
            q = c.map.fwd(c._dsk.Si([(A["t0"] - ext, A["pos"]), (A["t1"] + ext, A["pos"])]))
        else:
            q = c.map.fwd(c._dsk.Si([(A["pos"], A["t0"] - ext), (A["pos"], A["t1"] + ext)]))
        out["axes"].append({"p1": tuple(q[0]), "p2": tuple(q[1]), "kotovana": A["kotovana"], "wall": A.get("wall") is not None})
        if A.get("dev") is not None:
            dev_mm = abs(A["dev"]) * c.mmp
            devs.append(dev_mm)
            th = A["thick"]
            if not A["kotovana"] and abs(A["dev"]) > max(c.px(0.3), 0.1 * th):
                mid = ((q[0][0] + q[1][0]) / 2, (q[0][1] + q[1][1]) / 2)
                what = "sloupu" if A.get("column") else "zdi"
                out["warnings"].append({"level": "warn", "kind": "axis_offset", "p": mid, "x": None, "y": None,
                                        "text": f"Osa je kreslená {dev_mm:.2f} mm (papír) mimo střed {what} a kóty její polohu neurčují – v DXF posunuta do osy {what}. Ověřte."})
    st = out["stats"]
    st["walls"] = len(res["walls"])
    st["walls_kotovane"] = sum(1 for W in res["walls"] if W["kotovano"])
    st["openings"] = {k_: sum(1 for O in res["openings"] if O["kind"] == k_) for k_ in ("door", "window", "otvor")}
    st["columns"] = len(res["columns"])
    st["axes"] = len(out["axes"])
    st["axes_paired"] = len(devs)
    st["axis_dev_mean_mm"] = float(np.mean(devs)) if devs else None
    st["axis_dev_max_mm"] = float(np.max(devs)) if devs else None
    return out


def _union_loops(rects, res_mm):
    """sjednocení obdélníků (mm) rastrem → uzavřené obrysy s otvory; vrcholy přichycené na hrany obdélníků"""
    if not rects:
        return []
    R = np.array(rects, float)
    lo = R[:, :2].min(0)
    xs = np.unique(np.concatenate([R[:, 0], R[:, 2]]))
    ys = np.unique(np.concatenate([R[:, 1], R[:, 3]]))
    # mřížka z hran obdélníků (přesné rohy bez zaokrouhlení)
    grid = np.zeros((len(ys) - 1, len(xs) - 1), np.uint8)
    for x0, y0, x1, y1 in R:
        i0, i1 = np.searchsorted(xs, x0), np.searchsorted(xs, x1)
        j0, j1 = np.searchsorted(ys, y0), np.searchsorted(ys, y1)
        grid[j0:j1, i0:i1] = 1
    up = np.kron(grid, np.ones((3, 3), np.uint8))
    up = np.pad(up, 1)
    cs, hier = cv2.findContours(up, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    loops = []

    def to_mm(cnt):
        pts = []
        for x, y in cnt.reshape(-1, 2):
            # buňka mřížky: index = (souřadnice-1)//3, hrana na konci/začátku buňky
            ix = (x - 1 + 1) // 3
            iy = (y - 1 + 1) // 3
            pts.append((float(xs[min(ix, len(xs) - 1)]), float(ys[min(iy, len(ys) - 1)])))
        out = []
        for p in pts:
            if not out or (abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6):
                out.append(p)
        if len(out) > 1 and out[0] == out[-1]:
            out.pop()
        return out
    for cnt in cs:
        lp = to_mm(cnt)
        if len(lp) >= 3:
            loops.append(lp)
    return loops
