"""
Vyrobí testovací výstupy Claude pro testovací výkres (tests/fake_ai.py), souřadnice v px listu při 300 DPI:

  nastroje/test_ai_300dpi.json   – testovací režim appky (appka ho přepočte na DPI skenu);
                                   nová pole hatch_regions / insulation / levels jsou prázdná,
                                   protože syntetický výkres izolace ani výškové kóty nemá
  nastroje/test_cteni_pravda.json – „pravda“ pro test čtení po výřezech (nastroje/test_cteni.html):
                                   stejný výstup + ukázkové šrafy, izolace a výškové kóty
                                   (nejsou nakreslené na listu, slouží jen k testu slučování)

python nastroje/vyrob_test_ai.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
import fake_ai  # noqa: E402


def nova_pole(ai, gt, dpi, ukazka=False):
    """doplní pole hatch_regions, insulation, levels (kontrakt čtení AI); ukazka=True přidá ukázková data"""
    ai.setdefault("hatch_regions", [])
    ai.setdefault("insulation", [])
    ai.setdefault("levels", [])
    for k in ("axes", "element_marks", "notes"):
        ai.setdefault(k, [])
    if not ukazka:
        return ai
    ox, oy = gt["origin_paper_mm"]
    S = gt["scale"]

    def P(x, y):
        return [round((ox + x / S) / 25.4 * dpi, 1), round((oy + y / S) / 25.4 * dpi, 1)]

    def rect(x0, y0, x1, y1):
        return [P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)]

    px = lambda mm: round(mm / S / 25.4 * dpi, 1)
    WT, HT = 12450, 9450
    ai["hatch_regions"] = [
        # dlouhé pásy přes několik výřezů → test ořezu na jádra a navazování
        {"polygon": rect(-1000, HT + 800, WT + 1000, HT + 1800), "pattern": "earth", "angle_deg": None, "spacing_px": None, "note": "rostlá zemina"},
        {"polygon": rect(-1000, HT + 400, WT + 1000, HT + 800), "pattern": "gravel", "angle_deg": None, "spacing_px": None, "note": "štěrkopískové lože"},
        {"polygon": rect(-300, 0, -100, HT), "pattern": "insulation_thermal", "angle_deg": None, "spacing_px": None, "note": "polystyren 100 mm"},
        # malá plocha v jednom výřezu
        {"polygon": rect(4500, 4200, 4950, 4650), "pattern": "reinforced_concrete", "angle_deg": 45, "spacing_px": px(150), "note": "ŽB sloup 45/45"},
    ]
    ai["insulation"] = [
        {"kind": "waterproofing", "polyline": [P(-50, -50), P(WT + 50, -50), P(WT + 50, HT + 50), P(-50, HT + 50), P(-50, -50)],
         "thickness_px": None, "label": "hydroizolace 2× IPA"},
        {"kind": "thermal", "polyline": [P(-200, 0), P(-200, HT)], "thickness_px": px(200), "label": "polystyren 100 mm"},
    ]
    ai["levels"] = []
    for i, r in enumerate(gt["rooms"]):
        x, y = r["pos_mm"]
        ai["levels"].append({"text": "±0,000", "value_m": 0.0, **dict(zip(("x", "y"), P(x, y + 900)))})
    ai["levels"].append({"text": "-0,150", "value_m": -0.15, **dict(zip(("x", "y"), P(WT + 600, HT / 2)))})
    # osy s kroužky (přes několik výřezů), označení prvků, blok poznámek, dvojí kóta
    a0, a1, b = P(6000, -2500), P(6000, HT + 2500), P(6000, -2900)
    c0, c1, d = P(-2500, 4500), P(WT + 2500, 4500), P(-2900, 4500)
    ai["axes"] = [
        {"label": "3", "x1": a0[0], "y1": a0[1], "x2": a1[0], "y2": a1[1], "bubble_x": b[0], "bubble_y": b[1]},
        {"label": "B", "x1": c0[0], "y1": c0[1], "x2": c1[0], "y2": c1[1], "bubble_x": d[0], "bubble_y": d[1]},
    ]
    f1, st, stl = P(3000, 3000), P(9000, 7000), P(9600, 7600)
    ai["element_marks"] = [
        {"text": "F1", "frame": "circle", "x": f1[0], "y": f1[1], "leader_x": None, "leader_y": None, "refers_to": "pole desky"},
        {"text": "ST1", "frame": "rectangle", "x": st[0], "y": st[1], "leader_x": stl[0], "leader_y": stl[1], "refers_to": "zeď"},
    ]
    n0, n1 = [round(20 / 25.4 * dpi, 1), round(240 / 25.4 * dpi, 1)], [round(90 / 25.4 * dpi, 1), round(280 / 25.4 * dpi, 1)]
    ai["notes"] = [{"kind": "legend", "text": "LEGENDA:\nzdivo CP 45\nŽB sloupy – křížová šrafa\nkóty v mm",
                    "x0": n0[0], "y0": n0[1], "x1": n1[0], "y1": n1[1], "leader_x": None, "leader_y": None}]
    p0, p1, pt = P(450, 5000), P(1950, 5000), P(1200, 4800)
    ai["dimensions"].append({"value_text": "1500(870)", "value_mm": 1500.0, "value_alt_mm": 870.0, "x1": p0[0], "y1": p0[1], "x2": p1[0], "y2": p1[1],
                             "text_x": pt[0], "text_y": pt[1], "chain_role": "interior", "note": "", "confidence": "high"})
    return ai


if __name__ == "__main__":
    gt = json.load(open(os.path.join(HERE, "..", "tests", "data", "ground_truth.json"), encoding="utf-8"))
    ai = nova_pole(fake_ai.make(gt, 300.0), gt, 300.0)
    ai["_test"] = {"dpi": 300.0, "paper_mm": gt["paper_mm"]}
    with open(os.path.join(HERE, "test_ai_300dpi.json"), "w", encoding="utf-8") as f:
        json.dump(ai, f, ensure_ascii=False, indent=1)
    pravda = nova_pole(fake_ai.make(gt, 300.0), gt, 300.0, ukazka=True)
    pravda["_test"] = {"dpi": 300.0, "paper_mm": gt["paper_mm"]}
    with open(os.path.join(HERE, "test_cteni_pravda.json"), "w", encoding="utf-8") as f:
        json.dump(pravda, f, ensure_ascii=False, indent=1)
    print("ok", len(ai["walls"]), "zdí", len(ai["dimensions"]), "kót;", "pravda:", len(pravda["hatch_regions"]), "šraf",
          len(pravda["insulation"]), "izolací", len(pravda["levels"]), "výšek")
