"""Výběr few-shot ukázek: výřez skenu + SPRÁVNÉ čtení (z pravdy CAD) do lokální knihovny.

Ukázka je dvojice, kterou appka může poslat Claude před skutečným výřezem (viz js/ai.js, přepínač
cfg.fewshot): obrázek výřezu z jiného výkresu kanceláře a k němu vzorová odpověď ve stejném JSON jako
schéma čtení (SCHEMA v js/ai.js, souřadnice v px obrázku ukázky).

Jak vzniká:
  pravda (mm CAD) ──posun z porovnání──► mm modelu appky ──px_affine──► px skenu ──výřez, zmenšení──► px ukázky
Výběr výřezů: okna po skenu listu, každé se ohodnotí obsahem (kóty, zdi, otvory, texty, značky, výšky, osy)
a chybami appky v něm (tam ukázka pomůže nejvíc); hladově se vybírají okna, která přidají nejvíc nového.

Čísla kót v odpovědi jsou napsaná tak, jak jsou NA PAPÍŘE: převezme se přečtený text appky, když sedí
s pravdou, jinak se text odvodí z hodnoty a jednotky kót výkresu (cm: 31⁵). Texty se berou z CAD výkresu;
když se od čtení appky liší, ukázka dostane příznak k ověření (projektant mohl text v CAD změnit).
Ukázky se proto před použitím schvalují: náhled `<id>_nahled.jpg` a `uceni.py fewshot --schvalit <id>`.
"""
from __future__ import annotations

import base64
import json
import math
import os

import cv2
import numpy as np

from spolecne import dim_text_from_value, read_json, r3, write_json

CATS = ("dimensions", "walls", "openings", "texts", "element_marks", "levels", "axes")
CAP = {"dimensions": 8, "walls": 4, "openings": 3, "texts": 6, "element_marks": 3, "levels": 2, "axes": 2}
WEIGHT = {"dimensions": 3.0, "walls": 2.0, "openings": 1.5, "texts": 1.5, "element_marks": 1.5, "levels": 1.0, "axes": 1.0}
TEXT_CAT = {"room_number": "room_number", "room_name": "room_name", "area": "area", "level": "level", "mark": "mark",
            "axis": "axis", "label": "label", "note": "note", "title_block": "title_block"}


class Mapper:
    """pravda mm (CAD) → px skenu"""

    def __init__(self, app_model: dict, al: dict):
        A = app_model["px_affine"]
        self.x0, self.kx, self.y0, self.ky = A["x0"], A["kx"], A["y0"], A["ky"]
        self.dx, self.dy = al["dx"], al["dy"]
        self.mm_per_px = abs(self.kx)

    def px(self, p):
        X, Y = p[0] - self.dx, p[1] - self.dy
        return ((X - self.x0) / self.kx, (Y - self.y0) / self.ky)


def _inside(pt, t, m=0.0):
    x, y = pt
    return t[0] - m <= x <= t[2] + m and t[1] - m <= y <= t[3] + m


def _clip_seg(a, b, t):
    """úsečka a–b oříznutá obdélníkem t (Liang–Barsky) nebo None"""
    x1, y1 = a
    dx, dy = b[0] - x1, b[1] - y1
    u0, u1 = 0.0, 1.0
    for p, q in ((-dx, x1 - t[0]), (dx, t[2] - x1), (-dy, y1 - t[1]), (dy, t[3] - y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            u0 = max(u0, r)
        else:
            u1 = min(u1, r)
        if u0 > u1:
            return None
    return (x1 + u0 * dx, y1 + u0 * dy), (x1 + u1 * dx, y1 + u1 * dy)


def items_px(truth: dict, app_model: dict, cmp: dict, M: Mapper) -> dict:
    """prvky pravdy v px skenu (celý list) + co se má v ukázce psát"""
    unit = (app_model.get("drawing") or {}).get("dimension_unit") or "mm"
    dim_state = cmp["koty"]["polozky"]
    out = {k: [] for k in CATS}
    out["errors"] = []
    for d, st in zip(truth.get("dims", []), dim_state):
        a, b = M.px(d["p1"]), M.px(d["p2"])
        txt = st.get("app_text") if st["stav"] == "spravne" and st.get("app_text") else dim_text_from_value(d["value"], unit)
        out["dimensions"].append({"a": a, "b": b, "value_text": txt, "value_mm": d["value"]})
        if st["stav"] != "spravne":
            out["errors"].append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    for w in truth.get("wall_items", []):
        out["walls"].append({"a": M.px(w["p1"]), "b": M.px(w["p2"]), "t_px": w["thickness"] / M.mm_per_px, "t_mm": w["thickness"],
                             "material": w.get("material") or "unknown"})
    for w in cmp["zdi"]["polozky"]:
        if (w.get("pokryto_pct") or 0) < 90:
            out["errors"].append(M.px(((w["p1"][0] + w["p2"][0]) / 2, (w["p1"][1] + w["p2"][1]) / 2)))
    for o, st in zip(truth.get("openings", []), cmp["otvory"]["polozky"]):
        x0, y0, x1, y1 = o["rect"]
        if o["wall_o"] == "h":
            a, b = M.px((x0, (y0 + y1) / 2)), M.px((x1, (y0 + y1) / 2))
        else:
            a, b = M.px(((x0 + x1) / 2, y0)), M.px(((x0 + x1) / 2, y1))
        out["openings"].append({"a": a, "b": b, "kind": o["kind"], "label": o.get("label", ""), "width_mm": o.get("width_mm"),
                                "height_mm": o.get("height_mm")})
        if st["stav"] != "nalezen":
            out["errors"].append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    tstate = {id(t): s for t, s in zip(truth.get("texts", []), cmp["texty"]["polozky"])}
    for t in truth.get("texts", []):
        s = tstate.get(id(t), {})
        p = M.px(t["p"])
        cat = TEXT_CAT.get(t.get("category"), "other")
        rec = {"p": p, "text": t["text"], "h_px": (t.get("h") or 0) / M.mm_per_px, "rot": t.get("rot") or 0, "category": cat,
               "verify": s.get("stav") != "presne"}
        if cat == "mark":
            out["element_marks"].append(rec)
        elif cat == "level":
            out["levels"].append(rec)
        else:
            out["texts"].append(rec)
        if s.get("stav") == "chybi":
            out["errors"].append(p)
    for ax in truth.get("axes", []):
        out["axes"].append({"a": M.px(ax["p1"]), "b": M.px(ax["p2"]), "label": ax.get("label", ""),
                            "bubble": M.px(ax["bubble"]) if ax.get("bubble") else None})
    return out


def _text_inside(it, t):
    """celý text ve výřezu (odhad délky: 0,8 × výška na znak od bodu vložení) – useknuté texty ukázka nemá"""
    x, y = it["p"]
    w = len(it["text"]) * max(it.get("h_px") or 0, 10) * 0.8
    h = max(it.get("h_px") or 0, 10)
    return _inside((x, y), t) and _inside((x + w, y - h), t)


def _count(items, t):
    c = {}
    for k in CATS:
        n = 0
        for it in items[k]:
            if "p" in it:
                n += _text_inside(it, t)
            elif k == "dimensions":
                n += _inside(it["a"], t) and _inside(it["b"], t)
            else:
                n += _clip_seg(it["a"], it["b"], t) is not None
        c[k] = n
    c["errors"] = sum(_inside(p, t) for p in items["errors"])
    return c


def select_tiles(items, W, H, size, n, covered=None):
    """hladový výběr n oken (size × size px) – co nejvíc nových druhů obsahu a chyb appky, malý překryv"""
    step = max(100, size // 4)
    cands = []
    for y in range(0, max(1, H - size + 1), step):
        for x in range(0, max(1, W - size + 1), step):
            t = (x, y, min(W, x + size), min(H, y + size))
            cands.append((t, _count(items, t)))
    covered = dict(covered or {})
    chosen = []
    for _ in range(n):
        best = None
        for t, c in cands:
            if any(_iou(t, s) > 0.15 for s, _ in chosen):
                continue
            g = 0.0
            for k in CATS:
                v = min(c[k], CAP[k]) / CAP[k]
                g += WEIGHT[k] * v * (1.0 if covered.get(k, 0) < CAP[k] else 0.3)
            g += 1.5 * min(c["errors"], 4)
            if best is None or g > best[0]:
                best = (g, t, c)
        if not best or best[0] <= 0.5:
            break
        chosen.append((best[1], best[2]))
        for k in CATS:
            covered[k] = covered.get(k, 0) + best[2][k]
    return chosen, covered


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u else 0.0


def answer_for(items, t, s):
    """vzorová odpověď (schéma čtení js/ai.js) pro výřez t, souřadnice × s (zmenšení obrázku ukázky)"""
    X = lambda x: round((x - t[0]) * s)  # noqa: E731
    Y = lambda y: round((y - t[1]) * s)  # noqa: E731
    ans = {k: [] for k in ("walls", "openings", "dimensions", "axes", "element_marks", "levels", "texts", "unreadable", "warnings")}
    verify = 0
    for w in items["walls"]:
        c = _clip_seg(w["a"], w["b"], t)
        if not c:
            continue
        (x1, y1), (x2, y2) = c
        ans["walls"].append({"x1": X(x1), "y1": Y(y1), "x2": X(x2), "y2": Y(y2), "thickness_px": round(w["t_px"] * s),
                             "thickness_mm": w["t_mm"], "material": w["material"], "exterior": w["t_mm"] >= 400, "confidence": "high"})
    for o in items["openings"]:
        if not (_inside(o["a"], t) and _inside(o["b"], t)):
            continue
        ans["openings"].append({"kind": o["kind"], "x1": X(o["a"][0]), "y1": Y(o["a"][1]), "x2": X(o["b"][0]), "y2": Y(o["b"][1]),
                                "label": o["label"], "width_mm": o["width_mm"], "height_mm": o["height_mm"],
                                "hinge_x": None, "hinge_y": None, "swing_x": None, "swing_y": None, "note": ""})
    for d in items["dimensions"]:
        if not (_inside(d["a"], t) and _inside(d["b"], t)):
            continue
        mx, my = (d["a"][0] + d["b"][0]) / 2, (d["a"][1] + d["b"][1]) / 2
        ans["dimensions"].append({"value_text": d["value_text"], "value_mm": d["value_mm"], "value_alt_mm": None,
                                  "x1": X(d["a"][0]), "y1": Y(d["a"][1]), "x2": X(d["b"][0]), "y2": Y(d["b"][1]),
                                  "text_x": X(mx), "text_y": Y(my), "chain_role": "other", "note": "", "confidence": "high"})
    for a in items["axes"]:
        c = _clip_seg(a["a"], a["b"], t)
        if not c:
            continue
        (x1, y1), (x2, y2) = c
        b = a["bubble"] if a["bubble"] and _inside(a["bubble"], t) else None
        ans["axes"].append({"label": a["label"], "x1": X(x1), "y1": Y(y1), "x2": X(x2), "y2": Y(y2),
                            "bubble_x": X(b[0]) if b else None, "bubble_y": Y(b[1]) if b else None})
    for k, dst in (("texts", "texts"), ("element_marks", "element_marks"), ("levels", "levels")):
        for it in items[k]:
            if not _text_inside(it, t):
                continue
            verify += it["verify"]
            x, y = X(it["p"][0]), Y(it["p"][1])
            if dst == "texts":
                ans["texts"].append({"text": it["text"], "x": x, "y": y, "height_px": round(it["h_px"] * s), "angle_deg": round(it["rot"]),
                                     "category": it["category"], "confidence": "high"})
            elif dst == "element_marks":
                ans["element_marks"].append({"text": it["text"], "frame": "none", "x": x, "y": y, "leader_x": None, "leader_y": None, "refers_to": ""})
            else:
                v = it["text"].replace("±", "").replace(",", ".")
                try:
                    vm = float(v)
                except ValueError:
                    vm = None
                ans["levels"].append({"text": it["text"], "x": x, "y": y, "value_m": vm})
    return {k: v for k, v in ans.items() if v or k in ("unreadable", "warnings")}, verify


def preview(img_crop, ans, path):
    """náhled ke schválení: výřez + vzorová odpověď (zdi zeleně, kóty červeně s textem, otvory modře, texty fialově)"""
    v = cv2.cvtColor(img_crop, cv2.COLOR_GRAY2BGR) if img_crop.ndim == 2 else img_crop.copy()
    v = (v * 0.6 + 100).astype(np.uint8)
    for w in ans.get("walls", []):
        cv2.line(v, (w["x1"], w["y1"]), (w["x2"], w["y2"]), (0, 160, 0), max(2, w["thickness_px"] // 3))
    for o in ans.get("openings", []):
        cv2.line(v, (o["x1"], o["y1"]), (o["x2"], o["y2"]), (220, 100, 0), 6)
    for d in ans.get("dimensions", []):
        cv2.line(v, (d["x1"], d["y1"]), (d["x2"], d["y2"]), (0, 0, 220), 2)
        cv2.putText(v, str(d["value_text"]), (d["text_x"], d["text_y"] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 220), 2)
    for t in ans.get("texts", []) + ans.get("element_marks", []) + ans.get("levels", []):
        cv2.circle(v, (t["x"], t["y"]), 5, (160, 0, 160), -1)
        cv2.putText(v, _ascii(t["text"])[:24], (t["x"] + 8, t["y"] + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 0, 160), 1)
    cv2.imwrite(path, v, [cv2.IMWRITE_JPEG_QUALITY, 85])


def _ascii(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s) if ord(c) < 128)


def build(project: str, lib_dir: str, n: int = 3, size_mm: float = 130.0, max_side: int = 1280, covered=None):
    """ukázky z jednoho projektu (potřebuje _vystup/pravda.json, _vystup/porovnani.json, cteni_model.json, sken)"""
    from projekt import app_model, find_scan
    out = os.path.join(project, "_vystup")
    truth = read_json(os.path.join(out, "pravda.json"))
    cmp = read_json(os.path.join(out, "porovnani.json"))
    app = app_model(project, log=lambda *a: None)
    if not cmp["zarovnani"]["ok"]:
        raise RuntimeError("zarovnání čtení appky na CAD výkres je nejisté – ukázky by neseděly")
    img = cv2.imread(find_scan(project), cv2.IMREAD_GRAYSCALE)
    H, W = img.shape
    if app.get("sheet", {}).get("px") and list(app["sheet"]["px"]) != [W, H]:
        raise RuntimeError(f"sken {W}×{H} px neodpovídá listu modelu {app['sheet']['px']} – použijte srovnaný list z appky")
    M = Mapper(app, cmp["zarovnani"])
    items = items_px(truth, app, cmp, M)
    dpi = float(app.get("dpi") or 300.0)
    size = int(round(size_mm / 25.4 * dpi))
    chosen, covered = select_tiles(items, W, H, size, n, covered)
    fdir = os.path.join(lib_dir, "fewshot")
    os.makedirs(fdir, exist_ok=True)
    name = os.path.basename(os.path.normpath(project))
    recs = []
    for k, (t, c) in enumerate(chosen):
        x0, y0, x1, y1 = t
        crop = img[y0:y1, x0:x1]
        s = min(1.0, max_side / max(crop.shape))
        small = cv2.resize(crop, (round(crop.shape[1] * s), round(crop.shape[0] * s)), interpolation=cv2.INTER_AREA) if s < 1 else crop
        ans, verify = answer_for(items, t, s)
        uid = f"{name}__{k + 1}"
        cv2.imwrite(os.path.join(fdir, uid + ".jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 85])
        preview(small, ans, os.path.join(fdir, uid + "_nahled.jpg"))
        rec = {"id": uid, "projekt": name, "obrazek": uid + ".jpg", "w": small.shape[1], "h": small.shape[0],
               "vyrez_px": [x0, y0, x1, y1], "zmenseni": r3(s), "obsah": c, "k_overeni_textu": verify,
               "overeno": False, "odpoved": ans}
        write_json(os.path.join(fdir, uid + ".json"), rec)
        recs.append(rec)
    return recs, covered


def index(lib_dir: str) -> list[dict]:
    fdir = os.path.join(lib_dir, "fewshot")
    if not os.path.isdir(fdir):
        return []
    return [read_json(os.path.join(fdir, f)) for f in sorted(os.listdir(fdir)) if f.endswith(".json")]


def approve(lib_dir: str, uid: str, ok: bool = True):
    p = os.path.join(lib_dir, "fewshot", uid + ".json")
    rec = read_json(p)
    rec["overeno"] = ok
    write_json(p, rec)
    return rec


def bundle(lib_dir: str, out_path: str, all_: bool = False, limit: int = 3) -> dict:
    """balík pro appku (AI.setFewshot): obrázky v base64 + odpovědi; jen schválené, nejvýš `limit` ukázek"""
    recs = [r for r in index(lib_dir) if all_ or r.get("overeno")]
    recs.sort(key=lambda r: -sum(r["obsah"].get(k, 0) for k in CATS))
    recs = recs[:limit]
    ukazky = []
    for r in recs:
        with open(os.path.join(lib_dir, "fewshot", r["obrazek"]), "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        ukazky.append({"id": r["id"], "media_type": "image/jpeg", "b64": b64, "w": r["w"], "h": r["h"], "answer": r["odpoved"],
                       "overeno": bool(r.get("overeno"))})
    data = {"format": "vykresy-fewshot", "version": 1, "ukazky": ukazky}
    write_json(out_path, data, indent=None)
    # totéž jako skript pro testovací stránku nastroje/test_fewshot.html (načte se, jen když existuje)
    with open(os.path.splitext(out_path)[0] + ".js", "w", encoding="utf-8") as f:
        f.write("window.FEWSHOT_BALIK = ")
        json.dump(data, f, ensure_ascii=False)
        f.write(";\n")
    tok = sum(math.ceil(u["w"] / 28) * math.ceil(u["h"] / 28) for u in ukazky)      # jako AI.imgTokens v js/ai.js
    ans_tok = sum(len(str(u["answer"])) // 3 for u in ukazky)
    return {"ukazek": len(ukazky), "tokenu_obrazky": tok, "tokenu_odpovedi": ans_tok, "soubor": out_path,
            "kb": round(os.path.getsize(out_path) / 1024)}
