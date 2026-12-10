"""Model výkresu (JSON, docs/model-vykresu.md) → program v AutoLISPu, který výkres nakreslí v AutoCADu.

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

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.path.dirname(HERE), "lisp", "vk_knihovna.lsp")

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
              "prostup": "OTVORY_PROSTUPY"}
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
    for t in model.get("texty", []) + model.get("mistnosti", []):
        add(t["p"])
    for c in model.get("cary", []):
        for p in c["body"]:
            add(p)
    if not xs:
        return (0, 0, 1000, 1000)
    return (min(xs), min(ys), max(xs), max(ys))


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
            need.add(LINE_LAYER.get(c.get("druh", "ostatni"), "HRANY_POHLED"))
        for t in self.m.get("texty", []):
            if t.get("vrstva") in LAYERS:
                need.add(t["vrstva"])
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
        groups = {}
        order = []
        for w in self.m.get("zdi", []):
            mat = material(w.get("material"))
            nosna = bool(w.get("nosna", float(w["tloustka"]) >= 250))
            key = ("N" if nosna else "P") + "_" + mat.upper()
            if key not in groups:
                lay, pats = MATERIALS[mat]
                if not nosna and mat == "cihla":
                    pats = [("ANSI31", 0.30, 0)]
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
        for o, w, s, e, d, n, t, wd in inserts:
            self.opening(o, w, s, e, d, n, t, wd, ctr)

    def opening(self, o, w, s, e, d, n, t, wd, ctr):
        S = self.S
        kind = o.get("druh", "okno")
        mid = _mul(_add(s, e), 0.5)
        label = o.get("popis") or ""
        out_side = 1.0 if (mid[0] - ctr[0]) * n[0] + (mid[1] - ctr[1]) * n[1] > 0 else -1.0
        if kind == "okno":
            name = f"OKNO_{int(round(wd))}x{int(round(t))}"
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
                for a, b, pant in leaves:
                    hinge, other = (a, b) if pant == "od" else (b, a)
                    ux = _unit(_sub(other, hinge))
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

    def dims(self):
        n = 0
        # uchopení (osnap) hledá v aktuálním pohledu: nejdřív zobrazit celou kresbu
        self.emit('(command "_.ZOOM" "_E")')
        for k in self.m.get("koty", []):
            smer = {"h": "H", "v": "V"}.get(k.get("smer", "h"), "A")
            body = k["body"]
            if len(body) < 2:
                continue
            texty = k.get("texty") or []
            self.emit(f"(vk:kota-retez {pts(body)} {lstr(smer)} {num(k['cara'])} (list {' '.join(lstr(x or '') for x in texty)})"
                      f" {'T' if k.get('hledat') else 'nil'})")
            n += len(body) - 1
            if k.get("nejiste"):
                self.unsure(tuple(body[0]), "kóta", k.get("poznamka", ""))
        return n

    def rooms(self):
        for r in self.m.get("mistnosti", []):
            area = r.get("plocha")
            a = (f"{float(area):.2f}".replace(".", ",") + " m²") if area not in (None, "") else ""
            attrs = [r.get("cislo", ""), r.get("nazev", ""), a, r.get("podlaha", "")]
            self.emit(f"(vk:vloz \"MISTNOST\" \"MISTNOSTI\" {qpt(r['p'])} 1 1 0 (list {' '.join(lstr(x) for x in attrs)}))")

    def axes(self):
        S = self.S
        for o in self.m.get("osy", []):
            p1, p2 = tuple(o["p1"]), tuple(o["p2"])
            self.emit(f"(vk:cara \"OSY\" {pts([p1, p2])} nil)")
            d = _unit(_sub(p2, p1))
            ends = {"p1": [(p1, _mul(d, -1))], "p2": [(p2, d)], "obe": [(p1, _mul(d, -1)), (p2, d)],
                    "zadna": []}[o.get("znacka", "p1")]
            for p, out in ends:
                c = _add(p, _mul(out, 4.0 * S))
                self.emit(f"(vk:vloz \"OSA\" \"OSY_ZNACKY\" {qpt(c)} 1 1 0 (list {lstr(o.get('oznaceni', ''))}))")

    def texts_lines(self):
        S = self.S
        for t in self.m.get("texty", []):
            lay = t.get("vrstva") if t.get("vrstva") in LAYERS else "TEXT"
            h = float(t.get('vyska', 2.5)) * S
            self.emit(f"(vk:text {lstr(t['text'])} {qpt(t['p'])} {num(h)} {num(t.get('rot', 0))} {lstr(lay)} 1)")
            if t.get("ramecek") == "kruh":
                r = h * (0.55 + 0.32 * len(str(t["text"])))
                self.emit(f"(entmakex (list '(0 . \"CIRCLE\") (cons 8 {lstr(lay)}) (cons 10 '({num(t['p'][0])} {num(t['p'][1])} 0.0)) (cons 40 {num(r)})))")
        for c in self.m.get("cary", []):
            lay = LINE_LAYER.get(c.get("druh", "ostatni"), "HRANY_POHLED")
            self.emit(f"(vk:cara {lstr(lay)} {pts(c['body'])} {'T' if c.get('uzavrena') else 'nil'})")
        for st in self.m.get("schodiste", []):
            for ln in st.get("cary", []):
                self.emit(f"(vk:cara \"SCHODY\" {pts(ln)} nil)")
            if st.get("sipka"):
                self.emit(f"(vk:cara \"SCHODY\" {pts(st['sipka'])} nil)")
            if st.get("popis") and st.get("p"):
                self.emit(f"(vk:text {lstr(st['popis'])} {qpt(st['p'])} {num(2.5 * S)} 0 \"SCHODY\" 1)")
        for sr in self.m.get("srafy", []):
            mat = material(sr.get("material"))
            lay, pats = MATERIALS[mat]
            if sr.get("vzor"):
                pats = [tuple(sr["vzor"])]
                lay = lay if sr.get("material") else "SRAFA_OSTATNI"
            self.emit(f"(vk:srafa-plocha {pts(sr['obrys'])} \"HRANY_POHLED\" {lstr(lay)} '(%s))" %
                      " ".join("(%s %s %s)" % (lstr(p), num(sc), num(a)) for p, sc, a in pats))
        for u in self.m.get("nejista", []):
            p = u.get("p") or ((u["box"][0] + u["box"][2]) / 2, (u["box"][1] + u["box"][3]) / 2)
            self.unsure(p, u.get("co", ""), u.get("poznamka", ""), u.get("box"))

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
        x0, y0, x1, y1 = bbox(self.m)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        okno = (25.0, 10.0, sw - 10.0, sh - 10.0)
        need_w, need_h = (x1 - x0) / S, (y1 - y0) / S
        if need_w > okno[2] - okno[0] or need_h > okno[3] - okno[1]:
            self.warn.append(f"výkres {need_w:.0f}×{need_h:.0f} mm se v 1:{S:.0f} nevejde do výřezu na {fmt}")
        name = f"{fmt} 1-{int(S)}"
        self.emit(f"(vk:rozvrzeni {lstr(name)} {lstr(media)} {sw} {sh} {num(cx)} {num(cy)} '({' '.join(num(v) for v in okno)}))")
        r = self.m.get("razitko") or {}
        pole = [("Akce", r.get("akce", "")), ("Výkres", r.get("vykres", self.m.get("nazev", ""))),
                ("Měřítko", f"1:{int(S)}"), ("Datum", r.get("datum", "")), ("Č. výkresu", r.get("cislo", "")),
                ("Zdroj", r.get("zdroj", "překresleno z ručního výkresu"))]
        self.emit(f"(vk:razitko {lstr(name)} {sw} {sh} (list {' '.join('(list %s %s)' % (lstr(a), lstr(b)) for a, b in pole)}))")

    def build(self, out_dwg: str | None) -> str:
        self.setup()
        self.walls_and_openings()
        self.axes()
        self.texts_lines()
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


def program(model: dict, out_dwg: str | None) -> tuple[str, list[str]]:
    g = Generator(model)
    body = g.build(out_dwg)
    return library_text() + "\n" + body + "\n", g.warn


def load_model(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
