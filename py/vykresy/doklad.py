"""
Doklad o přijaté platbě (faktura) jako PDF A4 – zápis 43.

Data dokladu jsou řádek tabulky public.doklady (vystavuje ho databáze po zaplacení, číslo popořadě):
  cislo, vystaveno (RRRR-MM-DD), datum_platby, castka, mena, dph_platce, sazba_dph, zaklad, dph, predmet, vs,
  prodavajici {jmeno, adresa, ico, dic, rejstrik, email}, kupujici {jmeno, adresa, ico, dic, email}.
Údaje prodávajícího se v kódu NIKDY neuvádějí – přicházejí z databáze (tabulka public.prodavajici, vyplňuje majitel).

Neplátce DPH: „Faktura“ bez DPH, s větou „Nejsem plátce DPH.“; plátce: „Faktura – daňový doklad“ se základem, sazbou a DPH.
Náležitosti dokladu musí ověřit účetní (viz docs/vyvoj/2026-12-17_43_registrace-platba.md).
Kreslí se přes pdfout.Sheet / pdfout.to_pdf (vlastní PDF, vložené písmo s češtinou, bez dalších knihoven).
"""
from __future__ import annotations

from . import pdfout

W, H = 210.0, 297.0
M = 20.0                                   # okraj
LAY = "RAZITKO"


def _kc(v) -> str:
    """500 → „500,00“ (mezera po tisících)"""
    s = f"{float(v or 0):,.2f}"
    return s.replace(",", " ").replace(".", ",")


def _datum(s) -> str:
    """RRRR-MM-DD → D. M. RRRR"""
    s = str(s or "")[:10]
    try:
        y, m, d = s.split("-")
        return f"{int(d)}. {int(m)}. {y}"
    except ValueError:
        return s


def _lines(v) -> list[str]:
    return [x.strip() for x in str(v or "").replace("\r", "").split("\n") if x.strip()]


def _right(sh, s, x, y, h):
    sh.text(s, (x - pdfout.text_width(s, h), y), h, LAY, align="l")


def kontrola(d: dict) -> list[str]:
    """chybějící údaje, bez kterých doklad nejde vystavit"""
    p = d.get("prodavajici") or {}
    miss = [k for k in ("jmeno", "adresa", "ico") if not str(p.get(k) or "").strip()]
    if d.get("dph_platce") and not str(p.get("dic") or "").strip():
        miss.append("dic")
    for k in ("cislo", "vystaveno", "castka"):
        if d.get(k) in (None, ""):
            miss.append(k)
    return miss


def compose(d: dict) -> pdfout.Sheet:
    miss = kontrola(d)
    if miss:
        raise ValueError("Doklad nejde vystavit, chybí: " + ", ".join(miss))
    sh = pdfout.Sheet(W, H, "A4")
    p, k = d.get("prodavajici") or {}, d.get("kupujici") or {}
    platce = bool(d.get("dph_platce"))
    mena = "Kč" if (d.get("mena") or "CZK") == "CZK" else str(d.get("mena"))

    # ---- hlavička
    y = H - M - 6
    title = "Faktura – daňový doklad" if platce else "Faktura"
    sh.text(title, (M, y), 7.0, LAY, align="l")
    _right(sh, f"č. {d['cislo']}", W - M, y, 5.0)
    y -= 6
    sh.text("doklad o přijaté platbě – uhrazeno, nepožadujte další platbu", (M, y), 2.6, LAY, align="l")
    y -= 5
    sh.line([(M, y), (W - M, y)], LAY, lw=0.4)

    # ---- dodavatel / odběratel
    y -= 7
    col2 = W / 2 + 5
    sh.text("Dodavatel", (M, y), 3.2, LAY, align="l")
    sh.text("Odběratel", (col2, y), 3.2, LAY, align="l")
    ya = yb = y - 6.5
    h = 2.9
    rows_a = [p.get("jmeno")] + _lines(p.get("adresa")) + [f"IČO: {p.get('ico')}"]
    if str(p.get("dic") or "").strip():
        rows_a.append(f"DIČ: {p.get('dic')}")
    rows_a += _lines(p.get("rejstrik"))
    if platce:
        rows_a.append("Plátce DPH.")
    if str(p.get("email") or "").strip():
        rows_a.append(str(p.get("email")))
    for r in rows_a:
        for t in pdfout._wrap(r, h, W / 2 - M - 8):
            sh.text(t, (M, ya), h, LAY, align="l")
            ya -= 4.6
    rows_b = [k.get("jmeno") or k.get("email") or "—"] + _lines(k.get("adresa"))
    if str(k.get("ico") or "").strip():
        rows_b.append(f"IČO: {k.get('ico')}")
    if str(k.get("dic") or "").strip():
        rows_b.append(f"DIČ: {k.get('dic')}")
    if k.get("jmeno") and k.get("email"):
        rows_b.append(str(k.get("email")))
    for r in rows_b:
        for t in pdfout._wrap(r, h, W - M - col2):
            sh.text(t, (col2, yb), h, LAY, align="l")
            yb -= 4.6
    y = min(ya, yb) - 4
    sh.line([(M, y), (W - M, y)], LAY, lw=0.2)

    # ---- data a platba
    y -= 7
    info = [("Datum vystavení", _datum(d.get("vystaveno")))]
    if platce:
        info.append(("Datum uskutečnění plnění", _datum(d.get("datum_platby") or d.get("vystaveno"))))
    info += [("Datum úhrady", _datum(d.get("datum_platby"))),
             ("Způsob úhrady", "bankovním převodem (uhrazeno)"),
             ("Variabilní symbol", str(d.get("vs") or "—"))]
    for lab, val in info:
        sh.text(lab, (M, y), h, LAY, align="l")
        sh.text(val, (M + 64, y), h, LAY, align="l")
        y -= 5

    # ---- položky
    y -= 5
    sh.line([(M, y + 4.5), (W - M, y + 4.5)], LAY, lw=0.3)
    sh.text("Položka", (M, y), h, LAY, align="l")
    _right(sh, "Množství", W - M - 45, y, h)
    _right(sh, f"Cena ({mena})", W - M, y, h)
    sh.line([(M, y - 2.5), (W - M, y - 2.5)], LAY, lw=0.2)
    y -= 8
    predmet = d.get("predmet") or "Přístup do aplikace Výkresy do CAD"
    castka = float(d.get("castka") or 0)
    cena_pol = float(d.get("zaklad")) if platce and d.get("zaklad") is not None else castka
    lines = pdfout._wrap(predmet, h, W - 2 * M - 70)
    for i, t in enumerate(lines):
        sh.text(t, (M, y - i * 4.6), h, LAY, align="l")
    _right(sh, "1", W - M - 45, y, h)
    _right(sh, _kc(cena_pol), W - M, y, h)
    y -= 4.6 * len(lines) + 2
    sh.line([(M, y), (W - M, y)], LAY, lw=0.2)

    # ---- součty
    y -= 7
    if platce:
        for lab, val in ((f"Základ daně {_kc(d.get('sazba_dph'))} %", d.get("zaklad")),
                         (f"DPH {_kc(d.get('sazba_dph'))} %", d.get("dph"))):
            _right(sh, lab, W - M - 45, y, h)
            _right(sh, f"{_kc(val)} {mena}", W - M, y, h)
            y -= 5
    y -= 1.5
    _right(sh, "Celkem uhrazeno", W - M - 45, y, 3.6)
    _right(sh, f"{_kc(castka)} {mena}", W - M, y, 3.6)
    y -= 4
    sh.line([(W - M - 85, y), (W - M, y)], LAY, lw=0.4)
    if not platce:
        y -= 8
        sh.text("Nejsem plátce DPH.", (M, y), h, LAY, align="l")

    # ---- pata
    sh.text("Doklad vystaven elektronicky v aplikaci Výkresy do CAD.", (M, M), 2.4, LAY, align="l")
    return sh


def to_pdf(d: dict) -> bytes:
    return pdfout.to_pdf(compose(d), title=("Faktura " + str(d.get("cislo") or "")))
