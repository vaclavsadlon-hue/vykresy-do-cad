"""Učení appky z hotových projektů – příkazová řádka.

  python nastroje/uceni/uceni.py synteticky            náhradní projekt ze syntetiky (tests/data) do knihovny
  python nastroje/uceni/uceni.py import [složka]       DWG→DXF, pravda.json, styl.json, náhled (bez složky: všechny)
  python nastroje/uceni/uceni.py porovnej [složka]     čtení appky × pravda → porovnani.json + souhrn
  python nastroje/uceni/uceni.py regrese               import + porovnání všech párů, výsledky do _vysledky/
  python nastroje/uceni/uceni.py styl                  styl kanceláře ze všech výkresů → _knihovna/styl_kancelare.json
  python nastroje/uceni/uceni.py fewshot [složka] [--pocet N]     vybrat ukázky do _knihovna/fewshot/
  python nastroje/uceni/uceni.py fewshot --schvalit ID [ID…]      schválit ukázku (po kontrole náhledu)
  python nastroje/uceni/uceni.py fewshot --balik [--vse]          balík pro appku _knihovna/fewshot_balik.json
  python nastroje/uceni/uceni.py slovnik               kandidáti do slovníku zkratek (know-how) → _knihovna/slovnik_kandidati.md
  python nastroje/uceni/uceni.py vse                   regrese + styl + slovnik + fewshot

Knihovna: projekty-uceni/ v kořeni projektu (mimo git), nebo --knihovna CESTA, nebo proměnná VYKRESY_UCENI.
Nic se neposílá na internet a nevolá se placené API.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import porovnej  # noqa: E402
import pravda  # noqa: E402
import projekt  # noqa: E402
import styl  # noqa: E402
from spolecne import library_dir, read_json, write_json  # noqa: E402


def render_png(dxf_path: str, png_path: str):
    """náhled DXF (jen tisknuté hladiny) a audit ezdxf"""
    import ezdxf
    import matplotlib
    matplotlib.use("Agg")
    from ezdxf.addons.drawing import matplotlib as ezmpl
    doc = ezdxf.readfile(dxf_path)
    aud = doc.audit()
    for lay in doc.layers:
        if lay.dxf.plot == 0:
            lay.off()
    ezmpl.qsave(doc.modelspace(), png_path, bg="#FFFFFF", dpi=110, size_inches=(14, 10))
    return len(aud.errors)


def cmd_import(proj: str, lib: str, png=True):
    name = os.path.basename(proj)
    print(f"[import] {name}")
    dxf = projekt.cad_dxf(proj)
    inf = projekt.info(proj)
    mp = projekt.mapping(proj, lib)
    tr = pravda.extract(dxf, units=inf.get("jednotky_cad"), mapping=mp)
    projekt.save(proj, "pravda.json", tr)
    st = styl.extract(dxf, mapping=mp)
    projekt.save(proj, "styl.json", st)
    roles = {}
    for L in tr["pravda"]["hladiny"]:
        if L["n"]:
            roles.setdefault(L["role"], []).append(L["name"])
    print(f"    jednotky: {tr['pravda']['jednotky']}; pravda: {tr['stats']}")
    print(f"    hladiny podle role: " + "; ".join(f"{k}: {', '.join(v[:4])}" for k, v in sorted(roles.items())))
    if not tr["wall_items"]:
        print("    ⚠ žádné zdi – zkontrolujte role hladin (mapovani.json)")
    if png:
        err = render_png(dxf, os.path.join(proj, "_vystup", "vykres_nahled.png"))
        print(f"    audit DXF: {err} chyb, náhled _vystup/vykres_nahled.png")
    return tr


def cmd_compare(proj: str, lib: str):
    name = os.path.basename(proj)
    tp = os.path.join(proj, "_vystup", "pravda.json")
    if not os.path.isfile(tp):
        cmd_import(proj, lib, png=False)
    app = projekt.app_model(proj)
    if app is None:
        print(f"[porovnej] {name}: chybí cteni_model.json (model z appky) – jen pravda a styl")
        return None
    truth = read_json(tp)
    r = porovnej.compare(app, truth, scale=projekt.info(proj).get("meritko"))
    projekt.save(proj, "porovnani.json", r)
    print(f"[porovnej] {name}\n" + "\n".join("    " + ln for ln in porovnej.summary(r).splitlines()))
    return r


def cmd_regrese(lib: str):
    rows = []
    for p in projekt.projects(lib):
        try:
            cmd_import(p, lib, png=False)
            r = cmd_compare(p, lib)
        except Exception as e:  # jeden vadný projekt nezastaví ostatní
            print(f"    ✗ {os.path.basename(p)}: {e}")
            continue
        if r:
            rows.append({"projekt": os.path.basename(p), "celkem": r["celkem"], "koty": r["koty"]["skore"], "koty_n": r["koty"]["pravda"],
                         "koty_spatne": r["koty"]["spatna_hodnota"], "koty_chybi": r["koty"]["chybi"],
                         "zdi": r["zdi"]["skore"], "tloustky": r["zdi"]["tloustka_spravne_pct"], "otvory": r["otvory"]["skore"],
                         "texty": r["texty"]["skore"], "zarovnani_ok": r["zarovnani"]["ok"]})
    if not rows:
        print("[regrese] žádný pár se čtením appky")
        return None
    out = os.path.join(lib, "_vysledky")
    os.makedirs(out, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    prev = sorted(f for f in os.listdir(out) if f.startswith("regrese_") and f.endswith(".json"))
    prev_rows = {r["projekt"]: r for r in read_json(os.path.join(out, prev[-1]))["projekty"]} if prev else {}

    def avg(k):
        v = [r[k] for r in rows if r[k] is not None]
        return round(sum(v) / len(v), 1) if v else None
    # vážený průměr kót podle počtu (každá kóta stejně)
    nk = sum(r["koty_n"] for r in rows)
    tot = {"projektu": len(rows), "celkem": avg("celkem"), "koty_vazene": round(sum((r["koty"] or 0) * r["koty_n"] for r in rows) / nk, 1) if nk else None,
           "zdi": avg("zdi"), "tloustky": avg("tloustky"), "otvory": avg("otvory"), "texty": avg("texty")}
    write_json(os.path.join(out, f"regrese_{stamp}.json"), {"cas": stamp, "souhrn": tot, "projekty": rows})
    hist = os.path.join(out, "historie.csv")
    new = not os.path.isfile(hist)
    with open(hist, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["cas", "projektu", "celkem", "koty_vazene", "zdi", "tloustky", "otvory", "texty"])
        w.writerow([stamp] + [tot[k] for k in ("projektu", "celkem", "koty_vazene", "zdi", "tloustky", "otvory", "texty")])
    print("\n[regrese] projekt                 celkem   kóty    zdi  otvory  texty   (změna proti minule)")
    for r in rows:
        p = prev_rows.get(r["projekt"])
        d = f"{r['celkem'] - p['celkem']:+.1f}" if p and p.get("celkem") is not None and r["celkem"] is not None else "nový"
        print(f"    {r['projekt'][:22]:22} {r['celkem'] or 0:6.1f} {r['koty'] or 0:6.1f} {r['zdi'] or 0:6.1f} {r['otvory'] or 0:7.1f} {r['texty'] or 0:6.1f}   {d}")
    print(f"    {'PRŮMĚR':22} {tot['celkem'] or 0:6.1f} {tot['koty_vazene'] or 0:6.1f} {tot['zdi'] or 0:6.1f} {tot['otvory'] or 0:7.1f} {tot['texty'] or 0:6.1f}")
    print(f"    uloženo _vysledky/regrese_{stamp}.json, historie.csv")
    return tot


def _razitko_popis(r) -> str:
    if not r:
        return "nenalezeno"
    if r.get("block"):
        return f"blok {r['block']} ({len(r.get('attribs') or [])} atributů)"
    return f"{r.get('typ', 'rámeček')} {r.get('rozmer')} v {r.get('layout')}, {r.get('texty')} textů"


def cmd_styl(lib: str):
    sts = []
    for p in projekt.projects(lib):
        sp = os.path.join(p, "_vystup", "styl.json")
        if not os.path.isfile(sp):
            cmd_import(p, lib, png=False)
        if os.path.basename(p).startswith("_") and len(projekt.projects(lib)) > 1:
            continue                        # syntetika do stylu kanceláře nepatří, když jsou skutečné projekty
        sts.append(read_json(sp))
    m = styl.merge(sts)
    path = os.path.join(lib, "_knihovna", "styl_kancelare.json")
    write_json(path, m)
    print(f"[styl] {len(sts)} výkresů → {path}")
    print(f"    hladiny: {len(m.get('hladiny', []))}, kótovací styly: {[d['name'] for d in m.get('koty', [])][:3]}, "
          f"razítko: {_razitko_popis(m.get('razitko'))}")
    print("    mapování hladin appky: " + ", ".join(f"{k}→{v}" for k, v in m.get("mapovani_hladin", {}).items() if v))
    return m


def cmd_slovnik(lib: str):
    import slovnik
    out = os.path.join(lib, "_knihovna")
    os.makedirs(out, exist_ok=True)
    r = slovnik.build(projekt.projects(lib), out)
    print(f"[slovnik] {r['kandidatu']} zkratek/označení, z toho {r['novych']} není ve slovníku know-how → _knihovna/slovnik_kandidati.md")
    return r


def cmd_fewshot(lib: str, projs: list[str], n: int):
    import fewshot
    kdir = os.path.join(lib, "_knihovna")
    covered, total = {}, []
    for p in projs:
        if not os.path.isfile(os.path.join(p, "_vystup", "porovnani.json")):
            if cmd_compare(p, lib) is None:
                continue
        try:
            recs, covered = fewshot.build(p, kdir, n=n, covered=covered)
        except Exception as e:
            print(f"[fewshot] {os.path.basename(p)}: {e}")
            continue
        for r in recs:
            print(f"[fewshot] {r['id']}: {r['w']}×{r['h']} px, obsah {r['obsah']}, textů k ověření {r['k_overeni_textu']}")
        total += recs
    print(f"    {len(total)} ukázek v {os.path.join(kdir, 'fewshot')} – zkontrolujte *_nahled.jpg a schvalte: uceni.py fewshot --schvalit ID")
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prikaz", choices=["synteticky", "import", "porovnej", "regrese", "styl", "slovnik", "fewshot", "vse"])
    ap.add_argument("slozka", nargs="*")
    ap.add_argument("--knihovna")
    ap.add_argument("--pocet", type=int, default=3)
    ap.add_argument("--schvalit", nargs="+")
    ap.add_argument("--balik", action="store_true")
    ap.add_argument("--vse", action="store_true", help="u --balik i neschválené ukázky (jen pro test)")
    ap.add_argument("--bez-dwg", action="store_true")
    a = ap.parse_args(argv)
    lib = library_dir(a.knihovna, create=True)
    projs = [os.path.abspath(s) if os.path.isdir(s) else os.path.join(lib, s) for s in a.slozka] or projekt.projects(lib)
    if a.prikaz == "synteticky":
        import synteticky
        p = synteticky.build(lib, with_dwg=not a.bez_dwg)
        cmd_import(p, lib)
        cmd_compare(p, lib)
    elif a.prikaz == "import":
        for p in projs:
            cmd_import(p, lib)
    elif a.prikaz == "porovnej":
        for p in projs:
            cmd_compare(p, lib)
    elif a.prikaz == "regrese":
        cmd_regrese(lib)
    elif a.prikaz == "styl":
        cmd_styl(lib)
    elif a.prikaz == "slovnik":
        cmd_slovnik(lib)
    elif a.prikaz == "fewshot":
        import fewshot
        kdir = os.path.join(lib, "_knihovna")
        if a.schvalit:
            for uid in a.schvalit:
                fewshot.approve(kdir, uid)
                print(f"[fewshot] schváleno {uid}")
        elif a.balik:
            r = fewshot.bundle(kdir, os.path.join(kdir, "fewshot_balik.json"), all_=a.vse, limit=a.pocet)
            print(f"[fewshot] balík: {r}")
        else:
            cmd_fewshot(lib, projs, a.pocet)
    elif a.prikaz == "vse":
        cmd_regrese(lib)
        cmd_styl(lib)
        cmd_slovnik(lib)
        cmd_fewshot(lib, projekt.projects(lib), a.pocet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
