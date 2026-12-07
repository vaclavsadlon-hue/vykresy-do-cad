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
    ("OKNA", 4, "Continuous", 25, True),
    ("DVERE", 30, "Continuous", 25, True),
    ("KOTY", 2, "Continuous", 18, True),
    ("TEXT", 7, "Continuous", 25, True),
    ("MISTNOSTI", 5, "Continuous", 25, True),
    ("MISTNOSTI_OBRYS", 9, "DASHED", 13, True),
    ("SCHODY", 6, "Continuous", 25, True),
    ("SYMBOLY", 6, "Continuous", 18, True),
    ("CARY_OSTATNI", 3, "Continuous", 18, True),
    ("SKRYTE", 8, "DASHED", 18, True),
    ("OSY", 1, "DASHDOT", 18, True),
    ("RAZITKO", 8, "Continuous", 25, True),
    ("RAM_LISTU", 9, "Continuous", 13, True),
    ("KONTROLA", 1, "Continuous", 35, True),
    ("PODKLAD_NEZARAZENO", 211, "Continuous", 13, True),
    ("PODKLAD_CARY", 251, "Continuous", 9, False),
    ("SKEN", 7, "Continuous", 13, True),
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


def _setup(doc, S):
    doc.header["$INSUNITS"] = 4          # mm
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LTSCALE"] = S * 0.5
    doc.header["$PSLTSCALE"] = 0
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
        ds.dxf.dimexe = 1.5
        ds.dxf.dimexo = 1.0
        ds.dxf.dimgap = 0.8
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


def export(model: dict, image_name: str | None = None, image_px=None) -> tuple[str, dict]:
    """vrací (DXF jako text, zpráva z kontroly souboru)"""
    S = float(model.get("scale_den") or 100)
    doc = ezdxf.new("R2013", setup=True)
    _setup(doc, S)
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
    for mat, loops in model.get("walls", {}).items():
        for lp in loops:
            pass
        if not loops:
            continue
        for pat, sc, ang in HATCH.get(mat, HATCH["unknown"]):
            h = msp.add_hatch(color=256, dxfattribs={"layer": "ZDIVO_SRAFA"})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            for lp in loops:
                h.paths.add_polyline_path(lp, is_closed=True)
    for a, b in model.get("outlines", []):
        msp.add_line(a, b, dxfattribs={"layer": "ZDIVO"})
    for dw in model.get("diag_walls", []):
        msp.add_lwpolyline(dw["pts"], close=True, dxfattribs={"layer": "ZDIVO"})
        for pat, sc, ang in HATCH.get(dw["material"], HATCH["unknown"]):
            h = msp.add_hatch(color=256, dxfattribs={"layer": "ZDIVO_SRAFA"})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            h.paths.add_polyline_path(dw["pts"], is_closed=True)

    # ---------------- otvory
    for op in model.get("openings", []):
        x0, y0, x1, y1 = op["rect"]
        horiz = op["wall_o"] == "h"
        kind = op["kind"]
        if kind in ("window",):
            # rám na lících + sklo uprostřed
            if horiz:
                ym = (y0 + y1) / 2
                for y in (y0, y1):
                    msp.add_line((x0, y), (x1, y), dxfattribs={"layer": "OKNA"})
                g = min(0.4 * S, 0.15 * (y1 - y0))          # dvojitá čára skla ±0,4 mm na papíře
                msp.add_line((x0, ym - g), (x1, ym - g), dxfattribs={"layer": "OKNA"})
                msp.add_line((x0, ym + g), (x1, ym + g), dxfattribs={"layer": "OKNA"})
            else:
                xm = (x0 + x1) / 2
                for x in (x0, x1):
                    msp.add_line((x, y0), (x, y1), dxfattribs={"layer": "OKNA"})
                g = min(0.4 * S, 0.15 * (x1 - x0))
                msp.add_line((xm - g, y0), (xm - g, y1), dxfattribs={"layer": "OKNA"})
                msp.add_line((xm + g, y0), (xm + g, y1), dxfattribs={"layer": "OKNA"})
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
                leaf_end = (hx, hy + side * width)
                msp.add_line((hx, hy), leaf_end, dxfattribs={"layer": "DVERE"})
                a_leaf = 90 if side > 0 else 270
                a_jamb = 0 if ox > hx else 180
            else:
                hy = y0 if abs(hinge[1] - y0) <= abs(hinge[1] - y1) else y1
                side = 1 if swing[0] > (x0 + x1) / 2 else -1
                hx = x1 if side > 0 else x0
                oy = y1 if hy == y0 else y0
                leaf_end = (hx + side * width, hy)
                msp.add_line((hx, hy), leaf_end, dxfattribs={"layer": "DVERE"})
                a_leaf = 0 if side > 0 else 180
                a_jamb = 90 if oy > hy else 270
            s_a, e_a = sorted([a_leaf, a_jamb])
            if e_a - s_a > 180:
                s_a, e_a = e_a, s_a + 360
            msp.add_arc((hx, hy), width, s_a, e_a, dxfattribs={"layer": "DVERE"})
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
    lay_of = {"hidden": "SKRYTE", "axis": "OSY", "stairs": "SCHODY"}
    for ln in model.get("lines", []):
        msp.add_line(ln["p1"], ln["p2"], dxfattribs={"layer": lay_of.get(ln["kind"], "CARY_OSTATNI")})
    for st in model.get("stairs", []):
        for a, b in st["lines"]:
            msp.add_line(a, b, dxfattribs={"layer": "SCHODY"})
    for sy in model.get("symbols", []):
        x0, y0, x1, y1 = sy["box"]
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "SYMBOLY"})
        _text(msp, sy.get("label") or sy.get("kind"), ((x0 + x1) / 2, (y0 + y1) / 2), 1.8 * S, "SYMBOLY")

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

    # ---------------- legenda materiálů
    lx, ly = sw + 10 * S, sh - 10 * S
    _text(msp, "LEGENDA MATERIÁLŮ", (lx, ly), 3 * S, "TEXT", align=TextEntityAlignment.LEFT)
    for k, mat in enumerate(model.get("walls", {}).keys()):
        y = ly - (k + 1) * 9 * S
        box = [(lx, y - 3 * S), (lx + 12 * S, y - 3 * S), (lx + 12 * S, y + 3 * S), (lx, y + 3 * S)]
        msp.add_lwpolyline(box, close=True, dxfattribs={"layer": "ZDIVO"})
        for pat, sc, ang in HATCH.get(mat, HATCH["unknown"]):
            h = msp.add_hatch(color=256, dxfattribs={"layer": "ZDIVO_SRAFA"})
            h.set_pattern_fill(pat, scale=sc * S, angle=ang)
            h.paths.add_polyline_path(box, is_closed=True)
        _text(msp, MAT_CZ.get(mat, mat), (lx + 16 * S, y), 2.5 * S, "TEXT", align=TextEntityAlignment.MIDDLE_LEFT)

    doc.set_modelspace_vport(height=sh * 1.1, center=(sw / 2, sh / 2))
    auditor = doc.audit()
    report = {"errors": len(auditor.errors), "fixes": len(auditor.fixes),
              "entities": len(msp), "messages": [str(e.message) for e in auditor.errors][:20]}
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue(), report
