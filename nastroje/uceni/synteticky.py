"""Náhradní „projekt“ ze syntetiky: hotový CAD výkres (jak by ho nakreslil projektant) + čtení appky.

Z tests/data/ground_truth.json vznikne v knihovně složka `_synteticky/`:
  vykres.dxf      – CAD výkres ve stylu kanceláře: hladiny A-*, kótovací styl, bloky OKNO/DVERE/MISTNOST s atributy,
                    razítko v rozvržení, šrafy zdí, kóty DIMENSION, počátek posunutý jako ve skutečném projektu
  vykres.dwg      – totéž přes AutoCAD (je-li na PC), aby se ověřila cesta DWG → DXF
  sken.png        – vykres_300dpi.png (ruční výkres 300 DPI)
  cteni_model.json– model výkresu z appky (simulované čtení tests/fake_ai.py + jádro), formát vykresy-model
"""
from __future__ import annotations

import os
import shutil
import sys

import ezdxf

from spolecne import ROOT, library_dir, read_json, test_data_dir, write_json

OX, OY = 100000.0, 50000.0     # posun počátku CAD výkresu (projektant nekreslí od 0,0)
HT = 9450.0                     # výška budovy v pravdě (y pravdy roste dolů → Y = HT − y)

LAYERS = [  # název, barva, typ čáry, tloušťka (1/100 mm)
    ("A-ZDI-NOSNE", 7, "Continuous", 50), ("A-ZDI-PRICKY", 7, "Continuous", 35), ("A-SRAFA", 8, "Continuous", 13),
    ("A-OKNA", 4, "Continuous", 25), ("A-DVERE", 30, "Continuous", 25), ("A-KOTY", 2, "Continuous", 18),
    ("A-TEXT", 7, "Continuous", 25), ("A-MISTNOSTI", 5, "Continuous", 25), ("A-RAZITKO", 7, "Continuous", 35),
    ("A-RAM", 7, "Continuous", 70), ("A-VIEWPORT", 9, "Continuous", 13),
]


def P(x, y):
    return (OX + x, OY + HT - y)


def _setup(doc):
    for name, color, lt, lw in LAYERS:
        doc.layers.add(name, color=color, linetype=lt, lineweight=lw)
    doc.layers.get("A-VIEWPORT").dxf.plot = 0
    doc.styles.add("KANC", font="isocp.shx").dxf.width = 0.8
    ds = doc.dimstyles.new("KANC_100")
    for k, v in dict(dimtxt=2.5, dimasz=0.0, dimtsz=1.5, dimexe=1.5, dimexo=1.0, dimgap=0.8, dimscale=100, dimdec=0,
                     dimtad=1, dimclrd=2, dimclre=2, dimclrt=7, dimtxsty="KANC", dimlfac=1.0, dimdli=7.0).items():
        ds.set_dxf_attrib(k, v)
    # blok okna: jednotkový (šířka 1 × tloušťka 1), měřítko = šířka × tloušťka zdi
    b = doc.blocks.new("OKNO", base_point=(0, 0))
    b.add_lwpolyline([(0, 0), (1, 0), (1, 1), (0, 1)], close=True, dxfattribs={"layer": "0"})
    b.add_line((0, 0.45), (1, 0.45))
    b.add_line((0, 0.55), (1, 0.55))
    b.add_attdef("OZN", (0.5, -0.3), dxfattribs={"height": 0.2, "style": "KANC"})
    # blok dveří: křídlo + oblouk, jednotková šířka
    b = doc.blocks.new("DVERE_L", base_point=(0, 0))
    b.add_line((0, 0), (0, 1))
    b.add_arc((0, 0), 1, 0, 90)
    b.add_attdef("OZN", (0.5, -0.2), dxfattribs={"height": 0.2, "style": "KANC"})
    # popis místnosti
    b = doc.blocks.new("MISTNOST", base_point=(0, 0))
    b.add_attdef("CISLO", (0, 400), dxfattribs={"height": 300, "style": "KANC"})
    b.add_attdef("NAZEV", (0, 0), dxfattribs={"height": 250, "style": "KANC"})
    b.add_attdef("PLOCHA", (0, -400), dxfattribs={"height": 250, "style": "KANC"})
    b.add_attdef("PODLAHA", (0, -750), dxfattribs={"height": 200, "style": "KANC"})
    # razítko A3 (mm papíru)
    b = doc.blocks.new("RAZITKO_A3", base_point=(0, 0))
    b.add_lwpolyline([(0, 0), (180, 0), (180, 40), (0, 40)], close=True)
    for y in (10, 20, 30):
        b.add_line((0, y), (180, y))
    for tag, (x, y) in {"AKCE": (3, 33), "INVESTOR": (3, 23), "VYPRACOVAL": (3, 13), "DATUM": (120, 13),
                        "NAZEV_VYKRESU": (3, 3), "MERITKO": (120, 3), "CISLO_VYKRESU": (160, 3)}.items():
        b.add_attdef(tag, (x, y), dxfattribs={"height": 3.0 if tag != "NAZEV_VYKRESU" else 4.0, "style": "KANC"})


def _faces(rects, holes):
    """hrany sjednocení obdélníků zdí bez otvorů (souřadnicová komprese) + nepřekrývající se obdélníky pro šrafu"""
    xs = sorted({v for r in rects + holes for v in (r[0], r[2])})
    ys = sorted({v for r in rects + holes for v in (r[1], r[3])})

    def inside(r, cx, cy):
        return r[0] < cx < r[2] and r[1] < cy < r[3]

    nx, ny = len(xs) - 1, len(ys) - 1
    cov = [[False] * ny for _ in range(nx)]
    for i in range(nx):
        for j in range(ny):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            cov[i][j] = any(inside(r, cx, cy) for r in rects) and not any(inside(h, cx, cy) for h in holes)
    segs = []
    for j in range(ny + 1):   # vodorovné hrany
        run = None
        for i in range(nx):
            a = cov[i][j - 1] if j > 0 else False
            b = cov[i][j] if j < ny else False
            if a != b:
                run = [xs[i], xs[i + 1]] if run is None else [run[0], xs[i + 1]]
            elif run:
                segs.append(((run[0], ys[j]), (run[1], ys[j])))
                run = None
        if run:
            segs.append(((run[0], ys[j]), (run[1], ys[j])))
    for i in range(nx + 1):   # svislé hrany
        run = None
        for j in range(ny):
            a = cov[i - 1][j] if i > 0 else False
            b = cov[i][j] if i < nx else False
            if a != b:
                run = [ys[j], ys[j + 1]] if run is None else [run[0], ys[j + 1]]
            elif run:
                segs.append(((xs[i], run[0]), (xs[i], run[1])))
                run = None
        if run:
            segs.append(((xs[i], run[0]), (xs[i], run[1])))
    cells = [(xs[i], ys[j], xs[i + 1], ys[j + 1]) for i in range(nx) for j in range(ny) if cov[i][j]]
    return segs, cells


def make_dxf(gt: dict, path: str) -> dict:
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4
    doc.header["$LTSCALE"] = 100
    doc.header["$DIMSTYLE"] = "KANC_100"
    _setup(doc)
    msp = doc.modelspace()
    E = 450.0
    walls = gt["walls"]
    # otvory jako obdélníky přes tloušťku zdi (souřadnice pravdy)
    holes, ops = [], []
    for side, a, b in gt["windows"]:
        if side == "top":
            r = (a, 0, b, E)
        elif side == "bottom":
            r = (a, HT - E, b, HT)
        elif side == "left":
            r = (0, a, E, b)
        else:
            r = (12450 - E, a, 12450, b)
        holes.append(r)
        ops.append(("okno", side in ("top", "bottom"), r, b - a))
    for orient, c0, c1, a, b in gt["doors"]:
        r = (c0, a, c1, b) if orient == "v" else (a, c0, b, c1)
        holes.append(r)
        ops.append(("dvere", orient == "h", r, b - a))
    for mat, layer in (("brick", "A-ZDI-NOSNE"), ("partition", "A-ZDI-PRICKY")):
        rects = [tuple(w["rect_mm"]) for w in walls if w["material"] == mat]
        others = [tuple(w["rect_mm"]) for w in walls if w["material"] != mat]
        segs, cells = _faces(rects, holes + (others if mat == "partition" else []))
        for p, q in segs:
            msp.add_line(P(*p), P(*q), dxfattribs={"layer": layer})
        h = msp.add_hatch(dxfattribs={"layer": "A-SRAFA"})
        h.set_pattern_fill("ANSI31" if mat == "brick" else "ANSI32", scale=20.0 if mat == "brick" else 10.0)
        for x0, y0, x1, y1 in cells:
            h.paths.add_polyline_path([P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)], is_closed=True)
    # okna a dveře jako bloky
    for i, (kind, horiz, r, w) in enumerate(ops):
        x0, y0, x1, y1 = r
        lbl = f"{int(w / 10)}/150" if kind == "okno" else f"{int(w / 10)}/197"
        if kind == "okno":
            if horiz:
                ins, rot, sx, sy = P(x0, y1), 0, w, y1 - y0
            else:
                ins, rot, sx, sy = P(x1, y1), 90, w, x1 - x0
            ref = msp.add_blockref("OKNO", ins, dxfattribs={"layer": "A-OKNA", "xscale": sx, "yscale": sy, "rotation": rot})
        else:
            if horiz:
                ins, rot = P(x0, y0), 0
            else:
                ins, rot = P(x1, y1), 90       # Y CAD roste opačně než y pravdy → začátek křídla dole
            ref = msp.add_blockref("DVERE_L", ins, dxfattribs={"layer": "A-DVERE", "xscale": w, "yscale": w, "rotation": rot})
        ref.add_auto_attribs({"OZN": lbl})
        for a in ref.attribs:
            a.dxf.layer = ref.dxf.layer
            a.dxf.height = 250
            a.dxf.rotation = 0
            a.dxf.width = 0.8
    # kóty
    nd = 0
    for orient, pos, pts in gt["dim_chains"]:
        for a, b in zip(pts, pts[1:]):
            if orient == "h":
                d = msp.add_linear_dim(base=P(a, pos), p1=P(a, pos + (300 if pos < 0 else -300)), p2=P(b, pos + (300 if pos < 0 else -300)),
                                       angle=0, dimstyle="KANC_100", dxfattribs={"layer": "A-KOTY"})
            else:
                d = msp.add_linear_dim(base=P(pos, a), p1=P(pos + (300 if pos < 0 else -300), a), p2=P(pos + (300 if pos < 0 else -300), b),
                                       angle=90, dimstyle="KANC_100", dxfattribs={"layer": "A-KOTY"})
            d.render()
            nd += 1
    # místnosti a texty
    for r in gt["rooms"]:
        ref = msp.add_blockref("MISTNOST", P(*r["pos_mm"]), dxfattribs={"layer": "A-MISTNOSTI"})
        ref.add_auto_attribs({"CISLO": r["number"], "NAZEV": r["name"], "PLOCHA": f"{r['area']:.2f}".replace(".", ",") + " m²", "PODLAHA": r["floor"]})
    ox, oy = gt["origin_paper_mm"]
    S = gt["scale"]
    for s, (x, y), h in [("PŮDORYS 1.NP", (205, 22), 6), ("M 1:100", (205, 32), 4)]:
        msp.add_text(s, height=h * S, dxfattribs={"layer": "A-TEXT", "style": "KANC"}).set_placement(
            P((x - ox) * S, (y - oy) * S), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    # rozvržení A3 s razítkem
    lay = doc.layouts.new("A3 pudorys")
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    lay.add_lwpolyline([(10, 10), (410, 10), (410, 287), (10, 287)], close=True, dxfattribs={"layer": "A-RAM"})
    cx, cy = P(6225, 4725)
    lay.add_viewport(center=(210, 160), size=(390, 260), view_center_point=(cx, cy), view_height=26000, dxfattribs={"layer": "A-VIEWPORT"})
    raz = lay.add_blockref("RAZITKO_A3", (225, 12), dxfattribs={"layer": "A-RAZITKO"})
    raz.add_auto_attribs({"AKCE": "Rodinný dům Novákovi", "INVESTOR": "manželé Novákovi", "VYPRACOVAL": "Ing. J. Dvořák",
                          "DATUM": "1978", "NAZEV_VYKRESU": "Půdorys 1.NP", "MERITKO": "1:100", "CISLO_VYKRESU": "3"})
    doc.saveas(path)
    return {"dims": nd, "walls": len(walls), "openings": len(ops), "rooms": len(gt["rooms"])}


def make_app_model(gt: dict, sheet_png: str, out_json: str, sigma=0.3, seed=1):
    """čtení appky: simulace Claude (tests/fake_ai.py) + jádro → model JSON (formát vykresy-model)"""
    import cv2
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import fake_ai
    from vykresy import model as M
    from vykresy.linework import Linework
    from vykresy.reconstruct import Reconstructor
    img = cv2.imread(sheet_png, cv2.IMREAD_GRAYSCALE)
    ai = fake_ai.make(gt, 300.0, sigma_pct=sigma, seed=seed)
    r = Reconstructor(ai, Linework(img, 300.0), 300.0, (img.shape[1], img.shape[0]))
    m = r.run()
    with open(out_json, "w", encoding="utf-8") as f:
        f.write(M.dumps(m, underlay=False))
    write_json(os.path.join(os.path.dirname(out_json), "cteni_ai.json"), ai)
    return m["stats"]


def build(lib: str | None = None, with_dwg: bool = True) -> str:
    D = test_data_dir()
    gt = read_json(os.path.join(D, "ground_truth.json"))
    proj = os.path.join(library_dir(lib, create=True), "_synteticky")
    os.makedirs(proj, exist_ok=True)
    info = make_dxf(gt, os.path.join(proj, "vykres.dxf"))
    print(f"[synteticky] CAD výkres: {info}")
    if with_dwg:
        import dwg
        if dwg.available():
            r = dwg.dxf_to_dwg(os.path.join(proj, "vykres.dxf"), os.path.join(proj, "vykres.dwg"))
            print(f"[synteticky] DWG přes AutoCAD: {'ok' if r['ok'] else 'CHYBA'} ({r['seconds']} s)")
            if r["ok"]:   # projekt jako od projektanta: jen DWG, DXF vznikne při importu
                os.replace(os.path.join(proj, "vykres.dxf"), os.path.join(proj, "_vykres_zdroj.dxf"))
    sk = os.path.join(proj, "sken.png")
    if not os.path.isfile(sk):
        shutil.copyfile(os.path.join(D, "vykres_300dpi.png"), sk)
    st = make_app_model(gt, sk, os.path.join(proj, "cteni_model.json"))
    print(f"[synteticky] model appky: {st}")
    write_json(os.path.join(proj, "info.json"), {"nazev": "Syntetický půdorys (náhradní projekt)", "meritko": 100, "druh": "pudorys",
                                               "jednotky_cad": "mm", "dpi_skenu": 300, "poznamka": "vzniká z tests/data, ne skutečný projekt"})
    return proj


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
