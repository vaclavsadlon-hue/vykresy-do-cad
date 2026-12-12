"""Převod modelu z appky (výstup reconstruct.py v session ciste-prekresleni: "format": "vykresy-model",
anglické klíče, mm, y nahoru) na model pro AutoCAD ("format": "vykresy-acad", docs/model-acad.md).

Appka ví o každé zdi osu a tloušťku (wall_items), otvory jako obdélníky, kóty jako úsečky na kótovací
čáře. Tady se z toho stanou zdi s osou, otvory vztažené ke zdi a řetězce kót, jejichž body leží na
rozích kresby (aby je AutoCAD na kresbu navázal).
"""
from __future__ import annotations

import math
import re

LINE_KIND = {"outline": "pohled", "hidden": "hrana_skryta", "above": "hrana_nad", "slab_diagonal": "pohled",
             "penetration_cross": "prostup", "insulation": "izolace_tepelna", "waterproofing": "izolace_hydro"}
# druh symbolu z appky → druh čáry v modelu AutoCADu; značky (osy, výškové kóty, šipky…) kreslí vlastní prvky, obdélník ne
SYMBOL_KIND = {"sanitary": "zarizeni", "kitchen": "zarizeni", "heating": "zarizeni", "penetration": "prostup",
               "chimney": "ostatni", "shaft": "ostatni", "vent": "ostatni", "column": "ostatni", "other": "ostatni"}
SHEETS = [("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)]


def is_app_model(m: dict) -> bool:
    return m.get("format") == "vykresy-model" and "wall_items" in m


def _px(m, x, y):
    a = m.get("px_affine")
    if not a or x is None or y is None:
        return None
    return (a["x0"] + a["kx"] * x, a["y0"] + a["ky"] * y)


def _wall_of(op, walls):
    x0, y0, x1, y1 = op["rect"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    best, bd = None, 1e18
    for w in walls:
        if w.get("o") != op.get("wall_o"):
            continue
        rx0, ry0, rx1, ry1 = w["rect"]
        d = max(rx0 - cx, 0, cx - rx1) + max(ry0 - cy, 0, cy - ry1)
        if d < bd:
            best, bd = w, d
    return best if bd < 50 else None


def _vertices(m):
    vs = []
    for w in m.get("wall_items", []):
        x0, y0, x1, y1 = w["rect"]
        vs += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for o in m.get("openings", []):
        x0, y0, x1, y1 = o["rect"]
        vs += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for a, b in m.get("outlines", []):
        vs += [tuple(a), tuple(b)]
    for ln in m.get("lines", []) + m.get("axes", []):
        vs += [tuple(ln["p1"]), tuple(ln["p2"])]
    return vs


def _origin(v, line, horiz, verts, tol=2.0):
    """počátek pomocné čáry: roh kresby se stejnou souřadnicí podél kóty, nejblíž kótovací čáře"""
    best, bd = None, 1e18
    for x, y in verts:
        along, across = (x, y) if horiz else (y, x)
        if abs(along - v) <= tol and abs(across - line) < bd:
            best, bd = (x, y), abs(across - line)
    if best is None:
        return (v, line) if horiz else (line, v)
    return (v, best[1]) if horiz else (best[0], v)


def _dim_text(d):
    t = (d.get("text") or "").strip()
    meas = d.get("measured")
    if not t:
        return None
    if d.get("conflict") or d.get("used") is False:
        return t                                           # rozpor kót: text z papíru, kóta je v KONTROLA (zápis 28)
    num = re.match(r"^\s*(\d+(?:[.,]\d+)?)", t)
    # geometrie sedí na kóty přesně (reconstruct.py, zápis 28) → „<>“ ukáže skutečný rozměr = zapsaná hodnota
    if num and meas is not None and abs(float(num.group(1).replace(",", ".")) - meas) < 0.5:
        rest = t[num.end():]
        return ("<>" + rest) if rest.strip() else None      # „<>“ = změřená hodnota, zůstane asociativní
    return t                                               # na papíře je jiné číslo než v geometrii – ponechat text z papíru


def _chains(m, verts):
    groups = []
    for d in m.get("dims", []):
        if d.get("type") != "linear" or d.get("angle") not in (0, 90):
            continue
        horiz = d["angle"] == 0
        line = d["p1"][1] if horiz else d["p1"][0]
        a, b = (d["p1"][0], d["p2"][0]) if horiz else (d["p1"][1], d["p2"][1])
        for g in groups:
            if g["h"] == horiz and abs(g["line"] - line) < 1.0 and any(abs(a - e) < 1.0 or abs(b - e) < 1.0 for e in g["ends"]):
                g["segs"].append((min(a, b), max(a, b), d))
                g["ends"] += [a, b]
                break
        else:
            groups.append({"h": horiz, "line": line, "segs": [(min(a, b), max(a, b), d)], "ends": [a, b]})
    out = []
    for g in groups:
        segs = sorted(g["segs"], key=lambda s: s[0])
        # navazující úseky = jeden řetězec; mezera = nový řetězec
        cur = [segs[0]]
        for s in segs[1:]:
            if abs(s[0] - cur[-1][1]) < 1.0:
                cur.append(s)
            else:
                out.append((g, cur))
                cur = [s]
        out.append((g, cur))
    koty = []
    for g, segs in out:
        vals = [segs[0][0]] + [s[1] for s in segs]
        # body na kótovací čáře; počátky pomocných čar najde AutoCAD na skutečně nakreslené kresbě (hledat)
        body = [(v, g["line"]) if g["h"] else (g["line"], v) for v in vals]
        texty = [_dim_text(s[2]) for s in segs]
        # údaj pod čarou u otvoru (výška(parapet)) jako druhý řádek textu kóty, jak je na papíře (zápis 39)
        texty = [((t or "<>") + "\\X" + str(s[2]["below"])) if s[2].get("below") else t for t, s in zip(texty, segs)]
        k = {"smer": "h" if g["h"] else "v", "cara": g["line"], "body": [list(p) for p in body], "hledat": True}
        if any(texty):
            k["texty"] = texty
        koty.append(k)
    return koty


def convert(m: dict) -> dict:
    S = float(m.get("scale_den") or 100)
    popis = m.get("popis") or {}
    styl = popis.get("styl") or {}
    walls = m.get("wall_items", [])
    zdi = []
    for w in walls:
        # tloušťka podle skutečných líců (vyrovnaných přesně na kóty), ne zaokrouhlená – jinak se líce posunou
        # o půl rozdílu a kóty k lícům měří 1–3 mm vedle (zápis 28)
        t = round(float(w["thickness"]), 3) if w.get("thickness") else float(w.get("thickness_given") or 300)
        mat = w.get("material", "unknown")
        zdi.append({"id": f"Z{w['id']}", "osa": [w["p1"], w["p2"]], "tloustka": t, "presah": [0, 0],
                    "material": mat, "nosna": mat != "partition" and t >= 250,
                    **({"vzor": []} if mat == "partition" and styl.get("pricky_srafa") is False else {}),
                    **({"nejiste": True, "poznamka": w.get("evidence", "")} if w.get("evidence") == "ai" else {})})
    otvory = []
    dim_ends = ([], [])          # souřadnice konců kót podél x (vodorovné) a y (svislé)
    for d in m.get("dims", []):
        if d.get("type") == "linear" and d.get("angle") in (0, 90):
            ax_ = 0 if d["angle"] == 0 else 1
            dim_ends[ax_].extend([d["p1"][ax_], d["p2"][ax_]])
    for i, o in enumerate(m.get("openings", [])):
        w = _wall_of(o, walls)
        if not w:
            continue
        x0, y0, x1, y1 = o["rect"]
        p1 = w["p1"]
        ax = 0 if w["o"] == "h" else 1
        sgn = 1 if (w["p2"][ax] - w["p1"][ax]) >= 0 else -1
        lo, hi = (x0, x1) if ax == 0 else (y0, y1)
        nom = o.get("width_mm")
        kotovane = any(abs(v - lo) < 0.5 or abs(v - hi) < 0.5 for v in dim_ends[ax])
        if nom and abs((hi - lo) - nom) <= 10 and not kotovane:      # jmenovitá šířka z popisu, otvor vystředit v obdélníku
            c = (lo + hi) / 2
            lo, hi = c - nom / 2, c + nom / 2
        od = (lo - p1[ax]) if sgn > 0 else (p1[ax] - hi)
        rec = {"id": f"O{i + 1}", "druh": {"window": "okno", "door": "dvere", "double_door": "dvere_dvojite"}.get(o["kind"], "otvor"),
               "zed": f"Z{w['id']}", "od": od, "sirka": hi - lo, "popis": o.get("label") or "",
               "vyska": o.get("height_mm")}
        if o.get("frame_mm") and rec["druh"] == "dvere":
            rec["zarubne"] = o["frame_mm"]          # zárubeň odvozená z popisu dveří a otvoru (reconstruct)
        if o.get("hinge") and o.get("swing"):
            h, s = o["hinge"], o["swing"]
            rec["pant"] = "od" if abs(h[ax] - lo) <= abs(h[ax] - hi) else "do"
            if sgn < 0:
                rec["pant"] = "do" if rec["pant"] == "od" else "od"
            n = (-(w["p2"][1] - w["p1"][1]), w["p2"][0] - w["p1"][0])
            c = ((x0 + x1) / 2, (y0 + y1) / 2)
            rec["strana"] = "vlevo" if (s[0] - c[0]) * n[0] + (s[1] - c[1]) * n[1] > 0 else "vpravo"
        otvory.append(rec)
    verts = _vertices(m)
    osy = [{"oznaceni": a.get("label", ""), "p1": a["p1"], "p2": a["p2"], "znacka": "p1" if a.get("bubble") else "zadna"}
           for a in m.get("axes", [])]
    texty = []
    for t in m.get("texts", []):
        texty.append({"text": t["text"], "p": t["p"], "vyska": t.get("h", 2.5 * S) / S, "rot": t.get("rot", 0)})
    for k in m.get("marks", []):
        fr = {"circle": "kruh", "rectangle": "obdelnik", "hexagon": "obdelnik", "triangle": "obdelnik", "other": "obdelnik"}.get(k.get("frame"))
        texty.append({"text": k["text"], "p": k["p"], "vyska": k.get("h", 2.5 * S) / S, "vrstva": "OZNACENI",
                      **({"ramecek": fr} if fr else {}), **({"odkaz": list(k["leader"])} if k.get("leader") else {})})
    vyskove = [{"text": lv["text"], "p": lv["p"]} for lv in m.get("levels", [])]
    cary = [{"druh": LINE_KIND.get(l.get("kind"), "ostatni"), "body": [l["p1"], l["p2"]]} for l in m.get("lines", [])]
    for s in m.get("symbols", []):
        druh = SYMBOL_KIND.get(s.get("kind", "other"))
        if not druh:
            continue
        x0, y0, x1, y1 = s["box"]
        cary.append({"druh": druh, "body": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "uzavrena": True})
    srafy = []
    for h in m.get("hatches", []):
        cross = "kří" in (h.get("note") or "") or h.get("pattern") == "cross"
        sp = float(h.get("spacing") or 2.0 * S) / S          # rozteč na papíře v mm
        srafy.append({"obrys": h["poly"], "vzor": ["ANSI37" if cross else "ANSI31", sp / 3.175, 0]})
    nejista = []
    for u in m.get("unreadable", []):
        nejista.append({"box": u["box"], "co": u.get("what", ""), "poznamka": u.get("note", "")})
    for u in m.get("uncertain", []):
        if u.get("kind") == "unreadable" or u.get("confirmed"):
            continue
        p = _px(m, u.get("x"), u.get("y"))
        if p:
            nejista.append({"p": list(p), "co": "", "poznamka": u.get("text", "")})
    model = {"format": "vykresy-acad", "verze": 1, "nazev": (m.get("drawing") or {}).get("title", ""),
             "druh": (m.get("drawing") or {}).get("type", ""), "meritko": S,
             "zdi": zdi, "otvory": otvory, "koty": _chains(m, verts), "osy": osy, "texty": texty, "vyskove": vyskove, "cary": cary,
             "srafy": srafy, "nejista": nejista,
             "razitko": {"vykres": (m.get("drawing") or {}).get("title", ""), "zdroj": "překresleno z ručního výkresu (appka)"}}
    if popis:
        model["popis"] = popis                     # informace o výkresu z appky (zdroj, styl, nejistá místa…) – zápis 39
    # nejmenší formát listu, do kterého se výkres v měřítku vejde
    from .generator import bbox
    x0, y0, x1, y1 = bbox(model)
    w, h = (x1 - x0) / S + 45, (y1 - y0) / S + 30
    fmt = next((n for n, sw, sh in SHEETS if w <= sw and h <= sh), "A0")
    model["list"] = {"format": fmt}
    return model
