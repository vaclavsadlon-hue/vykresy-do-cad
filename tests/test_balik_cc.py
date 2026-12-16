"""
Balík pro Claude Code (zápis 42): export balíku → simulované čtení v Claude Code po úlohách (v px obrázku úlohy)
→ sloucit.py (samostatně, python -I) → cteni.json → nastroje/z_balicku.py → DXF (audit), model JSON, PDF, náhled.
Přesnost proti tests/data/ground_truth.json (stejné metriky jako run_all) a srovnání s čtením bez dělení na výřezy.

python tests/test_balik_cc.py          (potřebuje tests/data z make_synthetic.py)

Zadání úloh (texty z js/ai.js) tu nahrazuje zástupný text – shodu balíku se zadáním appky (SYSTEM, SCHEMA, výřezy,
jobText) a shodu Python sloučení s AI.merge ověřuje test v prohlížeči nastroje/test_balik_cc.js.
"""
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
import zipfile

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "py"))
sys.path.insert(0, os.path.join(ROOT, "nastroje"))
sys.path.insert(0, HERE)
import fake_ai  # noqa: E402
import z_balicku  # noqa: E402
from evaluate import evaluate  # noqa: E402
from vykresy import api, cteni, scan  # noqa: E402
from vykresy.linework import Linework  # noqa: E402
from vykresy.reconstruct import Reconstructor  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(D, "out", "balik_cc")
LIM_WALL, LIM_OPEN, LIM_DOOR, LIM_AREA = 30.0, 30.0, 40.0, 3.0      # jako tests/run_all.py
rows = []


def ok(name, cond, detail=""):
    rows.append((name, bool(cond), str(detail)))
    print(("OK    " if cond else "CHYBA ") + name + (f" – {detail}" if detail else ""), flush=True)


# ------------------------------------------------------------------ výřezy jako js/ai.js (planTiles, fitSide)
def jsround(x):
    return math.floor(x + 0.5)


def plan_tiles(W, H, dpi):
    mmW, mmH = W / dpi * 25.4, H / dpi * 25.4
    cols, rows_ = min(5, max(1, jsround(mmW / 105))), min(5, max(1, jsround(mmH / 105)))
    tw, th = W / cols, H / rows_
    ovx = max(0.12 * tw, 12 / 25.4 * dpi) if cols > 1 else 0
    ovy = max(0.12 * th, 12 / 25.4 * dpi) if rows_ > 1 else 0
    out = []
    for r in range(rows_):
        for c in range(cols):
            x0, y0 = max(0, c * tw - ovx), max(0, r * th - ovy)
            x1, y1 = min(W, (c + 1) * tw + ovx), min(H, (r + 1) * th + ovy)
            out.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "row": r, "col": c, "rows": rows_, "cols": cols,
                        "core": {"x0": c * tw, "y0": r * th, "x1": (c + 1) * tw, "y1": (r + 1) * th},
                        "label": f"řádek {r + 1} ze {rows_}, sloupec {c + 1} ze {cols}"})
    return out


def fit_side(w, h, max_side=2400):
    tok = lambda a, b: math.ceil(a / 28) * math.ceil(b / 28)  # noqa: E731
    L, S_ = max(w, h), min(w, h)
    lim = min(max_side, 2576)
    if L <= lim and tok(math.ceil(L) + 1, math.ceil(S_) + 1) <= 4784:
        return lim
    side = min(math.floor(L), lim)
    while side > 28 and tok(side, math.ceil(S_ * side / L)) > 4784:
        side -= 4
    return side


def make_spec(W, H, dpi, schema, skip):
    tiles = plan_tiles(W, H, dpi)
    ul = []
    ov = {"x": 0, "y": 0, "w": W, "h": H, "core": {"x0": 0, "y0": 0, "x1": W, "y1": H}, "label": "celý list"}
    ul.append({"poradi": 0, "faze": 1, "pruchod": "overview", "vyrez": -1, "soubor": "prehled.json", "popis": "přehled listu – celý list",
               "zadani": "Rozměr obrázku: {OUT_W} × {OUT_H} px.\n(zadání přehledu z js/ai.js)"})
    live = [i for i in range(len(tiles)) if i not in skip]
    for ph, p in ((1, "all"), (2, "check")):
        for i in live:
            ul.append({"poradi": len(ul), "faze": ph, "pruchod": p, "vyrez": i, "soubor": f"v{i + 1:02d}_{p}.json",
                       "popis": f"{p} – {tiles[i]['label']}", "zadani": "Rozměr obrázku: {OUT_W} × {OUT_H} px.\n(zadání úlohy z js/ai.js)"})
    return {"system": "SYSTEM (test)", "schema": schema, "rezim": "check", "rezim_popis": "důkladné (1 průchod + kontrola)",
            "prehled": {"tile": ov, "side": fit_side(W, H)},
            "vyrezy": [{"index": i, "tile": t, "side": fit_side(t["w"], t["h"]), "prazdny": i in skip} for i, t in enumerate(tiles)],
            "ulohy": ul}


# ------------------------------------------------------------------ schéma = AI.SCHEMA (pro test sestavené v Pythonu)
def schema_from_js():
    """AI.SCHEMA z js/ai.js – vyhodnotí definici (num, str, en, obj…) jednoduchým převodem do Pythonu"""
    src = open(os.path.join(ROOT, "js", "ai.js"), encoding="utf-8").read()
    a = src.index("const HATCH_PATTERNS")
    b = src.index("const ALL_KEYS")
    import textwrap
    js = textwrap.dedent("  " + src[a:b])
    num = {"type": "number"}
    numN = {"type": ["number", "null"]}
    str_ = {"type": "string"}

    def numD(d):
        return {"type": "number", "def": d}

    def en(*v):
        return {"type": "string", "enum": list(v)}

    def obj(props):
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    def arr(items):
        return {"type": "array", "items": items}

    pt = {"type": "array", "items": num, "point": True}

    def pts(m):
        return {"type": "array", "items": pt, "minItems": m}
    conf = en("high", "medium", "low")
    box = obj({"x0": num, "y0": num, "x1": num, "y1": num})
    import re
    py = js.replace("const ", "").replace(";", "").replace("{ type: 'boolean' }", "{'type': 'boolean'}")
    py = py.replace("{ anyOf: [box, { type: 'null' }] }", "{'anyOf': [box, {'type': 'null'}]}")
    py = py.replace("...HATCH_PATTERNS", "*HATCH_PATTERNS")
    py = re.sub(r"obj\(\{", "obj(dict(", py)
    # klíče `k: v` → `k=v` uvnitř dict(...) a uzavření `})` → `))`
    py = re.sub(r"(\b[a-z_0-9]+): ", r"\1=", py)
    py = py.replace("})", "))").replace("str,", "str_,").replace("str)", "str_)").replace("str\n", "str_\n")
    py = py.replace("=str ", "=str_ ")
    env = {"num": num, "numN": numN, "str_": str_, "numD": numD, "en": en, "obj": obj, "arr": arr, "pt": pt, "pts": pts,
           "conf": conf, "box": box, "dict": dict}
    exec(py, env)  # noqa: S102 – vlastní zdroj repa
    return env["SCHEMA"]


# ------------------------------------------------------------------ simulace Claude Code
def rep(o):
    if "x2" in o:
        return ((o["x1"] + o["x2"]) / 2, (o["y1"] + o["y2"]) / 2)
    if "text_x" in o:
        return (o["text_x"], o["text_y"])
    if "label_x" in o:
        return (o["label_x"], o["label_y"])
    if "x" in o:
        return (o["x"], o["y"])
    if "x0" in o:
        return ((o["x0"] + o["x1"]) / 2, (o["y0"] + o["y1"]) / 2)
    if o.get("polygon"):
        return tuple(o["polygon"][0])
    if o.get("polyline"):
        return tuple(o["polyline"][0])
    if o.get("lines"):
        return (o["lines"][0]["x1"], o["lines"][0]["y1"])
    return None


def inside(p, R):
    return p is not None and R["x0"] <= p[0] < R["x1"] and R["y0"] <= p[1] < R["y1"]


def simulate_tile(truth, R):
    """co by Claude Code vrátil z výřezu R (px listu): čáry, zdi a kóty až k okraji, kóta s číslem mimo výřez = „?“"""
    res = {}
    for key, items in truth.items():
        if not isinstance(items, list) or key in ("warnings",):
            continue
        out = []
        for o in items:
            if key in ("walls", "lines", "axes", "dimensions"):
                c = cteni.clip_seg(o["x1"], o["y1"], o["x2"], o["y2"], R)
                if not c or math.hypot(c[2] - c[0], c[3] - c[1]) < 4:
                    continue
                n = {**o, "x1": c[0], "y1": c[1], "x2": c[2], "y2": c[3]}
                if key == "dimensions" and not inside((o["text_x"], o["text_y"]), R):
                    n.update(value_text="?", value_mm=None, value_alt_mm=None, text_x=(c[0] + c[2]) / 2, text_y=(c[1] + c[3]) / 2)
                out.append(n)
            elif key == "hatch_regions":
                P = cteni.clip_poly(o["polygon"], R)
                if len(P) >= 3:
                    out.append({**o, "polygon": P})
            elif key == "insulation":
                out += [{**o, "polyline": P} for P in cteni.clip_polyline(o["polyline"], R)]
            elif inside(rep(o), R):
                out.append(o)
        res[key] = out
    return res


def to_img(data, img):
    s = img["scale"]
    return cteni.transform(data, s, -img["crop"][0] * s, -img["crop"][1] * s)


def main():
    t_all = time.time()
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    schema = schema_from_js()
    ok("schéma z js/ai.js", schema["type"] == "object" and "walls" in schema["properties"] and "hatch_regions" in schema["properties"],
       f"{len(schema['properties'])} klíčů")

    # 1) list jako v appce: syntetická fotka → srovnání
    img = cv2.imread(os.path.join(D, "foto.jpg"))
    det = scan.detect_page(img)
    rec = scan.rectify(img, det["quad"], "A3")
    sheet, dpi = rec["image"], rec["dpi"]
    H, W = sheet.shape
    api.c_set_sheet(sheet.tobytes(), W, H, dpi=dpi, paper_mm=rec["paper_mm"], source="foto")
    sid = api.c_sheet_id()["sken_id"]

    # 2) export balíku
    tiles = plan_tiles(W, H, dpi)
    ink = api.c_tile_ink([{k: t[k] for k in ("x", "y", "w", "h")} for t in tiles])["tiles"]
    skip = [i for i, x in enumerate(ink) if x and x.get("blobs") == 0]
    spec = make_spec(W, H, dpi, schema, skip)
    kh = [{"name": f, "text": open(os.path.join(ROOT, "docs", "knowhow", "cteni", f), encoding="utf-8").read()}
          for f in sorted(os.listdir(os.path.join(ROOT, "docs", "knowhow", "cteni"))) if f.endswith(".md")]
    t = time.time()
    meta, zb = api.c_export_claude(name="test_balik", spec=spec, projekt="Test balíku", app_version="test", knowhow=kh)
    t_exp = time.time() - t
    zpath = os.path.join(OUT, "test_balik_claude-code.zip")
    open(zpath, "wb").write(zb)
    z = zipfile.ZipFile(io.BytesIO(zb))
    names = z.namelist()
    need = ["sken.png", "sken_info.json", "prehled.jpg", "CTENI.md", "CLAUDE.md", "sloucit.py", "zadani/system.md", "zadani/schema.json",
            "zadani/ulohy.json", "cteni/README.txt"] + [f"vyrezy/v{i + 1:02d}.jpg" for i in range(len(tiles)) if i not in skip]
    miss = [n for n in need if n not in names]
    ok("balík: všechny soubory", not miss and z.testzip() is None,
       f"{len(names)} souborů, {len(zb) / 1e6:.2f} MB, {t_exp:.1f} s, výřezů {len(tiles)} (prázdných {len(skip)}), úloh {meta['ulohy']}" + (f", chybí {miss}" if miss else ""))
    info = json.loads(z.read("sken_info.json"))
    ok("sken_info: otisk, rozměr, DPI, papír", info["sken_id"] == sid and info["w"] == W and info["h"] == H and abs(info["dpi"] - dpi) < 1e-6
       and info["paper_mm"] == rec["paper_mm"], f"sken_id {sid}, {W}×{H} px, {dpi:.1f} DPI")
    sk = cv2.imdecode(np.frombuffer(z.read("sken.png"), np.uint8), cv2.IMREAD_GRAYSCALE)
    ok("sken.png: plné rozlišení, vyčištěný", sk.shape == (H, W) and np.median(sk) > 200, f"{sk.shape[1]}×{sk.shape[0]}, medián {np.median(sk):.0f}")
    ul = json.loads(z.read("zadani/ulohy.json"))
    good = True
    for v in ul["vyrezy"]:
        if v["prazdny"]:
            continue
        jpg = cv2.imdecode(np.frombuffer(z.read(v["soubor"]), np.uint8), cv2.IMREAD_GRAYSCALE)
        ref_meta, ref = api.c_tile_jpeg(v["tile"]["x"], v["tile"]["y"], v["tile"]["w"], v["tile"]["h"], max_side=v["side"], quality=88)
        good &= jpg.shape == (v["out_h"], v["out_w"]) and z.read(v["soubor"]) == ref and max(jpg.shape) <= 2576 \
            and math.ceil(jpg.shape[1] / 28) * math.ceil(jpg.shape[0] / 28) <= 4784
    ok("výřezy = tile_jpeg appky (stejné bajty), v limitech API", good, ", ".join(f"{v['out_w']}×{v['out_h']}" for v in ul["vyrezy"][:3]) + " …")
    zt = z.read(ul["ulohy"][1]["zadani"]).decode("utf-8")
    ok("zadání úlohy: skutečný rozměr obrázku dosazen", "{OUT_W}" not in zt and f"{ul['vyrezy'][ul['ulohy'][1]['vyrez']]['out_w']} ×" in zt, zt.splitlines()[0])
    ok("sloucit.py = py/vykresy/cteni.py", z.read("sloucit.py").decode("utf-8") == open(cteni.__file__, encoding="utf-8").read())
    md = z.read("CTENI.md").decode("utf-8")
    ok("CTENI.md: tabulka úloh, know-how, cesta zpět", all(u["soubor"] in md for u in ul["ulohy"]) and "knowhow/08_postup-cteni.md" in md
       and "z_balicku.py" in md and "nakresli_dwg" in md and sid in md, f"{len(md)} znaků")

    # 3) simulace Claude Code: každá úloha zvlášť, souřadnice v px obrázku úlohy
    bdir = os.path.join(OUT, "rozbaleny")
    z.extractall(bdir)
    truth = fake_ai.make(gt, dpi, sigma_pct=0.3, seed=1)
    truth_n = cteni.to_result(truth, schema)
    vyr = {v["index"]: v for v in ul["vyrezy"]}
    for u in ul["ulohy"]:
        if u["pruchod"] == "overview":
            d = {k: truth_n[k] for k in ("drawing", "title_block", "title_block_bbox", "rooms", "warnings")}
            d = to_img(d, ul["prehled"])
        elif u["pruchod"] == "check":
            d = {k: [] for k in ("walls", "dimensions", "texts", "unreadable", "warnings")}
        else:
            v = vyr[u["vyrez"]]
            x, y, w, h = v["crop"]
            d = to_img(simulate_tile(truth_n, {"x0": x, "y0": y, "x1": x + w, "y1": y + h}), v)
            d = json.loads(json.dumps(d, default=float), parse_float=lambda s: round(float(s)))    # Claude píše celé px
        txt = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        if u["soubor"] == "v01_all.json":
            txt = txt[:-1] + ",}"                                      # drobná chyba JSON – sloucit ji opraví jako appka
        open(os.path.join(bdir, "cteni", u["soubor"]), "w", encoding="utf-8").write(txt)

    # 4) sloucit.py samostatně (bez repa na cestě: python -I, ze složky balíku)
    t = time.time()
    r = subprocess.run([sys.executable, "-I", os.path.join(bdir, "sloucit.py"), bdir], capture_output=True, text=True, encoding="utf-8")
    t_sl = time.time() - t
    ok("sloucit.py → cteni.json", r.returncode == 0 and os.path.exists(os.path.join(bdir, "cteni.json")), f"{t_sl:.1f} s; " + r.stdout.strip().replace("\n", " | ")[:300] + r.stderr[-500:])
    obal = json.load(open(os.path.join(bdir, "cteni.json"), encoding="utf-8"))
    ai = obal["ai"]
    ok("cteni.json: obálka (format, sken_id, list_px, zdroj)", obal["format"] == "vykresy-cteni" and obal["sken_id"] == sid and obal["list_px"] == [W, H]
       and obal["zdroj"] == "Claude Code na PC" and obal["casti"]["hotovo"] == len(ul["ulohy"]), f"části {obal['casti']['hotovo']}/{obal['casti']['celkem']}")
    cnt_t = {k: len(v) for k, v in truth_n.items() if isinstance(v, list)}
    cnt_m = cteni.pocty(ai)
    ok("sloučení: zdi spojené přes hranice výřezů", cnt_m["walls"] <= cnt_t["walls"] + 2, f"zdí {cnt_m['walls']} (pravda {cnt_t['walls']})")
    ok("sloučení: kóty bez duplicit a bez „?“", abs(cnt_m["dimensions"] - cnt_t["dimensions"]) <= 2 and not any(d["value_text"] == "?" for d in ai["dimensions"]),
       f"kót {cnt_m['dimensions']} (pravda {cnt_t['dimensions']})")
    ok("sloučení: texty, otvory a místnosti jednou", cnt_m["texts"] == cnt_t["texts"] and cnt_m["openings"] == cnt_t["openings"] and cnt_m["rooms"] == cnt_t["rooms"],
       f"textů {cnt_m['texts']}/{cnt_t['texts']}, otvorů {cnt_m['openings']}/{cnt_t['openings']}, místností {cnt_m['rooms']}/{cnt_t['rooms']}")
    ok("sloučení: měřítko a jednotky z přehledu", ai["drawing"]["scale_denominator"] == truth_n["drawing"]["scale_denominator"]
       and ai["drawing"]["dimension_unit"] == truth_n["drawing"]["dimension_unit"], f"1:{ai['drawing']['scale_denominator']} {ai['drawing']['dimension_unit']}")

    # 5) přesnost: rekonstrukce z cteni.json vs. ze simulace bez dělení na výřezy (stejný sken ze balíku)
    lw = Linework(sk, dpi)
    ev = {}
    for tag, a in (("balík", cteni.priprav_ai(ai, schema)), ("přímo", truth)):
        rr = Reconstructor(json.loads(json.dumps(a)), lw, dpi, (W, H))
        model = rr.run()
        ev[tag] = evaluate(gt, rr, model)
    for tag in ("balík", "přímo"):
        e = ev[tag]
        print(f"      {tag:6}: zdi max {e['wall_max']:.1f} mm, otvory max {e['op_max']:.1f} mm, plochy max {e['area_max']:.2f} %, "
              f"kóta 345 odhalena {e['dim345']}, neprávem vyřazené {e['dims_false_reject']}, nepřiřazené {e['dims_unassigned']}")
    e = ev["balík"]
    ok_o = all(x <= (LIM_DOOR if n.startswith("dveře") else LIM_OPEN) for n, x in e["openings"])
    ok("přesnost z cteni.json (limity run_all)", e["wall_max"] <= LIM_WALL and ok_o and e["area_max"] <= LIM_AREA and e["dim345"] and not e["dims_false_reject"]
       and not e["dims_unassigned"], f"zdi {e['wall_max']:.1f} mm, otvory {e['op_max']:.1f} mm, plochy {e['area_max']:.2f} %")
    ok("balík ≈ přímé čtení (rozdíl zdí ≤ 5 mm)", abs(ev["balík"]["wall_max"] - ev["přímo"]["wall_max"]) <= 5.0,
       f"{ev['balík']['wall_max']:.1f} vs {ev['přímo']['wall_max']:.1f} mm")

    # 6) z_balicku.py: ZIP + cteni.json → DXF, model, PDF, náhled
    vys = os.path.join(OUT, "vystup")
    t = time.time()
    s = z_balicku.zpracuj(zpath, os.path.join(bdir, "cteni.json"), vys, log=lambda *a: print("      " + " ".join(str(x) for x in a)))
    t_zb = time.time() - t
    files = s["soubory"]
    ok("z_balicku: DXF audit 0", s["audit"]["errors"] == 0 and s["audit"]["entities"] > 100, f"{s['audit']['entities']} entit, oprav {s['audit']['fixes']}, {t_zb:.1f} s")
    ok("z_balicku: model JSON, PDF, sken, protokol, náhled PNG", all(k in files for k in ("dxf", "img", "pdf", "txt", "model", "readme", "dxf_png")),
       ", ".join(os.path.basename(p) for p in files.values()))
    mj = json.load(open(files["model"], encoding="utf-8"))
    ok("model JSON pro AutoCAD (nakresli_dwg)", mj.get("format") and mj.get("walls") and mj.get("popis"), f"format {mj.get('format')} v{mj.get('version')}, zdí {len(mj['walls'])}")
    ok("z_balicku: bez varování (otisk sedí)", not s["varovani"], "; ".join(s["varovani"]))
    # styl kanceláře
    styl = os.path.join(HERE, "styl_kancelare_test.json")
    s2 = z_balicku.zpracuj(bdir, "-", os.path.join(OUT, "vystup_styl"), styl=styl, pdf=False, vektorizace=False, nahled=False, log=lambda *a: None)
    mj2 = json.load(open(s2["soubory"]["model"], encoding="utf-8"))
    ok("z_balicku --styl (rozbalená složka, cteni.json z balíku)", s2["audit"]["errors"] == 0 and "styl_kancelare" in mj2, f"{s2['audit']['entities']} entit")

    # 7) chybné vstupy → srozumitelná česká chyba / varování
    def err(fn):
        try:
            fn()
        except ValueError as x:
            return str(x)
        return ""
    bad = os.path.join(OUT, "spatne.json")
    tile_px = dict(obal, ai=to_img(ai, {"scale": 3.0, "crop": [0, 0]}))
    json.dump(tile_px, open(bad, "w", encoding="utf-8"), ensure_ascii=False)
    m1 = err(lambda: z_balicku.zpracuj(zpath, bad, os.path.join(OUT, "x"), pdf=False, vektorizace=False, nahled=False, log=lambda *a: None))
    m2 = err(lambda: z_balicku.zpracuj(zpath, os.path.join(bdir, "sken_info.json"), os.path.join(OUT, "x"), log=lambda *a: None))
    json.dump(dict(obal, sken_id="0000000000000000"), open(bad, "w", encoding="utf-8"), ensure_ascii=False)
    s3 = z_balicku.zpracuj(zpath, bad, os.path.join(OUT, "x"), pdf=False, vektorizace=False, nahled=False, log=lambda *a: None)
    ok("chyba: souřadnice mimo list", "mimo list" in m1, m1[:120])
    ok("chyba: sken_info.json místo cteni.json", "není čtení výkresu" in m2, m2[:120])
    ok("varování: jiný otisk skenu (zpracuje se)", any("otisk" in v for v in s3["varovani"]) and s3["audit"]["errors"] == 0, "; ".join(s3["varovani"]))
    # chybějící a rozbitá část → hlášení, oblast do nečitelných
    os.remove(os.path.join(bdir, "cteni", "v02_all.json"))
    open(os.path.join(bdir, "cteni", "v03_all.json"), "w", encoding="utf-8").write('{"walls": [ {"x1": 1,')
    ob2, rep = cteni.sloucit_balik(bdir, zapsat=False)
    ok("chybějící / rozbitá část: varování + oblast v unreadable", len(rep["chybi"]) == 2 and rep["chyby"] and "chybí nebo je chybných" in ob2["ai"]["warnings"][0]
       and sum(1 for u in ob2["ai"]["unreadable"] if u["what"].startswith("nepřečteno")) == 2, rep["chyby"][0][:100])

    npass = sum(1 for r_ in rows if r_[1])
    print(f"\nVýsledek: {npass}/{len(rows)} OK za {time.time() - t_all:.0f} s")
    json.dump({"rows": rows, "ev": {k: {kk: vv for kk, vv in v.items() if kk in ('wall_max', 'op_max', 'area_max', 'dim345', 'dims_false_reject', 'dims_unassigned')}
                                    for k, v in ev.items()}, "audit": s["audit"], "zip_mb": len(zb) / 1e6, "t_export": t_exp, "t_sloucit": t_sl, "t_z_balicku": t_zb},
              open(os.path.join(OUT, "vysledek.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return 0 if npass == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
