"""Styl kanceláře z DXF projektanta → JSON šablona pro budoucí balík M (py/vykresy/sablona.py).

Z jednoho výkresu: hladiny (barva, typ a tloušťka čáry, tisk, role, počty entit), kótovací styly
(výška textu, šipky/čárky, přesahy, desetinná místa, měřítko), textové styly (písmo, šířka), bloky
(počty vložení, atributy, rozměr), razítko (blok s atributy v rozvržení), rozvržení (formát listu)
a návrh mapování hladin appky (dxfout.LAYERS) na hladiny kanceláře.
Z více výkresů: `merge()` → nejčastější hodnoty = šablona kanceláře (`styl_kancelare.json`).
"""
from __future__ import annotations

from collections import Counter, defaultdict

import ezdxf
from ezdxf import recover

from spolecne import UNIT_NAMES, block_role, layer_role, r3

FORMAT = "vykresy-styl-kancelare"
VERSION = 1

# hladiny appky (dxfout.LAYERS) → role hladiny kanceláře, podle které se hledá protějšek
APP_LAYER_ROLE = {
    "ZDIVO": "zdi", "ZDIVO_NOSNE": "zdi", "ZDIVO_PRICKY": "pricky", "ZDIVO_SRAFA": "srafy", "OKNA": "okna", "DVERE": "dvere",
    "KOTY": "koty", "KOTY_VYSKOVE": "koty_vyskove", "TEXT": "text", "MISTNOSTI": "mistnosti", "OSY": "osy", "OSY_ZNACKY": "osy",
    "RAZITKO": "razitko", "SCHODY": "schody", "HRANY_SKRYTE": "skryte", "SKRYTE": "skryte", "OZNACENI": "text",
}
DIM_KEYS = ("dimtxt", "dimasz", "dimtsz", "dimblk", "dimexe", "dimexo", "dimgap", "dimdec", "dimlfac", "dimscale", "dimtad",
            "dimtih", "dimtoh", "dimclrd", "dimclre", "dimclrt", "dimlwd", "dimlwe", "dimdli", "dimtxsty", "dimzin", "dimdsep")


def _lw(v):
    return None if v is None or v < 0 else r3(v / 100.0)     # 1/100 mm → mm; −1/−2/−3 = podle hladiny/bloku/výchozí


def extract(path: str, mapping: dict | None = None) -> dict:
    try:
        doc = ezdxf.readfile(path)
    except Exception:
        doc, _ = recover.readfile(path)
    hmap = (mapping or {}).get("hladiny") or {}
    counts = defaultdict(Counter)
    inserts = Counter()
    ent_lw = defaultdict(Counter)
    for lay in doc.layouts:
        for e in lay:
            ln = e.dxf.get("layer", "0")
            counts[ln][e.dxftype()] += 1
            if e.dxftype() == "INSERT":
                inserts[e.dxf.name] += 1
            lw = e.dxf.get("lineweight", -1)
            if lw is not None and lw >= 0:
                ent_lw[ln][lw] += 1
    layers = []
    for L in doc.layers:
        n = L.dxf.name
        role = layer_role(n, hmap)
        layers.append({"name": n, "role": role, "color": L.dxf.get("color", 7), "true_color": L.dxf.get("true_color"),
                       "linetype": L.dxf.get("linetype", "Continuous"), "lineweight_mm": _lw(L.dxf.get("lineweight", -3)),
                       "entity_lineweights_mm": {str(_lw(k)): v for k, v in ent_lw[n].most_common(3)},
                       "plot": bool(L.dxf.get("plot", 1)), "on": L.is_on(), "frozen": L.is_frozen(),
                       "entities": dict(counts[n]), "n": sum(counts[n].values())})
    layers.sort(key=lambda r: -r["n"])
    dimstyles = []
    used_ds = Counter(e.dxf.get("dimstyle", "Standard") for e in doc.modelspace().query("DIMENSION"))
    for ds in doc.dimstyles:
        rec = {"name": ds.dxf.name, "used": used_ds.get(ds.dxf.name, 0)}
        for k in DIM_KEYS:
            if ds.dxf.hasattr(k):
                v = ds.dxf.get(k)
                rec[k] = r3(v) if isinstance(v, float) else v
        dimstyles.append(rec)
    dimstyles.sort(key=lambda r: -r["used"])
    styles = [{"name": s.dxf.name, "font": s.dxf.get("font", ""), "bigfont": s.dxf.get("bigfont", ""), "width": r3(s.dxf.get("width", 1.0)),
               "height": r3(s.dxf.get("height", 0.0)), "oblique": r3(s.dxf.get("oblique", 0.0))} for s in doc.styles]
    text_use = Counter()
    heights = defaultdict(Counter)
    for e in doc.modelspace().query("TEXT MTEXT"):
        st = e.dxf.get("style", "Standard")
        text_use[st] += 1
        h = e.dxf.get("height", None) if e.dxftype() == "TEXT" else e.dxf.get("char_height", None)
        if h:
            heights[e.dxf.get("layer", "0")][r3(h)] += 1
    for s in styles:
        s["used"] = text_use.get(s["name"], 0)
    blocks = []
    for b in doc.blocks:
        if b.name.startswith("*") or b.is_any_layout:
            continue
        atts = [a.dxf.tag for a in b if a.dxftype() == "ATTDEF"]
        try:
            from ezdxf import bbox
            ext = bbox.extents(e for e in b if e.dxftype() != "ATTDEF")
            size = [r3(ext.size.x), r3(ext.size.y)] if ext.has_data else None
        except Exception:
            size = None
        blocks.append({"name": b.name, "role": block_role(b.name), "inserts": inserts.get(b.name, 0), "attribs": atts, "size": size,
                       "entities": len(b)})
    blocks.sort(key=lambda r: -r["inserts"])
    # razítko a rozvržení
    title, layouts = None, []
    for lay in doc.layouts:
        if lay.name == "Model":
            continue
        try:
            ps = lay.dxf_layout
            paper = [r3(ps.dxf.get("paper_width", 0)), r3(ps.dxf.get("paper_height", 0))]
        except Exception:
            paper = None
        vps = [{"scale": r3(v.dxf.get("view_height", 0) / v.dxf.get("height", 1)) if v.dxf.get("height") else None}
               for v in lay.query("VIEWPORT") if v.dxf.get("id", 0) != 1]
        layouts.append({"name": lay.name, "paper_mm": paper, "viewports": vps})
        for e in lay.query("INSERT"):
            if e.attribs and (block_role(e.dxf.name) == "razitko" or len(e.attribs) >= 4):
                title = {"block": e.dxf.name, "layout": lay.name, "insert": [r3(e.dxf.insert.x), r3(e.dxf.insert.y)],
                         "attribs": [{"tag": a.dxf.tag, "height": r3(a.dxf.get("height", 0)), "style": a.dxf.get("style", "")} for a in e.attribs]}
    hdr = doc.header
    out = {
        "format": FORMAT, "version": VERSION, "zdroj": [path.replace("\\", "/").split("/")[-1]],
        "jednotky": UNIT_NAMES.get(int(hdr.get("$INSUNITS", 0) or 0), "?"),
        "promenne": {k: r3(hdr.get(k)) if isinstance(hdr.get(k), float) else hdr.get(k)
                     for k in ("$LTSCALE", "$PSLTSCALE", "$DIMSCALE", "$DIMSTYLE", "$TEXTSTYLE", "$LUNITS", "$LUPREC", "$MEASUREMENT", "$LWDISPLAY")
                     if k in hdr},
        "hladiny": layers, "koty": dimstyles, "pisma": styles, "vysky_textu": {k: dict(v.most_common(5)) for k, v in heights.items()},
        "bloky": blocks, "razitko": title, "rozvrzeni": layouts,
    }
    out["mapovani_hladin"] = suggest_mapping(out)
    return out


def suggest_mapping(style: dict) -> dict:
    """hladina appky → nejpoužívanější hladina kanceláře se stejnou rolí (nebo null)"""
    by_role = defaultdict(list)
    for L in style["hladiny"]:
        by_role[L["role"]].append(L)
    out = {}
    for app, role in APP_LAYER_ROLE.items():
        c = sorted(by_role.get(role, []), key=lambda L: -L["n"])
        out[app] = c[0]["name"] if c else None
    return out


def merge(styles: list[dict]) -> dict:
    """styl kanceláře z více výkresů: hladiny podle výskytu, u každé nejčastější barva/čára/tloušťka"""
    if not styles:
        return {}
    acc = defaultdict(lambda: defaultdict(Counter))
    seen = Counter()
    for s in styles:
        for L in s["hladiny"]:
            seen[L["name"]] += 1
            for k in ("role", "color", "linetype", "lineweight_mm", "plot"):
                acc[L["name"]][k][str(L.get(k))] += 1
            acc[L["name"]]["n"]["n"] += L["n"]
    layers = []
    for name, d in acc.items():
        rec = {"name": name, "vyskyt": seen[name], "n": d["n"]["n"]}
        for k in ("role", "color", "linetype", "lineweight_mm", "plot"):
            v = d[k].most_common(1)[0][0]
            rec[k] = None if v == "None" else (int(v) if k == "color" else float(v) if k == "lineweight_mm" else v == "True" if k == "plot" else v)
        layers.append(rec)
    layers.sort(key=lambda r: (-r["vyskyt"], -r["n"]))
    ds = Counter()
    ds_rec = {}
    for s in styles:
        for d in s["koty"]:
            if d["used"]:
                ds[d["name"]] += d["used"]
                ds_rec[d["name"]] = d
    blocks = Counter()
    for s in styles:
        for b in s["bloky"]:
            blocks[b["name"]] += b["inserts"]
    tb = next((s["razitko"] for s in styles if s.get("razitko")), None)
    out = {"format": FORMAT, "version": VERSION, "zdroj": sorted({z for s in styles for z in s["zdroj"]}), "pocet_vykresu": len(styles),
           "jednotky": Counter(s["jednotky"] for s in styles).most_common(1)[0][0],
           "hladiny": layers, "koty": [dict(ds_rec[n], used=c) for n, c in ds.most_common()],
           "pisma": [p for s in styles for p in s["pisma"] if p.get("used")][:10],
           "bloky": [{"name": n, "inserts": c} for n, c in blocks.most_common(40)], "razitko": tb,
           "rozvrzeni": [l for s in styles for l in s["rozvrzeni"]][:10]}
    out["mapovani_hladin"] = suggest_mapping({"hladiny": layers})
    return out
