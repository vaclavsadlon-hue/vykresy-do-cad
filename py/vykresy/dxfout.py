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


def export(model: dict, image_name: str | None = None, image_px=None) -> tuple[str, dict]:
    """vrací (DXF jako text, zpráva z kontroly souboru)"""
    S = float(model.get("scale_den") or 100)
    # bez setup=True: ezdxf jinak přidá ~25 písem OpenSans, 12 kótovacích stylů EZ_* a palcové typy čar (zápis 23)
    doc = ezdxf.new("R2013", setup=False)
    _setup(doc, S)
    _blocks(doc)
    # měřená hodnota kóty (když uživatel text kóty smaže) v jednotkách předlohy
    unit = (model.get("drawing") or {}).get("dimension_unit") or "cm"
    ds = doc.dimstyles.get("KOTY")
    if unit == "cm":
        ds.dxf.dimlfac = 0.1
    elif unit == "m":
        ds.dxf.dimlfac = 0.001
        ds.dxf.dimdec = 2
    msp = doc.modelspace()
    sw, sh = model["sheet"]["w"], model["sheet"]["h"]

    # rámeček listu (pomáhá podložit sken)
    msp.add_lwpolyline([(0, 0), (sw, 0), (sw, sh), (0, sh)], close=True, dxfattribs={"layer": "RAM_LISTU"})

    # ---------------- zdivo
    # hladiny podle pravidel bod 9: obrysy ZDIVO_NOSNE / ZDIVO_PRICKY, šrafy SRAFA_<materiál> (dřív ZDIVO a ZDIVO_SRAFA)
    for mat, loops in model.get("walls", {}).items():
        if not loops:
            continue
        for pat, sc, ang in HATCH.get(mat, HATCH["unknown"]):
            h = msp.add_hatch(color=256, dxfattribs={"layer": WALL_HATCH_LAYER.get(mat, "SRAFA_OSTATNI")})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            for lp in loops:
                h.paths.add_polyline_path(lp, is_closed=True)
    outl = model.get("outlines", [])
    for (a, b), lay in zip(outl, _wall_layer_of(outl, model.get("walls", {}))):
        msp.add_line(a, b, dxfattribs={"layer": lay})
    for dw in model.get("diag_walls", []):
        msp.add_lwpolyline(dw["pts"], close=True, dxfattribs={"layer": "ZDIVO_PRICKY" if dw["material"] == "partition" else "ZDIVO_NOSNE"})
        for pat, sc, ang in HATCH.get(dw["material"], HATCH["unknown"]):
            h = msp.add_hatch(color=256, dxfattribs={"layer": WALL_HATCH_LAYER.get(dw["material"], "SRAFA_OSTATNI")})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            h.paths.add_polyline_path(dw["pts"], is_closed=True)

    # ---------------- otvory
    for op in model.get("openings", []):
        x0, y0, x1, y1 = op["rect"]
        horiz = op["wall_o"] == "h"
        kind = op["kind"]
        if kind in ("window",):
            # blok OKNO: rám na lících + dvojitá čára skla, atributy OZNACENI a SIRKA (výpis oken příkazem DATAEXTRACTION)
            _window(msp, x0, y0, x1, y1, horiz, op.get("label"))
            if op.get("label"):
                c = ((x0 + x1) / 2, (y0 + y1) / 2)
                off = 3.5 * S * 0.5
                p = (c[0], (y1 + off) if horiz else c[1]) if horiz else ((x1 + off), c[1])
                _text(msp, op["label"], p, 2.0 * S, "OKNA", 0 if horiz else 90)
        elif kind in ("door", "double_door", "gate"):
            width = (x1 - x0) if horiz else (y1 - y0)
            hinge, swing = op.get("hinge"), op.get("swing")
            if hinge is None or swing is None:
                # bez informace: pant na začátku, otevírání nahoru/doprava
                hinge = (x0, y1) if horiz else (x1, y0)
                swing = (x0, y1 + width) if horiz else (x1 + width, y0)
            if horiz:
                hx = x0 if abs(hinge[0] - x0) <= abs(hinge[0] - x1) else x1
                side = 1 if swing[1] > (y0 + y1) / 2 else -1
                hy = y1 if side > 0 else y0
                ox = x1 if hx == x0 else x0
                a_leaf = 90 if side > 0 else 270
                a_jamb = 0 if ox > hx else 180
            else:
                hy = y0 if abs(hinge[1] - y0) <= abs(hinge[1] - y1) else y1
                side = 1 if swing[0] > (x0 + x1) / 2 else -1
                hx = x1 if side > 0 else x0
                oy = y1 if hy == y0 else y0
                a_leaf = 0 if side > 0 else 180
                a_jamb = 90 if oy > hy else 270
            # blok DVERE (křídlo + oblouk otevírání), atributy OZNACENI a SIRKA
            _door(msp, (hx, hy), a_leaf, a_jamb, width, op.get("label"))
            if op.get("label"):
                # popis na opačnou stranu, než se dveře otevírají (nepřekrývá zeď ani oblouk)
                off = 2.0 * S
                if horiz:
                    c = ((x0 + x1) / 2, (y0 - off) if side > 0 else (y1 + off))
                else:
                    c = ((x0 - off) if side > 0 else (x1 + off), (y0 + y1) / 2)
                _text(msp, op["label"], c, 1.8 * S, "DVERE", 0 if horiz else 90)
        else:
            if op.get("label"):
                _text(msp, op["label"], ((x0 + x1) / 2, (y0 + y1) / 2), 1.8 * S, "OKNA", 0 if horiz else 90)

    # ---------------- kóty
    for d in model.get("dims", []):
        try:
            kw = {"dimstyle": "KOTY", "dxfattribs": {"layer": "KOTY"}}
            # text kóty jako na předloze (v cm, „12⁵“); skutečná hodnota zůstává v geometrii
            if d.get("override"):
                kw["text"] = str(d["override"])
            elif d.get("text"):
                kw["text"] = str(d["text"])
            if d["type"] == "linear":
                dim = msp.add_linear_dim(base=d["base"], p1=d["p1"], p2=d["p2"], angle=d["angle"], **kw)
            else:
                dim = msp.add_aligned_dim(p1=d["p1"], p2=d["p2"], distance=3 * S * 0.1, **kw)
            dim.render()
        except Exception as e:  # noqa: BLE001 – vadná kóta nesmí shodit celý export
            model.setdefault("warnings", []).append({"level": "warn", "text": f"Kótu „{d.get('text')}“ nešlo vytvořit: {e}", "x": None, "y": None, "kind": "dim"})

    # ---------------- texty
    for t in model.get("texts", []):
        layer = "RAZITKO" if t.get("category") == "title_block" else "TEXT"
        _text(msp, t["text"], t["p"], t["h"], layer, t.get("rot", 0))

    # ---------------- místnosti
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
        hgt = 3.0 * S
        for k, l in enumerate(lines):
            _text(msp, l, (x, y + (len(lines) / 2 - k - 0.5) * hgt * 1.6), hgt if k < 2 else 2.5 * S, "MISTNOSTI")
        for lp in r.get("loops", []):
            msp.add_lwpolyline(lp, close=True, dxfattribs={"layer": "MISTNOSTI_OBRYS"})

    # ---------------- ostatní čáry, schody, symboly
    lay_of = {"hidden": "SKRYTE", "axis": "OSY", "stairs": "SCHODY", "hidden_above": "HRANY_NAD", "section_line": "REZY_ROVINY",
              "terrain": "TEREN", "slab_diagonal": "OTVORY_PROSTUPY", "penetration_cross": "OTVORY_PROSTUPY"}
    for ln in model.get("lines", []):
        msp.add_line(ln["p1"], ln["p2"], dxfattribs={"layer": lay_of.get(ln["kind"], "CARY_OSTATNI")})
    for st in model.get("stairs", []):
        for a, b in st["lines"]:
            msp.add_line(a, b, dxfattribs={"layer": "SCHODY"})
    for sy in model.get("symbols", []):
        x0, y0, x1, y1 = sy["box"]
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "SYMBOLY"})
        _text(msp, sy.get("label") or sy.get("kind"), ((x0 + x1) / 2, (y0 + y1) / 2), 1.8 * S, "SYMBOLY")

    # ---------------- úplná kresba ze skenu (vektory, šrafy, izolace, výšky, doplněné kóty)
    if model.get("vector"):
        _vector(msp, model, S)

    # ---------------- kontrola
    n = 0
    for u in model.get("unreadable", []):
        x0, y0, x1, y1 = u["box"]
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "KONTROLA"})
        _text(msp, "NEČITELNÉ: " + (u.get("what") or ""), ((x0 + x1) / 2, y1 + 2.5 * S), 2.0 * S, "KONTROLA")
    for wn in model.get("warnings", []):
        if wn.get("p") is None or wn.get("level") != "warn":
            continue
        n += 1
        msp.add_circle(wn["p"], 4 * S, dxfattribs={"layer": "KONTROLA"})
        _text(msp, f"!{n}", (wn["p"][0] + 5 * S, wn["p"][1] + 3 * S), 2.5 * S, "KONTROLA")
        wn["marker"] = n
    for a, b in model.get("unexplained", []):
        msp.add_line(a, b, dxfattribs={"layer": "PODKLAD_NEZARAZENO"})
    for a, b in model.get("podklad", []):
        msp.add_line(a, b, dxfattribs={"layer": "PODKLAD_CARY"})

    # ---------------- sken jako podklad
    if image_name and image_px:
        img_def = doc.add_image_def(filename=image_name, size_in_pixel=tuple(image_px))
        msp.add_image(img_def, insert=(0, 0), size_in_units=(sw, sh), rotation=0, dxfattribs={"layer": "SKEN"})

    # ---------------- legenda materiálů (jen když jsou materiály; vše v hladině LEGENDA – zápis 23)
    mats = [m_ for m_, lps in model.get("walls", {}).items() if lps]
    if mats:
        lx, ly = sw + 10 * S, sh - 10 * S
        _text(msp, "LEGENDA MATERIÁLŮ", (lx, ly), 3 * S, "LEGENDA", align=TextEntityAlignment.LEFT)
        for k, mat in enumerate(mats):
            y = ly - (k + 1) * 9 * S
            box = [(lx, y - 3 * S), (lx + 12 * S, y - 3 * S), (lx + 12 * S, y + 3 * S), (lx, y + 3 * S)]
            msp.add_lwpolyline(box, close=True, dxfattribs={"layer": "LEGENDA"})
            for pat, sc, ang in HATCH.get(mat, HATCH["unknown"]):
                h = msp.add_hatch(color=256, dxfattribs={"layer": "LEGENDA"})
                h.set_pattern_fill(pat, scale=sc * S, angle=ang)
                h.paths.add_polyline_path(box, is_closed=True)
            _text(msp, MAT_CZ.get(mat, mat), (lx + 16 * S, y), 2.5 * S, "LEGENDA", align=TextEntityAlignment.MIDDLE_LEFT)

    # ---------------- soubor pro AutoCAD (zápis 23): dvojí kresba, hlavička, hladiny, rozvržení, úklid
    _layer_props(doc)
    n_dup = _replace_duplicates(doc, msp, S, sw, sh, APP_SKEN)
    _header(doc, S)
    layout_name = _layout(doc, S, sw, sh)
    _purge_layers(doc, msp)
    doc.set_modelspace_vport(height=sh * 1.1, center=(sw / 2, sh / 2))
    auditor = doc.audit()
    report = {"errors": len(auditor.errors), "fixes": len(auditor.fixes),
              "entities": len(msp), "messages": [str(e.message) for e in auditor.errors][:20],
              "kresba_nahrazena": n_dup, "layout": layout_name}
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue(), report
