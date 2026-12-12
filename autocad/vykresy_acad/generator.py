"""Model výkresu (JSON, docs/model-acad.md) → program v AutoLISPu, který výkres nakreslí v AutoCADu.

Generátor počítá jen polohy (obdélníky zdí z osy a tloušťky, vložení bloků oken a dveří, umístění
popisů). Všechno ostatní dělá AutoCAD sám svými příkazy: sjednocení zdí (REGION/UNION/SUBTRACT),
spojení obrysů (PEDIT), asociativní šrafy (-HATCH), asociativní kóty (DIMLINEAR/DIMCONTINUE
s uchopením), bloky s atributy (-INSERT), rozvržení s výřezem a nastavením tisku (-PLOT).

Jen standardní knihovna Pythonu (běží bez instalace balíčků).
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.path.dirname(HERE), "lisp", "vk_knihovna.lsp")
_PY = os.path.join(os.path.dirname(os.path.dirname(HERE)), "py")
if _PY not in sys.path:
    sys.path.insert(0, _PY)
from vykresy import popisky  # noqa: E402  (rozmístění popisků bez kolizí – čistý Python, sdílené s dxfout.py)

# ------------------------------------------------------------------ standardy výkresu (docs/pravidla-vykresu.md)
# hladina: (barva ACI, typ čáry, tloušťka 1/100 mm, tisknout, popis)
LAYERS = {
    "ZDIVO_NOSNE": (7, "Continuous", 70, True, "obrysy nosných zdí v řezu (0,70)"),
    "ZDIVO_PRICKY": (7, "Continuous", 35, True, "obrysy příček (0,35)"),
    "SRAFA_CIHLA": (8, "Continuous", 13, True, "šrafa cihelného zdiva"),
    "SRAFA_TVARNICE": (8, "Continuous", 13, True, "šrafa tvárnicového zdiva"),
    "SRAFA_KAMEN": (8, "Continuous", 13, True, "šrafa kamenného zdiva"),
    "SRAFA_BETON": (8, "Continuous", 13, True, "šrafa betonu"),
    "SRAFA_ZELEZOBETON": (8, "Continuous", 13, True, "šrafa železobetonu"),
    "SRAFA_DREVO": (8, "Continuous", 13, True, "šrafa dřeva"),
    "SRAFA_IZOLACE": (8, "Continuous", 13, True, "šrafa izolace"),
    "SRAFA_OSTATNI": (8, "Continuous", 13, True, "šrafa neurčeného materiálu"),
    "OKNA": (4, "Continuous", 18, True, "okna – bloky OKNO_šířka×tloušťka"),
    "DVERE": (30, "Continuous", 18, True, "dveře – bloky DVERE_šířka"),
    "KOTY": (2, "Continuous", 18, True, "kóty – asociativní, styl KOTY"),
    "TEXT": (7, "Continuous", 25, True, "texty"),
    "MISTNOSTI": (5, "Continuous", 25, True, "popisy místností – blok MISTNOST"),
    "OSY": (1, "CENTER", 18, True, "osy konstrukcí"),
    "OSY_ZNACKY": (1, "Continuous", 25, True, "kroužky os – blok OSA"),
    "SCHODY": (6, "Continuous", 25, True, "schodiště"),
    "HRANY_SKRYTE": (8, "DASHED", 18, True, "skryté hrany"),
    "HRANY_NAD": (7, "DASHED", 35, True, "hrany nad rovinou řezu"),
    "HRANY_POHLED": (3, "Continuous", 18, True, "hrany v pohledu, ostatní čáry"),
    "IZOLACE_TEPELNA": (140, "Continuous", 18, True, "tepelná izolace"),
    "IZOLACE_HYDRO": (150, "Continuous", 35, True, "hydroizolace"),
    "OZNACENI": (6, "Continuous", 25, True, "označení prvků (F1, P2 …)"),
    "KOTY_VYSKOVE": (7, "Continuous", 18, True, "výškové kóty"),
    "PREKLADY": (4, "Continuous", 18, True, "překlady nad otvory (vložky, uložení, symbol)"),
    "ZARIZENI": (3, "Continuous", 18, True, "zařizovací předměty a nábytek (vana, WC, umyvadla, skříně)"),
    "OBKLAD": (8, "Continuous", 18, True, "obklady stěn"),
    "OTVORY_PROSTUPY": (4, "Continuous", 18, True, "prostupy a otvory ve stropech"),
    "RAZITKO": (7, "Continuous", 25, True, "rámeček a razítko v rozvržení"),
    "VYREZY": (8, "Continuous", 13, False, "výřezy rozvržení – netiskne se"),
    "KONTROLA": (1, "Continuous", 35, False, "nejistá místa k ověření – netiskne se"),
}
LINETYPES = [  # název, popis, vzor v mm papíru (čárka kladná, mezera záporná, tečka 0)
    ("DASHED", "Čárkovaná __ __ __", [4.0, -1.5]),
    ("HIDDEN", "Čárkovaná krátká _ _ _", [2.5, -1.0]),
    ("CENTER", "Čerchovaná s dlouhými čárkami ____ . ____", [12.0, -1.5, 0.0, -1.5]),
    ("DASHDOT", "Čerchovaná __ . __ .", [6.0, -1.5, 0.0, -1.5]),
    ("DIVIDE", "Čerchovaná se dvěma tečkami ____ . . ____", [12.0, -1.5, 0.0, -1.5, 0.0, -1.5]),
]
# materiál → (hladina šrafy, [(vzor, měřítko vzoru na 1 mm papíru, úhel)])
MATERIALS = {
    "cihla": ("SRAFA_CIHLA", [("ANSI31", 0.45, 0)]),
    "tvarnice": ("SRAFA_TVARNICE", [("ANSI32", 0.45, 0)]),
    "kamen": ("SRAFA_KAMEN", [("ANSI33", 0.45, 0)]),
    "beton": ("SRAFA_BETON", [("AR-CONC", 0.035, 0)]),
    "zelezobeton": ("SRAFA_ZELEZOBETON", [("ANSI31", 0.30, 0), ("AR-CONC", 0.035, 0)]),
    "drevo": ("SRAFA_DREVO", [("ANSI36", 0.30, 0)]),
    "izolace": ("SRAFA_IZOLACE", [("INSUL", 0.2, 0)]),
    "nezname": ("SRAFA_OSTATNI", []),      # materiál nepřečten → bez šrafy (nic nepřidávat)
}
MAT_ALIAS = {"brick": "cihla", "block": "tvarnice", "stone": "kamen", "concrete": "beton", "reinforced_concrete": "zelezobeton",
             "wood": "drevo", "insulation": "izolace", "unknown": "nezname", "partition": "cihla", "pricka": "cihla"}
LINE_LAYER = {"hrana_skryta": "HRANY_SKRYTE", "hrana_nad": "HRANY_NAD", "pohled": "HRANY_POHLED", "ostatni": "HRANY_POHLED",
              "izolace_tepelna": "IZOLACE_TEPELNA", "izolace_hydro": "IZOLACE_HYDRO", "schody": "SCHODY", "osa": "OSY",
              "prostup": "OTVORY_PROSTUPY", "preklad": "PREKLADY", "zarizeni": "ZARIZENI", "obklad": "OBKLAD"}
SHEETS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}


# ------------------------------------------------------------------ pomocné
def lstr(s) -> str:
    """řetězec AutoLISPu; znaky mimo ASCII jako \\U+XXXX (AutoCAD je převede zpět)"""
    out = []
    for ch in str(s):
        o = ord(ch)
        if ch in '"\\':
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\P")
        elif 32 <= o < 127:
            out.append(ch)
        elif o <= 0xFFFF:
            out.append("\\U+%04X" % o)
    return '"' + "".join(out) + '"'


def num(v) -> str:
    v = float(v)
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s + (".0" if "." not in s else "")


def pt(p) -> str:
    return "(" + num(p[0]) + " " + num(p[1]) + ")"


def qpt(p) -> str:
    return "'" + pt(p)


def pts(ps) -> str:
    return "'(" + " ".join(pt(p) for p in ps) + ")"


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _mul(a, k):
    return (a[0] * k, a[1] * k)


def _unit(v):
    L = math.hypot(*v) or 1.0
    return (v[0] / L, v[1] / L)


def _left(v):
    return (-v[1], v[0])


def _deg(v):
    return math.degrees(math.atan2(v[1], v[0])) % 360.0


def _readable(v):
    """směr čitelný zleva/zdola: úhel v (-90, 90]"""
    a = _deg(v)
    return (a - 180.0 if 90.0 < a <= 270.0 else a) % 360.0


def material(m) -> str:
    m = (m or "nezname").lower()
    m = MAT_ALIAS.get(m, m)
    return m if m in MATERIALS else "nezname"


def wall_rect(w):
    p1, p2 = tuple(w["osa"][0]), tuple(w["osa"][1])
    t = float(w["tloustka"])
    d = _unit(_sub(p2, p1))
    n = _left(d)
    a, b = w.get("presah") or (t / 2.0, t / 2.0)
    s, e = _sub(p1, _mul(d, a)), _add(p2, _mul(d, b))
    h = t / 2.0
    return [_add(s, _mul(n, -h)), _add(e, _mul(n, -h)), _add(e, _mul(n, h)), _add(s, _mul(n, h))]


def _centroid(model):
    xs, ys = [], []
    for w in model.get("zdi", []):
        for p in w["osa"]:
            xs.append(p[0])
            ys.append(p[1])
    if not xs:
        return (0.0, 0.0)
    return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)


def bbox(model):
    xs, ys = [], []

    def add(p):
        xs.append(float(p[0]))
        ys.append(float(p[1]))
    for w in model.get("zdi", []):
        for p in wall_rect(w):
            add(p)
    for k in model.get("koty", []):
        for p in k["body"]:
            add(p)
        if k.get("smer") == "h":
            add((k["body"][0][0], k["cara"]))
        elif k.get("smer") == "v":
            add((k["cara"], k["body"][0][1]))
    for o in model.get("osy", []):
        add(o["p1"])
        add(o["p2"])
    for t in model.get("texty", []) + model.get("mistnosti", []) + model.get("vyskove", []):
        add(t["p"])
    for c in model.get("cary", []):
        for p in c["body"]:
            add(p)
    if not xs:
        return (0, 0, 1000, 1000)
    return (min(xs), min(ys), max(xs), max(ys))


# ------------------------------------------------------------------ id prvků (kroky MCP serveru, zápis 35)
ID_PREFIX = {"zdi": "Z", "otvory": "O", "koty": "K", "osy": "OS", "mistnosti": "M", "texty": "T", "cary": "C",
             "schodiste": "SCH", "srafy": "S", "vyskove": "V", "nejista": "N"}


def doplnit_id(model: dict) -> dict:
    """každý prvek modelu dostane jednoznačné id (zdi mají vlastní, ostatní K1, M2 …); mění model na místě"""
    used = set()
    for key in ID_PREFIX:
        for el in model.get(key, []) or []:
            if el.get("id"):
                used.add(str(el["id"]))
    for key, pre in ID_PREFIX.items():
        n = 0
        for el in model.get(key, []) or []:
            if not el.get("id"):
                while True:
                    n += 1
                    if f"{pre}{n}" not in used:
                        break
                el["id"] = f"{pre}{n}"
                used.add(el["id"])
    return model


def nove_id(model: dict, key: str) -> str:
    used = {str(el.get("id")) for k in ID_PREFIX for el in model.get(k, []) or []}
    n = 0
    while True:
        n += 1
        if f"{ID_PREFIX[key]}{n}" not in used:
            return f"{ID_PREFIX[key]}{n}"


# ------------------------------------------------------------------ generátor
class Generator:
    def __init__(self, model: dict):
        from . import z_appky
        if z_appky.is_app_model(model):          # model přímo z appky (reconstruct.py) → převést
            model = z_appky.convert(model)
        if model.get("format") not in (None, "vykresy-acad"):
            raise ValueError("neznámý formát modelu (čekám vykresy-acad nebo model z appky)")
        self.m = model
        self.S = float(model.get("meritko", 100))
        self.out: list[str] = []
        self.walls = {w["id"]: w for w in model.get("zdi", []) if w.get("id")}
        self.used_layers = {"ZDIVO_NOSNE", "ZDIVO_PRICKY", "KOTY", "TEXT", "VYREZY", "RAZITKO", "KONTROLA"}
        self.warn: list[str] = []
        doplnit_id(model)
        self.tagging = True      # každý prvek dostane XDATA VYKRESY (skupina, id) – kroky MCP serveru ho podle toho najdou

    def _mark(self):
        if self.tagging:
            self.emit("(setq vk:zn (entlast))")

    def _tag(self, skup: str, ident):
        if self.tagging:
            self.emit(f"(vk:oznac-od vk:zn {lstr(skup)} {lstr(ident)})")

    @staticmethod
    def _line_layer(c) -> str:
        """hladina čáry: výslovná `vrstva` (jen ze standardních hladin), jinak podle druhu"""
        if c.get("vrstva") in LAYERS:
            return c["vrstva"]
        return LINE_LAYER.get(c.get("druh", "ostatni"), "HRANY_POHLED")

    @staticmethod
    def _ok(el, only):
        return only is None or el.get("id") in only

    def emit(self, s: str):
        self.out.append(s)

    # -------------------------------------------------- jednotlivé části
    def setup(self):
        S = self.S
        self.emit(f"(vk:init {num(S)})")
        for name, desc, pat in LINETYPES:
            self.emit(f"(vk:typcary {lstr(name)} {lstr(desc)} '({' '.join(num(x) for x in pat)}))")
        self.emit('(vk:styl-textu "CZ" "arial.ttf")')
        # hladiny: jen ty, které výkres použije + základní sada půdorysu
        need = set(self.used_layers)
        for w in self.m.get("zdi", []):
            need.add(MATERIALS[material(w.get("material"))][0])
        if self.m.get("otvory"):
            need |= {"OKNA", "DVERE"}
        if self.m.get("mistnosti"):
            need.add("MISTNOSTI")
        if self.m.get("osy"):
            need |= {"OSY", "OSY_ZNACKY"}
        if self.m.get("schodiste"):
            need.add("SCHODY")
        for c in self.m.get("cary", []):
            need.add(self._line_layer(c))
        for t in self.m.get("texty", []):
            if t.get("vrstva") in LAYERS:
                need.add(t["vrstva"])
        if self.m.get("vyskove"):
            need.add("KOTY_VYSKOVE")
        for sr in self.m.get("srafy", []):
            need |= {"HRANY_POHLED", "SRAFA_OSTATNI" if sr.get("vzor") and not sr.get("material") else MATERIALS[material(sr.get("material"))][0]}
        for name in LAYERS:
            if name in need:
                col, lt, lw, plot, desc = LAYERS[name]
                self.emit(f"(vk:vrstva {lstr(name)} {col} {lstr(lt)} {lw} {'T' if plot else 'nil'} {lstr(desc)})")
        self.emit('(vk:styl-kot "KOTY" "CZ")')
        self.emit(f"(vk:blok-mistnost \"MISTNOST\")")
        self.emit(f"(vk:blok-osa \"OSA\")")

    def walls_and_openings(self):
        ctr = _centroid(self.m)
        self._mark()
        groups = {}
        order = []
        for w in self.m.get("zdi", []):
            mat = material(w.get("material"))
            nosna = bool(w.get("nosna", float(w["tloustka"]) >= 250))
            key = ("N" if nosna else "P") + "_" + mat.upper()
            vzor = w.get("vzor")          # vlastní šrafa zdi: [[vzor, měřítko na 1 mm papíru, úhel], ...]; [] = bez šrafy
            if vzor is not None:
                key += "_" + ("_".join("%s%s%s" % (str(v[0]).upper().replace("-", ""), num(v[1]).replace(".", "D"),
                                                   num(v[2]).replace(".", "D").replace("-", "M")) for v in vzor) or "BEZ")
            if key not in groups:
                lay, pats = MATERIALS[mat]
                if not nosna and mat == "cihla":
                    pats = [("ANSI31", 0.30, 0)]
                if vzor is not None:
                    pats = [(str(v[0]), float(v[1]), float(v[2])) for v in vzor]
                groups[key] = (key, "ZDIVO_NOSNE" if nosna else "ZDIVO_PRICKY", lay, pats)
                order.append(key)
            self.emit(f"(vk:zed {lstr(key)} {pts(wall_rect(w))})")
            if w.get("nejiste"):
                self.unsure(_mul(_add(tuple(w["osa"][0]), tuple(w["osa"][1])), 0.5), "zeď " + str(w.get("id", "")), w.get("poznamka", ""))
        # otvory: výřez ve zdi + blok
        inserts = []
        for o in self.m.get("otvory", []):
            w = self.walls.get(o.get("zed"))
            if not w:
                self.warn.append(f"otvor {o.get('id')}: neznámá zeď {o.get('zed')}")
                continue
            p1, p2 = tuple(w["osa"][0]), tuple(w["osa"][1])
            t = float(w["tloustka"])
            d = _unit(_sub(p2, p1))
            n = _left(d)
            s = _add(p1, _mul(d, float(o["od"])))
            wd = float(o["sirka"])
            e = _add(s, _mul(d, wd))
            h = t / 2.0 + 10.0
            self.emit(f"(vk:vyrez {pts([_add(s, _mul(n, -h)), _add(e, _mul(n, -h)), _add(e, _mul(n, h)), _add(s, _mul(n, h))])})")
            inserts.append((o, w, s, e, d, n, t, wd))
            if o.get("nejiste"):
                self.unsure(_mul(_add(s, e), 0.5), "otvor " + str(o.get("id", "")), o.get("poznamka", ""))
        nosne = [k for k in order if k.startswith("N_")] + [k for k in order if k.startswith("P_")]
        if nosne:
            self.emit("(vk:zdi-vytvor (list " + " ".join(
                "(list %s %s %s '(%s))" % (lstr(g[0]), lstr(g[1]), lstr(g[2]),
                                           " ".join("(%s %s %s)" % (lstr(p), num(sc), num(a)) for p, sc, a in g[3]))
                for g in (groups[k] for k in nosne)) + "))")
        self._tag("STAVBA", "ZDI")
        for o, w, s, e, d, n, t, wd in inserts:
            self._mark()
            self.opening(o, w, s, e, d, n, t, wd, ctr)
            self._tag("STAVBA", o.get("id", ""))

    def opening(self, o, w, s, e, d, n, t, wd, ctr):
        S = self.S
        kind = o.get("druh", "okno")
        mid = _mul(_add(s, e), 0.5)
        label = o.get("popis") or ""
        out_side = 1.0 if (mid[0] - ctr[0]) * n[0] + (mid[1] - ctr[1]) * n[1] > 0 else -1.0
        if kind == "okno":
            name = f"OKNO_{int(round(wd))}x{int(round(t))}"
            ram = o.get("ram")     # rám okna: {"sirka": 50, "posun": -50 (od osy zdi ven +), "pricka": 100}
            if ram:
                rs, rp, rk = float(ram.get("sirka", 50)), float(ram.get("posun", 0)), float(ram.get("pricka", 0))
                if out_side < 0:   # posun kladný = k vnějšímu líci; v bloku je +y vlevo od osy
                    rp = -rp
                if abs(_readable(d) - _deg(d)) > 1:   # blok se vloží od druhého konce (otočený o 180°)
                    rp = -rp
                name += "_R%s_%s%s_%s" % (num(rs), "M" if rp < 0 else "P", num(abs(rp)), num(rk))
                name = name.replace(".", "D")
                self.emit(f"(vk:blok-okno-ram {lstr(name)} {num(wd)} {num(t)} {num(rs)} {num(rp)} {num(rk)})")
            else:
                self.emit(f"(vk:blok-okno {lstr(name)} {num(wd)} {num(t)})")
            rot = _deg(d)
            p = s
            if abs(_readable(d) - rot) > 1:      # čitelný směr: vložit od druhého konce
                rot, p = _readable(d), e
            attrs = [label, str(int(round(wd))), str(o.get("vyska") or ""), str(o.get("parapet") or "")]
            self.emit(f"(vk:vloz {lstr(name)} \"OKNA\" {qpt(p)} 1 1 {num(rot)} (list {' '.join(lstr(a) for a in attrs)}))")
            side = out_side if o.get("popis_strana") is None else (1.0 if o["popis_strana"] == "vlevo" else -1.0)
            lay = "OKNA"
        elif kind in ("dvere", "dvere_dvojite", "otvor"):
            if kind == "otvor":
                side, lay = -out_side, "DVERE"
            else:
                leaves = [(s, e, o.get("pant", "od"))] if kind == "dvere" else [(s, mid, "od"), (e, mid, "od")]
                swing = 1.0 if o.get("strana", "vlevo") == "vlevo" else -1.0
                uy = _mul(n, swing)
                z = float(o.get("zarubne") or 0)     # zárubeň: křídlo je o 2× zárubeň užší než stavební otvor
                for a, b, pant in leaves:
                    hinge, other = (a, b) if pant == "od" else (b, a)
                    ux = _unit(_sub(other, hinge))
                    if z:
                        hinge = _add(hinge, _mul(ux, z))
                        other = _add(other, _mul(ux, -z if kind == "dvere" else 0.0))
                    lw = math.hypot(*_sub(other, hinge))
                    name = f"DVERE_{int(round(lw))}"
                    self.emit(f"(vk:blok-dvere {lstr(name)} {num(lw)})")
                    ins = _add(hinge, _mul(uy, t / 2.0))
                    cross = ux[0] * uy[1] - ux[1] * uy[0]
                    if cross > 0:
                        sx, rot = 1, _deg(ux)
                    else:
                        sx, rot = -1, _deg(_mul(ux, -1))
                    attrs = [label, str(int(round(wd))), str(o.get("vyska") or "")]
                    self.emit(f"(vk:vloz {lstr(name)} \"DVERE\" {qpt(ins)} {sx} 1 {num(rot)} (list {' '.join(lstr(x) for x in attrs)}))")
                side, lay = -swing, "DVERE"
        else:
            self.warn.append(f"otvor {o.get('id')}: neznámý druh {kind}")
            return
        if label:
            off = t / 2.0 + 2.2 * S
            p = _add(mid, _mul(n, side * off))
            self.emit(f"(vk:text {lstr(label)} {qpt(p)} {num(2.5 * S)} {num(_readable(d))} {lstr(lay)} 1)")

    def opening_label_box(self, o):
        """obdélník popisu otvoru (stejná poloha jako v opening) – překážka pro rozmístění popisků"""
        S = self.S
        w = self.walls.get(o.get("zed"))
        label = o.get("popis") or ""
        if not w or not label:
            return None
        p1, p2 = tuple(w["osa"][0]), tuple(w["osa"][1])
        t = float(w["tloustka"])
        d = _unit(_sub(p2, p1))
        n = _left(d)
        s = _add(p1, _mul(d, float(o["od"])))
        e = _add(s, _mul(d, float(o["sirka"])))
        mid = _mul(_add(s, e), 0.5)
        ctr = _centroid(self.m)
        out_side = 1.0 if (mid[0] - ctr[0]) * n[0] + (mid[1] - ctr[1]) * n[1] > 0 else -1.0
        kind = o.get("druh", "okno")
        if kind == "okno":
            side = out_side if o.get("popis_strana") is None else (1.0 if o["popis_strana"] == "vlevo" else -1.0)
        elif kind == "otvor":
            side = -out_side
        else:
            side = -(1.0 if o.get("strana", "vlevo") == "vlevo" else -1.0)
        p = _add(mid, _mul(n, side * (t / 2.0 + 2.2 * S)))
        return popisky.text_box(p, label, 2.5 * S, _readable(d))

    # -------------------------------------------------- rozmístění popisků bez kolizí (zápis 28)
    def _dim_segments(self):
        """(řetězec, úsek, text, střed úseku, délka, směr, kótovací čára, předchozí/další úsek existuje)"""
        out = []
        for ki, k in enumerate(self.m.get("koty", [])):
            smer = k.get("smer", "h")
            if smer not in ("h", "v") or len(k["body"]) < 2:
                continue
            ax = 0 if smer == "h" else 1
            texty = k.get("texty") or []
            body = k["body"]
            for i in range(len(body) - 1):
                a, b = float(body[i][ax]), float(body[i + 1][ax])
                L = abs(b - a)
                txt = texty[i] if i < len(texty) and texty[i] else "<>"
                txt = txt.replace("<>", str(int(round(L))))
                out.append((ki, i, txt, (a + b) / 2.0, L, smer, float(k["cara"]), i > 0, i < len(body) - 2, min(a, b), max(a, b)))
        return out

    def plan_labels(self):
        S = self.S
        R = popisky.Rozmisteni(S)
        h = 2.5 * S
        up = (1.0 + 1.25) * S                  # střed textu kóty nad kótovací čarou (DIMGAP + polovina výšky)
        self.dim_text_pos = {}
        self.text_pos = {}
        self.level_pos = {}
        # pevné překážky: texty dlouhých kót, bubliny os, místnosti, popisy otvorů, obyčejné texty
        short = []
        for ki, i, txt, mid, L, smer, cara, has_prev, has_next, lo, hi in self._dim_segments():
            need = len(txt) * h * popisky.CHAR_W + 2.0 * S
            if L >= need:
                p = (mid, cara + up) if smer == "h" else (cara - up, mid)
                R.prekazka(popisky.text_box(p, txt, h, 0 if smer == "h" else 90))
            else:
                short.append((ki, i, txt, mid, L, smer, cara, has_prev, has_next, lo, hi, need))
        for o in self.m.get("osy", []):
            p1, p2 = tuple(o["p1"]), tuple(o["p2"])
            d = _unit(_sub(p2, p1))
            for p, out in {"p1": [(p1, _mul(d, -1))], "p2": [(p2, d)], "obe": [(p1, _mul(d, -1)), (p2, d)], "zadna": []}[o.get("znacka", "p1")]:
                c = _add(p, _mul(out, 4.0 * S))
                R.prekazka((c[0] - 4 * S, c[1] - 4 * S, c[0] + 4 * S, c[1] + 4 * S))
        for r in self.m.get("mistnosti", []):
            x, y = r["p"]
            w = max(len(str(r.get(k_, "") or "")) for k_ in ("cislo", "nazev", "podlaha")) * 3.5 * S * popisky.CHAR_W / 2 + S
            R.prekazka((x - w, y - 8 * S, x + w, y + 8 * S))
        for o in self.m.get("otvory", []):
            R.prekazka(self.opening_label_box(o))
        for t in self.m.get("texty", []):
            if t.get("vrstva") not in ("OZNACENI", "KONTROLA", "KOTY_VYSKOVE") or t.get("pevne"):
                R.prekazka(popisky.text_box(t["p"], t["text"], float(t.get("vyska", 2.5)) * S, t.get("rot", 0)))
        # pohyblivé: texty krátkých kót (u své kóty), značky prvků, výškové kóty (s odkazovou čarou)
        for ki, i, txt, mid, L, smer, cara, has_prev, has_next, lo, hi, need in short:
            off = need / 2.0 + 1.0 * S
            rot = 0 if smer == "h" else 90
            cands = []
            for c, u in ((hi + off, up), (lo - off, up), (mid, -(1.0 + 2.5 + 0.5) * S), (mid, up)):
                cands.append((c, u))
            if has_next and not has_prev:
                cands.insert(0, cands.pop(1))          # začátek řetězce: text před kótu
            elif has_prev and has_next:
                cands.insert(0, cands.pop(2))          # uprostřed řetězce: pod kótovací čáru
            pos = [((c, cara + u) if smer == "h" else (cara - u, c)) for c, u in cands]
            base = popisky.text_box(pos[0], txt, h, rot)
            k_ = []
            for p in pos:
                k_.append((p[0] - pos[0][0], p[1] - pos[0][1]))
            more = R.kandidati(max_paper=6.0, step_paper=0.75)[1:]
            for p in pos:
                k_ += [(p[0] - pos[0][0] + dx, p[1] - pos[0][1] + dy) for dx, dy in more if abs(dx) + abs(dy) <= 3.0 * S]
            dx, dy = R.umisti(base, k_, name=f"kóta {txt}")
            self.dim_text_pos[(ki, i)] = (pos[0][0] + dx, pos[0][1] + dy)
        for ti, t in enumerate(self.m.get("texty", [])):
            if t.get("vrstva") != "OZNACENI" or t.get("pevne"):     # pevné popisky se nepřesouvají
                continue
            hh = float(t.get("vyska", 2.5)) * S
            box = self.mark_box(t["p"], t["text"], hh, t.get("ramecek"))
            dx, dy = R.umisti(box, name=t["text"])
            p = (t["p"][0] + dx, t["p"][1] + dy)
            nb = popisky.shift(box, dx, dy)
            leaders = []
            if t.get("odkaz"):
                q = popisky.nearest_on_box(nb, tuple(t["odkaz"]))
                leaders.append((q, tuple(t["odkaz"])))
            elif (dx, dy) != (0.0, 0.0):
                ld = R.odkaz(tuple(t["p"]), nb)
                if ld:
                    leaders.append(ld)
            self.text_pos[ti] = (p, leaders)
        for li, lv in enumerate(self.m.get("vyskove", [])):
            x, y = lv["p"]
            box = (x - 1.4 * S, y, x + 11 * S, y + 5.7 * S)
            dx, dy = R.umisti(box, name=lv["text"])
            p = (x + dx, y + dy)
            self.level_pos[li] = (p, ((x, y), p) if (dx, dy) != (0.0, 0.0) else None)
        self.rozmisteni = R
        return R

    def mark_box(self, p, text, h, frame):
        S = self.S
        x, y = p
        if frame == "kruh":
            r = h * (0.55 + 0.32 * len(str(text)))
            return (x - r, y - r, x + r, y + r)
        tw = max(1, len(str(text))) * h * popisky.CHAR_W
        hw, hh = tw / 2 + 1.0 * S, h / 2 + 1.0 * S
        return (x - hw, y - hh, x + hw, y + hh)

    def levels(self, only=None):
        """výškové kóty: trojúhelník s hrotem v bodě, vodorovná čárka a text nad ní (jako blok VYSKOVA_KOTA v DXF)"""
        S = self.S
        for li, lv in enumerate(self.m.get("vyskove", [])):
            if not self._ok(lv, only):
                continue
            self._mark()
            p, ld = self.level_pos.get(li, (tuple(lv["p"]), None))
            x, y = p
            hw, hh = 1.4 * S, 2.4 * S
            self.emit(f"(vk:cara \"KOTY_VYSKOVE\" {pts([(x - hw, y + hh), (x, y), (x + hw, y + hh)])} T)")
            self.emit(f"(vk:cara \"KOTY_VYSKOVE\" {pts([(x + hw, y + hh), (x + 11 * S, y + hh)])} nil)")
            self.emit(f"(vk:text {lstr(lv['text'])} {qpt((x + 5.5 * S, y + hh + 0.8 * S + 1.25 * S))} {num(2.5 * S)} 0 \"KOTY_VYSKOVE\" 1)")
            if ld:
                self.emit(f"(vk:cara \"KOTY_VYSKOVE\" {pts(list(ld))} nil)")
            self._tag("PRVEK", lv["id"])

    def dims(self, only=None):
        n = 0
        # uchopení (osnap) hledá v aktuálním pohledu: nejdřív zobrazit celou kresbu
        self.emit('(command "_.ZOOM" "_E")')
        for k in self.m.get("koty", []):
            smer = {"h": "H", "v": "V"}.get(k.get("smer", "h"), "A")
            body = k["body"]
            if len(body) < 2 or not self._ok(k, only):
                continue
            self._mark()
            texty = k.get("texty") or []
            ki = self.m["koty"].index(k)
            polohy = [getattr(self, "dim_text_pos", {}).get((ki, i)) for i in range(len(body) - 1)]
            if any(polohy):
                self.emit("(setq vk:*poloha-textu* (list " + " ".join(qpt(p) if p else "nil" for p in polohy) + "))")
            self.emit(f"(vk:kota-retez {pts(body)} {lstr(smer)} {num(k['cara'])} (list {' '.join(lstr(x or '') for x in texty)})"
                      f" {'T' if k.get('hledat') else 'nil'})")
            if any(polohy):
                self.emit("(setq vk:*poloha-textu* nil)")
            n += len(body) - 1
            if k.get("nejiste"):
                self.unsure(tuple(body[0]), "kóta", k.get("poznamka", ""))
            self._tag("STAVBA", k["id"])
        return n

    def rooms(self, only=None):
        for r in self.m.get("mistnosti", []):
            if not self._ok(r, only):
                continue
            self._mark()
            area = r.get("plocha")
            a = (f"{float(area):.2f}".replace(".", ",") + " m²") if area not in (None, "") else ""
            attrs = [r.get("cislo", ""), r.get("nazev", ""), a, r.get("podlaha", "")]
            self.emit(f"(vk:vloz \"MISTNOST\" \"MISTNOSTI\" {qpt(r['p'])} 1 1 0 (list {' '.join(lstr(x) for x in attrs)}))")
            self._tag("PRVEK", r["id"])

    def axes(self, only=None):
        S = self.S
        for o in self.m.get("osy", []):
            if not self._ok(o, only):
                continue
            self._mark()
            p1, p2 = tuple(o["p1"]), tuple(o["p2"])
            self.emit(f"(vk:cara \"OSY\" {pts([p1, p2])} nil)")
            d = _unit(_sub(p2, p1))
            ends = {"p1": [(p1, _mul(d, -1))], "p2": [(p2, d)], "obe": [(p1, _mul(d, -1)), (p2, d)],
                    "zadna": []}[o.get("znacka", "p1")]
            for p, out in ends:
                c = _add(p, _mul(out, 4.0 * S))
                self.emit(f"(vk:vloz \"OSA\" \"OSY_ZNACKY\" {qpt(c)} 1 1 0 (list {lstr(o.get('oznaceni', ''))}))")
            self._tag("PRVEK", o["id"])

    def texts_lines(self, only=None):
        S = self.S
        for ti, t in enumerate(self.m.get("texty", [])):
            if not self._ok(t, only):
                continue
            self._mark()
            lay = t.get("vrstva") if t.get("vrstva") in LAYERS else "TEXT"
            h = float(t.get('vyska', 2.5)) * S
            p, leaders = getattr(self, "text_pos", {}).get(ti, (tuple(t["p"]), []))
            just = 0 if t.get("zarovnani") == "vlevo" else 1     # vlevo: p je levý konec účaří
            self.emit(f"(vk:text {lstr(t['text'])} {qpt(p)} {num(h)} {num(t.get('rot', 0))} {lstr(lay)} {just})")
            if t.get("ramecek") == "kruh":
                r = h * (0.55 + 0.32 * len(str(t["text"])))
                self.emit(f"(entmakex (list '(0 . \"CIRCLE\") (cons 8 {lstr(lay)}) (cons 10 '({num(p[0])} {num(p[1])} 0.0)) (cons 40 {num(r)})))")
            elif t.get("ramecek") == "obdelnik":
                x0, y0, x1, y1 = self.mark_box(p, t["text"], h, "obdelnik")
                self.emit(f"(vk:cara {lstr(lay)} {pts([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])} T)")
            for a, b in leaders:
                self.emit(f"(vk:cara {lstr(lay)} {pts([a, b])} nil)")
            self._tag("PRVEK", t["id"])
        for c in self.m.get("cary", []):
            if not self._ok(c, only):
                continue
            self._mark()
            lay = self._line_layer(c)
            self.emit(f"(vk:cara {lstr(lay)} {pts(c['body'])} {'T' if c.get('uzavrena') else 'nil'})")
            self._tag("PRVEK", c["id"])
        for st in self.m.get("schodiste", []):
            if not self._ok(st, only):
                continue
            self._mark()
            for ln in st.get("cary", []):
                self.emit(f"(vk:cara \"SCHODY\" {pts(ln)} nil)")
            if st.get("sipka"):
                self.emit(f"(vk:cara \"SCHODY\" {pts(st['sipka'])} nil)")
            if st.get("popis") and st.get("p"):
                self.emit(f"(vk:text {lstr(st['popis'])} {qpt(st['p'])} {num(2.5 * S)} 0 \"SCHODY\" 1)")
            self._tag("PRVEK", st["id"])
        for sr in self.m.get("srafy", []):
            if not self._ok(sr, only):
                continue
            self._mark()
            mat = material(sr.get("material"))
            lay, pats = MATERIALS[mat]
            if sr.get("vzor"):
                pats = [tuple(sr["vzor"])]
                lay = lay if sr.get("material") else "SRAFA_OSTATNI"
            self.emit(f"(vk:srafa-plocha {pts(sr['obrys'])} \"HRANY_POHLED\" {lstr(lay)} '(%s))" %
                      " ".join("(%s %s %s)" % (lstr(p), num(sc), num(a)) for p, sc, a in pats))
            self._tag("PRVEK", sr["id"])
        for u in self.m.get("nejista", []):
            if not self._ok(u, only):
                continue
            self._mark()
            p = u.get("p") or ((u["box"][0] + u["box"][2]) / 2, (u["box"][1] + u["box"][3]) / 2)
            self.unsure(p, u.get("co", ""), u.get("poznamka", ""), u.get("box"))
            self._tag("PRVEK", u["id"])

    def unsure(self, p, what, note, box=None):
        S = self.S
        if box:
            x0, y0, x1, y1 = box
            self.emit(f"(vk:cara \"KONTROLA\" {pts([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])} T)")
        else:
            r = 6.0 * S
            self.emit(f"(vk:cara \"KONTROLA\" {pts([(p[0] - r, p[1] - r), (p[0] + r, p[1] - r), (p[0] + r, p[1] + r), (p[0] - r, p[1] + r)])} T)")
        txt = ("? " + " – ".join(x for x in (what, note) if x)).strip()
        self.emit(f"(vk:text {lstr(txt)} {qpt((p[0], p[1] + 8.0 * S))} {num(2.0 * S)} 0 \"KONTROLA\" 1)")

    def layout(self):
        S = self.S
        fmt = (self.m.get("list") or {}).get("format", "A3").upper()
        sw, sh = SHEETS.get(fmt, SHEETS["A3"])
        media = f"ISO_full_bleed_{fmt}_({sw:.2f}_x_{sh:.2f}_MM)"
        lst = self.m.get("list") or {}
        x0, y0, x1, y1 = bbox(self.m)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        okno = (25.0, 10.0, sw - 10.0, sh - 10.0)
        # volitelně: okno výřezu na papíře [x0 y0 x1 y1] mm a bod modelu ve středu výřezu (jako na předloze)
        if lst.get("okno"):
            okno = tuple(float(v) for v in lst["okno"])
        if lst.get("stred"):
            cx, cy = (float(v) for v in lst["stred"])
            x0, y0 = cx - (okno[2] - okno[0]) * S / 2.0, cy - (okno[3] - okno[1]) * S / 2.0
            x1, y1 = 2 * cx - x0, 2 * cy - y0
        need_w, need_h = (x1 - x0) / S, (y1 - y0) / S
        if need_w > okno[2] - okno[0] or need_h > okno[3] - okno[1]:
            self.warn.append(f"výkres {need_w:.0f}×{need_h:.0f} mm se v 1:{S:.0f} nevejde do výřezu na {fmt}")
        name = f"{fmt} 1-{int(S)}"
        self.emit("(vk:smaz-list)")
        self.emit(f"(vk:rozvrzeni {lstr(name)} {lstr(media)} {sw} {sh} {num(cx)} {num(cy)} '({' '.join(num(v) for v in okno)}))")
        r = self.m.get("razitko") or {}
        pole = [("Akce", r.get("akce", "")), ("Výkres", r.get("vykres", self.m.get("nazev", ""))),
                ("Měřítko", f"1:{int(S)}"), ("Datum", r.get("datum", "")), ("Č. výkresu", r.get("cislo", "")),
                ("Zdroj", r.get("zdroj", "překresleno z ručního výkresu"))]
        self.emit("(setq vk:zn (entlast))")
        self.emit(f"(vk:razitko {lstr(name)} {sw} {sh} (list {' '.join('(list %s %s)' % (lstr(a), lstr(b)) for a, b in pole)}))")
        self.emit('(vk:oznac-od vk:zn "LIST" "RAZITKO")')

    def body(self) -> None:
        """celý výkres bez nastavení konce (pro kroky MCP serveru)"""
        self.plan_labels()
        self.setup()
        self.walls_and_openings()
        self.axes()
        self.texts_lines()
        self.levels()
        self.dims()
        self.rooms()
        self.layout()
        for w in self.warn:
            self.emit(f"(vk:info \"VAROVANI\" {lstr(w)})")

    def build(self, out_dwg: str | None) -> str:
        self.plan_labels()
        self.setup()
        self.walls_and_openings()
        self.axes()
        self.texts_lines()
        self.levels()
        self.dims()            # až po kresbě: kóty se navazují na její vrcholy
        self.rooms()
        self.layout()
        for w in self.warn:
            self.emit(f"(vk:info \"VAROVANI\" {lstr(w)})")
        self.emit(f"(vk:dokonci {lstr(out_dwg.replace(os.sep, '/')) if out_dwg else 'nil'})")
        return "\n".join(self.out)


def library_text() -> str:
    with open(LIB, encoding="ascii") as f:
        return f.read()


def library_version() -> str:
    """otisk knihovny: podle něj zive.py pozná, jestli už ji výkres v běžícím AutoCADu má načtenou"""
    import hashlib
    return "vk:" + hashlib.sha1(library_text().encode("ascii")).hexdigest()[:10]


def library_for_session() -> str:
    return library_text().replace('(setvar "USERS5" "vk:knihovna")', f'(setvar "USERS5" "{library_version()}")')


def to_script_lines(lisp: str) -> list[str]:
    """LISP pro skript .scr: bez komentářů a prázdných řádků (prázdný řádek = Enter = opakování příkazu),
    každý výraz nejvýš vyšší úrovně na samostatných řádcích bez odsazení."""
    out = []
    for ln in lisp.splitlines():
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        out.append(s)
    return out


def program(model: dict, out_dwg: str | None, styl=None) -> tuple[str, list[str]]:
    """styl: styl kanceláře (styl_kancelare.json / dict) – jinak ten, který nese model v klíči styl_kancelare (zápis 40)"""
    from . import kancelar_acad
    g = Generator(model)
    body = kancelar_acad.vloz(g.build(out_dwg), styl if styl is not None else model.get("styl_kancelare"), g.S)
    return library_text() + "\n" + body + "\n", g.warn


def load_model(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
