"""Výstup podle přečtených faktů (zápis 39): druhý řádek kóty okna, zárubně z popisu dveří, příčky bez šrafy
podle stylu, zařizovací předměty do AutoCADu jako zařízení (ne prostupy), blok `popis` a README v exportu.

Syntetický výkres + simulace AI (jako test_pipeline); fakta se doplní do modelu tak, jak by je přečetlo čtení.
"""
from __future__ import annotations

import io
import json
import os
import sys

import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "py"))
sys.path.insert(0, os.path.join(ROOT, "autocad"))
sys.path.insert(0, HERE)
import ezdxf  # noqa: E402
import fake_ai  # noqa: E402
from vykresy import dxfout, model as mdl  # noqa: E402
from vykresy.linework import Linework  # noqa: E402
from vykresy.reconstruct import Reconstructor, opening_output_facts  # noqa: E402
from vykresy_acad import generator, z_appky  # noqa: E402

D = os.path.join(HERE, "data")
FAIL = []


def check(cond, msg):
    print(("  OK   " if cond else "  CHYBA ") + msg)
    if not cond:
        FAIL.append(msg)


def postav():
    sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    dpi = 300.0
    lw = Linework(sheet, dpi)
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    ai = fake_ai.make(gt, dpi, sigma_pct=0.3, seed=1)
    return Reconstructor(ai, lw, dpi, sheet.shape[::-1]).run()


def kota_otvoru(m, op):
    x0, y0, x1, y1 = op["rect"]
    h = op["wall_o"] == "h"
    lo, hi = (x0, x1) if h else (y0, y1)
    for d in m["dims"]:
        if d.get("type") == "linear" and (d["angle"] == 0) == h:
            a, b = (d["p1"][0], d["p2"][0]) if h else (d["p1"][1], d["p2"][1])
            if abs(min(a, b) - lo) < 5 and abs(max(a, b) - hi) < 5:
                return d
    return None


def main():
    print("== výstup podle přečtených faktů (zápis 39)")
    m = postav()
    okno = next((o for o in m["openings"] if o["kind"] == "window" and kota_otvoru(m, o)), None)
    dvere = next((o for o in m["openings"] if o["kind"] == "door"), None)
    check(okno is not None and dvere is not None, "syntetický výkres má okno s kótou a dveře")
    # fakta, jak by je přečetlo čtení: údaj pod čarou u okna, popis dveří o 100 mm užší než otvor
    okno["note"] = "pod čarou 1750(850)"
    x0, y0, x1, y1 = dvere["rect"]
    sirka = (x1 - x0) if dvere["wall_o"] == "h" else (y1 - y0)
    dvere["width_mm"] = sirka - 100
    jine = [o for o in m["openings"] if o is not okno and o is not dvere]
    for o in jine:
        o["note"], o.pop("frame_mm", None)
    opening_output_facts(m)
    check(kota_otvoru(m, okno).get("below") == "1750(850)", "okno: údaj pod čarou → below u úseku kóty")
    check(dvere.get("frame_mm") == 50, f"dveře: zárubeň (otvor − popis)/2 = {dvere.get('frame_mm')}")
    check(not any(o.get("frame_mm") for o in jine if o["kind"] == "door" and not o.get("width_mm")),
          "dveře bez popisu šířky: žádná zárubeň (nic nepřidávat)")

    # DXF: druhý řádek kóty, užší křídlo, šrafy příček podle stylu
    m["popis"] = mdl.popis(m, {"druh": "test"}, None)
    txt, rep = dxfout.export(m)
    doc = ezdxf.read(io.StringIO(txt))
    check(len(doc.audit().errors) == 0, "DXF: audit bez chyb")
    texty = [e.dxf.text for e in doc.modelspace().query("DIMENSION")]
    check(any(t.endswith("\\X1750(850)") for t in texty), "DXF: kóta okna má druhý řádek 1750(850)")
    dv = [e for e in doc.modelspace().query("INSERT") if e.dxf.name == "DVERE"]
    check(any(abs(abs(e.dxf.xscale) - (sirka - 100)) < 0.5 for e in dv), f"DXF: křídlo dveří {sirka - 100:.0f} mm (otvor {sirka:.0f})")
    srafy = lambda d: sum(1 for e in d.modelspace().query("HATCH") if e.dxf.layer == dxfout.WALL_HATCH_LAYER.get("partition", "SRAFA_OSTATNI"))
    n_pr = srafy(doc)
    m["popis"] = mdl.popis(m, {"druh": "test"}, {"pricky_srafa": False})
    doc2 = ezdxf.read(io.StringIO(dxfout.export(m)[0]))
    has_part = bool(m["walls"].get("partition"))
    check((not has_part) or (n_pr > 0 and srafy(doc2) == 0), f"DXF: příčky se šrafou {n_pr}, se stylem pricky_srafa=false {srafy(doc2)}")

    # převod do AutoCADu
    m["symbols"] = [{"kind": "sanitary", "label": "WC", "box": (100, 100, 500, 700)},
                    {"kind": "level_mark", "label": "", "box": (900, 900, 1000, 1000)},
                    {"kind": "penetration", "label": "", "box": (1200, 1200, 1400, 1400)}]
    ac = z_appky.convert(json.loads(json.dumps(mdl.to_dict(m))))
    druhy = [c["druh"] for c in ac["cary"] if c.get("uzavrena")]
    check(druhy.count("zarizeni") == 1 and druhy.count("prostup") == 1 and len(druhy) == 2,
          f"AutoCAD: WC → zarizeni, prostup → prostup, značka bez obdélníku ({druhy})")
    check(any(o.get("zarubne") == 50 for o in ac["otvory"]), "AutoCAD: dveře mají zarubne 50")
    check(any(t and t.endswith("\\X1750(850)") for k in ac["koty"] for t in k.get("texty") or []), "AutoCAD: kóta okna <>\\X1750(850)")
    check(ac.get("popis", {}).get("styl", {}).get("pricky_srafa") is False, "AutoCAD: blok popis převzat")
    check(all(z.get("vzor") == [] for z in ac["zdi"] if z["material"] == "partition"), "AutoCAD: příčky vzor [] podle stylu")
    g = generator.Generator(json.loads(json.dumps(ac)))
    g.body()
    check(not g.warn, f"generátor: model bez varování ({g.warn[:2]})")

    # popis a README
    p = m["popis"]
    check(p["styl"]["nazev"] == "predloha" and "rám okna v půdorysu" in p["necteno"] and p["znalosti"] == ["postup"],
          "popis: styl, co se nečetlo, znalosti")
    rd = mdl.readme(m, "test")
    check("test_model.json" in rd and "Nejistá místa" in rd and "nakresli.py" in rd, "README: výpis z popisu")
    check(mdl.from_dict(mdl.to_dict(m)).get("popis") == json.loads(json.dumps(mdl.to_dict(m)))["popis"], "model JSON nese blok popis")

    print("VÝSLEDEK:", "vše prošlo" if not FAIL else f"{len(FAIL)} chyb")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
