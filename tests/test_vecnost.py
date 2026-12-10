"""
Test kontrol věrohodnosti (py/vykresy/kontrola.py: plausibility, dim_text_mm) – docs/knowhow/cteni/06_kontrolni-pravidla.md.
Každé pravidlo: jeden případ, který má upozornit, a jeden běžný, který upozornit NESMÍ (žádné falešné poplachy).
Navíc: výstup simulovaného Clauda (tests/fake_ai.py, kóty v cm) nesmí vyvolat žádné „warn“ z věrohodnosti.
Spuštění:  PYTHONUTF8=1 python tests/test_vecnost.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))

from vykresy import kontrola as K  # noqa: E402

fails = []


def ok(name, cond, detail=""):
    print(f"  {'OK ' if cond else 'CHYBA'}  {name}" + (f"  ({detail})" if detail else ""))
    if not cond:
        fails.append(name)


MODEL = {"mm_per_px": 100 * 25.4 / 300, "scale_den": 100, "sheet": {"w": 42000, "h": 29700, "px": [4961, 3508]}}


def run(ai, model=MODEL):
    return K.plausibility(model, ai)


def kinds(ws, level=None):
    return [w["kind"] for w in ws if level is None or w["level"] == level]


def drawing(unit="mm", typ="pudorys", floor="1NP"):
    return {"type": typ, "dimension_unit": unit, "floor_or_level": floor}


def dim(text, mm, alt=None, role="structure"):
    return {"value_text": text, "value_mm": mm, "value_alt_mm": alt, "text_x": 100, "text_y": 100, "chain_role": role,
            "x1": 0, "y1": 0, "x2": 1, "y2": 0}


print("převod zápisu kóty na mm")
ok("mm: 9630 → 9630", K.dim_text_mm("9630", "mm") == [9630])
ok("cm s horním indexem: 31⁵ → 315", K.dim_text_mm("31⁵", "cm") == [315])
ok("cm: 360 → 3600", K.dim_text_mm("360", "cm") == [3600])
ok("m: 3,60 → 3600", K.dim_text_mm("3,60", "m") == [3600])
ok("mm s mezerou tisíců: 9 630 → 9630", K.dim_text_mm("9 630", "mm") == [9630])
ok("dvojí hodnota bere první: 1500(870)", K.dim_text_mm("1500(870)", "mm") == [1500])
ok("„?“ a „3×1200“ se nekontrolují", K.dim_text_mm("?", "mm") is None and K.dim_text_mm("3×1200", "mm") is None)

print("kóty")
ws = run({"drawing": drawing("cm"), "dimensions": [dim("360", 360), dim("31⁵", 315)]})
ok("cm výkres, 360 převedeno jako 360 mm → upozornění", kinds(ws).count("vec_dim_convert") == 1, [w["text"] for w in ws][:1])
ws = run({"drawing": drawing("cm"), "dimensions": [dim("360", 3600), dim("31⁵", 315), dim("45", 450, role="thickness")]})
ok("cm výkres, správné převody → bez upozornění", "vec_dim_convert" not in kinds(ws))
ws = run({"drawing": drawing("mm"), "dimensions": [dim(str(v), v) for v in (30, 45, 360, 15, 30, 120)]})
ok("medián kót 30–45 mm v půdorysu → podezřelá jednotka", "vec_dim_unit" in kinds(ws))
ws = run({"drawing": drawing("mm"), "dimensions": [dim(str(v), v) for v in (3600, 4500, 300, 1500, 9630, 1200)]})
ok("běžné kóty v mm → bez upozornění na jednotku", "vec_dim_unit" not in kinds(ws))
ws = run({"drawing": drawing("mm", "detail"), "dimensions": [dim(str(v), v) for v in (30, 45, 60, 15, 30, 120)]})
ok("detail s drobnými kótami → bez upozornění na jednotku", "vec_dim_unit" not in kinds(ws))
ws = run({"drawing": drawing("mm"), "dimensions": [dim("96300", 96300), dim("9630", 9630)]})
ok("kóta 96 300 mm na A3 v 1:100 → nevejde se na list", kinds(ws).count("vec_dim_sheet") == 1)
ws = run({"drawing": drawing("mm"), "dimensions": [dim("1750(850)", 1750, 850, role="detail")]})
ok("půdorys: 1750(850) → info „údaj otvoru“", kinds(ws, "info") == ["vec_dim_opening_height"])
ws = run({"drawing": drawing("mm", "vykres_tvaru"), "dimensions": [dim("1500(870)", 1500, 870)]})
ok("výkres tvaru: dvojí kóta 1500(870) → bez upozornění", "vec_dim_opening_height" not in kinds(ws))

print("zdi")
wall = lambda t, tp=None: {"x1": 100, "y1": 100, "x2": 900, "y2": 100, "thickness_mm": t, "thickness_px": tp or t / MODEL["mm_per_px"]}
ws = run({"drawing": drawing(), "walls": [wall(45)]})
ok("zeď 45 mm (cm čteno jako mm) → nesmysl", "vec_wall_thickness" in kinds(ws, "warn"))
ws = run({"drawing": drawing(), "walls": [wall(t) for t in (150, 300, 450, 480, 375, 65, 100, 240, 440)]})
ok("běžné tloušťky (i s omítkou 480) → bez upozornění", kinds(ws) == [], kinds(ws))
ws = run({"drawing": drawing(), "walls": [wall(213)]})
ok("213 mm → info netypické", kinds(ws) == ["vec_wall_atypical"])
ws = run({"drawing": drawing(), "walls": [wall(450, tp=450 / MODEL["mm_per_px"] / 10)]})
ok("tloušťka 450 mm, v kresbě ~45 mm → nesouhlasí s kresbou", "vec_wall_scale" in kinds(ws))

print("otvory")
op = lambda kind, w, h, note="", label="": {"kind": kind, "width_mm": w, "height_mm": h, "note": note, "label": label,
                                            "x1": 100, "y1": 100, "x2": 200, "y2": 100}
ws = run({"drawing": drawing(), "openings": [op("door", 1970, 800, label="197/80")]})
ok("dveře 1970 × 800 → prohozená čísla", kinds(ws) == ["vec_open_swap"])
ws = run({"drawing": drawing(), "openings": [op("door", 800, 1970), op("double_door", 1450, 1970), op("window", 1200, 1500, "p=850"),
                                              op("window", 600, 600, "P 1,500"), op("door", 900, 2020)]})
ok("běžné dveře a okna s parapetem → bez upozornění", kinds(ws) == [], kinds(ws))
ws = run({"drawing": drawing(), "openings": [op("door", 80, 197)]})
ok("dveře 80 × 197 (cm bez převodu) → mimo rozsah", kinds(ws) == ["vec_open_size"])
ws = run({"drawing": drawing("mm"), "openings": [op("window", 1200, 1500, "p=8500")]})
ok("parapet 8500 mm → mimo rozsah", kinds(ws) == ["vec_open_sill"])
ws = run({"drawing": drawing("cm"), "openings": [op("window", 1200, 1500, "p=90")]})
ok("cm výkres: p=90 → 900 mm, v pořádku", kinds(ws) == [])

print("schodiště")
ws = run({"drawing": drawing(), "stairs": [{"label": "14× 175/280", "lines": []}], "texts": [{"text": "17 × 17,5/28", "x": 1, "y": 1}]})
ok("14× 175/280 a 17 × 17,5/28 (cm) → v pořádku", kinds(ws) == [], kinds(ws))
ws = run({"drawing": drawing(), "stairs": [{"label": "14× 175/380", "lines": []}]})
ok("14× 175/380 (2h+b = 730) → upozornění", kinds(ws) == ["vec_stair"])
ws = run({"drawing": drawing(), "texts": [{"text": "16× 275/180", "x": 1, "y": 1}]})
ok("16× 275/180 (prohozené h/b) → upozornění", kinds(ws) == ["vec_stair"])

print("výškové kóty")
lv = lambda t, v: {"text": t, "value_m": v, "x": 10, "y": 10}
ws = run({"drawing": drawing(), "levels": [lv("±0,000", 0), lv("+2,800", 2.8), lv("−0,150", -0.15), lv("+5,830", 5.83)]})
ok("běžné výšky → bez upozornění", kinds(ws) == [], kinds(ws))
ws = run({"drawing": drawing(), "levels": [lv("+2,800", 28)]})
ok("+2,800 převedeno na 28 m → upozornění", kinds(ws) == ["vec_level_value"])
ws = run({"drawing": drawing(), "levels": [lv("+285,450", 285.45), lv("285,450 m n. m.", 285.45)]})
ok("+285,450 bez „m n. m.“ → upozornění, s „m n. m.“ ne", kinds(ws) == ["vec_level_value"])

print("místnosti")
room = lambda n, a, h="": {"number": n, "name": "pokoj", "area_m2": a, "height_text": h, "label_x": 10, "label_y": 10}
ws = run({"drawing": drawing(floor="1.NP"), "rooms": [room("101", 18.45, "sv. v. 2600"), room("102", 12.3, "2,60"), room("103", 4.2)]})
ok("běžné místnosti 1NP → bez upozornění", kinds(ws) == [], kinds(ws))
ws = run({"drawing": drawing(), "rooms": [room("101", 1845)]})
ok("plocha 1845 m² → ztracená čárka", kinds(ws) == ["vec_room"])
ws = run({"drawing": drawing("cm"), "rooms": [room("101", 18.4, "sv. v. 26")]})
ok("sv. v. 26 v cm výkresu = 260 mm → mimo rozsah", kinds(ws) == ["vec_room"])
ws = run({"drawing": drawing(floor="1NP"), "rooms": [room("201", 18), room("202", 12), room("203", 4)]})
ok("místnosti 2xx na půdorysu 1NP → info", kinds(ws) == ["vec_room_floor"])

print("simulovaný Claude (tests/fake_ai.py, kóty v cm)")
sys.path.insert(0, HERE)
import fake_ai  # noqa: E402
GT = os.path.join(HERE, "data", "ground_truth.json")
if not os.path.exists(GT):                      # data vyrobí tests/make_synthetic.py (spouští ho run_all.py)
    import make_synthetic  # noqa: E402
    make_synthetic.main() if hasattr(make_synthetic, "main") else None
gt = json.load(open(GT, encoding="utf-8"))
for misread in (False, True):
    ai = fake_ai.make(gt, 300, misread=misread)
    ws = run(ai)
    ok(f"fake_ai (misread={misread}): žádné „warn“ z věrohodnosti", kinds(ws, "warn") == [], [w["text"] for w in ws if w["level"] == "warn"][:3])

print()
print("VÝSLEDEK:", "vše v pořádku" if not fails else f"{len(fails)} chyb: {fails}")
sys.exit(1 if fails else 0)
