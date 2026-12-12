"""
Export modelu do DXF (AutoCAD 2013+) pomocí knihovny ezdxf.

- jednotky: milimetry, měřítko 1:1 (model), kóty a texty nastavené pro tisk v měřítku výkresu
- zdivo jako uzavřené obrysy + skutečné šrafy (HATCH) podle materiálu
- skutečné kóty (DIMENSION) s vlastním kótovacím stylem
- okna, dveře (křídlo + oblouk otevírání), místnosti s plochou, schody, symboly
- hladina KONTROLA: co je potřeba zkontrolovat (nečitelné, rozpory v kótách, plochy…)
- hladiny PODKLAD_*: surové čáry ze skenu (vypnuté) a nezařazené čáry
"""
from __future__ import annotations

import io
import math

import ezdxf
from ezdxf.enums import TextEntityAlignment

from . import popisky

LAYERS = [
    # název, barva ACI, typ čáry, tloušťka (1/100 mm), zapnuto
    ("ZDIVO", 7, "Continuous", 50, True),
    ("ZDIVO_SRAFA", 8, "Continuous", 13, True),
    ("OKNA", 4, "Continuous", 18, True),      # pravidla bod 5: okna a dveře tenkou čarou 0,18
    ("DVERE", 30, "Continuous", 18, True),
    ("KOTY", 2, "Continuous", 18, True),
    ("TEXT", 7, "Continuous", 25, True),
    ("MISTNOSTI", 5, "Continuous", 25, True),
    ("MISTNOSTI_OBRYS", 9, "DASHED", 13, True),
    ("SCHODY", 6, "Continuous", 25, True),
    ("SYMBOLY", 6, "Continuous", 18, True),
    ("CARY_OSTATNI", 3, "Continuous", 18, True),
    ("SKRYTE", 8, "DASHED", 18, True),
    ("OSY", 1, "CENTER", 18, True),          # ČSN: tenká čerchovaná s dlouhými čárkami (CENTER), ne krátká DASHDOT
    ("RAZITKO", 8, "Continuous", 25, True),
    ("RAM_LISTU", 9, "Continuous", 13, True),
    ("KONTROLA", 1, "Continuous", 35, True),
    ("PODKLAD_NEZARAZENO", 211, "Continuous", 13, True),
    ("PODKLAD_CARY", 251, "Continuous", 9, False),
    ("SKEN", 7, "Continuous", 13, True),
    # úplná vektorizace kresby ze skenu (vectorize.py + classify.py), názvy podle docs/pravidla-vykresu.md bod 9;
    # tloušťka čáry je změřená u každé entity (1:1 se skenem), na hladině je výchozí hodnota
    ("KRESBA_ZDI", 7, "Continuous", 50, True),
    ("KRESBA_OTVORY", 4, "Continuous", 18, True),
    ("SRAFA_KRESBA", 8, "Continuous", 18, True),
    ("IZOLACE_TEPELNA", 140, "Continuous", 18, True),
    ("IZOLACE_HYDRO", 150, "Continuous", 35, True),
    ("KOTY_KRESBA", 2, "Continuous", 18, True),
    ("OSY_ZNACKY", 1, "Continuous", 25, True),
    ("OSY_KRESBA", 1, "Continuous", 18, True),
    ("OZNACENI", 6, "Continuous", 25, True),
    ("ZDIVO_NOSNE", 7, "Continuous", 70, True),
    ("ZDIVO_PRICKY", 7, "Continuous", 35, True),
    ("SLOUPY", 7, "Continuous", 70, True),
    ("HRANY_SKRYTE", 8, "DASHED", 18, True),
    ("HRANY_NAD", 7, "DASHED", 35, True),
    ("HRANY_POHLED", 3, "Continuous", 18, True),
    ("OTVORY_PROSTUPY", 4, "Continuous", 18, True),
    ("KOTY_VYSKOVE", 7, "Continuous", 18, True),
    ("KRESBA_PLOCHY", 7, "Continuous", 25, True),
    ("KRESBA_NEZARAZENO", 3, "Continuous", 18, True),
    ("TEXT_KRESBA", 8, "Continuous", 18, True),
    ("SRAFA_CIHLA", 8, "Continuous", 13, True),
    ("SRAFA_TVARNICE", 8, "Continuous", 13, True),
    ("SRAFA_KAMEN", 8, "Continuous", 13, True),
    ("SRAFA_BETON", 8, "Continuous", 13, True),
    ("SRAFA_ZELEZOBETON", 8, "Continuous", 13, True),
    ("SRAFA_IZOLACE", 8, "Continuous", 13, True),
    ("SRAFA_ZEMINA", 8, "Continuous", 13, True),
    ("SRAFA_STERK", 8, "Continuous", 13, True),
    ("SRAFA_PISEK", 8, "Continuous", 13, True),
    ("SRAFA_DREVO", 8, "Continuous", 13, True),
    ("SRAFA_OCEL", 8, "Continuous", 13, True),
    ("SRAFA_OSTATNI", 8, "Continuous", 13, True),
    ("KOTY_DOPLNENE", 1, "Continuous", 18, True),
    # druhy výkresů (docs/knowhow/druhy-vykresu/pro-dxf.md); prázdné hladiny nevadí, kresba do nich přijde podle druhu prvku
    ("REZY_ROVINY", 7, "CENTER", 50, True),       # stopa roviny řezu: tlustá čerchovaná + šipky a písmena
    ("TEREN", 7, "Continuous", 50, True),         # rostlý / upravený terén v řezech a pohledech
    ("HRANICE_POZEMKU", 6, "DIVIDE", 35, True),   # situace: čerchovaná se dvěma tečkami
    ("STAV_BOURANE", 40, "DASHED", 35, True),     # bourací práce (na papíře žlutě, čárkovaně nebo křížkováno)
    ("STAV_NOVE", 10, "Continuous", 50, True),    # nové konstrukce ve stavebních úpravách (na papíře červeně)
    ("KROV", 32, "Continuous", 35, True),
    ("VYZTUZ", 1, "Continuous", 50, True),        # pruty výztuže tlustou čarou
    ("TZB_ZTI", 5, "Continuous", 35, True),
    ("TZB_UT", 1, "Continuous", 35, True),
    ("TZB_VZT", 3, "Continuous", 35, True),
    ("TZB_ELEKTRO", 6, "Continuous", 25, True),
    ("TZB_PLYN", 2, "Continuous", 35, True),
    ("SITE", 4, "Continuous", 35, True),          # inženýrské sítě v situaci
]

# materiál → (vzor šrafy, měřítko vzoru na 1:100, úhel)
HATCH = {
    "brick": [("ANSI31", 0.45, 0)],
    "block": [("ANSI32", 0.45, 0)],
    "stone": [("ANSI33", 0.45, 0)],
    "concrete": [("AR-CONC", 0.035, 0)],
    "reinforced_concrete": [("ANSI31", 0.30, 0), ("AR-CONC", 0.035, 0)],
    "partition": [("ANSI31", 0.25, 0)],
    "wood": [("ANSI36", 0.30, 0)],
    "insulation": [("INSUL", 0.2, 0)],
    "unknown": [("ANSI31", 0.45, 0)],
}
MAT_CZ = {"brick": "cihelné zdivo", "block": "tvárnicové zdivo", "stone": "kamenné zdivo", "concrete": "beton",
          "reinforced_concrete": "železobeton", "partition": "příčky", "wood": "dřevo", "insulation": "izolace", "unknown": "neurčeno"}


# ---------------------------------------------------------------- kontrola v AutoCADu (zápis 23)
# hladiny, které session autocad-kontrola přidává (mimo seznam LAYERS, aby se nepletla se změnami hladin z knowhow-druhy)
LAYERS_EXTRA = [
    ("LEGENDA", 7, "Continuous", 18, True),
    ("KRESBA_NAHRAZENA", 8, "Continuous", 13, False),   # tahy ze skenu, které nahradil chytrý prvek (kóta, text, zeď, šrafa, osa)
    ("VYREZY", 8, "Continuous", 13, True),               # rámečky výřezů v rozvržení
]
# hladiny, které se netisknou (pomocné, kontrolní, podklad)
NOPLOT = {"KONTROLA", "SKEN", "RAM_LISTU", "PODKLAD_NEZARAZENO", "PODKLAD_CARY", "MISTNOSTI_OBRYS", "KOTY_DOPLNENE",
          "KRESBA_NAHRAZENA", "VYREZY", "Defpoints"}
# starší hladiny, které se po exportu smažou, když v nich nic není (nové jsou ZDIVO_NOSNE/PRICKY, SRAFA_*, HRANY_*)
LEGACY_EMPTY = {"ZDIVO", "ZDIVO_SRAFA", "CARY_OSTATNI", "SKRYTE", "PODKLAD_NEZARAZENO", "PODKLAD_CARY", "KRESBA_OTVORY", "MISTNOSTI_OBRYS"}
LAYER_DESC = {
    "ZDIVO_NOSNE": "obrysy nosných zdí v řezu (0,70)", "ZDIVO_PRICKY": "obrysy příček (0,35)", "SLOUPY": "obrysy sloupů",
    "OKNA": "okna (bloky OKNO)", "DVERE": "dveře (bloky DVERE)", "KOTY": "kóty – DIMENSION, styl KOTY",
    "KOTY_DOPLNENE": "kóty změřené z kresby, nepřečtené – netiskne se, ověřit", "KOTY_KRESBA": "kóty ze skenu jen jako kresba",
    "OSY": "osy – čára", "OSY_ZNACKY": "kroužky os", "TEXT": "texty", "MISTNOSTI": "popisy místností", "LEGENDA": "legenda materiálů",
    "KONTROLA": "co zkontrolovat – netiskne se", "SKEN": "sken jako podklad – netiskne se",
    "KRESBA_NAHRAZENA": "tahy ze skenu nahrazené chytrým prvkem – vypnuto, netiskne se",
    "KRESBA_NEZARAZENO": "kresba ze skenu, nezařazená", "RAM_LISTU": "okraj papíru – netiskne se", "VYREZY": "výřezy rozvržení",
}
# typy čar v mm na papíře (ISO 128 / ČSN 01 3420: čárky 3–12 mm, mezery 1–2 mm); LTSCALE = měřítko → v modelu i ve výřezu 1:S sedí
LINETYPES_MM = [
    ("DASHED", "Čárkovaná __ __ __", [5.5, 4.0, -1.5]),
    ("HIDDEN", "Čárkovaná krátká _ _ _", [3.5, 2.5, -1.0]),
    ("CENTER", "Čerchovaná s dlouhými čárkami ____ . ____", [15.0, 12.0, -1.5, 0.0, -1.5]),
    ("DASHDOT", "Čerchovaná __ . __ .", [9.0, 6.0, -1.5, 0.0, -1.5]),
    ("DIVIDE", "Čerchovaná se dvěma tečkami ____ . . ____", [16.5, 12.0, -1.5, 0.0, -1.5, 0.0, -1.5]),
    ("PHANTOM", "Čárkovaná se dvěma tečkami ____ . . ____", [16.5, 12.0, -1.5, 0.0, -1.5, 0.0, -1.5]),
]
WALL_HATCH_LAYER = {"brick": "SRAFA_CIHLA", "block": "SRAFA_TVARNICE", "stone": "SRAFA_KAMEN", "concrete": "SRAFA_BETON",
                    "reinforced_concrete": "SRAFA_ZELEZOBETON", "wood": "SRAFA_DREVO", "insulation": "SRAFA_IZOLACE"}
# formáty ISO 216 na šířku (mm) pro rozvržení
SHEETS = [("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)]


def _linetypes(doc):
    for name, desc, pat in LINETYPES_MM:
        if name not in doc.linetypes:
            doc.linetypes.add(name, pattern=pat, description=desc)


def _header(doc, S):
    """jednotky mm, 1:1; typy čar a kóty pro tisk v měřítku 1:S; aktuální styl KOTY a písmo CZ"""
    h = doc.header
    h["$INSUNITS"] = 4                   # mm
    h["$MEASUREMENT"] = 1                # metrické šrafy a typy čar
    h["$LUNITS"] = 2
    h["$LUPREC"] = 0                     # souřadnice a DIST v celých mm
    h["$AUNITS"] = 0
    h["$LTSCALE"] = S                    # typy čar jsou v mm papíru → × měřítko
    h["$PSLTSCALE"] = 1                  # ve výřezu rozvržení se přepočte měřítkem výřezu
    h["$CELTSCALE"] = 1.0
    h["$LWDISPLAY"] = 0                  # tloušťky na obrazovce vypnuté: v modelu je AutoCAD kreslí v pixelech a text ze skenu slévá do skvrn (ověřeno v AutoCADu); tisk je s tloušťkami
    h["$TEXTSTYLE"] = "CZ"
    h["$DIMSTYLE"] = "KOTY"
    h["$CLAYER"] = "0"
    ds = doc.dimstyles.get("KOTY")
    # proměnné aktuálního kótovacího stylu musí odpovídat stylu KOTY, jinak AutoCAD ukáže „<přepsání stylu>“
    for k in ("dimscale", "dimtxt", "dimasz", "dimexe", "dimexo", "dimgap", "dimtad", "dimjust", "dimtih", "dimtoh", "dimdec",
              "dimlunit", "dimzin", "dimlfac", "dimtmove", "dimclrd", "dimclre", "dimclrt", "dimdsep"):
        if ds.dxf.hasattr(k):
            try:
                h["$" + k.upper()] = ds.dxf.get(k)
            except Exception:  # noqa: BLE001 – neznámá proměnná hlavičky nesmí shodit export
                pass
    h["$DIMBLK"] = "_ARCHTICK"
    h["$DIMTXSTY"] = "CZ"


def _layer_props(doc):
    """tisk, popisy hladin; netisknuté hladiny podle NOPLOT"""
    for name, color, lt, lw, on in LAYERS_EXTRA:
        if name not in doc.layers:
            lay = doc.layers.add(name, color=color, linetype=lt, lineweight=lw)
            if not on:
                lay.off()
    for lay in doc.layers:
        n = lay.dxf.name
        if n in NOPLOT:
            lay.dxf.plot = 0
        if n in LAYER_DESC:
            try:
                lay.description = LAYER_DESC[n]
            except Exception:  # noqa: BLE001
                pass


def _blocks(doc):
    """jednotkové bloky otvorů: OKNO (1 × 1, délka × tloušťka zdi), DVERE (pant v 0,0, křídlo po +Y, oblouk od +X); atributy OZNACENI, SIRKA"""
    if "OKNO" not in doc.blocks:
        b = doc.blocks.new("OKNO", dxfattribs={"description": "okno v otvoru zdi – měřítko X = šířka otvoru, Y = tloušťka zdi"})
        for y in (0.0, 1.0, 0.4, 0.6):            # líce rámu + dvojitá čára skla
            b.add_line((0, y), (1, y), dxfattribs={"layer": "0"})
        b.add_line((0, 0), (0, 1), dxfattribs={"layer": "0"})
        b.add_line((1, 0), (1, 1), dxfattribs={"layer": "0"})
    if "DVERE" not in doc.blocks:
        b = doc.blocks.new("DVERE", dxfattribs={"description": "dveře – pant v počátku, měřítko = šířka křídla"})
        b.add_line((0, 0), (0, 1), dxfattribs={"layer": "0"})
        b.add_arc((0, 0), 1.0, 0, 90, dxfattribs={"layer": "0"})
    for bn in ("OKNO", "DVERE"):
        b = doc.blocks.get(bn)
        if not any(e.dxftype() == "ATTDEF" for e in b):
            for k, tag in enumerate(("OZNACENI", "SIRKA")):
                a = b.add_attdef(tag, insert=(0.5, 0.5 - 0.2 * k), text="", height=0.1, dxfattribs={"layer": "0"})
                a.is_invisible = True
                a.dxf.prompt = "Označení" if tag == "OZNACENI" else "Šířka otvoru [mm]"


def _attribs(ref, label, width):
    ref.add_auto_attribs({"OZNACENI": str(label or ""), "SIRKA": f"{width:.0f}"})


def _window(msp, x0, y0, x1, y1, horiz, label=None):
    """okno jako blok OKNO přes celý otvor"""
    if horiz:
        ins, sx, sy, rot = (x0, y0), x1 - x0, y1 - y0, 0
    else:
        ins, sx, sy, rot = (x1, y0), y1 - y0, x1 - x0, 90
    if abs(sx) < 1e-6 or abs(sy) < 1e-6:
        return None
    ref = msp.add_blockref("OKNO", ins, dxfattribs={"layer": "OKNA", "xscale": sx, "yscale": sy, "rotation": rot})
    _attribs(ref, label, sx)
    return ref


def _door(msp, hinge, a_leaf, a_jamb, width, label=None):
    """dveře jako blok DVERE: pant, směr k protějšímu ostění (a_jamb) a směr křídla (a_leaf) ve stupních"""
    if width <= 1e-6:
        return None
    mirror = (a_leaf - a_jamb) % 360 == 270
    ref = msp.add_blockref("DVERE", hinge, dxfattribs={"layer": "DVERE", "xscale": width, "yscale": -width if mirror else width,
                                                        "rotation": a_jamb % 360})
    _attribs(ref, label, width)
    return ref


def _wall_layer_of(outlines, walls):
    """obrys zdi → ZDIVO_PRICKY, když leží jen na obrysu příček, jinak ZDIVO_NOSNE"""
    part = walls.get("partition") or []
    other = [lp for m, lps in walls.items() if m != "partition" for lp in lps]

    def on(loops, p):
        for lp in loops:
            n = len(lp)
            for k in range(n):
                (ax, ay), (bx, by) = lp[k], lp[(k + 1) % n]
                dx, dy = bx - ax, by - ay
                L2 = dx * dx + dy * dy
                if L2 < 1e-9:
                    continue
                t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
                if math.hypot(ax + t * dx - p[0], ay + t * dy - p[1]) < 1.0:
                    return True
        return False
    out = []
    for a, b in outlines:
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        out.append("ZDIVO_PRICKY" if part and on(part, m) and not on(other, m) else "ZDIVO_NOSNE")
    return out


def _layout(doc, S, sw, sh):
    """rozvržení pro tisk: formát ISO podle velikosti listu, jeden výřez přes celý list v měřítku 1:S, monochrome.ctb"""
    pw, ph = sw / S, sh / S
    land = pw >= ph
    a, b = (pw, ph) if land else (ph, pw)
    fmt, fw, fh = next(((n, w, h) for n, w, h in SHEETS if w >= a - 1 and h >= b - 1), SHEETS[-1])
    if not land:
        fw, fh = fh, fw
    sc = f"1-{S:.0f}" if S >= 1 else f"{1 / S:.0f}-1"
    name = f"{fmt} {sc}"
    old = doc.layouts.get("Layout1") if "Layout1" in doc.layouts else None
    if old is not None:
        doc.layouts.rename("Layout1", name)
    lay = doc.layouts.get(name) if name in doc.layouts else doc.layouts.new(name)
    lay.page_setup(size=(fw, fh), margins=(0, 0, 0, 0), units="mm", scale=(1, 1),   # tisk 1:1 (int by byl index standardního měřítka, 1 = 1/128")
                   name=f"ISO_full_bleed_{fmt}_({max(fw, fh):.2f}_x_{min(fw, fh):.2f}_MM)",
                   device="DWG To PDF.pc3")
    try:
        lay.dxf_layout.dxf.current_style_sheet = "monochrome.ctb"
    except Exception:  # noqa: BLE001
        pass
    # výřez přes celý list papíru: střed papíru = střed listu v modelu, výška pohledu = výška listu → měřítko přesně 1:S
    vp = lay.add_viewport(center=(fw / 2, fh / 2), size=(pw, ph), view_center_point=(sw / 2, sh / 2), view_height=sh,
                          dxfattribs={"layer": "VYREZY"})
    vp.dxf.flags = vp.dxf.flags | 16384      # zamčené zobrazení (posun kolečkem nezmění měřítko)
    return name


def _replace_duplicates(doc, msp, S, sw, sh, app):
    """
    Tahy ze skenu (XDATA app), které leží pod chytrým prvkem stejného druhu (text, kóta, šrafa, zeď, osa), se přesunou
    do vypnuté netisknuté hladiny KRESBA_NAHRAZENA. V souboru zůstávají (nic se nevynechá), ale netisknou se dvakrát
    a uchopování v AutoCADu nechytá dvě čáry přes sebe. Původní hladina zůstane v XDATA.
    """
    import numpy as np
    import cv2
    from ezdxf import bbox as ezbbox, path as ezpath

    res = 0.25 * S                                   # mm modelu na pixel masky (0,25 mm papíru)
    m = 20 * S                                       # okraj kolem listu
    W, H = int((sw + 2 * m) / res) + 1, int((sh + 2 * m) / res) + 1
    if W * H > 40e6:
        return 0
    masks = {k: np.zeros((H, W), np.uint8) for k in ("anot", "srafa", "zdi", "osy")}
    tol = max(1, int(round(0.6 * S / res)))          # 0,6 mm papíru kolem čáry chytrého prvku

    def P(pts):
        a = np.asarray([(p[0], p[1]) for p in pts], float)
        return np.round(((a + m) / res) * 4).astype(np.int32)

    def line(mask, pts):
        if len(pts) >= 2:
            cv2.polylines(mask, [P(pts)], False, 255, 2 * tol + 1, cv2.LINE_8, shift=2)

    def box(mask, e, grow):
        try:
            bb = ezbbox.extents([e], fast=True)
        except Exception:  # noqa: BLE001
            return
        if not bb.has_data:
            return
        (x0, y0), (x1, y1) = (bb.extmin.x - grow, bb.extmin.y - grow), (bb.extmax.x + grow, bb.extmax.y + grow)
        cv2.fillPoly(mask, [P([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])], 255, shift=2)

    def flat(e):
        try:
            p = ezpath.make_path(e)
            return [(v.x, v.y) for v in p.flattening(res)]
        except Exception:  # noqa: BLE001
            return []

    skip = {"KONTROLA", "KOTY_DOPLNENE", "SKEN", "RAM_LISTU", "LEGENDA", "PODKLAD_CARY", "PODKLAD_NEZARAZENO", "MISTNOSTI_OBRYS"}
    wall_layers = {"ZDIVO", "ZDIVO_NOSNE", "ZDIVO_PRICKY", "SLOUPY"}
    kresba = []
    for e in msp:
        lay = e.dxf.layer
        if e.has_xdata(app):
            kresba.append(e)
            continue
        if lay in skip:
            continue
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"):
            box(masks["anot"], e, 0.5 * S)
        elif t == "DIMENSION":
            try:
                for v in e.virtual_entities():
                    if v.dxftype() == "LINE":
                        line(masks["anot"], [v.dxf.start, v.dxf.end])
                    else:
                        box(masks["anot"], v, 0.5 * S)
            except Exception:  # noqa: BLE001
                pass
        elif t == "INSERT" and lay == "KOTY_VYSKOVE":
            box(masks["anot"], e, 0.5 * S)
        elif t == "HATCH" and e.dxf.pattern_name != "SOLID":
            try:
                for p in ezpath.from_hatch(e):
                    pts = [(v.x, v.y) for v in p.flattening(res)]
                    if len(pts) >= 3:
                        cv2.fillPoly(masks["srafa"], [P(pts)], 255, shift=2)
                        line(masks["srafa"], pts + pts[:1])
            except Exception:  # noqa: BLE001
                pass
        elif lay in wall_layers and t in ("LINE", "LWPOLYLINE"):
            pts = flat(e)
            line(masks["zdi"], pts + (pts[:1] if t == "LWPOLYLINE" and e.closed else []))
        elif lay == "OSY" and t == "LINE":
            line(masks["osy"], [e.dxf.start, e.dxf.end])
    which = {"TEXT_KRESBA": "anot", "KOTY_KRESBA": "anot", "KOTY_VYSKOVE": "anot", "SRAFA_KRESBA": "srafa", "KRESBA_ZDI": "zdi", "OSY_KRESBA": "osy"}
    if "KRESBA_NAHRAZENA" not in doc.layers:
        return 0
    n = 0
    for e in kresba:
        k = which.get(e.dxf.layer)
        if k is None or not masks[k].any():
            continue
        pts = flat(e)
        if not pts:
            continue
        a = np.asarray(pts, float)
        if len(a) >= 2:                              # zhustit úseky na krok masky
            seg = []
            for p0, p1 in zip(a[:-1], a[1:]):
                c = max(1, int(np.hypot(*(p1 - p0)) / res))
                seg.append(p0 + (p1 - p0) * (np.arange(c)[:, None] / c))
            seg.append(a[-1:])
            a = np.vstack(seg)
        ij = np.round((a + m) / res).astype(int)
        ok = (ij[:, 0] >= 0) & (ij[:, 0] < W) & (ij[:, 1] >= 0) & (ij[:, 1] < H)
        if not ok.all():
            continue
        if (masks[k][ij[:, 1], ij[:, 0]] > 0).mean() >= 0.9:
            orig = e.dxf.layer
            e.dxf.layer = "KRESBA_NAHRAZENA"
            e.set_xdata(app, [(1000, "kresba"), (1000, orig)])
            n += 1
    return n


def _purge_layers(doc, msp):
    used = {e.dxf.layer for e in msp}
    for lay in list(doc.layers):
        n = lay.dxf.name
        if n in LEGACY_EMPTY and n not in used:
            doc.layers.remove(n)


def _setup(doc, S):
    _linetypes(doc)
    if "CZ" not in doc.styles:
        doc.styles.add("CZ", font="arial.ttf")
    for name, color, lt, lw, on in LAYERS:
        if name in doc.layers:
            continue
        lay = doc.layers.add(name, color=color, linetype=lt if lt in doc.linetypes else "Continuous", lineweight=lw)
        if not on:
            lay.off()
    if "KOTY" not in doc.dimstyles:
        ds = doc.dimstyles.new("KOTY")
        ds.dxf.dimtxsty = "CZ"
        ds.dxf.dimtxt = 2.5
        ds.dxf.dimasz = 1.5
        ds.dxf.dimblk = "ARCHTICK"
        ds.dxf.dimexe = 2.5          # přesah pomocné čáry (pravidla bod 9)
        ds.dxf.dimexo = 1.5          # odsazení pomocné čáry od obrysu
        ds.dxf.dimgap = 1.0          # text 1 mm nad kótovací čarou
        ds.dxf.dimtad = 1
        ds.dxf.dimjust = 0
        ds.dxf.dimtih = 0
        ds.dxf.dimtoh = 0
        ds.dxf.dimscale = S
        ds.dxf.dimdec = 0
        ds.dxf.dimlunit = 2
        ds.dxf.dimzin = 8
        ds.dxf.dimclrd = 2
        ds.dxf.dimclre = 2
        ds.dxf.dimclrt = 7
        ds.dxf.dimtmove = 2


def _text(msp, s, p, h, layer, rot=0.0, align=TextEntityAlignment.MIDDLE_CENTER):
    if not s:
        return
    t = msp.add_text(str(s), height=h, rotation=rot, dxfattribs={"layer": layer, "style": "CZ"})
    t.set_placement(p, align=align)
    return t


# vzor HATCH pro typ šrafy: (název, měřítko na 1 mm rozteče papíru) – čárové šrafy jsou „uživatelské“ (úhel + rozteč)
VEC_HATCH = {
    "concrete": ("AR-CONC", 0.03), "reinforced_concrete": None, "gravel": ("GRAVEL", 0.04), "earth": ("EARTH", 0.05),
    "sand": ("AR-SAND", 0.03), "insulation_thermal": ("INSUL", 0.08), "stone": ("ANSI33", 0.3),
}


def _user_hatch(h, angle, spacing, double=False):
    d = [[0.0, (0.0, 0.0), (0.0, 1.0), []]]
    if double:
        d.append([90.0, (0.0, 0.0), (-1.0, 0.0), []])
    h.set_pattern_fill("_USER", color=256, angle=angle, scale=spacing, double=int(double), pattern_type=0, definition=d)


APP_SKEN = "VYKRESY_SKEN"      # XDATA: entita je kresba převzatá ze skenu (ne geometrie od AI)


def _level_block(doc, S):
    """blok výškové kóty v jednotkách modelu pro měřítko S: hrot v bodě (0, 0), vodorovná čárka, atribut nad ní"""
    if "VYSKOVA_KOTA" in doc.blocks:
        return
    b = doc.blocks.new("VYSKOVA_KOTA")
    hw, hh = 1.4 * S, 2.4 * S
    b.add_lwpolyline([(-hw, hh), (0, 0), (hw, hh), (-hw, hh)], dxfattribs={"layer": "0"})
    b.add_line((hw, hh), (11 * S, hh), dxfattribs={"layer": "0"})
    a = b.add_attdef("VYSKA", insert=(5.5 * S, hh + 0.8 * S), text="±0,000", height=2.5 * S, dxfattribs={"layer": "0", "style": "CZ"})
    a.set_placement((5.5 * S, hh + 0.8 * S), align=TextEntityAlignment.BOTTOM_CENTER)


def _vector(msp, model, S):
    vec = model["vector"]
    doc = msp.doc
    if APP_SKEN not in doc.appids:
        doc.appids.new(APP_SKEN)
    for e in vec.get("entities", []):
        # kresba ze skenu už má čárky nakreslené → typ čáry vždy plný (i v hladinách OSY, HRANY_SKRYTE)
        att = {"layer": e["layer"], "linetype": "Continuous"}
        if e.get("lw"):
            att["lineweight"] = int(e["lw"])
        t = e["t"]
        ent = None
        if t == "poly":
            v = e["v"]
            if len(v) < 2:
                continue
            ent = msp.add_lwpolyline([(x, y, 0, 0, b) for x, y, b in v], format="xyseb", close=e.get("closed", False), dxfattribs=att)
        elif t == "arc":
            ent = msp.add_arc(e["c"], e["r"], e["sa"], e["ea"], dxfattribs=att)
        elif t == "circle":
            ent = msp.add_circle(e["c"], e["r"], dxfattribs=att)
        elif t == "dot":
            # tečka = vyplněný kroužek (DONUT): dvě poloviny oblouku s šířkou = poloměr
            x, y = e["c"]
            r = max(e["r"], 1e-3)
            att["const_width"] = r
            ent = msp.add_lwpolyline([(x - r / 2, y, 0, 0, 1), (x + r / 2, y, 0, 0, 1)], format="xyseb", close=True, dxfattribs=att)
        elif t == "solid":
            ent = msp.add_hatch(color=256, dxfattribs={"layer": e["layer"]})
            ent.set_solid_fill(color=256)
            for k, ring in enumerate(e["rings"]):
                if len(ring) >= 3:
                    ent.paths.add_polyline_path(ring, is_closed=True, flags=1 if k == 0 else 0)
        if ent is not None:
            ent.set_xdata(APP_SKEN, [(1000, "kresba")])
    for hh in vec.get("hatches", []):
        b = hh["boundary"]
        if len(b) < 3:
            continue
        h = msp.add_hatch(color=256, dxfattribs={"layer": hh.get("layer", "SRAFA_OSTATNI")})
        kind, pat = hh["kind"], hh["pattern"]
        sp = max(hh["spacing"], 1e-3)
        if kind in ("lines", "cross") or pat in ("brick", "block", "reinforced_concrete", "wood", "steel", "other"):
            _user_hatch(h, hh["angle"], sp, double=(kind == "cross" or pat == "reinforced_concrete"))
        else:
            name, k = VEC_HATCH.get(pat) or ("ANSI31", 0.3)
            h.set_pattern_fill(name, color=256, angle=0.0, scale=max(0.01, sp * k))
        h.paths.add_polyline_path(b, is_closed=True)
    # izolace od AI: tepelná = cik-cak v pásu tloušťky, hydroizolace = silná čárkovaná, ostatní = čára s popisem
    for ins in vec.get("insulation", []):
        pts = ins["pts"]
        kind = ins["kind"]
        if kind == "thermal" and len(pts) >= 2:
            zz = []
            t = max(ins["thickness"], 0.5 * S)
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
            if len(zz) >= 2:
                msp.add_lwpolyline(zz, dxfattribs={"layer": "IZOLACE_TEPELNA", "lineweight": 18})
        elif len(pts) >= 2:
            att = {"layer": "IZOLACE_HYDRO" if kind in ("waterproofing", "vapor") else "IZOLACE_TEPELNA", "lineweight": 70 if kind == "waterproofing" else 25}
            if kind in ("waterproofing", "vapor"):
                att["linetype"] = "DASHED" if kind == "waterproofing" else "DASHDOT"
            msp.add_lwpolyline(pts, dxfattribs=att)
        if ins.get("label") and len(pts) >= 2:
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            rot = math.degrees(math.atan2(y1 - y0, x1 - x0))
            if rot > 90 or rot < -90:
                rot += 180
            _text(msp, ins["label"], ((x0 + x1) / 2, (y0 + y1) / 2), 1.8 * S, "IZOLACE_HYDRO" if kind in ("waterproofing", "vapor") else "IZOLACE_TEPELNA", rot % 360)
    # výškové kóty: blok VYSKOVA_KOTA (trojúhelník hrotem na čáře) s atributem VYSKA (pravidla bod 4.3 a 9)
    if vec.get("levels"):
        _level_block(doc, S)
    for lv in vec.get("levels", []):
        ref = msp.add_blockref("VYSKOVA_KOTA", lv["p"], dxfattribs={"layer": "KOTY_VYSKOVE"})
        ref.add_auto_attribs({"VYSKA": lv["text"]})
    # zdi, otvory, sloupy a osy rozpoznané přímo z kresby (zdi.py, pravidla body 3 a 8)
    sc = vec.get("scan") or {}
    for g in sc.get("walls", []):
        for lp in g["loops"]:
            msp.add_lwpolyline(lp, close=True, dxfattribs={"layer": g["layer"]})
        for lb in g.get("labels", []):
            _text(msp, lb["text"], lb["p"], 1.5 * S, "KONTROLA", lb["rot"])
    for op in sc.get("openings", []):
        x0, y0, x1, y1 = op["rect"]
        horiz = op["wall_o"] == "h"
        if op["kind"] == "window":
            _window(msp, x0, y0, x1, y1, horiz, op.get("label"))          # blok OKNO (zápis 23)
        elif op["kind"] == "door" and op.get("hinge"):
            hx, hy = op["hinge"]
            wd = op["width"]
            # křídlo kolmo ke zdi z pantu, oblouk od křídla k protějšímu ostění → blok DVERE
            if horiz:
                ox = x1 if abs(hx - x0) < abs(hx - x1) else x0
                side = 1 if hy >= (y0 + y1) / 2 else -1
                a_leaf, a_jamb = (90 if side > 0 else 270), (0 if ox > hx else 180)
            else:
                oy = y1 if abs(hy - y0) < abs(hy - y1) else y0
                side = 1 if hx >= (x0 + x1) / 2 else -1
                a_leaf, a_jamb = (0 if side > 0 else 180), (90 if oy > hy else 270)
            _door(msp, (hx, hy), a_leaf, a_jamb, wd, op.get("label"))
        else:
            msp.add_lwpolyline(op.get("corners") or [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "OTVORY_PROSTUPY"})
    for x0, y0, x1, y1 in sc.get("prostupy", []):
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "OTVORY_PROSTUPY"})
        msp.add_line((x0, y0), (x1, y1), dxfattribs={"layer": "OTVORY_PROSTUPY"})
        msp.add_line((x0, y1), (x1, y0), dxfattribs={"layer": "OTVORY_PROSTUPY"})
    for corners in sc.get("columns", []):
        msp.add_lwpolyline(corners, close=True, dxfattribs={"layer": "SLOUPY"})
    for ax in sc.get("axes", []):
        msp.add_line(ax["p1"], ax["p2"], dxfattribs={"layer": "OSY"})
    # kóty, které jsou v kresbě, ale AI je nepřečetla – změřená délka s otazníkem
    for d in vec.get("extra_dims", []):
        try:
            kw = {"dimstyle": "KOTY", "dxfattribs": {"layer": "KOTY_DOPLNENE"}, "text": d["text"]}
            if d.get("angle") is not None:
                p1, p2 = d["p1"], d["p2"]
                base = p1
                dim = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=d["angle"], **kw)
            else:
                dim = msp.add_aligned_dim(p1=d["p1"], p2=d["p2"], distance=0.0, **kw)
            dim.render()
        except Exception as ex:  # noqa: BLE001
            model.setdefault("warnings", []).append({"level": "warn", "text": f"Doplněnou kótu nešlo vytvořit: {ex}", "kind": "dim"})


# ---------------------------------------------------------------- čisté překreslení (zápis 25)
# Do tisknutých hladin jde jen to, co vzniklo z porozumění výkresu (zdi, otvory, kóty, osy, texty, šrafy od AI).
# Obtažené tahy ze skenu (vektorizace, čáry ze skenu) jdou jen do jedné vypnuté netisknuté hladiny PODKLAD,
# sken jako rastr do vypnuté hladiny SKEN přesně pod výkresem.
PODKLAD = "PODKLAD"
KEEP_LAYERS = {"0", "Defpoints", "ZDIVO_NOSNE", "ZDIVO_PRICKY", "OKNA", "DVERE", "KOTY", "TEXT", "OSY", "OSY_ZNACKY", "SKEN", PODKLAD, "KONTROLA"}
LINE_LAYER = {"hidden": "HRANY_SKRYTE", "hidden_above": "HRANY_NAD", "axis": "OSY", "stairs": "SCHODY", "diagonal": "HRANY_POHLED",
              "slab_diagonal": "HRANY_POHLED", "penetration_cross": "OTVORY_PROSTUPY", "arc": "HRANY_POHLED", "section_line": "REZY_ROVINY",
              "leader": "TEXT", "terrain": "TEREN", "break_line": "HRANY_POHLED", "outline": "HRANY_POHLED", "other": "HRANY_POHLED"}
SYMBOL_CZ = {"chimney": "komín", "vent": "větrání", "sanitary": "", "kitchen": "", "heating": "", "north_arrow": "S", "section_mark": "",
             "column": "", "axis_mark": "", "level_mark": "", "arrow": "", "detail_mark": "", "penetration": "", "shaft": "šachta", "other": ""}
# šrafy oblastí od AI: vzor → [(název, měřítko na 1:1, úhel)] nebo "user" (čárová šrafa s roztečí z čtení)
REGION_HATCH = {
    "brick": "user", "block": "user", "stone": [("ANSI33", 0.45, 0)], "concrete": [("AR-CONC", 0.035, 0)],
    "reinforced_concrete": "user2", "insulation_thermal": [("INSUL", 0.2, 0)], "insulation_water": [("ANSI37", 0.3, 0)],
    "earth": [("EARTH", 0.05, 0)], "gravel": [("GRAVEL", 0.04, 0)], "sand": [("AR-SAND", 0.03, 0)], "wood": [("ANSI36", 0.3, 0)],
    "steel": [("ANSI32", 0.2, 0)], "glass": [("ANSI37", 0.2, 0)], "other": "cross",
}
REGION_LAYER = {"brick": "SRAFA_CIHLA", "block": "SRAFA_TVARNICE", "stone": "SRAFA_KAMEN", "concrete": "SRAFA_BETON",
                "reinforced_concrete": "SRAFA_ZELEZOBETON", "insulation_thermal": "SRAFA_IZOLACE", "insulation_water": "SRAFA_IZOLACE",
                "earth": "SRAFA_ZEMINA", "gravel": "SRAFA_STERK", "sand": "SRAFA_PISEK", "wood": "SRAFA_DREVO", "steel": "SRAFA_OCEL"}


def _px_affine(model):
    """lineární převod px listu → mm modelu (pro rastr skenu pod výkresem)"""
    a = model.get("px_affine")
    if a:
        return a
    sw, sh = model["sheet"]["w"], model["sheet"]["h"]
    W, H = model["sheet"]["px"]
    return {"x0": 0.0, "kx": sw / W, "y0": sh, "ky": -sh / H}


def _dim_text_pos(d, S, prev_end, next_start):
    """krátká kóta: text mimo kótu na tu stranu, kde nesousedí další kóta řetězce (jinak by se texty překrývaly)"""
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
    up = (1.0 + 1.25) * S                       # text nad kótovací čarou (DIMGAP + polovina výšky)
    if next_start is None:
        c = hi + off                            # za konec řetězce
    elif prev_end is None:
        c = lo - off                            # před začátek řetězce
    else:
        c = (lo + hi) / 2                       # uprostřed řetězce: text pod kótovací čáru (sousední texty jsou nad ní)
        up = -(1.0 + 2.5 + 0.5) * S
    if horiz:
        return (c, p1[1] + up)
    return (p1[0] - up, c)


def _dim_chain_neighbors(dims, d, S):
    """sousedé kóty v řetězci (stejný směr a kótovací čára): (předchozí, další) nebo None"""
    horiz = d.get("angle", 0) == 0
    line = d["p1"][1] if horiz else d["p1"][0]
    tol = 0.5 * S

    def ends(e):
        return (min(e["p1"][0], e["p2"][0]), max(e["p1"][0], e["p2"][0])) if horiz else (min(e["p1"][1], e["p2"][1]), max(e["p1"][1], e["p2"][1]))
    lo, hi = ends(d)
    same = [e for e in dims if e is not d and e.get("type") == "linear" and e.get("angle") == d.get("angle")
            and abs((e["p1"][1] if horiz else e["p1"][0]) - line) < tol]
    prev_end = next((e for e in same if abs(ends(e)[1] - lo) < tol), None)
    next_start = next((e for e in same if abs(ends(e)[0] - hi) < tol), None)
    return prev_end, next_start


def _opening_label(op, S):
    """(text, bod, výška, úhel, hladina, zarovnání) popisu otvoru – stejně jako v _openings"""
    if not op.get("label"):
        return None
    x0, y0, x1, y1 = op["rect"]
    horiz = op["wall_o"] == "h"
    if op["kind"] == "window":
        off = 2.5 * S
        p = ((x0 + x1) / 2, y1 + off) if horiz else (x1 + off, (y0 + y1) / 2)
        return op["label"], p, 2.5 * S, 0 if horiz else 90, "bc"
    if op["kind"] in ("door", "double_door", "gate"):
        return None                       # poloha závisí na křídle – kreslí _openings, jen hrubá překážka níže
    return op["label"], ((x0 + x1) / 2, (y0 + y1) / 2), 2.5 * S, 0 if horiz else 90, "mc"


def plan_labels(model, S):
    """
    Rozmístění popisků bez kolizí (zápis 28): texty dlouhých kót, bubliny os, místnosti, texty a popisy otvorů
    jsou pevné; texty krátkých kót, značky prvků (F1, ST1 …) a výškové kóty se posunou na nejbližší volné místo,
    značky a výškové kóty s odkazovou čarou. Vrací {"dim": {index: bod textu}, "mark": {i: (bod, [čáry])},
    "level": {i: (bod, čára|None)}, "moved": [...]}.
    """
    R = popisky.Rozmisteni(S)
    h = 2.5 * S
    up = (1.0 + 1.25) * S
    dims = model.get("dims", [])
    plan = {"dim": {}, "mark": {}, "level": {}}
    short = []
    for i, d in enumerate(dims):
        txt = str(d.get("override") or d.get("text") or "")
        if d.get("type") != "linear" or not txt:
            continue
        horiz = d.get("angle", 0) == 0
        p1, p2 = d["p1"], d["p2"]
        lo, hi = (min(p1[0], p2[0]), max(p1[0], p2[0])) if horiz else (min(p1[1], p2[1]), max(p1[1], p2[1]))
        line = p1[1] if horiz else p1[0]
        prev_end, next_start = _dim_chain_neighbors(dims, d, S)
        loc = _dim_text_pos(d, S, prev_end, next_start)
        rot = 0 if horiz else 90
        if loc is None:
            mid = (lo + hi) / 2
            R.prekazka(popisky.text_box((mid, line + up) if horiz else (line - up, mid), txt, h, rot))
        else:
            short.append((i, txt, horiz, lo, hi, line, loc, rot))
    for ax in model.get("axes", []):
        b, r = ax.get("bubble"), ax.get("r") or 5 * S
        if b is not None:
            R.prekazka((b[0] - r, b[1] - r, b[0] + r, b[1] + r))
    for r in model.get("rooms", []):
        x, y = r["p"]
        n = max([len(str(r.get(k) or "")) for k in ("number", "name", "floor")] + [9])
        w = n * 3.5 * S * popisky.CHAR_W / 2
        R.prekazka((x - w, y - 7 * S, x + w, y + 7 * S))
    for t in model.get("texts", []):
        R.prekazka(popisky.text_box(t["p"], t["text"], t["h"], t.get("rot", 0)))
    # pohyblivé: texty krátkých kót – výchozí poloha podle řetězce, jinak na druhé straně, pod čarou, kousek dál
    for i, txt, horiz, lo, hi, line, loc, rot in short:
        need = (len(txt) * 2.5 * 0.75 + 1.5) * S
        off = need / 2 + 1.0 * S
        along = [hi + off, lo - off, (lo + hi) / 2]
        acc = [up, -(1.0 + 2.5 + 0.5) * S]
        pos = [loc] + [((c, line + u) if horiz else (line - u, c)) for c in along for u in acc]
        base = popisky.text_box(loc, txt, h, rot)
        ring = [(dx, dy) for dx, dy in R.kandidati(max_paper=3.0, step_paper=0.75)]
        cands = [(p[0] - loc[0] + dx, p[1] - loc[1] + dy) for p in pos for dx, dy in ring]
        dx, dy = R.umisti(base, cands, name=f"kóta {txt}")
        plan["dim"][i] = (loc[0] + dx, loc[1] + dy)
    # popisy otvorů: jen malý posun podél zdi nebo od ní (bez odkazové čáry)
    plan["open"] = {}
    for i, op in enumerate(model.get("openings", [])):
        lab = _opening_label(op, S)
        if not lab:
            continue
        box = popisky.text_box(lab[1], lab[0], lab[2], lab[3], lab[4])
        dx, dy = R.umisti(box, R.kandidati(max_paper=4.0, step_paper=0.5, smery=[0, 180, 90, 270]), name=lab[0])
        plan["open"][i] = (lab[1][0] + dx, lab[1][1] + dy)
    for i, mk in enumerate(model.get("marks", [])):
        box = _mark_box(mk, S)
        dx, dy = R.umisti(box, name=mk["text"])
        p = (mk["p"][0] + dx, mk["p"][1] + dy)
        lines = []
        if not mk.get("leader") and (dx, dy) != (0.0, 0.0):
            ld = R.odkaz(tuple(mk["p"]), popisky.shift(box, dx, dy))
            if ld:
                lines.append(ld)
        plan["mark"][i] = (p, lines)
    for i, L in enumerate(model.get("levels") or []):
        x, y = L["p"]
        box = (x - 1.4 * S, y, x + 11 * S, y + 5.7 * S)
        dx, dy = R.umisti(box, name=L["text"])
        p = (x + dx, y + dy)
        plan["level"][i] = (p, ((x, y), p) if (dx, dy) != (0.0, 0.0) else None)
    plan["moved"] = R.moved
    plan["boxes"] = R.boxes
    return plan


def _mark_box(mk, S):
    x, y = mk["p"]
    h = 3.5 * S
    tw = max(1, len(mk["text"])) * h * 0.9
    fr = mk.get("frame") or "none"
    if fr == "circle":
        r = max(tw / 2 + 1.0 * S, 4.0 * S)
        return (x - r, y - r, x + r, y + r)
    if fr in ("rectangle", "hexagon", "triangle", "other"):
        hw, hh = tw / 2 + 1.5 * S, h / 2 + 1.5 * S
        return (x - hw, y - hh, x + hw, y + hh)
    return popisky.text_box((x, y), mk["text"], h)


def _hatch_material(model, mat) -> bool:
    """styl výkresu (popis.styl): příčky bez šrafy, když je tak výkres nakreslený nebo to chce styl kanceláře (zápis 39)"""
    styl = (model.get("popis") or {}).get("styl") or {}
    return not (mat == "partition" and styl.get("pricky_srafa") is False)


def _wall_polylines(msp, model, S):
    """obrysy zdí jako uzavřené LWPOLYLINE + asociativní HATCH podle materiálu (neurčený materiál bez šrafy)"""
    n = 0
    for mat, loops in model.get("walls", {}).items():
        if not loops:
            continue
        layer = "ZDIVO_PRICKY" if mat == "partition" else "ZDIVO_NOSNE"
        plines = [msp.add_lwpolyline(lp, close=True, dxfattribs={"layer": layer}) for lp in loops]
        n += len(plines)
        if mat == "unknown" or not _hatch_material(model, mat):
            continue
        for pat, sc, ang in HATCH.get(mat, []):
            h = msp.add_hatch(color=256, dxfattribs={"layer": WALL_HATCH_LAYER.get(mat, "SRAFA_OSTATNI")})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            for lp, pl in zip(loops, plines):
                path = h.paths.add_polyline_path(lp, is_closed=True)
                try:
                    h.associate(path, [pl])
                except Exception:  # noqa: BLE001 – asociace je bonus, šrafa platí i bez ní
                    pass
    for dw in model.get("diag_walls", []):
        pl = msp.add_lwpolyline(dw["pts"], close=True, dxfattribs={"layer": "ZDIVO_PRICKY" if dw["material"] == "partition" else "ZDIVO_NOSNE"})
        if dw["material"] == "unknown" or not _hatch_material(model, dw["material"]):
            continue
        for pat, sc, ang in HATCH.get(dw["material"], []):
            h = msp.add_hatch(color=256, dxfattribs={"layer": WALL_HATCH_LAYER.get(dw["material"], "SRAFA_OSTATNI")})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            path = h.paths.add_polyline_path(dw["pts"], is_closed=True)
            try:
                h.associate(path, [pl])
            except Exception:  # noqa: BLE001
                pass
    return n


def _openings(msp, model, S, plan=None):
    for oi, op in enumerate(model.get("openings", [])):
        x0, y0, x1, y1 = op["rect"]
        horiz = op["wall_o"] == "h"
        kind = op["kind"]
        if kind in ("window",):
            _window(msp, x0, y0, x1, y1, horiz, op.get("label"))
            if op.get("label"):
                off = 2.5 * S
                p = ((x0 + x1) / 2, y1 + off) if horiz else (x1 + off, (y0 + y1) / 2)
                if plan is not None and oi in plan.get("open", {}):
                    p = plan["open"][oi]
                _text(msp, op["label"], p, 2.5 * S, "OKNA", 0 if horiz else 90, TextEntityAlignment.BOTTOM_CENTER)
        elif kind in ("door", "double_door", "gate"):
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
            z = float(op.get("frame_mm") or 0)
            if kind == "door" and 0 < z < width / 4:    # zárubeň: křídlo užší o 2 × z, pant posunutý o z
                hx, hy = (hx + (z if a_jamb == 0 else -z), hy) if horiz else (hx, hy + (z if a_jamb == 90 else -z))
                width -= 2 * z
            _door(msp, (hx, hy), a_leaf, a_jamb, width, op.get("label"))
            if op.get("label"):
                off = 2.0 * S
                c = ((x0 + x1) / 2, (y0 - off) if side > 0 else (y1 + off)) if horiz else ((x0 - off) if side > 0 else (x1 + off), (y0 + y1) / 2)
                _text(msp, op["label"], c, 2.5 * S, "DVERE", 0 if horiz else 90)
        else:
            # otvor bez výplně: obrys ostění je v obrysu zdi; popis k otvoru
            if op.get("label"):
                p = (plan or {}).get("open", {}).get(oi) or ((x0 + x1) / 2, (y0 + y1) / 2)
                _text(msp, op["label"], p, 2.5 * S, "OKNA", 0 if horiz else 90)


def _dims(msp, model, S, plan=None):
    dims = [d for d in model.get("dims", [])]
    # řetězce: stejný směr a stejná kótovací čára → kvůli umístění textů krátkých kót
    lin = [d for d in dims if d["type"] == "linear"]
    for di, d in enumerate(dims):
        try:
            kw = {"dimstyle": "KOTY", "dxfattribs": {"layer": "KOTY"}}
            if d.get("override"):
                kw["text"] = str(d["override"])
            elif d.get("text"):
                kw["text"] = str(d["text"])
            if d.get("below"):                     # údaj pod čarou u otvoru (výška(parapet)), jak je na papíře
                kw["text"] = kw.get("text", "<>") + "\\X" + str(d["below"])
            if d["type"] == "linear":
                horiz = d["angle"] == 0
                lo = min(d["p1"][0], d["p2"][0]) if horiz else min(d["p1"][1], d["p2"][1])
                hi = max(d["p1"][0], d["p2"][0]) if horiz else max(d["p1"][1], d["p2"][1])
                line = d["p1"][1] if horiz else d["p1"][0]
                tol = 0.5 * S
                same = [e for e in lin if e is not d and e["angle"] == d["angle"] and abs((e["p1"][1] if horiz else e["p1"][0]) - line) < tol]
                ends = lambda e: (min(e["p1"][0], e["p2"][0]), max(e["p1"][0], e["p2"][0])) if horiz else (min(e["p1"][1], e["p2"][1]), max(e["p1"][1], e["p2"][1]))
                prev_end = next((e for e in same if abs(ends(e)[1] - lo) < tol), None)
                next_start = next((e for e in same if abs(ends(e)[0] - hi) < tol), None)
                loc = _dim_text_pos(d, S, prev_end, next_start)
                if plan is not None and di in plan["dim"]:
                    loc = plan["dim"][di]
                if loc is not None:
                    kw["location"] = loc
                dim = msp.add_linear_dim(base=d["base"], p1=d["p1"], p2=d["p2"], angle=d["angle"], **kw)
            else:
                dim = msp.add_aligned_dim(p1=d["p1"], p2=d["p2"], distance=3 * S * 0.1, **kw)
            dim.render()
            if d.get("below"):
                # ezdxf nechá „\X“ v MTEXT bloku kóty doslova; v bloku zalomit řádek (\P), kóta sama si \X drží
                # a AutoCAD při přegenerování dá druhý řádek pod čáru
                blk = msp.doc.blocks.get(dim.dimension.dxf.geometry)
                for t in (blk.query("MTEXT") if blk else []):
                    t.text = t.text.replace("\\X", "\\P")
        except Exception as e:  # noqa: BLE001 – vadná kóta nesmí shodit celý export
            model.setdefault("warnings", []).append({"level": "warn", "text": f"Kótu „{d.get('text')}“ nešlo vytvořit: {e}", "x": None, "y": None, "kind": "dim"})


def _axes(msp, model, S):
    for ax in model.get("axes", []):
        p1, p2, b, r = list(ax["p1"]), list(ax["p2"]), ax.get("bubble"), ax.get("r") or 5 * S
        if b is not None:
            # čára osy končí na obvodu kroužku
            k = 0 if ax["o"] == "h" else 1
            if b[k] >= p2[k]:
                p2[k] = b[k] - r
            elif b[k] <= p1[k]:
                p1[k] = b[k] + r
        msp.add_line(tuple(p1), tuple(p2), dxfattribs={"layer": "OSY"})
        if b is not None:
            msp.add_circle(b, r, dxfattribs={"layer": "OSY_ZNACKY"})
            if ax.get("label"):
                _text(msp, ax["label"], b, 5.0 * S, "OSY_ZNACKY")


def _marks(msp, model, S, plan=None):
    for i, mk in enumerate(model.get("marks", [])):
        x, y = mk["p"]
        extra = []
        if plan is not None and i in plan["mark"]:
            (x, y), extra = plan["mark"][i]
        h = 3.5 * S
        tw = max(1, len(mk["text"])) * h * 0.9
        fr = mk.get("frame") or "none"
        if fr == "circle":
            r = max(tw / 2 + 1.0 * S, 4.0 * S)
            msp.add_circle((x, y), r, dxfattribs={"layer": "OZNACENI"})
            edge = lambda tx, ty: (x + (tx - x) * r / max(1e-9, math.hypot(tx - x, ty - y)), y + (ty - y) * r / max(1e-9, math.hypot(tx - x, ty - y)))
        elif fr in ("rectangle", "hexagon", "triangle", "other"):
            hw, hh = tw / 2 + 1.5 * S, h / 2 + 1.5 * S
            msp.add_lwpolyline([(x - hw, y - hh), (x + hw, y - hh), (x + hw, y + hh), (x - hw, y + hh)], close=True, dxfattribs={"layer": "OZNACENI"})

            def edge(tx, ty, hw=hw, hh=hh):
                dx, dy = tx - x, ty - y
                f = min(hw / max(1e-9, abs(dx)), hh / max(1e-9, abs(dy)))
                return (x + dx * f, y + dy * f)
        else:
            edge = lambda tx, ty: (x, y)
        rot = 0.0
        _text(msp, mk["text"], (x, y), h, "OZNACENI", rot)
        if mk.get("leader"):
            lx, ly = mk["leader"]
            msp.add_line(edge(lx, ly), (lx, ly), dxfattribs={"layer": "OZNACENI"})
        for a, b in extra:                      # odkaz posunuté značky k jejímu místu (zápis 28)
            msp.add_line(edge(*a), a, dxfattribs={"layer": "OZNACENI"})


def _region_hatches(msp, model, S):
    for hr in model.get("hatches", []):
        pat = hr.get("pattern") or "other"
        spec = REGION_HATCH.get(pat, "cross")
        lay = REGION_LAYER.get(pat, "SRAFA_OSTATNI")
        sp = hr.get("spacing") or 1.5 * S
        ang = hr.get("angle")
        ang = 45.0 if ang is None else float(ang)
        if spec in ("user", "user2", "cross"):
            h = msp.add_hatch(color=256, dxfattribs={"layer": lay})
            _user_hatch(h, ang, sp, double=(spec == "cross"))
            h.paths.add_polyline_path(hr["poly"], is_closed=True)
            if spec == "user2":
                h2 = msp.add_hatch(color=256, dxfattribs={"layer": lay})
                h2.set_pattern_fill("AR-CONC", scale=0.035 * S)
                h2.paths.add_polyline_path(hr["poly"], is_closed=True)
        else:
            for name, sc, a0 in spec:
                h = msp.add_hatch(color=256, dxfattribs={"layer": lay})
                h.set_pattern_fill(name, scale=sc * S, angle=a0)
                h.paths.add_polyline_path(hr["poly"], is_closed=True)


def _levels(msp, model, S, plan=None):
    lv = model.get("levels") or []
    if not lv:
        return
    _level_block(msp.doc, S)
    for i, L in enumerate(lv):
        p, ld = (plan["level"].get(i) if plan is not None else None) or (L["p"], None)
        if ld:
            msp.add_line(ld[0], ld[1], dxfattribs={"layer": "KOTY_VYSKOVE"})
        ref = msp.add_blockref("VYSKOVA_KOTA", p, dxfattribs={"layer": "KOTY_VYSKOVE"})
        ref.add_auto_attribs({"VYSKA": L["text"]})


def _insulation(msp, model, S):
    for ins in model.get("insulation", []):
        pts, kind = ins["pts"], ins["kind"]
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
            if len(zz) >= 2:
                msp.add_lwpolyline(zz, dxfattribs={"layer": "IZOLACE_TEPELNA"})
        else:
            att = {"layer": "IZOLACE_HYDRO" if kind in ("waterproofing", "vapor") else "IZOLACE_TEPELNA"}
            if kind == "vapor":
                att["linetype"] = "DASHDOT"
            msp.add_lwpolyline(pts, dxfattribs=att)
        if ins.get("label"):
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            rot = math.degrees(math.atan2(y1 - y0, x1 - x0))
            if rot > 90 or rot < -90:
                rot += 180
            _text(msp, ins["label"], ((x0 + x1) / 2, (y0 + y1) / 2), 1.8 * S, att["layer"] if kind != "thermal" else "IZOLACE_TEPELNA", rot % 360)


def _podklad(msp, model):
    """obtažené tahy ze skenu – jen do vypnuté netisknuté hladiny PODKLAD (nikdy do tisknutých hladin).
    XDATA VYKRESY_SKEN nese původní druh tahu (kvůli měření věrnosti podkladu v testech)."""
    n = 0
    doc = msp.doc
    if APP_SKEN not in doc.appids:
        doc.appids.new(APP_SKEN)
    vec = model.get("vector")
    if vec:
        for e in vec.get("entities", []):
            att = {"layer": PODKLAD}
            if e.get("lw"):
                att["lineweight"] = int(e["lw"])
            t = e["t"]
            ent = None
            if t == "poly" and len(e["v"]) >= 2:
                ent = msp.add_lwpolyline([(x, y, 0, 0, b) for x, y, b in e["v"]], format="xyseb", close=e.get("closed", False), dxfattribs=att)
            elif t == "arc":
                ent = msp.add_arc(e["c"], e["r"], e["sa"], e["ea"], dxfattribs=att)
            elif t == "circle":
                ent = msp.add_circle(e["c"], e["r"], dxfattribs=att)
            elif t == "dot":
                x, y = e["c"]
                r = max(e["r"], 1e-3)
                att["const_width"] = r
                ent = msp.add_lwpolyline([(x - r / 2, y, 0, 0, 1), (x + r / 2, y, 0, 0, 1)], format="xyseb", close=True, dxfattribs=att)
            elif t == "solid":
                ent = msp.add_hatch(color=256, dxfattribs={"layer": PODKLAD})
                ent.set_solid_fill(color=256)
                for k, ring in enumerate(e["rings"]):
                    if len(ring) >= 3:
                        ent.paths.add_polyline_path(ring, is_closed=True, flags=1 if k == 0 else 0)
            if ent is not None:
                ent.set_xdata(APP_SKEN, [(1000, "kresba"), (1000, e.get("layer") or "")])
                n += 1
        return n
    for a, b in model.get("podklad", []):
        msp.add_line(a, b, dxfattribs={"layer": PODKLAD}).set_xdata(APP_SKEN, [(1000, "cara")])
        n += 1
    return n


RASTER_CLASSES = ("RASTERVARIABLES", "IMAGE", "IMAGEDEF", "IMAGEDEF_REACTOR")


def _strip_raster_classes(text: str) -> tuple[str, list]:
    """
    ezdxf zapisuje do CLASSES vždy třídu RASTERVARIABLES (aplikace ISM), i když výkres žádný rastr nemá.
    AutoCAD 2027 pak při otevření hlásí „Proxy informace – chybějící aplikace ISM“. Bez rastru ji nepotřebujeme.
    Vrací (text, seznam tříd, které zůstaly).
    """
    import re
    i0 = text.find("\nCLASSES\n")
    i1 = text.find("\nENDSEC", i0) if i0 >= 0 else -1
    if i0 < 0 or i1 < 0:
        return text, []
    body = text[i0:i1]
    if re.search(r"\n *0\n(IMAGE|IMAGEDEF)\n", text[i1:]):      # rastr ve výkresu je → třídy nechat
        return text, re.findall(r"\n *1\n([A-Z_0-9]+)\n", body)
    parts = re.split(r"(?=\n *0\nCLASS\n)", body)
    keep = [pt for pt in parts if not re.match(r"\n *0\nCLASS\n *1\n(" + "|".join(RASTER_CLASSES) + r")\n", pt)]
    body2 = "".join(keep)
    return text[:i0] + body2 + text[i1:], re.findall(r"\n *1\n([A-Z_0-9]+)\n", body2)


def square_size(model: dict, image_px) -> tuple[int, int]:
    """rozměr obrázku skenu se čtvercovými pixely v mm modelu (AutoCAD připojuje rastr jen s jedním měřítkem)"""
    A = _px_affine(model)
    iw, ih = image_px
    W, H = model["sheet"]["px"]
    ratio = (abs(A["ky"]) * H) / (abs(A["kx"]) * W)          # skutečná výška / šířka listu
    return int(iw), max(1, int(round(iw * ratio)))


def attach_info(model: dict, image_name: str, image_px) -> dict:
    """
    Kam a jak velký sken připojit v AutoCADu (obrázek musí mít čtvercové pixely – viz square_size).
    Rastr se do DXF nedává: třídy IMAGE/IMAGEDEF/RASTERVARIABLES (aplikace ISM) vyvolávají v AutoCADu
    při otevření DXF hlášku „Proxy informace – chybějící aplikace ISM“ (ověřeno v AutoCADu 2027, zápis 25).
    """
    A = _px_affine(model)
    W, H = model["sheet"]["px"]
    width = abs(A["kx"]) * W
    height = abs(A["ky"]) * H
    ins = (A["x0"], A["y0"] + A["ky"] * H)
    script = "\r\n".join([
        "_.-LAYER", "_ON", "SKEN", "_THAW", "SKEN", "",
        "_.CLAYER", "SKEN",
        "_.-IMAGE", "_ATTACH", f'"{image_name}"', f"{ins[0]:.3f},{ins[1]:.3f}", f"{width:.3f}", "0",
        "_.DRAWORDER", "_L", "", "_B",
        "_.CLAYER", "0",
        "_.ZOOM", "_E", ""])
    return {"image": image_name, "insert": [round(ins[0], 3), round(ins[1], 3)], "width": round(width, 3),
            "height": round(height, 3), "px": [int(image_px[0]), int(image_px[1])], "script": script}


def _image(doc, msp, model, image_name, image_px):
    """sken jako rastr ve vypnuté hladině SKEN – vložený lineárním převodem px → mm, takže leží přesně pod výkresem"""
    if not (image_name and image_px):
        return
    A = _px_affine(model)
    W, H = model["sheet"]["px"]
    iw, ih = image_px
    fx, fy = W / iw, H / ih                      # obrázek exportu může být zmenšený
    img_def = doc.add_image_def(filename=image_name, size_in_pixel=(iw, ih))
    sw, sh = model["sheet"]["w"], model["sheet"]["h"]
    im = msp.add_image(img_def, insert=(0, 0), size_in_units=(sw, sh), rotation=0, dxfattribs={"layer": "SKEN"})
    # levý dolní roh obrázku = px (0, H); u = +1 px vpravo, v = +1 px nahoru (řádky obrázku rostou dolů)
    im.dxf.insert = (A["x0"], A["y0"] + A["ky"] * H, 0)
    im.dxf.u_pixel = (A["kx"] * fx, 0, 0)
    im.dxf.v_pixel = (0, -A["ky"] * fy, 0)


def _extents(model, S):
    """rozsah tisknuté kresby (zdi, kóty, osy, texty) v mm modelu"""
    xs, ys = [], []

    def add(p):
        xs.append(p[0]); ys.append(p[1])
    for loops in model.get("walls", {}).values():
        for lp in loops:
            for p in lp:
                add(p)
    for d in model.get("dims", []):
        add(d["p1"]); add(d["p2"])
    for ax in model.get("axes", []):
        add(ax["p1"]); add(ax["p2"])
        if ax.get("bubble"):
            r = ax.get("r") or 5 * S
            add((ax["bubble"][0] - r, ax["bubble"][1] - r)); add((ax["bubble"][0] + r, ax["bubble"][1] + r))
    for k in ("texts", "marks", "levels"):
        for t in model.get(k, []):
            add(t["p"])
    for ln in model.get("lines", []):
        add(ln["p1"]); add(ln["p2"])
    if not xs:
        return None
    m = 8 * S
    return (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)


def _layout_ext(doc, S, ext):
    """rozvržení: nejmenší formát ISO na šířku, do kterého se vejde tisknutá kresba v měřítku 1:S, výřez na střed"""
    x0, y0, x1, y1 = ext
    w, h = x1 - x0, y1 - y0
    pw, ph = w / S, h / S
    land = pw >= ph
    a, b = (pw, ph) if land else (ph, pw)
    fmt, fw, fh = next(((n, W_, H_) for n, W_, H_ in SHEETS if W_ - 20 >= a and H_ - 20 >= b), SHEETS[-1])
    if not land:
        fw, fh = fh, fw
    sc = f"1-{S:.0f}" if S >= 1 else f"{1 / S:.0f}-1"
    name = f"{fmt} {sc}"
    if "Layout1" in doc.layouts:
        doc.layouts.rename("Layout1", name)
    lay = doc.layouts.get(name) if name in doc.layouts else doc.layouts.new(name)
    lay.page_setup(size=(fw, fh), margins=(0, 0, 0, 0), units="mm", scale=(1, 1),
                   name=f"ISO_full_bleed_{fmt}_({max(fw, fh):.2f}_x_{min(fw, fh):.2f}_MM)", device="DWG To PDF.pc3")
    try:
        lay.dxf_layout.dxf.current_style_sheet = "monochrome.ctb"
    except Exception:  # noqa: BLE001
        pass
    vw, vh = fw - 20, fh - 20                   # okraj 10 mm
    vp = lay.add_viewport(center=(fw / 2, fh / 2), size=(vw, vh), view_center_point=((x0 + x1) / 2, (y0 + y1) / 2), view_height=vh * S,
                          dxfattribs={"layer": "VYREZY"})
    vp.dxf.flags = vp.dxf.flags | 16384
    return name


def _purge_all(doc, msp):
    """smaže prázdné hladiny mimo základní sadu (projektant nemá v souboru 60 prázdných hladin)"""
    used = {e.dxf.layer for e in msp}
    for lay in list(doc.layers):
        n = lay.dxf.name
        if n not in used and n not in KEEP_LAYERS and n != "VYREZY":
            try:
                doc.layers.remove(n)
            except Exception:  # noqa: BLE001
                pass


def export(model: dict, image_name: str | None = None, image_px=None, embed_image: bool = False, styl=None) -> tuple[str, dict]:
    """čistý výkres podle porozumění (zápis 25) → (DXF jako text, zpráva z kontroly souboru)
    styl: styl kanceláře (kancelar.nacti – JSON / dict / Styl); bez něj standardní hladiny appky (zápis 40)"""
    from . import kancelar
    styl = kancelar.nacti(styl)
    S = float(model.get("scale_den") or 100)
    doc = ezdxf.new("R2013", setup=False)
    _setup(doc, S)
    kancelar.dxf_priprav(doc, styl, S)
    if PODKLAD not in doc.layers:
        doc.layers.add(PODKLAD, color=8, linetype="Continuous", lineweight=13).off()
    _blocks(doc)
    unit = (model.get("drawing") or {}).get("dimension_unit") or "cm"
    ds = doc.dimstyles.get("KOTY")
    if unit == "cm":
        ds.dxf.dimlfac = 0.1
    elif unit == "m":
        ds.dxf.dimlfac = 0.001
        ds.dxf.dimdec = 2
    msp = doc.modelspace()
    sw, sh = model["sheet"]["w"], model["sheet"]["h"]

    n_walls = _wall_polylines(msp, model, S)
    _region_hatches(msp, model, S)
    plan = plan_labels(model, S)
    _openings(msp, model, S, plan)
    _dims(msp, model, S, plan)
    _axes(msp, model, S)
    _marks(msp, model, S, plan)
    _levels(msp, model, S, plan)
    _insulation(msp, model, S)
    for t in model.get("texts", []):
        layer = "RAZITKO" if t.get("category") == "title_block" else "TEXT"
        _text(msp, t["text"], t["p"], t["h"], layer, t.get("rot", 0))
    for nt in model.get("notes", []):
        mt = msp.add_mtext(nt["text"], dxfattribs={"layer": "TEXT", "style": "CZ", "char_height": nt["h"], "width": nt["w"]})
        mt.set_location(nt["p"], attachment_point=1)
    for r in model.get("rooms", []):
        x, y = r["p"]
        lines = [r.get("number"), r.get("name")]
        if r.get("area_written"):
            lines.append(f"{r['area_written']:.2f} m²".replace(".", ","))
        elif r.get("area_calc"):
            lines.append(f"{r['area_calc']:.2f} m²".replace(".", ","))
        if r.get("floor"):
            lines.append(r["floor"])
        lines = [l for l in lines if l]
        hgt = 3.5 * S
        for k, l in enumerate(lines):
            _text(msp, l, (x, y + (len(lines) / 2 - k - 0.5) * hgt * 1.6), hgt if k < 2 else 2.5 * S, "MISTNOSTI")
    for ln in model.get("lines", []):
        msp.add_line(ln["p1"], ln["p2"], dxfattribs={"layer": LINE_LAYER.get(ln["kind"], "HRANY_POHLED")})
    for st in model.get("stairs", []):
        for a, b in st["lines"]:
            msp.add_line(a, b, dxfattribs={"layer": "SCHODY"})
    for sy in model.get("symbols", []):
        x0, y0, x1, y1 = sy["box"]
        lay = "OTVORY_PROSTUPY" if sy.get("kind") in ("penetration", "shaft") else "SYMBOLY"
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": lay})
        lab = sy.get("label") or SYMBOL_CZ.get(sy.get("kind"), "")
        if lab:
            _text(msp, lab, ((x0 + x1) / 2, (y0 + y1) / 2), 2.5 * S, lay)

    # ---------------- kontrola (netiskne se): nečitelná a nepotvrzená nejistá místa
    for u in model.get("unreadable", []):
        x0, y0, x1, y1 = u["box"]
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "KONTROLA"})
        _text(msp, "NEČITELNÉ: " + (u.get("what") or ""), ((x0 + x1) / 2, y1 + 2.5 * S), 2.5 * S, "KONTROLA")
    n = 0
    for wn in model.get("warnings", []):
        if wn.get("p") is None or wn.get("level") != "warn":
            continue
        n += 1
        msp.add_circle(wn["p"], 4 * S, dxfattribs={"layer": "KONTROLA"})
        _text(msp, f"!{n}", (wn["p"][0] + 5 * S, wn["p"][1] + 3 * S), 2.5 * S, "KONTROLA")
        wn["marker"] = n

    n_podklad = _podklad(msp, model)
    attach = None
    if image_name and image_px:
        if embed_image:
            _image(doc, msp, model, image_name, image_px)
        else:
            attach = attach_info(model, image_name, image_px)

    # ---------------- legenda materiálů – jen materiály, které jsou na výkrese šrafované
    mats = [m_ for m_, lps in model.get("walls", {}).items() if lps and m_ != "unknown"]
    ext = _extents(model, S) or (0, 0, sw, sh)
    if mats:
        lx, ly = ext[2] + 5 * S, ext[3] - 5 * S
        _text(msp, "LEGENDA MATERIÁLŮ", (lx, ly), 3.5 * S, "LEGENDA", align=TextEntityAlignment.LEFT)
        for k, mat in enumerate(mats):
            y = ly - (k + 1) * 9 * S
            box = [(lx, y - 3 * S), (lx + 12 * S, y - 3 * S), (lx + 12 * S, y + 3 * S), (lx, y + 3 * S)]
            msp.add_lwpolyline(box, close=True, dxfattribs={"layer": "LEGENDA"})
            for pat, sc, ang in (HATCH.get(mat, []) if _hatch_material(model, mat) else []):   # příčky bez šrafy → prázdný vzorek
                h = msp.add_hatch(color=256, dxfattribs={"layer": "LEGENDA"})
                h.set_pattern_fill(pat, scale=sc * S, angle=ang)
                h.paths.add_polyline_path(box, is_closed=True)
            _text(msp, MAT_CZ.get(mat, mat), (lx + 16 * S, y), 2.5 * S, "LEGENDA", align=TextEntityAlignment.MIDDLE_LEFT)
        ext = (ext[0], ext[1], lx + 16 * S + max(len(MAT_CZ.get(m_, m_)) for m_ in mats) * 2.0 * S + 5 * S, ext[3])

    _layer_props(doc)
    if PODKLAD in doc.layers:
        doc.layers.get(PODKLAD).dxf.plot = 0
        doc.layers.get(PODKLAD).description = "obtažené tahy ze skenu – jen podklad, vypnuto, netiskne se"
    if "SKEN" in doc.layers:
        doc.layers.get("SKEN").off()
    _header(doc, S)
    layout_name = _layout_ext(doc, S, ext)
    _purge_all(doc, msp)
    styl_rep = kancelar.dxf_dokonci(doc, styl, S)
    doc.set_modelspace_vport(height=(ext[3] - ext[1]) * 1.1, center=((ext[0] + ext[2]) / 2, (ext[1] + ext[3]) / 2))
    auditor = doc.audit()
    plotted = sum(1 for e in msp if doc.layers.get(e.dxf.layer).dxf.plot != 0 and doc.layers.get(e.dxf.layer).is_on())
    report = {"errors": len(auditor.errors), "fixes": len(auditor.fixes), "entities": len(msp), "plotted": plotted,
              "messages": [str(e.message) for e in auditor.errors][:20], "podklad": n_podklad, "walls_polylines": n_walls,
              "layout": layout_name, "kresba_nahrazena": 0, "attach": attach,
              "popisky_posunute": len(plan["moved"]), "popisky_kolize": popisky.kolize(plan["boxes"])}
    if styl_rep:
        report["styl_kancelare"] = styl_rep
    buf = io.StringIO()
    doc.write(buf)
    text, report["classes"] = _strip_raster_classes(buf.getvalue())
    return text, report


def export_podklad(sheet_mm, sheet_px, segments, image_name=None, image_px=None, S=100.0) -> tuple[str, dict]:
    """
    Bez čtení Claudem: jen PODKLAD K PŘEKRESLENÍ (ne hotový výkres) – čáry ze skenu v hladině PODKLAD,
    sken v hladině SKEN a zřetelné označení. Měřítko neznámé → model 1:1 v mm papíru × S.
    """
    doc = ezdxf.new("R2013", setup=False)
    _linetypes(doc)
    doc.styles.add("CZ", font="arial.ttf")
    doc.layers.add(PODKLAD, color=8, lineweight=13)
    doc.layers.add("SKEN", color=7, lineweight=13)
    doc.layers.add("KONTROLA", color=1, lineweight=35)
    msp = doc.modelspace()
    sw, sh = sheet_mm
    W, H = sheet_px
    k = sw / W
    for x1, y1, x2, y2 in segments:
        msp.add_line((x1 * k, sh - y1 * k), (x2 * k, sh - y2 * k), dxfattribs={"layer": PODKLAD})
    attach = None
    if image_name and image_px:                  # rastr ne do DXF (hláška ISM v AutoCADu) – připojí ho skript
        attach = attach_info({"sheet": {"px": [W, H], "w": sw, "h": sh}, "px_affine": {"x0": 0.0, "kx": k, "y0": sh, "ky": -k}},
                             image_name, image_px)
    t = msp.add_text("PODKLAD K PŘEKRESLENÍ – NENÍ HOTOVÝ VÝKRES (výkres nebyl přečten, rozměry nejsou podle kót)",
                     height=5 * S, dxfattribs={"layer": "KONTROLA", "style": "CZ"})
    t.set_placement((0, sh + 8 * S), align=TextEntityAlignment.BOTTOM_LEFT)
    for lay in doc.layers:
        if lay.dxf.name in (PODKLAD, "SKEN", "KONTROLA"):
            lay.dxf.plot = 0
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    doc.header["$TEXTSTYLE"] = "CZ"
    doc.set_modelspace_vport(height=sh * 1.2, center=(sw / 2, sh / 2))
    aud = doc.audit()
    buf = io.StringIO()
    doc.write(buf)
    text, classes = _strip_raster_classes(buf.getvalue())
    return text, {"errors": len(aud.errors), "entities": len(msp), "podklad": len(segments), "kind": "podklad", "attach": attach,
                  "classes": classes}
