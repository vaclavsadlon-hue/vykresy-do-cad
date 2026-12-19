"""
Doklad o přijaté platbě – faktura PDF (py/vykresy/doklad.py, zápis 43).

python tests/test_doklad.py        # testy + PDF a PNG do tests/out/ (doklad_neplatce.*, doklad_platce.*)

Ověřuje (jen smyšlené údaje – skutečné údaje prodávajícího jsou jen v Supabase, tabulka public.prodavajici):
  - neplátce DPH (výchozí): nadpis „Faktura“, věta „Nejsem plátce DPH.“, bez DIČ/DPH/DUZP,
  - plátce: „Faktura – daňový doklad“, DIČ, základ a DPH, datum uskutečnění plnění, bez věty o neplátci,
  - bez údajů prodávajícího (jméno, adresa, IČO; u plátce DIČ) doklad nevznikne,
  - PDF je platné a text jde vytáhnout (ToUnicode), příkaz jádra doklad_pdf vrací PDF s názvem faktura_<číslo>.pdf.
Náležitosti dokladu musí uživatel ověřit s účetní – test kontroluje jen to, co appka slibuje.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)

from vykresy import api, doklad, pdfout  # noqa: E402
from test_pdf import _pdf_text  # noqa: E402

rows = []


def ok(name, cond, detail=""):
    rows.append((name, bool(cond), detail))
    print(("OK    " if cond else "CHYBA ") + name + (f" – {detail}" if detail else ""))


BASE = dict(cislo="20260001", vystaveno="2026-12-17", datum_platby="2026-12-16", castka=500, mena="CZK", vs="3765708945",
            predmet="Registrace a přístup do aplikace Výkresy do CAD (jednorázově, bez omezení doby)",
            prodavajici=dict(jmeno="Testovací Prodávající", adresa="Zkušební 1\n000 00 Testov", ico="00000000",
                             rejstrik="Fyzická osoba zapsaná v živnostenském rejstříku", email="prodej@example.test"),
            kupujici=dict(email="kupujici@example.test"), dph_platce=False)
PLATCE = {**BASE, "dph_platce": True, "sazba_dph": 21, "zaklad": 413.22, "dph": 86.78,
          "prodavajici": {**BASE["prodavajici"], "dic": "CZ00000000"},
          "kupujici": {"jmeno": "Odběratel s.r.o.", "adresa": "Odběratelská 2, 111 11 Test", "ico": "11111111", "email": "f@example.test"}}


def texty(d):
    return [op[1] for op in doklad.compose(d).ops if op[0] == "T"]


def main():
    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)

    t = texty(BASE)
    joined = "\n".join(t)
    ok("neplátce: nadpis „Faktura“ (ne daňový doklad)", "Faktura" in t and "daňový doklad" not in joined)
    ok("neplátce: věta „Nejsem plátce DPH.“", "Nejsem plátce DPH." in t)
    ok("neplátce: bez DIČ, DPH a DUZP", "DIČ" not in joined and "DPH 21" not in joined and "uskutečnění" not in joined)
    ok("neplátce: číslo, VS, IČO, částka a „uhrazeno“", "č. 20260001" in t and "3765708945" in joined and "IČO: 00000000" in t
       and "500,00 Kč" in joined and "uhrazeno" in joined.lower(), "")
    ok("odběratel: jen e-mail, když fakturační údaje chybí", "kupujici@example.test" in t)

    t2 = texty(PLATCE)
    j2 = "\n".join(t2)
    ok("plátce: „Faktura – daňový doklad“", "Faktura – daňový doklad" in t2)
    ok("plátce: DIČ, základ, DPH a DUZP", "DIČ: CZ00000000" in t2 and "413,22 Kč" in j2 and "86,78 Kč" in j2 and "uskutečnění" in j2)
    ok("plátce: bez věty o neplátci", "Nejsem plátce DPH." not in t2)
    ok("plátce: odběratel s IČO", "Odběratel s.r.o." in t2 and "IČO: 11111111" in t2)

    for nm, bad in (("bez prodávajícího", {**BASE, "prodavajici": {}}),
                    ("bez IČO", {**BASE, "prodavajici": {**BASE["prodavajici"], "ico": ""}}),
                    ("plátce bez DIČ", {**PLATCE, "prodavajici": BASE["prodavajici"]}),
                    ("bez čísla", {**BASE, "cislo": ""})):
        try:
            doklad.to_pdf(bad)
            ok(f"{nm}: doklad nevznikne", False)
        except ValueError as e:
            ok(f"{nm}: doklad nevznikne", True, str(e))

    for nm, d in (("neplatce", BASE), ("platce", PLATCE)):
        pdf = doklad.to_pdf(d)
        open(os.path.join(out, f"doklad_{nm}.pdf"), "wb").write(pdf)
        open(os.path.join(out, f"doklad_{nm}.png"), "wb").write(pdfout.to_png(doklad.compose(d), dpi=110)[1])
        txt = _pdf_text(pdf)
        ok(f"{nm}: platné PDF s vytažitelným textem", pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-64:] and "Faktura" in txt
           and ("Nejsem plátce DPH" in txt) == (nm == "neplatce"), f"{len(pdf)} B")

    meta, b = api.c_doklad_pdf(doklad=BASE)
    ok("jádro doklad_pdf: PDF a název faktura_<číslo>.pdf", b.startswith(b"%PDF-") and meta["files"][0]["name"] == "faktura_20260001.pdf"
       and meta["files"][0]["size"] == len(b))

    n_ok = sum(1 for r in rows if r[1])
    print(f"\nTEST DOKLADU: {'VŠE PROŠLO' if n_ok == len(rows) else 'SELHALO'} {n_ok}/{len(rows)}")
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
