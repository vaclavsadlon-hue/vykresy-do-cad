"""Nakreslí model výkresu v AutoCADu (bez okna) a uloží DWG.

    python autocad/nakresli.py model.json vystup.dwg
    python autocad/nakresli.py model.json vystup.dwg --kontrola
    python autocad/nakresli.py model.json --jen-lisp program.lsp     (jen vygeneruje AutoLISP, třeba pro APPLOAD)
    python autocad/nakresli.py model.json vystup.dwg --styl styl_kancelare.json   (hladiny, kóty a písmo kanceláře)

Bez --styl se použije styl kanceláře, který nese model (klíč styl_kancelare – model z appky, když byl styl
nahraný v Nastavení); --styl ""  ho vypne.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vykresy_acad import generator, kontrola, kresli  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="model výkresu → DWG nakreslený AutoCADem")
    ap.add_argument("model")
    ap.add_argument("dwg", nargs="?")
    ap.add_argument("--jen-lisp", metavar="SOUBOR", help="jen uložit program v AutoLISPu (výkres se nekreslí)")
    ap.add_argument("--kontrola", action="store_true", help="po uložení DWG znovu otevřít a vypsat kontrolu")
    ap.add_argument("--styl", metavar="CESTA", help="styl kanceláře (styl_kancelare.json z nastroje/uceni/uceni.py styl)")
    a = ap.parse_args()
    model = generator.load_model(a.model)
    if a.styl is not None:
        from vykresy import kancelar
        st = kancelar.nacti_soubor(a.styl) if a.styl else None
        model.pop("styl_kancelare", None)
        if st:
            model["styl_kancelare"] = st.kompaktni()
            print(json.dumps({"styl_kancelare": st.souhrn(float(model.get("meritko") or model.get("scale_den") or 100))},
                             ensure_ascii=False), file=sys.stderr)
    if a.jen_lisp:
        prog, warn = generator.program(model, os.path.abspath(a.dwg) if a.dwg else None)
        with open(a.jen_lisp, "w", encoding="ascii") as f:
            f.write(prog)
        print(json.dumps({"lisp": os.path.abspath(a.jen_lisp), "varovani": warn}, ensure_ascii=False, indent=1))
        return 0
    if not a.dwg:
        ap.error("chybí cesta k DWG")
    r = kresli.model_to_dwg(model, a.dwg)
    if a.kontrola and r["ok"]:
        r["kontrola"] = kontrola.check_dwg(r["dwg"])
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] and not r["chyby"] else 1


if __name__ == "__main__":
    sys.exit(main())
