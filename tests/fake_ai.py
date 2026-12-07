"""
Simulace výstupu Claude pro testovací výkres (bez API klíče).

Z přesných dat (ground_truth.json) vytvoří JSON ve stejném formátu, jaký vrací Claude,
ale se záměrnými chybami, jaké AI dělá:
  - nepřesné souřadnice (náhodný posun, sigma v % šířky listu)
  - zdi zadané od rohu k rohu přibližně (střed / okraj)
  - jedna špatně přečtená kóta ("315" pod kávovou skvrnou přečtena jako "345")
  - nečitelné místo nahlášené v "unreadable"
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))


def make(gt, dpi, sigma_pct=0.3, seed=1, misread=True):
    rnd = random.Random(seed)
    ox, oy = gt["origin_paper_mm"]
    S = gt["scale"]
    W_px = gt["paper_mm"][0] / 25.4 * dpi
    sig = W_px * sigma_pct / 100

    def P(x, y, noise=True):
        px = (ox + x / S) / 25.4 * dpi
        py = (oy + y / S) / 25.4 * dpi
        if noise:
            px += rnd.gauss(0, sig)
            py += rnd.gauss(0, sig)
        return px, py

    def n(v):
        return v + rnd.gauss(0, sig)

    walls = []
    for w in gt["walls"]:
        x0, y0, x1, y1 = w["rect_mm"]
        t = min(x1 - x0, y1 - y0)
        if (x1 - x0) >= (y1 - y0):
            yc = (y0 + y1) / 2
            a, _ = P(x0, yc)
            b, _ = P(x1, yc)
            _, c = P(0, yc)
            walls.append({"x1": a, "y1": c, "x2": b, "y2": n(c), "thickness_px": t / S / 25.4 * dpi * rnd.uniform(0.8, 1.2),
                          "thickness_mm": t if rnd.random() < 0.6 else None, "material": w["material"], "exterior": t >= 450, "confidence": "high"})
        else:
            xc = (x0 + x1) / 2
            _, a = P(xc, y0)
            _, b = P(xc, y1)
            c, _ = P(xc, 0)
            walls.append({"x1": c, "y1": a, "x2": n(c), "y2": b, "thickness_px": t / S / 25.4 * dpi * rnd.uniform(0.8, 1.2),
                          "thickness_mm": t if rnd.random() < 0.6 else None, "material": w["material"], "exterior": t >= 450, "confidence": "high"})

    openings = []
    E, WT, HT = 450, 12450, 9450
    for side, a, b in gt["windows"]:
        if side == "top":
            p1, p2 = P(a, E / 2), P(b, E / 2)
        elif side == "bottom":
            p1, p2 = P(a, HT - E / 2), P(b, HT - E / 2)
        elif side == "left":
            p1, p2 = P(E / 2, a), P(E / 2, b)
        else:
            p1, p2 = P(WT - E / 2, a), P(WT - E / 2, b)
        openings.append({"kind": "window", "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1], "label": f"{int((b - a) / 10)}/150",
                         "width_mm": b - a, "height_mm": 1500, "hinge_x": None, "hinge_y": None, "swing_x": None, "swing_y": None, "note": ""})
    for orient, c0, c1, a, b in gt["doors"]:
        cm = (c0 + c1) / 2
        if orient == "v":
            p1, p2 = P(cm, a), P(cm, b)
            hinge = P(c1, a)
            swing = P(c1 + (b - a) * 0.5, a + (b - a) * 0.4)
        else:
            p1, p2 = P(a, cm), P(b, cm)
            hinge = P(a, c1)
            swing = P(a + (b - a) * 0.4, c1 + (b - a) * 0.5)
        openings.append({"kind": "door", "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1], "label": f"{int((b - a) / 10)}/197",
                         "width_mm": b - a, "height_mm": 1970, "hinge_x": hinge[0], "hinge_y": hinge[1], "swing_x": swing[0], "swing_y": swing[1], "note": ""})

    dims = []
    for orient, pos, pts in gt["dim_chains"]:
        for a, b in zip(pts, pts[1:]):
            v = b - a
            txt = f"{int(v // 10)}" + ("⁵" if v % 10 == 5 else "")
            val = float(v)
            conf = "high"
            if misread and orient == "h" and pos == -1200 and a == 9300:
                txt, val, conf = "345", 3450.0, "low"          # skvrna od kávy
            if orient == "h":
                p1, p2 = P(a, pos), P(b, pos)
                tx, ty = P((a + b) / 2, pos)
                ty -= 2.2 / 25.4 * dpi
            else:
                p1, p2 = P(pos, a), P(pos, b)
                tx, ty = P(pos, (a + b) / 2)
                tx -= 2.2 / 25.4 * dpi
            dims.append({"value_text": txt, "value_mm": val, "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1],
                         "text_x": tx, "text_y": ty, "confidence": conf})

    rooms, texts = [], []
    for r in gt["rooms"]:
        x, y = P(*r["pos_mm"])
        rooms.append({"number": r["number"], "name": r["name"], "area_m2": r["area"], "floor_finish": r["floor"], "height_text": "",
                      "label_x": x, "label_y": y})
    for s, (x, y), h in [("PŮDORYS 1.NP", (205, 22), 6), ("M 1:100", (205, 32), 4)]:
        texts.append({"text": s, "x": x / 25.4 * dpi, "y": y / 25.4 * dpi, "height_px": h / 25.4 * dpi, "angle_deg": 0, "category": "label", "confidence": "high"})
    for s, (x, y) in [("Rodinný dům Novákovi", (360, 252)), ("Ing. J. Dvořák 1978", (360, 266)), ("3 Půdorys 1.NP M 1:100", (360, 280))]:
        texts.append({"text": s, "x": x / 25.4 * dpi, "y": y / 25.4 * dpi, "height_px": 3 / 25.4 * dpi, "angle_deg": 0, "category": "title_block", "confidence": "high"})

    # další prvky (izolace, oblasti šraf, výškové kóty, popisky detailu) – souřadnice v mm papíru
    ex = gt.get("extras") or {}
    k = dpi / 25.4

    def Qn(x, y, noise=True):
        return (x * k + (rnd.gauss(0, sig) if noise else 0), y * k + (rnd.gauss(0, sig) if noise else 0))

    hatch_regions = []
    for h in ex.get("hatch_regions", []):
        hatch_regions.append({"polygon": [list(Qn(x, y)) for x, y in h["polygon"]], "pattern": h["pattern"], "angle_deg": h["angle_deg"],
                              "spacing_px": h["spacing_mm"] * k, "note": h.get("note", "")})
    insulation = [{"kind": i["kind"], "polyline": [list(Qn(x, y)) for x, y in i["polyline"]], "thickness_px": i["thickness_mm"] * k,
                   "label": i.get("label", "")} for i in ex.get("insulation", [])]
    levels = []
    for lv in ex.get("levels", []):
        x, y = Qn(lv["x"], lv["y"])
        levels.append({"text": lv["text"], "value_m": lv["value_m"], "x": x, "y": y})
    for t in ex.get("texts", []):
        x, y = Qn(t["x"], t["y"])
        texts.append({"text": t["text"], "x": x, "y": y, "height_px": t["h"] * k, "angle_deg": 0, "category": "label", "confidence": "high"})
    # kóty detailu a celková kóta dole (ex["omitted_dims"]) AI v simulaci záměrně vynechá

    sx, sy = P(10600, -1500, noise=False)
    r = 9 / 25.4 * dpi
    ai = {
        "drawing": {"type": "pudorys", "title": "Půdorys 1.NP", "scale_text": "M 1:100", "scale_denominator": 100, "dimension_unit": "cm",
                    "floor_or_level": "1.NP", "summary": "Půdorys přízemí rodinného domu, 4 místnosti."},
        "title_block": {"project": "Rodinný dům Novákovi", "investor": "", "location": "", "author": "Ing. J. Dvořák", "drawn_by": "",
                        "date": "1978", "drawing_number": "3", "part": "", "stage": "", "other": []},
        "title_block_bbox": {"x0": 250 / 25.4 * dpi, "y0": 245 / 25.4 * dpi, "x1": 410 / 25.4 * dpi, "y1": 287 / 25.4 * dpi},
        "walls": walls, "openings": openings, "dimensions": dims, "rooms": rooms, "texts": texts,
        "stairs": [], "symbols": [], "lines": [],
        "hatch_regions": hatch_regions, "insulation": insulation, "levels": levels,
        "unreadable": [{"x0": sx - r, "y0": sy - r, "x1": sx + r, "y1": sy + r, "what": "kóta v horním řetězci", "note": "skvrna – hodnota 345 nejistá"}] if misread else [],
        "warnings": ["Kóta 345 v horním řetězci je částečně zakrytá skvrnou."] if misread else [],
    }
    return ai


if __name__ == "__main__":
    gt = json.load(open(os.path.join(HERE, "data", "ground_truth.json"), encoding="utf-8"))
    print(json.dumps(make(gt, 300), ensure_ascii=False)[:500])
