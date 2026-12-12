"""Společné pomůcky nástrojů učení z projektů (nastroje/uceni/).

Projekty uživatele leží MIMO git (repozitář je veřejný) v adresáři `projekty-uceni/` v kořeni
projektu (je v .gitignore). Z worktree se hledá i v hlavním checkoutu o tři úrovně výš.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MAIN_ROOT = os.path.abspath(os.path.join(ROOT, "..", "..", ".."))   # hlavní checkout, když běžíme z .claude/worktrees/<jméno>
LIB_NAME = "projekty-uceni"

sys.path.insert(0, os.path.join(ROOT, "py"))


def library_dir(arg: str | None = None, create: bool = False) -> str:
    """adresář knihovny projektů: argument > proměnná VYKRESY_UCENI > projekty-uceni/ v projektu (nebo v hlavním checkoutu)"""
    if arg:
        p = os.path.abspath(arg)
    elif os.environ.get("VYKRESY_UCENI"):
        p = os.path.abspath(os.environ["VYKRESY_UCENI"])
    else:
        p = os.path.join(ROOT, LIB_NAME)
        alt = os.path.join(MAIN_ROOT, LIB_NAME)
        if not os.path.isdir(p) and os.path.isdir(alt) and os.path.isfile(os.path.join(MAIN_ROOT, "CLAUDE.md")):
            p = alt
    if create:
        os.makedirs(p, exist_ok=True)
    return p


def test_data_dir() -> str:
    """tests/data (syntetika) – ve worktree chybí, leží v hlavním checkoutu"""
    for base in (ROOT, MAIN_ROOT):
        p = os.path.join(base, "tests", "data")
        if os.path.isfile(os.path.join(p, "ground_truth.json")):
            return p
    raise FileNotFoundError("tests/data/ground_truth.json nenalezen – spusťte python tests/make_synthetic.py")


def out_dir(project: str) -> str:
    p = os.path.join(project, "_vystup")
    os.makedirs(p, exist_ok=True)
    return p


def read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, data, indent: int | None = 1):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent, allow_nan=False, default=_jdef)


def _jdef(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, set):
        return sorted(o)
    return str(o)


def r3(v):
    return None if v is None else round(float(v), 3)


def ascii_up(s: str) -> str:
    """bez diakritiky, velkými písmeny (pro porovnání názvů hladin a bloků)"""
    s = unicodedata.normalize("NFKD", str(s))
    return "".join(c for c in s if not unicodedata.combining(c)).upper()


def norm_text(s: str) -> str:
    """text pro porovnání: NFKC, malá písmena, sjednocené mezery, bez mezer kolem interpunkce"""
    s = unicodedata.normalize("NFKC", str(s or "")).casefold()
    s = s.replace(" ", " ").replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s*([.,:;/()\-+=×x])\s*", r"\1", s)
    return s


# ---------------------------------------------------------------- role hladin
# role → vzory názvu hladiny (bez diakritiky, velkými). Pořadí rozhoduje (první shoda).
ROLE_PATTERNS = [
    ("koty_vyskove", r"VYSK|LEVEL|KOTY?_?V|NIVEL"),
    ("koty", r"KOT|DIM|ROZM"),
    ("osy", r"(^|[^A-Z])OS[AY]([^A-Z]|$)|AXIS|GRID|RASTR|OSY_|CENTER"),
    ("okna", r"OKN|WINDOW|(^|[-_ ])WIN([-_ ]|$)|GLAZ"),
    ("dvere", r"DVER|DOOR|VRAT"),
    ("srafy", r"SRAF|HATCH|VYPLN|PATT"),
    ("pricky", r"PRICK|PARTIT"),
    ("zdi", r"ZDI|ZDIV|STEN|WALL|KCE|KONSTR|NOSN|OBVOD|ZELEZOB|(^|[-_ ])ZB([-_ ]|$)|BETON|CIHL|MASON"),
    ("mistnosti", r"MIST|ROOM|PLOCH|AREA"),
    ("razitko", r"RAZIT|TITLE|RAM_|RAMEC|BORDER|FRAME|HLAVICK"),
    ("text", r"TEXT|POPIS|ANNO|TXT|NAPIS|OZNAC|ZNACK|MARK|TAG"),
    ("zarizeni", r"ZARIZ|NABYT|FURN|SANIT|KUCH|EQUIP|ZTI"),
    ("schody", r"SCHOD|STAIR"),
    ("skryte", r"SKRYT|HIDDEN|NAD_|ABOVE"),
]


def layer_role(name: str, mapping: dict | None = None) -> str:
    """role hladiny podle názvu; mapping = {"zdi": ["HLADINA1", ...], ...} z mapovani.json projektu má přednost"""
    if mapping:
        for role, names in mapping.items():
            if any(ascii_up(name) == ascii_up(n) for n in names):
                return role
    u = ascii_up(name)
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, u):
            return role
    return "jine"


def block_role(name: str) -> str | None:
    u = ascii_up(name)
    if re.search(r"OKN|WINDOW|(^|[-_ ])WIN", u):
        return "okna"
    if re.search(r"DVER|DOOR|VRAT", u):
        return "dvere"
    if re.search(r"RAZIT|TITLE|HLAVICK|RAMEC", u):
        return "razitko"
    if re.search(r"OSA|AXIS|GRID|BUBL", u):
        return "osy"
    if re.search(r"VYSK|LEVEL|KOTA_?V", u):
        return "koty_vyskove"
    return None


UNIT_NAMES = {0: "bez jednotek", 1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
UNIT_TO_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}


def dim_text_from_value(value_mm: float, unit: str = "mm") -> str:
    """text kóty, jak se píše na papír v dané jednotce (cm: 31⁵ = 315 mm; m: 3,15)"""
    v = float(value_mm)
    if unit == "cm":
        cm = v / 10.0
        whole = int(math.floor(cm + 1e-6))
        frac = int(round((cm - whole) * 10))
        if frac == 10:
            whole, frac = whole + 1, 0
        sup = "⁰¹²³⁴⁵⁶⁷⁸⁹"
        return f"{whole}" + (sup[frac] if frac else "")
    if unit == "m":
        return f"{v / 1000.0:.2f}".replace(".", ",")
    return f"{int(round(v))}"
