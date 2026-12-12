"""Test nástrojů učení z projektů na syntetice (bez API, bez skutečných projektů).

  python nastroje/uceni/test_uceni.py [--bez-dwg]

1. syntetický „projekt“ (CAD ve stylu kanceláře → DWG přes AutoCAD → zpět DXF) + čtení appky (simulace + jádro)
2. pravda z DXF proti tests/data/ground_truth.json: zdi (líce, tloušťky), otvory, kóty, místnosti, razítko
3. porovnání čtení appky s pravdou: musí najít záměrně špatně přečtenou kótu (315 → 345 pod skvrnou)
4. druhý styl výkresu: DXF, který kreslí appka sama (dxfout – sjednocené obrysy zdí, jiné hladiny) → pravda → porovnání
   s modelem, ze kterého vznikl (má vyjít ~100 %)
5. styl kanceláře (hladiny, kótovací styl, razítko, mapování hladin appky)
6. few-shot: výběr ukázek, odpovědi v souřadnicích výřezu, balík
Knihovna testu: dočasná složka (knihovna uživatele se nemění).
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import porovnej  # noqa: E402
import pravda  # noqa: E402
import uceni  # noqa: E402
from spolecne import read_json, test_data_dir, write_json  # noqa: E402

rows = []


def ok(name, cond, detail=""):
    rows.append((name, bool(cond), detail))
    print(f"{'OK   ' if cond else 'CHYBA'} {name}" + (f" – {detail}" if detail else ""))


def main():
    no_dwg = "--bez-dwg" in sys.argv
    lib = tempfile.mkdtemp(prefix="vk_uceni_test_")
    try:
        args = ["synteticky", "--knihovna", lib] + (["--bez-dwg"] if no_dwg else [])
        uceni.main(args)
        proj = os.path.join(lib, "_synteticky")
        gt = read_json(os.path.join(test_data_dir(), "ground_truth.json"))
        tr = read_json(os.path.join(proj, "_vystup", "pravda.json"))
        import dwg
        if not no_dwg and dwg.available():
            ok("DWG → DXF přes AutoCAD bez okna", os.path.isfile(os.path.join(proj, "_vystup", "vykres.dxf")), "accoreconsole, DXFOUT 2018")

        # --- 2. pravda proti ground_truth.json (CAD má Y nahoru a posunutý počátek)
        OX, OY, HT = 100000.0, 50000.0, 9450.0
        exp = sorted((round(w["rect_mm"][0]), round(HT - w["rect_mm"][3]), round(w["rect_mm"][2]), round(HT - w["rect_mm"][1])) for w in gt["walls"])
        got = sorted((round(w["rect"][0] - OX), round(w["rect"][1] - OY), round(w["rect"][2] - OX), round(w["rect"][3] - OY)) for w in tr["wall_items"])
        ok("zdi z líců: 7 zdí, obdélníky přesně jako ground_truth (mm)", got == exp, f"{len(got)} zdí")
        mats = sorted(w["material"] for w in tr["wall_items"])
        ok("materiál zdí: šrafa ANSI31 → cihla, hladina příček → příčka", mats == sorted(w["material"] for w in gt["walls"]), ", ".join(mats))
        n_dims = sum(len(c[2]) - 1 for c in gt["dim_chains"])
        vals = sorted(round(d["value"]) for d in tr["dims"])
        exp_v = sorted(round(b - a) for c in gt["dim_chains"] for a, b in zip(c[2], c[2][1:]))
        ok("kóty DIMENSION: počet a hodnoty", vals == exp_v, f"{len(vals)}/{n_dims}")
        w_exp = sorted([b - a for _, a, b in gt["windows"]] + [b - a for _, _, _, a, b in gt["doors"]])
        w_got = sorted(round(o["width_mm"]) for o in tr["openings"])
        ok("otvory z bloků OKNO/DVERE: počet, druh a šířky", w_got == w_exp and sum(o["kind"] == "door" for o in tr["openings"]) == len(gt["doors"]),
           f"{len(w_got)} otvorů")
        rooms = sorted((r["number"], r["name"], r["area_written"]) for r in tr["rooms"])
        ok("místnosti z atributů bloku", rooms == sorted((r["number"], r["name"], r["area"]) for r in gt["rooms"]), str(rooms))
        ok("razítko z rozvržení (atributy)", tr["title_block"].get("project") == "Rodinný dům Novákovi" and tr["title_block"].get("drawing_number") == "3")

        # --- 3. porovnání
        r = read_json(os.path.join(proj, "_vystup", "porovnani.json"))
        bad = [d for d in r["koty"]["polozky"] if d["stav"] == "spatna_hodnota"]
        ok("zarovnání čtení appky na CAD (posun hlasováním)", r["zarovnani"]["ok"], f"{r['zarovnani']}")
        ok("porovnání najde špatně přečtenou kótu 315 → 345", len(bad) == 1 and bad[0]["value"] == 3150 and str(bad[0]["app_text"]) == "345",
           f"kóty {r['koty']['spravne']}/{r['koty']['pravda']}")
        ok("zdi: pokrytí a tloušťky ≥ 95 %, chyba osy ≤ 20 mm", r["zdi"]["skore"] >= 95 and r["zdi"]["tloustka_spravne_pct"] >= 95
           and r["zdi"]["chyba_osy_max_mm"] <= 20, f"{r['zdi']['skore']} % / {r['zdi']['tloustka_spravne_pct']} % / max {r['zdi']['chyba_osy_max_mm']} mm")
        ok("otvory a texty 100 %", r["otvory"]["skore"] == 100 and r["texty"]["skore"] == 100, f"celkem {r['celkem']} %")

        # --- 5. styl kanceláře
        m = uceni.cmd_styl(lib)
        mp = m["mapovani_hladin"]
        ok("styl: mapování hladin appky na hladiny kanceláře", mp.get("ZDIVO_NOSNE") == "A-ZDI-NOSNE" and mp.get("KOTY") == "A-KOTY"
           and mp.get("OKNA") == "A-OKNA", ", ".join(f"{k}→{v}" for k, v in mp.items() if v))
        ok("styl: kótovací styl a razítko", m["koty"] and m["koty"][0]["name"] == "KANC_100" and (m["razitko"] or {}).get("block") == "RAZITKO_A3")

        # --- 4. druhý styl: DXF appky (dxfout) jako „projekt“
        from vykresy import dxfout, model as M
        app = read_json(os.path.join(proj, "cteni_model.json"))
        text, _rep = dxfout.export(M.from_dict(app))
        p2 = os.path.join(lib, "z_appky")
        os.makedirs(p2)
        with open(os.path.join(p2, "vykres.dxf"), "w", encoding="utf-8") as f:
            f.write(text)
        shutil.copyfile(os.path.join(proj, "cteni_model.json"), os.path.join(p2, "cteni_model.json"))
        write_json(os.path.join(p2, "info.json"), {"meritko": 100})
        t2 = pravda.extract(os.path.join(p2, "vykres.dxf"))
        r2 = porovnej.compare(app, t2)
        ok("DXF appky (sjednocené obrysy, hladiny ZDIVO_*): zdi a kóty vytěžené", t2["stats"]["walls"] >= 6 and t2["stats"]["dims"] == len(app["dims"]),
           f"{t2['stats']}")
        ok("DXF appky × model appky: kóty 100 %, zdi ≥ 95 %", r2["koty"]["skore"] == 100 and r2["zdi"]["skore"] >= 95,
           f"kóty {r2['koty']['skore']} %, zdi {r2['zdi']['skore']} %, tloušťky {r2['zdi']['tloustka_spravne_pct']} %, otvory {r2['otvory']['skore']} %, "
           f"texty {r2['texty']['skore']} %, posun {r2['zarovnani']['dx']}/{r2['zarovnani']['dy']}")

        # --- 6. few-shot
        recs = uceni.cmd_fewshot(lib, [proj], 3)
        n_d = sum(len(rc["odpoved"].get("dimensions", [])) for rc in recs)
        inside = all(0 <= v <= max(rc["w"], rc["h"]) for rc in recs for d in rc["odpoved"].get("dimensions", []) for v in (d["x1"], d["y1"], d["x2"], d["y2"]))
        has_err = any(d["value_text"] == "315" for rc in recs for d in rc["odpoved"].get("dimensions", []))
        ok("few-shot: 3 ukázky, kóty uvnitř výřezu, text kót jako na papíře (cm)", len(recs) == 3 and inside and n_d > 0, f"{n_d} kót")
        ok("few-shot: vybere místo, kde appka chybovala (kóta 315 pod skvrnou)", has_err)
        import fewshot
        for rc in recs:
            fewshot.approve(os.path.join(lib, "_knihovna"), rc["id"])
        b = fewshot.bundle(os.path.join(lib, "_knihovna"), os.path.join(lib, "_knihovna", "fewshot_balik.json"))
        ok("few-shot balík pro appku", b["ukazek"] == 3, str(b))
    finally:
        shutil.rmtree(lib, ignore_errors=True)
    n_bad = sum(not c for _, c, _ in rows)
    print(f"\n{'VŠE PROŠLO' if not n_bad else f'CHYB: {n_bad}'} ({len(rows)} kontrol)")
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
