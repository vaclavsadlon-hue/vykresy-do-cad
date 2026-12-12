"""Kreslení po krocích jako projektant: osy, zeď, otvor, řetězec kót, text, místnost, šrafa, hladina;
úpravy (posun a protažení zdi, tloušťka, otvor, výměna bloku, smazání); dotazy; rozvržení.

Vedle každého výkresu `x.dwg` leží model `x.vk.json` (formát vykresy-acad, docs/model-acad.md) – co je
ve výkresu za stavební prvky a s jakým id. Každá entita v DWG nese v XDATA aplikace VYKRESY skupinu a id:
  STAVBA – zdi (sjednocené obrysy a šrafy, id ZDI), otvory (blok + popis, id otvoru), řetězce kót (id kóty),
  PRVEK  – osy, texty, místnosti, šrafy ploch, čáry, schodiště, výškové kóty, nejistá místa,
  LIST   – razítko v rozvržení.

Jak se mění výkres:
  * přidání osy, textu, místnosti, šrafy nebo kóty: AutoCAD nakreslí jen nový prvek,
  * přidání, změna nebo smazání zdi či otvoru: AutoCAD znovu sestaví skupinu STAVBA (zdi se sjednotí,
    otvory vyříznou, kóty se znovu navážou na nové rohy) – jinak by sjednocení zdí nesedělo,
  * posun a protažení zdi: příkaz STRETCH s křížovým oknem jako u projektanta. Asociativní kóty a šrafy
    přepočítá AutoCAD sám, model se posune stejně (body v okně o stejný vektor).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re

from . import bezpecnost, generator, z_appky
from .generator import LAYERS, MATERIALS, lstr, num

# ------------------------------------------------------------------ model vedle výkresu


def cesta_modelu(dwg: str) -> str:
    return os.path.splitext(dwg)[0] + ".vk.json"


def nacti(dwg: str) -> dict:
    p = cesta_modelu(dwg)
    if not os.path.isfile(p):
        raise FileNotFoundError(f"výkres nemá model {os.path.basename(p)} – založ ho nástrojem novy_vykres nebo nakresli_dwg")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def uloz(dwg: str, m: dict) -> str:
    p = cesta_modelu(dwg)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return p


def normalizuj(m: dict) -> dict:
    if z_appky.is_app_model(m):
        m = z_appky.convert(m)
    m = copy.deepcopy(m)
    m.setdefault("format", "vykresy-acad")
    m.setdefault("verze", 1)
    for k in generator.ID_PREFIX:
        m.setdefault(k, [])
    generator.doplnit_id(m)
    return m


def prazdny(nazev: str = "", meritko: float = 100, format_listu: str = "A3", druh: str = "pudorys", razitko=None) -> dict:
    return normalizuj({"format": "vykresy-acad", "verze": 1, "nazev": nazev, "druh": druh, "meritko": meritko,
                       "list": {"format": format_listu}, "razitko": razitko or {}})


def najdi(m: dict, ident: str):
    for k in generator.ID_PREFIX:
        for el in m.get(k, []):
            if str(el.get("id")) == ident:
                return k, el
    return None, None


# ------------------------------------------------------------------ validace vstupů

def _bod(p, co="bod"):
    if not (isinstance(p, (list, tuple)) and len(p) == 2):
        raise ValueError(f"{co} musí být [x, y] v mm")
    x, y = float(p[0]), float(p[1])
    if not (math.isfinite(x) and math.isfinite(y)) or abs(x) > 1e7 or abs(y) > 1e7:
        raise ValueError(f"{co} mimo rozsah: {p}")
    return [x, y]


def _cislo(v, co, lo=None, hi=None):
    v = float(v)
    if not math.isfinite(v) or (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ValueError(f"{co} mimo rozsah ({lo}–{hi}): {v}")
    return v


def _text(v, co="text", maxlen=500):
    v = "" if v is None else str(v)
    if len(v) > maxlen:
        raise ValueError(f"{co} je delší než {maxlen} znaků")
    return v


def _volba(v, co, moznosti):
    if v not in moznosti:
        raise ValueError(f"{co} musí být jedno z {', '.join(moznosti)}: {v!r}")
    return v


def _nove_id(m, key, ident):
    if ident:
        ident = bezpecnost.ident(ident)
        if najdi(m, ident)[1] is not None:
            raise ValueError(f"id {ident} už ve výkresu je")
        return ident
    return generator.nove_id(m, key)


def prvek(m: dict, druh: str, a: dict) -> tuple[str, dict]:
    """z argumentů nástroje sestaví prvek modelu (ověří typy a rozsahy); vrátí (klíč modelu, prvek)"""
    if druh == "osa":
        el = {"oznaceni": _text(a.get("oznaceni"), "označení", 8), "p1": _bod(a["p1"], "p1"), "p2": _bod(a["p2"], "p2"),
              "znacka": _volba(a.get("znacka", "p1"), "znacka", ("p1", "p2", "obe", "zadna"))}
        key = "osy"
    elif druh == "zed":
        osa = a["osa"]
        if not (isinstance(osa, list) and len(osa) == 2):
            raise ValueError("osa zdi musí být [[x,y],[x,y]]")
        el = {"osa": [_bod(osa[0], "osa[0]"), _bod(osa[1], "osa[1]")], "tloustka": _cislo(a["tloustka"], "tloušťka", 10, 3000),
              "material": _volba(generator.material(a.get("material", "nezname")), "materiál", tuple(MATERIALS))}
        if math.dist(*el["osa"]) < 1:
            raise ValueError("osa zdi má nulovou délku")
        if "nosna" in a:
            el["nosna"] = bool(a["nosna"])
        if a.get("presah") is not None:
            el["presah"] = [_cislo(a["presah"][0], "přesah", 0, 3000), _cislo(a["presah"][1], "přesah", 0, 3000)]
        key = "zdi"
    elif druh == "otvor":
        el = {"druh": _volba(a.get("druh", "okno"), "druh", ("okno", "dvere", "dvere_dvojite", "otvor")),
              "zed": bezpecnost.ident(a["zed"]), "od": _cislo(a["od"], "od", 0, 1e6), "sirka": _cislo(a["sirka"], "šířka", 100, 20000)}
        for k in ("vyska", "parapet"):
            if a.get(k) is not None:
                el[k] = _cislo(a[k], k, 0, 20000)
        if a.get("popis"):
            el["popis"] = _text(a["popis"], "popis", 40)
        if a.get("pant"):
            el["pant"] = _volba(a["pant"], "pant", ("od", "do"))
        if a.get("strana"):
            el["strana"] = _volba(a["strana"], "strana", ("vlevo", "vpravo"))
        if a.get("popis_strana"):
            el["popis_strana"] = _volba(a["popis_strana"], "popis_strana", ("vlevo", "vpravo"))
        key = "otvory"
    elif druh == "kota":
        body = [_bod(p, "bod kóty") for p in a["body"]]
        if len(body) < 2 or len(body) > 200:
            raise ValueError("řetězec kót potřebuje 2–200 bodů")
        el = {"smer": _volba(a.get("smer", "h"), "směr", ("h", "v", "sikma")), "body": body, "cara": _cislo(a["cara"], "čára", -1e7, 1e7)}
        if a.get("texty"):
            el["texty"] = [None if t is None else _text(t, "text kóty", 40) for t in a["texty"]]
        if a.get("hledat"):
            el["hledat"] = True
        key = "koty"
    elif druh == "text":
        el = {"text": _text(a["text"]), "p": _bod(a["p"]), "vyska": _cislo(a.get("vyska", 2.5), "výška", 0.5, 50),
              "rot": _cislo(a.get("rot", 0), "natočení", -360, 360)}
        vr = a.get("vrstva", "TEXT")
        if vr not in LAYERS:
            raise ValueError(f"hladina textu musí být jedna ze standardních: {', '.join(LAYERS)}")
        el["vrstva"] = vr
        if a.get("ramecek"):
            el["ramecek"] = _volba(a["ramecek"], "rámeček", ("kruh", "obdelnik"))
        key = "texty"
    elif druh == "mistnost":
        el = {"cislo": _text(a.get("cislo"), "číslo", 20), "nazev": _text(a.get("nazev"), "název", 80), "p": _bod(a["p"])}
        if a.get("plocha") is not None:
            el["plocha"] = _cislo(a["plocha"], "plocha", 0, 1e6)
        if a.get("podlaha"):
            el["podlaha"] = _text(a["podlaha"], "podlaha", 80)
        key = "mistnosti"
    elif druh == "srafa":
        ob = [_bod(p, "bod obrysu") for p in a["obrys"]]
        if len(ob) < 3 or len(ob) > 500:
            raise ValueError("obrys šrafy potřebuje 3–500 bodů")
        el = {"material": _volba(generator.material(a.get("material", "beton")), "materiál", tuple(MATERIALS)), "obrys": ob}
        key = "srafy"
    elif druh == "cara":
        el = {"druh": _volba(a.get("druh", "ostatni"), "druh čáry", tuple(generator.LINE_LAYER)),
              "body": [_bod(p) for p in a["body"]], "uzavrena": bool(a.get("uzavrena"))}
        if len(el["body"]) < 2:
            raise ValueError("čára potřebuje aspoň 2 body")
        key = "cary"
    else:
        raise ValueError(f"neznámý druh prvku {druh}")
    if a.get("nejiste"):
        el["nejiste"] = True
        if a.get("poznamka"):
            el["poznamka"] = _text(a["poznamka"], "poznámka", 200)
    el["id"] = _nove_id(m, key, a.get("id"))
    return key, el


# ------------------------------------------------------------------ program kroku


def _gen(m: dict) -> generator.Generator:
    g = generator.Generator(m)
    g.plan_labels()
    g.out = []
    g.setup()
    return g


def program_stavba(m: dict) -> list[str]:
    """zdi, otvory a kóty znovu: staré entity skupiny STAVBA pryč, AutoCAD je sestaví z modelu"""
    g = _gen(m)
    g.emit('(vk:info "SMAZANO" (vk:smaz-oznacene "STAVBA" nil))')
    g.walls_and_openings()
    g.dims()
    for w in g.warn:
        g.emit(f"(vk:info \"VAROVANI\" {lstr(w)})")
    return g.out


def program_prvek(m: dict, key: str, ident: str) -> list[str]:
    if key in ("zdi", "otvory"):
        return program_stavba(m)
    g = _gen(m)
    only = {ident}
    if key == "koty":
        g.dims(only)
    elif key == "osy":
        g.axes(only)
    elif key == "mistnosti":
        g.rooms(only)
    elif key == "vyskove":
        g.levels(only)
    else:
        g.texts_lines(only)
    return g.out


def program_cely(m: dict) -> list[str]:
    g = generator.Generator(m)
    g.body()
    return g.out


def program_novy(m: dict) -> list[str]:
    g = generator.Generator(m)
    g.used_layers |= {"OKNA", "DVERE", "MISTNOSTI", "OSY", "OSY_ZNACKY", "SRAFA_CIHLA", "SRAFA_BETON", "SRAFA_ZELEZOBETON", "OZNACENI"}
    g.setup()
    return g.out


def program_rozvrzeni(m: dict) -> list[str]:
    g = _gen(m)
    g.layout()
    for w in g.warn:
        g.emit(f"(vk:info \"VAROVANI\" {lstr(w)})")
    return g.out


def program_hladina(nazev, barva, typ, tloustka, tisk, popis) -> list[str]:
    nazev = bezpecnost.jmeno(nazev, "jméno hladiny")
    barva = int(_cislo(barva, "barva (ACI)", 1, 255))
    lw_ok = (-3, 0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
    tloustka = int(tloustka)
    if tloustka not in lw_ok:
        raise ValueError(f"tloušťka čáry (1/100 mm) musí být jedna z {lw_ok}")
    typ = _volba(typ or "Continuous", "typ čáry", ("Continuous",) + tuple(n for n, _, _ in generator.LINETYPES))
    return [f"(vk:vrstva-nastav {lstr(nazev)} {barva} {lstr(typ)} {tloustka} {'T' if tisk else 'nil'} {lstr(_text(popis, 'popis', 200))})",
            f'(vk:info "HLADINA" {lstr(nazev)})']


# ------------------------------------------------------------------ geometrie úprav


def _okno(rect, margin=10.0):
    xs, ys = [p[0] for p in rect], [p[1] for p in rect]
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)


def _v_okne(p, okno):
    return okno[0] <= p[0] <= okno[2] and okno[1] <= p[1] <= okno[3]


def _otvory_abs(m):
    walls = {w["id"]: w for w in m.get("zdi", [])}
    out = {}
    for o in m.get("otvory", []):
        w = walls.get(o.get("zed"))
        if not w:
            continue
        p1, p2 = w["osa"]
        L = math.dist(p1, p2) or 1.0
        d = ((p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L)
        out[o["id"]] = [p1[0] + d[0] * o["od"], p1[1] + d[1] * o["od"]]
    return out


def _prepocti_od(m, abs_starts):
    walls = {w["id"]: w for w in m.get("zdi", [])}
    for o in m.get("otvory", []):
        w = walls.get(o.get("zed"))
        if not w or o["id"] not in abs_starts:
            continue
        p1, p2 = w["osa"]
        L = math.dist(p1, p2) or 1.0
        d = ((p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L)
        s = abs_starts[o["id"]]
        o["od"] = round((s[0] - p1[0]) * d[0] + (s[1] - p1[1]) * d[1], 4)


def natahni_model(m: dict, okno, v, krome_zdi=()):
    """totéž co STRETCH v AutoCADu, jen v modelu: body v okně se posunou o v (osy zdí, otvory, kóty, texty …)"""
    starts = _otvory_abs(m)
    mv = lambda p: [round(p[0] + v[0], 4), round(p[1] + v[1], 4)] if _v_okne(p, okno) else p
    for w in m.get("zdi", []):
        if w["id"] not in krome_zdi:
            w["osa"] = [mv(p) for p in w["osa"]]
    for oid, s in starts.items():
        starts[oid] = mv(s)
    for k in m.get("koty", []):
        k["body"] = [mv(p) for p in k["body"]]
    for o in m.get("osy", []):
        o["p1"], o["p2"] = mv(o["p1"]), mv(o["p2"])
    for key in ("texty", "mistnosti", "vyskove"):
        for t in m.get(key, []):
            t["p"] = mv(t["p"])
    for c in m.get("cary", []):
        c["body"] = [mv(p) for p in c["body"]]
    for s_ in m.get("srafy", []):
        s_["obrys"] = [mv(p) for p in s_["obrys"]]
    for st in m.get("schodiste", []):
        st["cary"] = [[mv(p) for p in ln] for ln in st.get("cary", [])]
        if st.get("sipka"):
            st["sipka"] = [mv(p) for p in st["sipka"]]
        if st.get("p"):
            st["p"] = mv(st["p"])
    for u in m.get("nejista", []):
        if u.get("p"):
            u["p"] = mv(u["p"])
    _prepocti_od(m, starts)
    return m


def _zed(m, ident):
    for w in m.get("zdi", []):
        if w["id"] == ident:
            return w
    raise KeyError(f"zeď {ident} v modelu není (seznam_objektu ukáže id)")


def _smer(w):
    p1, p2 = w["osa"]
    L = math.dist(p1, p2) or 1.0
    return ((p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L), L


def _program_natazeni(m, okno, v, posun_texty=()):
    g = _gen(m)
    g.emit(f"(vk:natahni {num(okno[0])} {num(okno[1])} {num(okno[2])} {num(okno[3])} {num(v[0])} {num(v[1])})")
    if posun_texty:
        g.emit(f"(vk:info \"POSUNUTO_POPISU\" (vk:posun-oznacene (list {' '.join(lstr(i) for i in posun_texty)}) '(\"TEXT\") {num(v[0])} {num(v[1])}))")
    return g.out


def posun_zdi(m: dict, ident: str, vektor) -> tuple[list[str], dict, dict]:
    """posune celou zeď kolmo na její osu (STRETCH křížovým oknem kolem zdi): navazující zdi se protáhnou,
    okna a dveře ve zdi se posunou s ní, asociativní kóty se přepočítají"""
    w = _zed(m, ident)
    v = _bod(vektor, "posun")
    d, _ = _smer(w)
    along = v[0] * d[0] + v[1] * d[1]
    if abs(along) > 0.5:
        raise ValueError(f"posun zdi musí být kolmý na její osu (složka podél osy {along:.1f} mm) – podél osy použij protahni_zed")
    okno = _okno(generator.wall_rect(w))
    if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
        raise ValueError("posun šikmé zdi zatím neumím (křížové okno je obdélník v osách)")
    # kóty rovnoběžné se zdí, které měří jen body na ní: projektant vezme do okna i jejich kótovací čáru
    svisla = abs(d[0]) < 1e-6
    smer_kot = "v" if svisla else "h"
    okno = list(okno)
    s_kotami = []
    for k in m.get("koty", []):
        if k.get("smer") == smer_kot and all(_v_okne(p, okno) for p in k["body"]):
            c = float(k["cara"])
            if svisla:
                okno[0], okno[2] = min(okno[0], c - 10.0), max(okno[2], c + 10.0)
            else:
                okno[1], okno[3] = min(okno[1], c - 10.0), max(okno[3], c + 10.0)
            s_kotami.append(k["id"])
    okno = tuple(okno)
    texty = [o["id"] for o in m.get("otvory", []) if o.get("zed") == ident and o.get("popis")]
    m2 = natahni_model(copy.deepcopy(m), okno, v)
    for k in m2.get("koty", []):
        if k["id"] in s_kotami:
            k["cara"] = round(float(k["cara"]) + (v[0] if svisla else v[1]), 4)
    return _program_natazeni(m, okno, v, texty), m2, {"okno": okno, "vektor": v, "kotovaci_cary_posunuty": s_kotami}


def protahni_zed(m: dict, ident: str, konec: str, o: float) -> tuple[list[str], dict, dict]:
    """prodlouží (o > 0) nebo zkrátí zeď na konci `od` (začátek osy) nebo `do` (konec osy) – STRETCH
    křížovým oknem kolem čela zdi. Jen pro volné čelo (ne v rohu: tam patří posun_zdi té druhé zdi)."""
    w = _zed(m, ident)
    _volba(konec, "konec", ("od", "do"))
    o = _cislo(o, "o kolik", -1e5, 1e5)
    d, L = _smer(w)
    if o < 0 and -o >= L:
        raise ValueError("zeď by zmizela")
    t = float(w["tloustka"])
    a, b = w.get("presah") or (t / 2.0, t / 2.0)
    p1, p2 = w["osa"]
    if konec == "do":
        face = (p2[0] + d[0] * b, p2[1] + d[1] * b)
        v = [d[0] * o, d[1] * o]
    else:
        face = (p1[0] - d[0] * a, p1[1] - d[1] * a)
        v = [-d[0] * o, -d[1] * o]
    n = (-d[1], d[0])
    h = t / 2.0
    rect = [(face[0] + n[0] * h, face[1] + n[1] * h), (face[0] - n[0] * h, face[1] - n[1] * h)]
    okno = _okno(rect, 10.0)
    m2 = copy.deepcopy(m)
    w2 = _zed(m2, ident)
    starts = _otvory_abs(m2)
    if konec == "do":
        w2["osa"][1] = [round(p2[0] + v[0], 4), round(p2[1] + v[1], 4)]
    else:
        w2["osa"][0] = [round(p1[0] + v[0], 4), round(p1[1] + v[1], 4)]
    _prepocti_od(m2, starts)              # otvory zůstanou, kde byly
    natahni_model(m2, okno, v, krome_zdi=(ident,))
    return _program_natazeni(m, okno, v), m2, {"okno": okno, "vektor": v}


def tloustka_zdi(m: dict, ident: str, tloustka: float, zachovat: str = "vnitrni") -> tuple[list[str], dict, dict]:
    """změní tloušťku zdi. zachovat = vnitrni (líc do místnosti zůstane, zeď roste ven), vnejsi, osa.
    Kóty na posunutém líci se v modelu posunou s ním; AutoCAD pak skupinu STAVBA sestaví znovu."""
    w = _zed(m, ident)
    _volba(zachovat, "zachovat", ("vnitrni", "vnejsi", "osa"))
    t_new = _cislo(tloustka, "tloušťka", 10, 3000)
    t_old = float(w["tloustka"])
    dt = t_new - t_old
    d, L = _smer(w)
    n = (-d[1], d[0])
    ctr = generator._centroid(m)
    mid = ((w["osa"][0][0] + w["osa"][1][0]) / 2, (w["osa"][0][1] + w["osa"][1][1]) / 2)
    ven = 1.0 if (mid[0] - ctr[0]) * n[0] + (mid[1] - ctr[1]) * n[1] > 0 else -1.0     # strana n, která vede ven
    a, b = w.get("presah") or (t_old / 2.0, t_old / 2.0)
    p1, p2 = w["osa"]
    s = (p1[0] - d[0] * a, p1[1] - d[1] * a)
    e = (p2[0] + d[0] * b, p2[1] + d[1] * b)
    moves = {"vnitrni": [(ven, dt)], "vnejsi": [(-ven, dt)], "osa": [(1.0, dt / 2), (-1.0, dt / 2)]}[zachovat]
    m2 = copy.deepcopy(m)
    w2 = _zed(m2, ident)
    shift = sum(side * dist for side, dist in moves) / 2.0 if zachovat != "osa" else 0.0
    for side, dist in moves:                 # body kót na posouvaném líci
        off = side * t_old / 2.0
        face = [(s[0] + n[0] * off, s[1] + n[1] * off), (e[0] + n[0] * off, e[1] + n[1] * off)]
        natahni_model(m2, _okno(face, 10.0), [n[0] * side * dist, n[1] * side * dist], krome_zdi=(ident,))
    w2["tloustka"] = t_new
    w2["presah"] = [a, b]                    # čela zdi zůstanou, kde byla (roh se nepřetáhne přes sousední zeď)
    w2["osa"] = [[round(p[0] + n[0] * shift, 4), round(p[1] + n[1] * shift, 4)] for p in w2["osa"]]
    if "nosna" not in w2:
        w2["nosna"] = t_old >= 250
    return program_stavba(m2), m2, {"posun_osy": shift}


def _ostena(m, oid):
    """(zeď, začátek, konec) otvoru v absolutních souřadnicích"""
    key, o = najdi(m, oid)
    w = next((x for x in m.get("zdi", []) if x["id"] == o.get("zed")), None) if o else None
    if not w:
        return None
    d, _ = _smer(w)
    p1 = w["osa"][0]
    s = (p1[0] + d[0] * o["od"], p1[1] + d[1] * o["od"])
    return w, s, (s[0] + d[0] * o["sirka"], s[1] + d[1] * o["sirka"])


def _body_na_ostenich(m, oid):
    """body kót, které leží na ostění otvoru (na líci zdi): [(kóta, index bodu, které ostění)]"""
    r = _ostena(m, oid)
    if not r:
        return []
    w, s, e = r
    d, _ = _smer(w)
    n = (-d[1], d[0])
    p1 = w["osa"][0]
    h = float(w["tloustka"]) / 2.0 + 1.0
    out = []
    for k in m.get("koty", []):
        for i, p in enumerate(k["body"]):
            if abs((p[0] - p1[0]) * n[0] + (p[1] - p1[1]) * n[1]) > h:
                continue
            for j, q in enumerate((s, e)):
                if abs((p[0] - q[0]) * d[0] + (p[1] - q[1]) * d[1]) < 0.5:
                    out.append((k["id"], i, j))
    return out


def uprav_otvor(m: dict, ident: str, zmeny: dict) -> tuple[list[str], dict]:
    m2 = copy.deepcopy(m)
    key, o = najdi(m2, ident)
    if key != "otvory":
        raise KeyError(f"otvor {ident} v modelu není")
    base = {k: v for k, v in o.items() if k != "id"}
    base.update({k: v for k, v in zmeny.items() if v is not None})
    base["id"] = None
    _, nove = prvek({"zdi": m2["zdi"]}, "otvor", base)
    nove["id"] = ident
    if nove["zed"] not in {w["id"] for w in m2["zdi"]}:
        raise KeyError(f"zeď {nove['zed']} v modelu není")
    stare = _ostena(m2, ident)
    na_ostenich = _body_na_ostenich(m2, ident)
    m2["otvory"] = [nove if x["id"] == ident else x for x in m2["otvory"]]
    # kóty na ostěních jdou s ostěním (jako když projektant otvor rozšíří a kótu přetáhne)
    nove_o = _ostena(m2, ident)
    if stare and nove_o and stare[0]["id"] == nove_o[0]["id"]:
        kk = {k["id"]: k for k in m2.get("koty", [])}
        for kid, i, j in na_ostenich:
            dv = (nove_o[1 + j][0] - stare[1 + j][0], nove_o[1 + j][1] - stare[1 + j][1])
            p = kk[kid]["body"][i]
            kk[kid]["body"][i] = [round(p[0] + dv[0], 4), round(p[1] + dv[1], 4)]
    return program_stavba(m2), m2


_BLOK_OKNO = re.compile(r"^OKNO_(\d{3,5})x(\d{2,4})$")
_BLOK_DVERE = re.compile(r"^DVERE_(\d{3,5})$")


def program_vymena_bloku(m: dict, novy: str, ident: str | None, stary: str | None) -> list[str]:
    novy = bezpecnost.jmeno(novy, "jméno bloku")
    if stary:
        stary = bezpecnost.jmeno(stary, "jméno bloku")
    if not ident and not stary:
        raise ValueError("zadej id otvoru nebo původní blok")
    g = _gen(m)
    if (mo := _BLOK_OKNO.match(novy)):
        g.emit(f"(vk:blok-okno {lstr(novy)} {num(mo.group(1))} {num(mo.group(2))})")
    elif (md := _BLOK_DVERE.match(novy)):
        g.emit(f"(vk:blok-dvere {lstr(novy)} {num(md.group(1))})")
    g.emit(f"(vk:vymen-blok {('(list ' + lstr(bezpecnost.ident(ident)) + ')') if ident else 'nil'} {lstr(stary) if stary else 'nil'} {lstr(novy)})")
    return g.out


def smaz(m: dict, ident: str) -> tuple[list[str], dict, list[str]]:
    m2 = copy.deepcopy(m)
    key, el = najdi(m2, ident)
    if el is None:
        raise KeyError(f"prvek {ident} v modelu není")
    smazano = [ident]
    m2[key] = [x for x in m2[key] if x.get("id") != ident]
    if key == "zdi":
        ops = [o["id"] for o in m2.get("otvory", []) if o.get("zed") == ident]
        m2["otvory"] = [o for o in m2.get("otvory", []) if o.get("zed") != ident]
        smazano += ops
        return program_stavba(m2), m2, smazano
    if key == "otvory":
        visi = sorted({kid for kid, _, _ in _body_na_ostenich(m, ident)})
        telo = program_stavba(m2)
        if visi:
            telo.append(f"(vk:info \"VAROVANI\" {lstr('kóty ' + ', '.join(visi) + ' měřily ostění smazaného otvoru – uprav nebo smaž je')})")
        return telo, m2, smazano
    return [f'(vk:info "SMAZANO" (vk:smaz-oznacene nil (list {lstr(ident)})))'], m2, smazano


# ------------------------------------------------------------------ dotazy → přehledné výsledky


def _f(s):
    try:
        return float(s.replace(",", "."))
    except (ValueError, AttributeError):
        return None


def objekty(radky: list[list[str]]) -> dict:
    """VK|OBJ řádky → po prvcích (id) a souhrn podle typu a hladiny"""
    prvky: dict = {}
    typy: dict = {}
    hladiny: dict = {}
    bez = 0
    for r in radky:
        h, ty, lay, skup, ident, bb, ex = (r + [""] * 7)[:7]
        typy[ty] = typy.get(ty, 0) + 1
        hladiny[lay] = hladiny.get(lay, 0) + 1
        if not ident:
            bez += 1
            continue
        p = prvky.setdefault(ident, {"skupina": skup, "entity": {}, "hladiny": set(), "rozsah": None, "bloky": set()})
        p["entity"][ty] = p["entity"].get(ty, 0) + 1
        p["hladiny"].add(lay)
        if ty == "INSERT" and ex:
            p["bloky"].add(ex)
        if bb:
            x0, y0, x1, y1 = (_f(v) for v in bb.split(","))
            if None not in (x0, y0, x1, y1):
                q = p["rozsah"]
                p["rozsah"] = [x0, y0, x1, y1] if q is None else [min(q[0], x0), min(q[1], y0), max(q[2], x1), max(q[3], y1)]
    for p in prvky.values():
        p["hladiny"] = sorted(p["hladiny"])
        p["bloky"] = sorted(p["bloky"])
        if not p["bloky"]:
            del p["bloky"]
    return {"prvky": prvky, "typy": typy, "hladiny": hladiny, "entit_bez_id": bez}


def hladiny(radky) -> list[dict]:
    out = []
    for r in radky:
        n, col, lt, lw, plot, st, cnt, desc = (r + [""] * 8)[:8]
        out.append({"nazev": n, "barva": int(col or 7), "typ_cary": lt, "tloustka": int(lw or -3), "tisk": plot == "ano",
                    "stav": st, "entit": int(cnt or 0), "popis": desc})
    return out


def bloky(radky) -> list[dict]:
    return [{"nazev": r[0], "vlozeni": int(r[1] or 0), "atributy": [a for a in (r[2] if len(r) > 2 else "").split(",") if a]} for r in radky]


def kontrola_kot(m: dict, radky) -> dict:
    """kóty ve výkresu proti modelu: měřená hodnota, zobrazený text, asociativita"""
    ocek: dict = {}
    for k in m.get("koty", []):
        b = k["body"]
        vals = []
        for i in range(len(b) - 1):
            if k.get("smer") == "h":
                vals.append(abs(b[i + 1][0] - b[i][0]))
            elif k.get("smer") == "v":
                vals.append(abs(b[i + 1][1] - b[i][1]))
            else:
                vals.append(math.dist(b[i], b[i + 1]))
        ocek[k["id"]] = (vals, k.get("texty") or [])
    poradi: dict = {}
    koty, problemy = [], []
    asoc = 0
    for r in radky:
        h, ident, meas, txt, a, p13, p14 = (r + [""] * 7)[:7]
        meas = _f(meas)
        i = poradi.get(ident, 0)
        poradi[ident] = i + 1
        row = {"kota": ident or "(bez id)", "usek": i + 1, "meri": round(meas, 2) if meas is not None else None,
               "text": txt or "<>", "asociativni": a == "A"}
        asoc += a == "A"
        if ident in ocek and i < len(ocek[ident][0]):
            e = ocek[ident][0][i]
            row["model"] = round(e, 2)
            if meas is not None and abs(meas - e) > 0.5:
                problemy.append(f"{ident}/{i + 1}: kóta měří {meas:.1f}, model {e:.1f}")
        shown = txt.replace("<>", f"{meas:.0f}") if txt and meas is not None else (f"{meas:.0f}" if meas is not None else "")
        row["zobrazeno"] = shown
        if txt and "<>" not in txt and meas is not None:
            num_txt = _f(re.sub(r"[^\d,.\-]", "", txt) or "x")
            if num_txt is not None and abs(num_txt - meas) > 0.5:
                problemy.append(f"{ident}/{i + 1}: přepsaný text {txt!r}, kóta měří {meas:.0f} (při úpravě se nepřepočítá)")
        koty.append(row)
    return {"kot": len(koty), "asociativnich": asoc, "problemy": problemy, "koty": koty}


def rozmery(m: dict, rozsah: str | None, obj: dict, ident: str | None) -> dict:
    out: dict = {}
    if rozsah:
        v = [_f(x) for x in rozsah.split(",")]
        if None not in v and len(v) == 4:
            out["vykres"] = {"rozsah": v, "sirka": round(v[2] - v[0], 1), "vyska": round(v[3] - v[1], 1)}
    zdi = []
    for w in m.get("zdi", []):
        d, L = _smer(w)
        t = float(w["tloustka"])
        a, b = w.get("presah") or (t / 2.0, t / 2.0)
        zdi.append({"id": w["id"], "osa_delka": round(L, 1), "delka_s_preshy": round(L + a + b, 1), "tloustka": t,
                    "material": w.get("material"), "smer": "vodorovná" if abs(d[1]) < 1e-6 else "svislá" if abs(d[0]) < 1e-6 else "šikmá"})
    out["zdi"] = zdi
    out["otvory"] = [{"id": o["id"], "druh": o.get("druh"), "zed": o.get("zed"), "od": o["od"], "sirka": o["sirka"]} for o in m.get("otvory", [])]
    if ident:
        p = obj["prvky"].get(ident)
        out["prvek"] = {"id": ident, "rozsah_ve_vykresu": p["rozsah"] if p else None,
                        "rozmer": [round(p["rozsah"][2] - p["rozsah"][0], 1), round(p["rozsah"][3] - p["rozsah"][1], 1)] if p and p["rozsah"] else None}
    return out
