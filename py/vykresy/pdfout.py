"""
PDF k tisku a náhled PNG – kreslí se z MODELU výkresu (docs/model-vykresu.md), ne z DXF.

Jedno kreslení → seznam prvků na papíře (mm, počátek levý dolní roh listu) → dva výstupy:
  - to_pdf(): vlastní minimální zápis PDF 1.4 (bez knihoven; vložené písmo Type3 z obrysů v pismo.py, čeština vč. 31⁵),
  - to_png(): náhled přes OpenCV (už je v jádře načtené), text vyplněním týchž obrysů znaků.
Matplotlib by v Pyodide 0.28.3 znamenal 9,9 MB stahování navíc (matplotlib + fonttools, pillow, pytz…), viz zápis 32.

List a razítko jako DWG z AutoCADu (autocad/lisp: vk:razitko): nejmenší ISO formát, do jehož okna (25/10 mm od kraje)
se kresba v měřítku 1:scale_den vejde, rámeček 20 mm vlevo / 5 mm jinde, razítko 180 mm vpravo dole.
Tloušťky čar podle hladin (docs/pravidla-vykresu.md bod 5 a 9, dxfout.LAYERS), černobíle. Netisknou se KONTROLA, PODKLAD, SKEN
(KONTROLA jde jen do náhledu s kontrola=True, červeně).
"""
from __future__ import annotations

import math
import time
import unicodedata
import zlib

SHEETS = [("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)]
FRAME_L, FRAME_O = 20.0, 5.0                 # rámeček: vlevo (vazba) a ostatní strany, mm papíru
WIN_L, WIN_O = 25.0, 10.0                    # okno pro kresbu uvnitř rámečku (jako výřez v DWG)
STAMP_W, STAMP_ROW, STAMP_LAB = 180.0, 6.0, 40.0
PT = 72.0 / 25.4                             # bodů PDF na mm

# hladina → tloušťka čáry v mm (shodné s dxfout.LAYERS / 100, ověřuje tests/test_pdf.py) a typ čáry
LW = {
    "ZDIVO_NOSNE": 0.70, "ZDIVO_PRICKY": 0.35, "SLOUPY": 0.70,
    "OKNA": 0.18, "DVERE": 0.18, "OTVORY_PROSTUPY": 0.18,
    "KOTY": 0.18, "KOTY_VYSKOVE": 0.18,
    "OSY": 0.18, "OSY_ZNACKY": 0.25, "OZNACENI": 0.25,
    "TEXT": 0.25, "MISTNOSTI": 0.25, "SCHODY": 0.25, "SYMBOLY": 0.18,
    "HRANY_POHLED": 0.18, "HRANY_SKRYTE": 0.18, "HRANY_NAD": 0.35,
    "REZY_ROVINY": 0.50, "TEREN": 0.50,
    "IZOLACE_TEPELNA": 0.18, "IZOLACE_HYDRO": 0.35,
    "SRAFA": 0.13, "LEGENDA": 0.18, "RAZITKO": 0.25, "KONTROLA": 0.35,
}
LTYPE = {"OSY": "CENTER", "HRANY_SKRYTE": "DASHED", "HRANY_NAD": "DASHED", "REZY_ROVINY": "CENTER"}
DASH = {"DASHED": [4.0, 1.5], "CENTER": [12.0, 1.5, 0.3, 1.5], "DASHDOT": [6.0, 1.5, 0.3, 1.5],
        "DIVIDE": [12.0, 1.5, 0.3, 1.5, 0.3, 1.5]}      # mm papíru, jako dxfout.LINETYPES_MM
TICK_LW = 0.35                                          # šikmá čárka kóty (ARCHTICK je v tisku silnější než kótovací čára)
NOPLOT = {"KONTROLA"}
RED = (40, 40, 220)                                     # BGR – jen náhled KONTROLA

LINE_LAYER = {"hidden": "HRANY_SKRYTE", "hidden_above": "HRANY_NAD", "axis": "OSY", "stairs": "SCHODY", "diagonal": "HRANY_POHLED",
              "slab_diagonal": "HRANY_POHLED", "penetration_cross": "OTVORY_PROSTUPY", "arc": "HRANY_POHLED", "section_line": "REZY_ROVINY",
              "leader": "TEXT", "terrain": "TEREN", "break_line": "HRANY_POHLED", "outline": "HRANY_POHLED", "other": "HRANY_POHLED"}
SYMBOL_CZ = {"chimney": "komín", "vent": "větrání", "north_arrow": "S", "shaft": "šachta"}
TB_EXTRA = [("investor", "Investor"), ("location", "Místo"), ("author", "Projektant"), ("drawn_by", "Kreslil"),
            ("part", "Část"), ("stage", "Stupeň")]
MAT_CZ = {"brick": "cihelné zdivo", "block": "tvárnicové zdivo", "stone": "kamenné zdivo", "concrete": "beton",
          "reinforced_concrete": "železobeton", "partition": "příčky", "wood": "dřevo", "insulation": "izolace", "unknown": "neurčeno"}

# šrafy v mm papíru: [(úhel, rozteč, čárkování | None, posun)], tečky (rozteč) | None
# – přepočet vzorů z dxfout.HATCH (ANSI31 = 3,175 mm × měřítko vzoru)
WALL_PATTERN = {
    "brick": ([(45, 1.43, None, 0)], None),
    "block": ([(45, 2.86, None, 0), (45, 2.86, None, 0.5)], None),
    "stone": ([(45, 2.86, None, 0), (45, 2.86, [1.5, 0.75], 1.43)], None),
    "concrete": ([], 0.9),
    "reinforced_concrete": ([(45, 0.95, None, 0)], 0.9),
    "partition": ([(45, 0.79, None, 0)], None),
    "wood": ([(45, 1.9, [3.2, 0.8], 0)], None),
    "insulation": ([(45, 1.2, None, 0), (135, 1.2, None, 0)], None),
}
REGION_PATTERN = {
    "stone": WALL_PATTERN["stone"], "concrete": ([], 0.9), "insulation_thermal": WALL_PATTERN["insulation"],
    "insulation_water": ([(45, 0.95, None, 0), (135, 0.95, None, 0)], None), "earth": ([(0, 1.6, [1.0, 1.0], 0), (90, 1.6, [1.0, 1.0], 0.8)], None),
    "gravel": ([], 1.2), "sand": ([], 0.6), "wood": WALL_PATTERN["wood"], "steel": ([(45, 0.64, None, 0)], None),
    "glass": ([(45, 0.64, None, 0), (135, 0.64, None, 0)], None),
}

# ---------------------------------------------------------------- písmo: obrysy z pismo.py (VykresySans, odvozené z DejaVu Sans)
# Nevložená Helvetica nestačí: prohlížeče bez Arialu pak č, ř, ů nenakreslí (ověřeno, zápis 32). Obrysy se proto vkládají
# do PDF jako písmo Type3 (jen použité znaky) a týmiž obrysy se kreslí náhled PNG – PDF a náhled vypadají stejně.
SUBST = {"\u00a0": " ", "\t": " ", "\r": " ", "\n": " "}
_font = {}


def _glyphs():
    if "g" not in _font:
        from . import pismo
        d = pismo.load()
        _font["g"], _font["cap"] = d["glyphs"], d["meta"]["cap"] / 1000.0
        _font["paths"] = {}
    return _font["g"]


def _ch(ch):
    """znak, který písmo umí (jinak bez diakritiky, jinak ?)"""
    g = _glyphs()
    ch = SUBST.get(ch, ch)
    if ch in g:
        return ch
    base = unicodedata.normalize("NFD", ch)[0]
    return base if base in g else "?"


def _norm(s):
    return "".join(_ch(c) for c in str(s))


def _cap():
    _glyphs()
    return _font["cap"]


def text_width(s, h):
    """šířka textu výšky h (výška verzálek, mm)"""
    g = _glyphs()
    return sum(g[c][0] for c in _norm(s)) * h / (_cap() * 1000.0)


def _path(ch):
    """obrys znaku → [(op, body)] v 1/1000 velikosti"""
    _glyphs()
    P = _font["paths"]
    if ch not in P:
        t = _font["g"][ch][1].split()
        out, i = [], 0
        n = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}
        while i < len(t):
            op = t[i]
            k = n[op]
            out.append((op, [int(v) for v in t[i + 1:i + 1 + k]]))
            i += 1 + k
        P[ch] = out
    return P[ch]


def _flat(ch, steps=4):
    """obrys znaku jako uzavřené lomené čáry (pro náhled PNG)"""
    rings, cur, last = [], [], (0, 0)
    for op, a in _path(ch):
        if op == "M":
            if len(cur) > 2:
                rings.append(cur)
            cur, last = [(a[0], a[1])], (a[0], a[1])
        elif op == "L":
            last = (a[0], a[1])
            cur.append(last)
        elif op == "Q":
            (x0, y0), (cx, cy), (x1, y1) = last, (a[0], a[1]), (a[2], a[3])
            for k in range(1, steps + 1):
                t = k / steps
                cur.append(((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1))
            last = (x1, y1)
        elif op == "C":
            (x0, y0) = last
            for k in range(1, steps + 1):
                t = k / steps
                u = 1 - t
                cur.append((u ** 3 * x0 + 3 * u * u * t * a[0] + 3 * u * t * t * a[2] + t ** 3 * a[4],
                            u ** 3 * y0 + 3 * u * u * t * a[1] + 3 * u * t * t * a[3] + t ** 3 * a[5]))
            last = (a[4], a[5])
        elif op == "Z":
            if len(cur) > 2:
                rings.append(cur)
            cur = []
    if len(cur) > 2:
        rings.append(cur)
    return rings


# ---------------------------------------------------------------- list (seznam prvků na papíře)
class Sheet:
    """prvky v mm papíru; každý nese hladinu (tloušťka a typ čáry se berou z LW a LTYPE při kreslení)"""

    def __init__(self, w, h, fmt):
        self.w, self.h, self.fmt = float(w), float(h), fmt
        self.ops = []

    def line(self, pts, layer, closed=False, lw=None, dash=None):
        pts = [(float(x), float(y)) for x, y in pts]
        if len(pts) >= 2:
            self.ops.append(("L", pts, layer, closed, lw, dash))

    def segs(self, segs, layer, lw=None, dash=None):
        if segs:
            self.ops.append(("S", segs, layer, lw, dash))

    def fill(self, rings, layer, gray=0.0):
        rings = [[(float(x), float(y)) for x, y in r] for r in rings if len(r) >= 3]
        if rings:
            self.ops.append(("F", rings, layer, gray))

    def dots(self, pts, layer, r=0.12):
        if pts:
            self.ops.append(("D", pts, layer, r))

    def circle(self, c, r, layer, lw=None, n=None):
        n = n or max(24, min(96, int(r * 8)))
        self.line([(c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)], layer, True, lw)

    def arc(self, c, r, a0, a1, layer):
        """oblouk od a0 k a1 (stupně, kratší cestou)"""
        d = (a1 - a0 + 180) % 360 - 180
        n = max(8, int(abs(d) / 6))
        self.line([(c[0] + r * math.cos(math.radians(a0 + d * k / n)), c[1] + r * math.sin(math.radians(a0 + d * k / n))) for k in range(n + 1)], layer)

    def text(self, s, p, h, layer, rot=0.0, align="mc"):
        s = str(s or "").strip()
        if s and h > 0:
            self.ops.append(("T", s, float(p[0]), float(p[1]), float(h), float(rot or 0.0), align, layer))

    def clip(self, rect):
        self.ops.append(("C", rect))

    def unclip(self):
        self.ops.append(("U",))

    def layers(self):
        return sorted({o[2] if o[0] in ("L", "S", "F", "D") else o[7] for o in self.ops if o[0] in ("L", "S", "F", "D", "T")})


# ---------------------------------------------------------------- geometrie šraf
def _hatch(rings, angle, spacing, offset=0.0, max_lines=4000):
    """rovnoběžné čáry pod úhlem (stupně) s roztečí, oříznuté plochou (sudá-lichá pravidlo, otvory v ploše) → úsečky"""
    if spacing <= 0:
        return []
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    edges, vmin, vmax = [], float("inf"), float("-inf")
    for ring in rings:
        rp = [(x * ca + y * sa, -x * sa + y * ca) for x, y in ring]
        for i in range(len(rp)):
            p, q = rp[i], rp[(i + 1) % len(rp)]
            if p[1] != q[1]:
                edges.append((p, q))
            vmin, vmax = min(vmin, p[1]), max(vmax, p[1])
    if not edges:
        return []
    spacing = max(spacing, (vmax - vmin) / max_lines)
    out = []
    k0, k1 = math.ceil((vmin - offset) / spacing), math.floor((vmax - offset) / spacing)
    for k in range(k0, k1 + 1):
        v = offset + k * spacing
        xs = sorted(p[0] + (v - p[1]) * (q[0] - p[0]) / (q[1] - p[1]) for p, q in edges if (p[1] <= v < q[1]) or (q[1] <= v < p[1]))
        for i in range(0, len(xs) - 1, 2):
            u0, u1 = xs[i], xs[i + 1]
            if u1 - u0 > 1e-6:
                out.append(((u0 * ca - v * sa, u0 * sa + v * ca), (u1 * ca - v * sa, u1 * sa + v * ca)))
    return out


def _inside(rings, x, y):
    c = False
    for ring in rings:
        n = len(ring)
        for i in range(n):
            (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                c = not c
    return c


def _dots(rings, step, max_n=20000):
    """tečky betonu: mřížka s deterministickým rozházením uvnitř plochy"""
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if (x1 - x0) * (y1 - y0) / (step * step) > max_n:
        step = math.sqrt((x1 - x0) * (y1 - y0) / max_n)
    out = []
    j = 0
    y = y0 + step / 2
    while y < y1:
        x = x0 + step / 2
        while x < x1:
            j += 1
            jx = ((j * 7919) % 101) / 101.0 - 0.5
            jy = ((j * 104729) % 97) / 97.0 - 0.5
            px, py = x + jx * step * 0.6, y + jy * step * 0.6
            if _inside(rings, px, py):
                out.append((px, py))
            x += step
        y += step
    return out


def _pattern(sh, rings, spec, layer="SRAFA"):
    fams, dot = spec
    for ang, sp, dash, off in fams:
        sh.segs(_hatch(rings, ang, sp, off), layer, dash=dash)
    if dot:
        sh.dots(_dots(rings, dot), layer)


# ---------------------------------------------------------------- kreslení modelu
def _extents(model, S):
    """rozsah tisknuté kresby v mm modelu (jako dxfout._extents)"""
    xs, ys = [], []

    def add(p):
        xs.append(p[0])
        ys.append(p[1])
    for loops in (model.get("walls") or {}).values():
        for lp in loops:
            for p in lp:
                add(p)
    for dw in model.get("diag_walls") or []:
        for p in dw["pts"]:
            add(p)
    for d in model.get("dims") or []:
        add(d["p1"])
        add(d["p2"])
        if d.get("base"):
            add(d["base"])
    for ax in model.get("axes") or []:
        add(ax["p1"])
        add(ax["p2"])
        if ax.get("bubble"):
            r = ax.get("r") or 5 * S
            add((ax["bubble"][0] - r, ax["bubble"][1] - r))
            add((ax["bubble"][0] + r, ax["bubble"][1] + r))
    for k in ("texts", "marks", "levels", "rooms", "notes"):
        for t in model.get(k) or []:
            add(t["p"])
    for ln in model.get("lines") or []:
        add(ln["p1"])
        add(ln["p2"])
    for o in model.get("openings") or []:
        add(o["rect"][:2])
        add(o["rect"][2:])
    if not xs:
        return None
    m = 8 * S
    return [min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m]


def _unconfirmed(model):
    return sum(1 for u in model.get("uncertain") or [] if u.get("level") == "warn" and not u.get("confirmed"))


def _dim_text_pos(d, S, prev_end, next_start):
    """krátká kóta: text mimo kótu (stejná logika jako dxfout._dim_text_pos) → střed textu v mm modelu"""
    txt = str(d.get("override") or d.get("text") or "")
    if not txt:
        return None
    p1, p2 = d["p1"], d["p2"]
    horiz = d.get("angle", 0) == 0
    span = abs(p2[0] - p1[0]) if horiz else abs(p2[1] - p1[1])
    need = (len(txt) * 2.5 * 0.75 + 1.5) * S
    if span >= need:
        return None
    lo, hi = (min(p1[0], p2[0]), max(p1[0], p2[0])) if horiz else (min(p1[1], p2[1]), max(p1[1], p2[1]))
    off = need / 2 + 1.0 * S
    up = (1.0 + 1.25) * S
    if next_start is None:
        c = hi + off
    elif prev_end is None:
        c = lo - off
    else:
        c = (lo + hi) / 2
        up = -(1.0 + 2.5 + 0.5) * S
    return (c, p1[1] + up) if horiz else (p1[0] - up, c)


class _Draw:
    def __init__(self, model, sheet, S, ox, oy):
        self.m, self.sh, self.S, self.ox, self.oy = model, sheet, S, ox, oy

    def P(self, p):
        return (self.ox + p[0] / self.S, self.oy + p[1] / self.S)

    def PL(self, pts):
        return [self.P(p) for p in pts]

    # -------- zdi a šrafy
    def walls(self):
        sh = self.sh
        for mat, loops in (self.m.get("walls") or {}).items():
            loops = [self.PL(lp) for lp in loops if len(lp) >= 3]
            if not loops:
                continue
            if mat in WALL_PATTERN:
                _pattern(sh, loops, WALL_PATTERN[mat])
            for lp in loops:
                sh.line(lp, "ZDIVO_PRICKY" if mat == "partition" else "ZDIVO_NOSNE", closed=True)
        for dw in self.m.get("diag_walls") or []:
            lp = self.PL(dw["pts"])
            if dw.get("material") in WALL_PATTERN:
                _pattern(sh, [lp], WALL_PATTERN[dw["material"]])
            sh.line(lp, "ZDIVO_PRICKY" if dw.get("material") == "partition" else "ZDIVO_NOSNE", closed=True)

    def region_hatches(self):
        for hr in self.m.get("hatches") or []:
            if len(hr.get("poly") or []) < 3:
                continue
            ring = [self.PL(hr["poly"])]
            pat = hr.get("pattern") or "other"
            sp = (hr.get("spacing") or 1.5 * self.S) / self.S
            ang = 45.0 if hr.get("angle") is None else float(hr["angle"])
            if pat in ("brick", "block"):
                _pattern(self.sh, ring, ([(ang, sp, None, 0)], None))
            elif pat == "reinforced_concrete":
                _pattern(self.sh, ring, ([(ang, sp, None, 0)], 0.9))
            elif pat in REGION_PATTERN:
                _pattern(self.sh, ring, REGION_PATTERN[pat])
            else:                                                     # other / neznámý vzor → křížová šrafa
                _pattern(self.sh, ring, ([(ang, sp, None, 0), (ang + 90, sp, None, 0)], None))

    # -------- otvory
    def openings(self):
        sh, S = self.sh, self.S
        for op in self.m.get("openings") or []:
            x0, y0, x1, y1 = op["rect"]
            horiz = op.get("wall_o") == "h"
            a, b = self.P((x0, y0)), self.P((x1, y1))
            rect = [(a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1])]
            sh.fill([rect], "OKNA", gray=1.0)                      # otvor přeruší obrys a šrafu zdi
            kind = op.get("kind")
            lay = "DVERE" if kind in ("door", "double_door", "gate") else "OKNA"
            # ostění (čela zdi v otvoru) patří k obrysu zdi
            wl = "ZDIVO_NOSNE"
            if horiz:
                sh.line([rect[0], rect[3]], wl)
                sh.line([rect[1], rect[2]], wl)
            else:
                sh.line([rect[0], rect[1]], wl)
                sh.line([rect[3], rect[2]], wl)
            if kind == "window":
                for f in (0.0, 1.0, 0.4, 0.6):                       # blok OKNO: líce rámu + dvojitá čára skla
                    if horiz:
                        y = a[1] + (b[1] - a[1]) * f
                        sh.line([(a[0], y), (b[0], y)], lay)
                    else:
                        x = a[0] + (b[0] - a[0]) * f
                        sh.line([(x, a[1]), (x, b[1])], lay)
                if op.get("label"):
                    off = 2.5
                    p = ((a[0] + b[0]) / 2, b[1] + off) if horiz else (b[0] + off, (a[1] + b[1]) / 2)
                    sh.text(op["label"], p, 2.5, lay, 0 if horiz else 90, "bc")
            elif lay == "DVERE":
                self._door(op, x0, y0, x1, y1, horiz)
            elif op.get("label"):
                sh.text(op["label"], ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), 2.5, "OKNA", 0 if horiz else 90)

    def _door(self, op, x0, y0, x1, y1, horiz):
        """dveře: křídlo + oblouk otevírání (stejná volba pantu a strany jako dxfout._openings)"""
        sh = self.sh
        width = (x1 - x0) if horiz else (y1 - y0)
        hinge, swing = op.get("hinge"), op.get("swing")
        if hinge is None or swing is None:
            hinge = (x0, y1) if horiz else (x1, y0)
            swing = (x0, y1 + width) if horiz else (x1 + width, y0)
        if horiz:
            hx = x0 if abs(hinge[0] - x0) <= abs(hinge[0] - x1) else x1
            side = 1 if swing[1] > (y0 + y1) / 2 else -1
            hy = y1 if side > 0 else y0
            ox = x1 if hx == x0 else x0
            a_leaf, a_jamb = (90 if side > 0 else 270), (0 if ox > hx else 180)
        else:
            hy = y0 if abs(hinge[1] - y0) <= abs(hinge[1] - y1) else y1
            side = 1 if swing[0] > (x0 + x1) / 2 else -1
            hx = x1 if side > 0 else x0
            oy = y1 if hy == y0 else y0
            a_leaf, a_jamb = (0 if side > 0 else 180), (90 if oy > hy else 270)
        c = self.P((hx, hy))
        r = width / self.S
        sh.line([c, (c[0] + r * math.cos(math.radians(a_leaf)), c[1] + r * math.sin(math.radians(a_leaf)))], "DVERE")
        sh.arc(c, r, a_jamb, a_leaf, "DVERE")
        if op.get("label"):
            off = 2.0
            a, b = self.P((x0, y0)), self.P((x1, y1))
            p = (((a[0] + b[0]) / 2, (a[1] - off) if side > 0 else (b[1] + off)) if horiz
                 else ((a[0] - off) if side > 0 else (b[0] + off), (a[1] + b[1]) / 2))
            sh.text(op["label"], p, 2.5, "DVERE", 0 if horiz else 90)

    # -------- kóty
    def _anchors(self):
        """body kresby, ke kterým vedou pomocné čáry kót (AutoCAD je hledá na nakreslené kresbě – vk:kota „hledat“)"""
        pts = []
        for loops in (self.m.get("walls") or {}).values():
            for lp in loops:
                pts += [tuple(p) for p in lp]
        for dw in self.m.get("diag_walls") or []:
            pts += [tuple(p) for p in dw["pts"]]
        for o in self.m.get("openings") or []:
            x0, y0, x1, y1 = o["rect"]
            pts += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for ln in self.m.get("lines") or []:
            pts += [tuple(ln["p1"]), tuple(ln["p2"])]
        for s in self.m.get("symbols") or []:
            x0, y0, x1, y1 = s["box"]
            pts += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for ax in self.m.get("axes") or []:
            pts += [tuple(ax["p1"]), tuple(ax["p2"])]
        return pts

    def dims(self):
        sh, S = self.sh, self.S
        dims = self.m.get("dims") or []
        lin = [d for d in dims if d.get("type") == "linear" and d.get("angle") in (0, 90)]
        anchors = self._anchors()
        done = set()
        tol = 0.6 * S
        for d in dims:
            txt = str(d.get("override") or d.get("text") or "")
            if d.get("type") == "linear" and d.get("angle") in (0, 90):
                horiz = d["angle"] == 0
                base = d.get("base") or d["p1"]
                L = base[1] if horiz else base[0]
                a, b = (d["p1"][0], d["p2"][0]) if horiz else (d["p1"][1], d["p2"][1])
                ends = [(a, L) if horiz else (L, a), (b, L) if horiz else (L, b)]
                sh.line(self.PL(ends), "KOTY")
                for e in ends:
                    self._tick(self.P(e), horiz)
                    key = (round(e[0] / tol), round(e[1] / tol), horiz)
                    if key not in done:
                        done.add(key)
                        self._ext(e, horiz, L, anchors, tol)
                # text: nad kótovací čarou uprostřed, u krátké kóty mimo (jako DXF)
                line = d["p1"][1] if horiz else d["p1"][0]
                lo, hi = min(a, b), max(a, b)
                same = [e for e in lin if e is not d and e["angle"] == d["angle"] and abs((e["p1"][1] if horiz else e["p1"][0]) - line) < 0.5 * S]
                rng = lambda e: (min(e["p1"][0], e["p2"][0]), max(e["p1"][0], e["p2"][0])) if horiz else (min(e["p1"][1], e["p2"][1]), max(e["p1"][1], e["p2"][1]))  # noqa: E731
                prev_end = next((e for e in same if abs(rng(e)[1] - lo) < 0.5 * S), None)
                next_start = next((e for e in same if abs(rng(e)[0] - hi) < 0.5 * S), None)
                loc = _dim_text_pos(d, S, prev_end, next_start)
                if loc is not None:
                    sh.text(txt, self.P(loc), 2.5, "KOTY", 0 if horiz else 90, "mc")
                else:
                    mid = self.P(((a + b) / 2, L) if horiz else (L, (a + b) / 2))
                    sh.text(txt, (mid[0], mid[1] + 1.0) if horiz else (mid[0] - 1.0, mid[1]), 2.5, "KOTY", 0 if horiz else 90, "bc")
            else:
                p1, p2 = self.P(d["p1"]), self.P(d["p2"])
                L_ = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if L_ < 1e-6:
                    continue
                sh.line([p1, p2], "KOTY")
                ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
                for e in (p1, p2):
                    self._tick(e, None, ang)
                rot = ang + 180 if (ang > 90 or ang <= -90) else ang
                nx, ny = -math.sin(math.radians(rot)), math.cos(math.radians(rot))
                sh.text(txt, ((p1[0] + p2[0]) / 2 + nx, (p1[1] + p2[1]) / 2 + ny), 2.5, "KOTY", rot, "bc")

    def _tick(self, c, horiz, ang=None):
        """hraniční značka: šikmá čárka 45° doprava, 1,5 mm (pravidla bod 4.1, styl KOTY – ARCHTICK)"""
        a = (0.0 if horiz else 90.0) if ang is None else ang
        t = math.radians(a + 45)
        h = 0.75 * math.sqrt(2)
        self.sh.line([(c[0] - h * math.cos(t), c[1] - h * math.sin(t)), (c[0] + h * math.cos(t), c[1] + h * math.sin(t))], "KOTY", lw=TICK_LW)

    def _ext(self, e, horiz, L, anchors, tol):
        """pomocná čára od nejbližšího bodu kresby (odsazení 1,5 mm) přes kótovací čáru (přesah 2,5 mm)"""
        S = self.S
        k = 0 if horiz else 1                    # souřadnice podél kóty
        best = None
        for p in anchors:
            if abs(p[k] - e[k]) <= tol:
                dist = p[1 - k] - L
                if abs(dist) > 2.0 * S and (best is None or abs(dist) < abs(best)):
                    best = dist
        if best is None or abs(best) > 120 * S:
            lo, hi = L - 1.5 * S, L + 1.5 * S                    # bez kresby: krátká čárka přes kótovací čáru
        else:
            sgn = 1 if best > 0 else -1
            start = L + best - sgn * 1.5 * S
            end = L - sgn * 2.5 * S
            lo, hi = start, end
        if horiz:
            self.sh.line([self.P((e[0], lo)), self.P((e[0], hi))], "KOTY")
        else:
            self.sh.line([self.P((lo, e[1])), self.P((hi, e[1]))], "KOTY")

    # -------- osy, značky, výškové kóty, texty
    def axes(self):
        S = self.S
        for ax in self.m.get("axes") or []:
            p1, p2, bb, r = list(ax["p1"]), list(ax["p2"]), ax.get("bubble"), ax.get("r") or 5 * S
            if bb is not None:
                k = 0 if ax.get("o") == "h" else 1
                if bb[k] >= p2[k]:
                    p2[k] = bb[k] - r
                elif bb[k] <= p1[k]:
                    p1[k] = bb[k] + r
            self.sh.line([self.P(p1), self.P(p2)], "OSY")
            if bb is not None:
                self.sh.circle(self.P(bb), r / S, "OSY_ZNACKY")
                if ax.get("label"):
                    self.sh.text(ax["label"], self.P(bb), 5.0, "OSY_ZNACKY")

    def marks(self):
        sh = self.sh
        for mk in self.m.get("marks") or []:
            x, y = self.P(mk["p"])
            h = 3.5
            tw = max(1, len(mk.get("text") or "")) * h * 0.9
            fr = mk.get("frame") or "none"
            edge = lambda tx, ty: (x, y)   # noqa: E731
            if fr == "circle":
                r = max(tw / 2 + 1.0, 4.0)
                sh.circle((x, y), r, "OZNACENI")
                edge = lambda tx, ty, r=r: (x + (tx - x) * r / max(1e-9, math.hypot(tx - x, ty - y)), y + (ty - y) * r / max(1e-9, math.hypot(tx - x, ty - y)))  # noqa: E731
            elif fr in ("rectangle", "rect", "hexagon", "triangle", "other"):
                hw, hh = tw / 2 + 1.5, h / 2 + 1.5
                sh.line([(x - hw, y - hh), (x + hw, y - hh), (x + hw, y + hh), (x - hw, y + hh)], "OZNACENI", closed=True)

                def edge(tx, ty, hw=hw, hh=hh):
                    dx, dy = tx - x, ty - y
                    f = min(hw / max(1e-9, abs(dx)), hh / max(1e-9, abs(dy)))
                    return (x + dx * f, y + dy * f)
            sh.text(mk.get("text"), (x, y), h, "OZNACENI")
            if mk.get("leader"):
                lx, ly = self.P(mk["leader"])
                sh.line([edge(lx, ly), (lx, ly)], "OZNACENI")

    def levels(self):
        for lv in self.m.get("levels") or []:
            x, y = self.P(lv["p"])
            hw, hh = 1.4, 2.4                        # blok VYSKOVA_KOTA v mm papíru
            self.sh.line([(x - hw, y + hh), (x, y), (x + hw, y + hh)], "KOTY_VYSKOVE", closed=True)
            self.sh.line([(x + hw, y + hh), (x + 11, y + hh)], "KOTY_VYSKOVE")
            self.sh.text(lv.get("text"), (x + 5.5, y + hh + 0.8), 2.5, "KOTY_VYSKOVE", 0, "bc")

    def insulation(self):
        S = self.S
        for ins in self.m.get("insulation") or []:
            pts, kind = ins.get("pts") or [], ins.get("kind")
            if len(pts) < 2:
                continue
            if kind == "thermal":
                zz = []
                t = max(ins.get("thickness") or 0.0, 0.5 * S)
                for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                    L = math.hypot(x1 - x0, y1 - y0)
                    if L < 1e-6:
                        continue
                    ux, uy = (x1 - x0) / L, (y1 - y0) / L
                    n = max(2, int(L / (t * 0.5)))
                    for k in range(n + 1):
                        s_ = L * k / n
                        side = (t / 2) * (1 if k % 2 else -1)
                        zz.append((x0 + ux * s_ - uy * side, y0 + uy * s_ + ux * side))
                self.sh.line(self.PL(zz), "IZOLACE_TEPELNA")
                lay = "IZOLACE_TEPELNA"
            else:
                lay = "IZOLACE_HYDRO" if kind in ("waterproofing", "vapor") else "IZOLACE_TEPELNA"
                self.sh.line(self.PL(pts), lay, dash=DASH["DASHDOT"] if kind == "vapor" else None)
            if ins.get("label"):
                (x0, y0), (x1, y1) = pts[0], pts[-1]
                rot = math.degrees(math.atan2(y1 - y0, x1 - x0))
                if rot > 90 or rot < -90:
                    rot += 180
                self.sh.text(ins["label"], self.P(((x0 + x1) / 2, (y0 + y1) / 2)), 1.8, lay, rot % 360)

    def texts(self, stamp=None):
        sh, S = self.sh, self.S
        self.skipped = 0
        for t in self.m.get("texts") or []:
            if stamp and t.get("category") == "title_block":
                x, y = self.P(t["p"])
                if stamp[0] - 2 <= x <= stamp[2] + 2 and stamp[1] - 2 <= y <= stamp[3] + 2:
                    self.skipped += 1                    # původní razítko z papíru pod naším razítkem – údaje jsou v něm
                    continue
            sh.text(t.get("text"), self.P(t["p"]), (t.get("h") or 2.5 * S) / S, "TEXT", t.get("rot") or 0)
        for nt in self.m.get("notes") or []:
            h = (nt.get("h") or 2.5 * S) / S
            w = (nt.get("w") or 0) / S
            x, y = self.P(nt["p"])
            for k, ln in enumerate(_wrap(nt.get("text") or "", h, w)):
                sh.text(ln, (x, y - h - k * h * 1.6), h, "TEXT", 0, "l")
        for r in self.m.get("rooms") or []:
            x, y = self.P(r["p"])
            lines = [r.get("number"), r.get("name")]
            if r.get("area_written"):
                lines.append(f"{r['area_written']:.2f} m²".replace(".", ","))
            elif r.get("area_calc"):
                lines.append(f"{r['area_calc']:.2f} m²".replace(".", ","))
            if r.get("floor"):
                lines.append(r["floor"])
            lines = [str(v) for v in lines if v]
            hgt = 3.5
            for k, ln in enumerate(lines):
                sh.text(ln, (x, y + (len(lines) / 2 - k - 0.5) * hgt * 1.6), hgt if k < 2 else 2.5, "MISTNOSTI")

    def lines(self):
        for ln in self.m.get("lines") or []:
            self.sh.line([self.P(ln["p1"]), self.P(ln["p2"])], LINE_LAYER.get(ln.get("kind"), "HRANY_POHLED"))
        for st in self.m.get("stairs") or []:
            for a, b in st.get("lines") or []:
                self.sh.line([self.P(a), self.P(b)], "SCHODY")
        for sy in self.m.get("symbols") or []:
            x0, y0, x1, y1 = sy["box"]
            lay = "OTVORY_PROSTUPY" if sy.get("kind") in ("penetration", "shaft") else "SYMBOLY"
            self.sh.line(self.PL([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), lay, closed=True)
            lab = sy.get("label") or SYMBOL_CZ.get(sy.get("kind"), "")
            if lab:
                self.sh.text(lab, self.P(((x0 + x1) / 2, (y0 + y1) / 2)), 2.5, lay)

    def legend(self, ext):
        """legenda materiálů – jen šrafované materiály zdí (jako DXF), vpravo od kresby"""
        mats = [m for m, lps in (self.m.get("walls") or {}).items() if lps and m != "unknown"]
        if not mats:
            return
        sh = self.sh
        lx, ly = self.P((ext[2] + 5 * self.S, ext[3] - 5 * self.S))
        sh.text("LEGENDA MATERIÁLŮ", (lx, ly), 3.5, "LEGENDA", 0, "ml")
        for k, mat in enumerate(mats):
            y = ly - (k + 1) * 9
            box = [(lx, y - 3), (lx + 12, y - 3), (lx + 12, y + 3), (lx, y + 3)]
            if mat in WALL_PATTERN:
                _pattern(sh, [box], WALL_PATTERN[mat], "LEGENDA")
            sh.line(box, "LEGENDA", closed=True)
            sh.text(MAT_CZ.get(mat, mat), (lx + 16, y), 2.5, "LEGENDA", 0, "ml")

    def kontrola(self, model):
        """jen náhled (netiskne se): nečitelná místa a nepotvrzené nejistoty"""
        sh, S = self.sh, self.S
        for u in model.get("unreadable") or []:
            x0, y0, x1, y1 = u["box"]
            sh.line(self.PL([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), "KONTROLA", closed=True)
            sh.text("NEČITELNÉ: " + (u.get("what") or ""), self.P(((x0 + x1) / 2, y1)), 2.5, "KONTROLA", 0, "bc")
        A = model.get("px_affine")
        n = 0
        for u in model.get("uncertain") or []:
            if u.get("confirmed") or u.get("level") != "warn" or u.get("x") is None or not A:
                continue
            n += 1
            p = self.P((A["x0"] + A["kx"] * u["x"], A["y0"] + A["ky"] * u["y"]))
            sh.circle(p, 4.0, "KONTROLA")
            sh.text(f"!{n}", (p[0] + 5, p[1] + 3), 2.5, "KONTROLA", 0, "l")


def _wrap(text, h, w):
    out = []
    for para in str(text).split("\n"):
        if w <= 0:
            out.append(para)
            continue
        cur = ""
        for word in para.split(" "):
            t = (cur + " " + word).strip()
            if cur and text_width(t, h) > w:
                out.append(cur)
                cur = word
            else:
                cur = t
        out.append(cur)
    return out


def _choose_sheet(dw, dh, fmt=None):
    """nejmenší ISO formát, do jehož okna pro kresbu (rámeček s vazbou: −35 × −20 mm) se kresba v měřítku vejde"""
    portrait = dh > dw * 1.15
    fits = lambda W, H: dw <= W - WIN_L - WIN_O and dh <= H - 2 * WIN_O   # noqa: E731
    cand = [(n, *((H, W) if portrait else (W, H))) for n, W, H in SHEETS]
    if fmt:
        n, W, H = next((c for c in cand if c[0] == fmt), cand[1])
        return n, W, H, fits(W, H)
    for n, W, H in cand:
        if fits(W, H):
            return n, W, H, True
    n, W, H = cand[-1]
    return n, W, H, False


def compose(model: dict, name: str = "vykres", fmt: str | None = None, kontrola: bool = False) -> tuple[Sheet, dict]:
    """model výkresu → list (seznam prvků na papíře) + informace o rozvržení"""
    S = float(model.get("scale_den") or 100)
    sheet_mm = model.get("sheet") or {}
    ext = _extents(model, S) or [0, 0, float(sheet_mm.get("w") or 42000), float(sheet_mm.get("h") or 29700)]
    mats = [m for m, lps in (model.get("walls") or {}).items() if lps and m != "unknown"]
    ext_l = list(ext)
    if mats:                                                     # legenda vpravo od kresby
        ext_l[2] = ext[2] + 5 * S + 16 * S + max(len(MAT_CZ.get(m, m)) for m in mats) * 2.0 * S + 5 * S
    dw, dh = (ext_l[2] - ext_l[0]) / S, (ext_l[3] - ext_l[1]) / S
    fname, W, H, fits = _choose_sheet(dw, dh, fmt)
    sh = Sheet(W, H, fname)
    dr = model.get("drawing") or {}
    tb = model.get("title_block") or {}
    n_unc = _unconfirmed(model)
    src = "překresleno z ručního výkresu (appka)"
    if n_unc:
        src += f" – NEPOTVRZENO {n_unc} míst"
    pole = [("Akce", tb.get("project") or ""), ("Výkres", dr.get("title") or name), ("Měřítko", f"1:{S:.0f}"),
            ("Datum", tb.get("date") or ""), ("Č. výkresu", tb.get("drawing_number") or "")]
    pole += [(lab, str(tb[k])) for k, lab in TB_EXTRA if tb.get(k)]
    pole += [(f"Pozn. {i + 1}" if len(tb.get("other") or []) > 1 else "Pozn.", str(o)) for i, o in enumerate((tb.get("other") or [])[:4]) if o]
    pole.append(("Zdroj", src))
    stamp_h = STAMP_ROW * len(pole)
    stamp = (W - FRAME_O - STAMP_W, FRAME_O, W - FRAME_O, FRAME_O + stamp_h)
    # okno pro kresbu; nad razítkem, když se tam vejde
    wx0, wy0, wx1, wy1 = WIN_L, WIN_O, W - WIN_O, H - WIN_O
    above = wy0 + stamp_h + 3
    if dh <= wy1 - above:
        wy0 = above
    ox = (wx0 + wx1) / 2 - (ext_l[0] + ext_l[2]) / 2 / S
    oy = (wy0 + wy1) / 2 - (ext_l[1] + ext_l[3]) / 2 / S
    d = _Draw(model, sh, S, ox, oy)
    sh.clip((WIN_L, WIN_O, W - WIN_O, H - WIN_O))
    d.region_hatches()
    d.walls()
    d.openings()
    d.insulation()
    d.lines()
    d.dims()
    d.axes()
    d.marks()
    d.levels()
    d.texts(stamp)
    d.legend(ext)
    if kontrola:
        d.kontrola(model)
    sh.unclip()
    # rámeček a razítko (vk:razitko)
    sh.line([(FRAME_L, FRAME_O), (W - FRAME_O, FRAME_O), (W - FRAME_O, H - FRAME_O), (FRAME_L, H - FRAME_O)], "RAZITKO", closed=True)
    x0, y0 = W - FRAME_O - STAMP_W, FRAME_O
    sh.line([(x0, y0), (x0 + STAMP_W, y0), (x0 + STAMP_W, y0 + stamp_h), (x0, y0 + stamp_h)], "RAZITKO", closed=True)
    y = y0 + stamp_h
    for lab, val in pole:
        y -= STAMP_ROW
        sh.line([(x0, y), (x0 + STAMP_W, y)], "RAZITKO")
        sh.text(lab, (x0 + 2, y + 2), 1.8, "RAZITKO", 0, "l")
        v = str(val)
        while v and text_width(v, 2.5) > STAMP_W - STAMP_LAB - 3:
            v = v[:-2] + "…"
        sh.text(v, (x0 + STAMP_LAB + 2, y + 1.7), 2.5, "RAZITKO", 0, "l")
    sh.line([(x0 + STAMP_LAB, y0), (x0 + STAMP_LAB, y0 + stamp_h)], "RAZITKO")
    info = {"format": fname, "size_mm": [W, H], "scale": f"1:{S:.0f}", "fits": fits, "drawing_mm": [round(dw, 1), round(dh, 1)],
            "unconfirmed": n_unc, "stamp_rows": len(pole), "title_texts_in_stamp": d.skipped, "ops": len(sh.ops), "layers": sh.layers()}
    if not fits:
        info["warning"] = f"Výkres {dw:.0f}×{dh:.0f} mm se v měřítku 1:{S:.0f} nevejde na {fname} – okraje jsou oříznuté."
    return sh, info


# ---------------------------------------------------------------- PDF
def _n(v):
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class _Enc:
    """kódování písma Type3: každý použitý znak dostane kód 1–255 (jen použité znaky se do PDF vloží)"""

    def __init__(self):
        self.codes = {}

    def code(self, ch):
        if ch not in self.codes:
            if len(self.codes) >= 254:
                ch = "?"
                if ch in self.codes:
                    return self.codes[ch]
            c = len(self.codes) + 1
            if c in (40, 41, 92):                       # ( ) \ přeskočit – kratší řetězce bez escapování
                self.codes[f"_skip{c}"] = c
                c = len(self.codes) + 1
            self.codes[ch] = c
        return self.codes[ch]

    def string(self, s):
        return "<" + "".join("%02X" % self.code(ch) for ch in s) + ">"

    def used(self):
        return sorted(((c, ch) for ch, c in self.codes.items() if not ch.startswith("_skip")), key=lambda x: x[0])


def _pdf_str(s):
    """textový řetězec PDF (metadata) v UTF-16BE"""
    return "<FEFF" + str(s).encode("utf-16-be").hex().upper() + ">"


def _align(s, h, align):
    w = text_width(s, h)
    dx = {"mc": -w / 2, "bc": -w / 2, "l": 0.0, "ml": 0.0}.get(align, -w / 2)
    dy = {"mc": -h / 2, "ml": -h / 2}.get(align, 0.0)
    return dx, dy


def _charproc(ch):
    g = _glyphs()[ch]
    pts = [(a[i], a[i + 1]) for _, a in _path(ch) for i in range(0, len(a), 2)]
    bb = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else (0, 0, 0, 0)
    ops, last = [], (0, 0)
    for op, a in _path(ch):
        if op == "M":
            ops.append(f"{a[0]} {a[1]} m")
            last = (a[0], a[1])
        elif op == "L":
            ops.append(f"{a[0]} {a[1]} l")
            last = (a[0], a[1])
        elif op == "Q":                                 # kvadratická → kubická Bézierova křivka
            (x0, y0), (cx, cy), (x1, y1) = last, (a[0], a[1]), (a[2], a[3])
            ops.append(f"{_n(x0 + 2 * (cx - x0) / 3)} {_n(y0 + 2 * (cy - y0) / 3)} {_n(x1 + 2 * (cx - x1) / 3)} {_n(y1 + 2 * (cy - y1) / 3)} {x1} {y1} c")
            last = (x1, y1)
        elif op == "C":
            ops.append(" ".join(str(v) for v in a) + " c")
            last = (a[4], a[5])
        elif op == "Z":
            ops.append("h")
    body = f"{g[0]} 0 {bb[0]} {bb[1]} {bb[2]} {bb[3]} d1\n" + (" ".join(ops) + " f" if ops else "")
    return body, g[0], bb


def _tounicode(used):
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def", "/CMapName /Adobe-Identity-UCS def",
             "/CMapType 2 def", "1 begincodespacerange", "<00> <FF>", "endcodespacerange", f"{len(used)} beginbfchar"]
    lines += [f"<{c:02X}> <{ch.encode('utf-16-be').hex().upper()}>" for c, ch in used]
    lines += ["endbfchar", "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(lines).encode("ascii")


def _stream(data: bytes, compress=True, extra=""):
    if compress:
        data = zlib.compress(data, 6)
        return f"<< /Length {len(data)} /Filter /FlateDecode{extra} >>\nstream\n".encode() + data + b"\nendstream"
    return f"<< /Length {len(data)}{extra} >>\nstream\n".encode() + data + b"\nendstream"


def to_pdf(sh: Sheet, title: str = "výkres", compress: bool = True) -> bytes:
    """list → PDF 1.4 (jedna strana o rozměru listu, souřadnice v mm přes matici cm, písmo Type3 z pismo.py)"""
    enc = _Enc()
    c = [f"{_n(PT)} 0 0 {_n(PT)} 0 0 cm", "1 j 0 J 0 G 0 g"]
    state = {"lw": None, "dash": None}

    def pen(layer, lw=None, dash=None):
        w = lw if lw is not None else LW.get(layer, 0.25)
        dsh = dash if dash is not None else DASH.get(LTYPE.get(layer, ""))
        if w != state["lw"]:
            c.append(f"{_n(w)} w")
            state["lw"] = w
        key = tuple(dsh) if dsh else None
        if key != state["dash"]:
            c.append(("[" + " ".join(_n(v) for v in dsh) + "] 0 d") if dsh else "[] 0 d")
            state["dash"] = key

    for op in sh.ops:
        k = op[0]
        if k == "C":
            x0, y0, x1, y1 = op[1]
            c.append(f"q {_n(x0)} {_n(y0)} {_n(x1 - x0)} {_n(y1 - y0)} re W n")
            state.update(lw=None, dash=None)
        elif k == "U":
            c.append("Q")
            state.update(lw=None, dash=None)
        elif op[2 if k != "T" else 7] in NOPLOT:
            continue
        elif k == "L":
            _, pts, layer, closed, lw, dash = op
            pen(layer, lw, dash)
            c.append(f"{_n(pts[0][0])} {_n(pts[0][1])} m " + " ".join(f"{_n(x)} {_n(y)} l" for x, y in pts[1:]) + (" h S" if closed else " S"))
        elif k == "S":
            _, segs, layer, lw, dash = op
            pen(layer, lw, dash)
            for i in range(0, len(segs), 200):
                c.append(" ".join(f"{_n(a[0])} {_n(a[1])} m {_n(b[0])} {_n(b[1])} l" for a, b in segs[i:i + 200]) + " S")
        elif k == "F":
            _, rings, layer, gray = op
            c.append(f"{_n(gray)} g " + " ".join(f"{_n(r[0][0])} {_n(r[0][1])} m " + " ".join(f"{_n(x)} {_n(y)} l" for x, y in r[1:]) + " h"
                                             for r in rings) + " f* 0 g")
        elif k == "D":
            _, pts, layer, r = op
            for i in range(0, len(pts), 400):
                c.append(" ".join(f"{_n(x - r)} {_n(y - r)} {_n(2 * r)} {_n(2 * r)} re" for x, y in pts[i:i + 400]) + " f")
        elif k == "T":
            _, s, x, y, h, rot, align, layer = op
            s = _norm(s)
            dx, dy = _align(s, h, align)
            ca, sa = math.cos(math.radians(rot)), math.sin(math.radians(rot))
            tx, ty = x + dx * ca - dy * sa, y + dx * sa + dy * ca
            c.append(f"BT /F1 {_n(h / _cap())} Tf {_n(ca)} {_n(sa)} {_n(-sa)} {_n(ca)} {_n(tx)} {_n(ty)} Tm {enc.string(s)} Tj ET")
    content = ("\n".join(c) + "\n").encode("latin-1")
    used = enc.used() or [(1, " ")]
    W, H = sh.w * PT, sh.h * PT
    # objekty: 1 katalog, 2 strany, 3 strana, 4 obsah, 5 písmo, 6 ToUnicode, 7 Info, 8+ glyfy
    procs, widths, bbs = {}, {}, []
    for code, ch in used:
        body, w, bb = _charproc(ch)
        procs[code] = body.encode("ascii")
        widths[code] = w
        bbs.append(bb)
    fc, lc = used[0][0], used[-1][0]
    fbb = (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs))
    first_glyph = 8
    gobj = {code: first_glyph + i for i, (code, _) in enumerate(used)}
    diffs = "[" + " ".join(f"{code} /g{code}" for code, _ in used) + "]"
    charprocs = "<< " + " ".join(f"/g{code} {gobj[code]} 0 R" for code, _ in used) + " >>"
    wl = " ".join(str(widths.get(cd, 0)) for cd in range(fc, lc + 1))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(W)} {_n(H)}] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>").encode(),
        _stream(content, compress),
        (f"<< /Type /Font /Subtype /Type3 /Name /F1 /FontBBox [{fbb[0]} {fbb[1]} {fbb[2]} {fbb[3]}] /FontMatrix [0.001 0 0 0.001 0 0] "
         f"/CharProcs {charprocs} /Encoding << /Type /Encoding /Differences {diffs} >> /FirstChar {fc} /LastChar {lc} "
         f"/Widths [{wl}] /ToUnicode 6 0 R /Resources << >> >>").encode(),
        _stream(_tounicode(used), compress),
        (f"<< /Title {_pdf_str(title)} /Producer {_pdf_str('Digitalizace výkresů – pdfout.py (písmo VykresySans z DejaVu Sans)')} "
         f"/CreationDate (D:{time.strftime('%Y%m%d%H%M%S')}) >>").encode(),
    ] + [_stream(procs[code], compress) for code, _ in used]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, ob in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + ob + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 7 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def image_pdf(data: bytes, filt: str, w: int, h: int, page_mm, title: str = "sken", gray: bool = True) -> bytes:
    """
    Jednostránkové PDF 1.4 s jedním obrázkem přes celou stranu o rozměru page_mm (sken 1:1, zápis 46).
      data + filt: 'png' = spojená data IDAT z 8bit šedého PNG (zlib s prediktory PNG – PDF je umí přímo, /Predictor 15);
                   'dct' = celý soubor JPEG.
    Rozlišení obrázku v PDF = w / (page_mm[0] / 25,4) DPI – tisk „Skutečná velikost“ dá list 1:1.
    """
    if filt not in ("png", "dct"):
        raise ValueError(f"Neznámý filtr obrázku {filt}")
    W, H = float(page_mm[0]) * PT, float(page_mm[1]) * PT
    cs = "/DeviceGray" if gray else "/DeviceRGB"
    f = (f"/FlateDecode /DecodeParms << /Predictor 15 /Colors {1 if gray else 3} /BitsPerComponent 8 /Columns {int(w)} >>"
         if filt == "png" else "/DCTDecode")
    content = f"q {_n(W)} 0 0 {_n(H)} 0 0 cm /Im1 Do Q\n".encode("ascii")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(W)} {_n(H)}] /Resources << /XObject << /Im1 5 0 R >> >> /Contents 4 0 R >>").encode(),
        _stream(content, True),
        f"<< /Type /XObject /Subtype /Image /Width {int(w)} /Height {int(h)} /ColorSpace {cs} /BitsPerComponent 8 /Filter {f} /Length {len(data)} >>\nstream\n".encode()
        + data + b"\nendstream",
        (f"<< /Title {_pdf_str(title)} /Producer {_pdf_str('Digitalizace výkresů – sken 1:1 (pdfout.image_pdf)')} "
         f"/CreationDate (D:{time.strftime('%Y%m%d%H%M%S')}) >>").encode(),
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, ob in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + ob + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)



# ---------------------------------------------------------------- PNG náhled (OpenCV)
def to_png(sh: Sheet, dpi: float = 100.0, kontrola: bool = False):
    """list → obrázek (numpy, šedý; s kontrola=True barevný BGR). Vrací (obrázek, bajty PNG)."""
    import cv2
    import numpy as np

    k = dpi / 25.4
    Wp, Hp = int(round(sh.w * k)), int(round(sh.h * k))
    img = np.full((Hp, Wp, 3), 255, np.uint8)
    SH = 4
    F = 1 << SH

    def px(p):
        return (int(round(p[0] * k * F)), int(round((sh.h - p[1]) * k * F)))

    def thick(layer, lw):
        w = lw if lw is not None else LW.get(layer, 0.25)
        return max(1, int(round(w * k)))

    def dashed(pts, pattern):
        segs, pat_i, left, on = [], 0, pattern[0], True
        for a, b in zip(pts, pts[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            pos = 0.0
            while pos < L - 1e-9:
                step = min(left, L - pos)
                if on:
                    t0, t1 = pos / L, (pos + step) / L
                    segs.append(((a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0), (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)))
                pos += step
                left -= step
                if left <= 1e-9:
                    pat_i = (pat_i + 1) % len(pattern)
                    left, on = pattern[pat_i], not on
        return segs

    clip = base = None
    for op in sh.ops:
        kd = op[0]
        if kd == "C":
            clip, base = op[1], img.copy()
            continue
        if kd == "U":
            if clip is not None:                       # mimo okno kresby vrátit původní obsah (jako ořez výřezem v DWG)
                x0, y0, x1, y1 = clip
                c0, r0 = max(0, int(x0 * k)), max(0, int((sh.h - y1) * k))
                c1, r1 = int(math.ceil(x1 * k)), int(math.ceil((sh.h - y0) * k))
                keep = img[r0:r1, c0:c1].copy()
                img[:] = base
                img[r0:r1, c0:c1] = keep
            clip = base = None
            continue
        layer = op[7] if kd == "T" else op[2]
        if layer in NOPLOT and not kontrola:
            continue
        col = RED if layer == "KONTROLA" else (0, 0, 0)
        if kd in ("L", "S"):
            if kd == "L":
                _, pts, _, closed, lw, dash = op
                dsh = dash if dash is not None else DASH.get(LTYPE.get(layer, ""))
                pp = pts + [pts[0]] if closed else pts
                if not dsh:
                    cv2.polylines(img, [np.array([px(p) for p in pp], np.int32)], False, col, thick(layer, lw), cv2.LINE_AA, SH)
                    continue
                segs = dashed(pp, dsh)
            else:
                _, segs, _, lw, dash = op
                if dash:
                    segs = [s for a, b in segs for s in dashed([a, b], dash)]
            t = thick(layer, lw)
            for a, b in segs:
                cv2.line(img, px(a), px(b), col, t, cv2.LINE_AA, SH)
        elif kd == "F":
            _, rings, _, gray = op
            g = int(round(255 * gray))
            cv2.fillPoly(img, [np.array([px(p) for p in r], np.int32) for r in rings], (g, g, g), cv2.LINE_AA, SH)
        elif kd == "D":
            _, pts, _, r = op
            rr = max(1, int(round(r * k * F)))
            for p in pts:
                cv2.circle(img, px(p), rr, col, -1, cv2.LINE_AA, SH)
        elif kd == "T":
            _, s, x, y, h, rot, align, _ = op
            polys = _text_polys(s, x, y, h, rot, align, max(2, min(8, int(h * k / 4))))
            if polys:
                cv2.fillPoly(img, [np.array([px(p) for p in r], np.int32) for r in polys], col, cv2.LINE_AA, SH)
    if not kontrola:
        img = img[:, :, 0].copy()
    ok, enc = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    return img, enc.tobytes()


def _text_polys(s, x, y, h, rot, align, steps=4):
    """obrysy znaků textu jako mnohoúhelníky v mm papíru (stejné obrysy jako písmo v PDF)"""
    s = _norm(s)
    dx, dy = _align(s, h, align)
    sc = h / (_cap() * 1000.0)
    ca, sa = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    g = _glyphs()
    out, adv = [], 0.0
    for ch in s:
        for ring in _flat(ch, steps):
            out.append([(x + (dx + adv + u * sc) * ca - (dy + v * sc) * sa, y + (dx + adv + u * sc) * sa + (dy + v * sc) * ca) for u, v in ring])
        adv += g[ch][0] * sc
    return out



# ---------------------------------------------------------------- vstup
def render(model: dict, name: str = "vykres", fmt: str | None = None, pdf: bool = True, png: bool = True,
           dpi: float = 100.0, kontrola: bool = False) -> dict:
    """model → {"pdf": bajty | None, "png": bajty | None, "info": {...}}"""
    t0 = time.time()
    sh, info = compose(model, name, fmt, kontrola=kontrola)
    info["ms_compose"] = int((time.time() - t0) * 1000)
    out = {"pdf": None, "png": None, "info": info}
    if pdf:
        t = time.time()
        out["pdf"] = to_pdf(sh, title=(model.get("drawing") or {}).get("title") or name)
        info["pdf_bytes"] = len(out["pdf"])
        info["ms_pdf"] = int((time.time() - t) * 1000)
    if png:
        t = time.time()
        img, out["png"] = to_png(sh, dpi, kontrola=kontrola)
        info["png"] = {"w": int(img.shape[1]), "h": int(img.shape[0]), "dpi": dpi, "bytes": len(out["png"])}
        info["ms_png"] = int((time.time() - t) * 1000)
    info["ms"] = int((time.time() - t0) * 1000)
    return out
