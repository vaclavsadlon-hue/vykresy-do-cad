"""Bezpečnost MCP serveru: soubory jen v povolených složkách, jména hladin a bloků bez zvláštních znaků.

Povolené složky:
  * proměnná prostředí VYKRESY_MCP_SLOZKY (víc složek oddělených středníkem), jinak Dokumenty\\Vykresy,
  * vždy dočasná složka serveru (%TEMP%\\vykresy-mcp) pro mezivýsledky,
  * jen ke čtení: autocad\\priklady (vzorové modely).
Server nikdy nesahá na bezpečnostní nastavení AutoCADu (SECURELOAD, důvěryhodné cesty) a nemá nástroj
pro libovolný příkaz, AutoLISP nebo shell: AutoCAD dostává jen program sestavený generátorem z čísel
a textů, které generátor sám převede (lstr: uvozovky a zpětná lomítka escapované, mimo ASCII \\U+XXXX).
"""
from __future__ import annotations

import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRIKLADY = os.path.join(os.path.dirname(HERE), "priklady")

PRIPONY_DWG = (".dwg",)
PRIPONY_PDF = (".pdf",)
PRIPONY_MODEL = (".json",)
PRIPONY_PNG = (".png",)

_JMENO = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")


def docasna() -> str:
    p = os.path.join(tempfile.gettempdir(), "vykresy-mcp")
    os.makedirs(p, exist_ok=True)
    return p


def slozky() -> list[str]:
    env = os.environ.get("VYKRESY_MCP_SLOZKY", "")
    roots = [p.strip() for p in env.split(";") if p.strip()] if env.strip() else \
        [os.path.join(os.path.expanduser("~"), "Documents", "Vykresy")]
    return [os.path.realpath(os.path.expanduser(r)) for r in roots] + [os.path.realpath(docasna())]


def _uvnitr(p: str, root: str) -> bool:
    p, root = os.path.normcase(p), os.path.normcase(root)
    try:
        return os.path.commonpath([p, root]) == root
    except ValueError:          # jiný disk
        return False


def cesta(p: str, pripony: tuple[str, ...], zapis: bool = True) -> str:
    """ověří cestu souboru a vrátí ji absolutní; zápis jen do povolených složek, čtení navíc z autocad\\priklady"""
    if not isinstance(p, str) or not p.strip():
        raise ValueError("chybí cesta souboru")
    if p.startswith("\\\\") or p.startswith("//"):
        raise PermissionError("síťové cesty nejsou povolené")
    rp = os.path.realpath(os.path.abspath(os.path.expanduser(p.strip())))
    if os.path.splitext(rp)[1].lower() not in pripony:
        raise PermissionError(f"soubor musí mít příponu {', '.join(pripony)}: {p}")
    roots = slozky()
    if not zapis:
        roots = roots + [os.path.realpath(PRIKLADY)]
    if not any(_uvnitr(rp, r) for r in roots):
        raise PermissionError(f"cesta {rp} je mimo povolené složky ({'; '.join(roots)}). "
                              "Další složku povolí uživatel proměnnou VYKRESY_MCP_SLOZKY v nastavení MCP serveru.")
    if zapis:
        os.makedirs(os.path.dirname(rp), exist_ok=True)
    elif not os.path.isfile(rp):
        raise FileNotFoundError(f"soubor neexistuje: {rp}")
    return rp


def jmeno(s: str, co: str = "jméno") -> str:
    """jméno hladiny nebo bloku: písmena bez diakritiky, číslice, _ a -"""
    if not isinstance(s, str) or not _JMENO.match(s):
        raise ValueError(f"{co} smí obsahovat jen A–Z, 0–9, _ a - (nejvýš 64 znaků): {s!r}")
    return s


def ident(s) -> str:
    s = str(s)
    if not _ID.match(s):
        raise ValueError(f"id prvku smí obsahovat jen A–Z, 0–9, _ a -: {s!r}")
    return s
