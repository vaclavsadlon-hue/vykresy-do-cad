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
    if title is None:
        title = _frame_title(doc)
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


def _frame_title(doc) -> dict | None:
    """razítko nakreslené jako rámeček (čáry / polylinie v hladině razítka, např. RAMECEK) s texty uvnitř (zápis 38: v kanceláři
    není razítko blokem s atributy). Vybere se nejmenší obdélník hladiny razítka, ve kterém jsou aspoň 3 texty; z textů se
    ukládá výška, styl a poloha v rámečku (obsah jen zkráceně – styl zůstává mimo git, ale jména do šablony nepatří)."""
    from ezdxf import bbox as ebbox
    best = None
    for lay in doc.layouts:
        frames, texts = [], []
        for e in lay:
            t = e.dxftype()
            if t in ("TEXT", "MTEXT"):
                p = e.dxf.insert
                h = e.dxf.get("height", None) if t == "TEXT" else e.dxf.get("char_height", None)
                txt = e.dxf.text if t == "TEXT" else e.plain_text()
                texts.append((p.x, p.y, h, e.dxf.get("style", "Standard"), txt, e.dxf.get("layer", "0")))
            elif t in ("LWPOLYLINE", "POLYLINE", "LINE") and layer_role(e.dxf.get("layer", "0")) == "razitko":
                frames.append(e)
        if len(texts) < 3:
            continue
        if not frames and lay.name != "Model":
            g = _grid_title(lay, texts)          # razítko z čar v papíru (tabulka z LINE na libovolné hladině)
            if g and (best is None or g[0] < best[0]):
                best = g
            continue
        if not frames:
            continue
        rects = []
        for e in frames:
            if e.dxftype() != "LINE":
                try:
                    ext = ebbox.extents([e])
                except Exception:  # noqa: BLE001
                    continue
                if ext.has_data and ext.size.x > 0 and ext.size.y > 0:
                    rects.append((ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y, e.dxf.layer))
        if not rects:          # rámeček z čar: obálka všech čar hladiny razítka
            try:
                ext = ebbox.extents(frames)
                if ext.has_data and ext.size.x > 0 and ext.size.y > 0:
                    rects.append((ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y, frames[0].dxf.layer))
            except Exception:  # noqa: BLE001
                pass
        for x0, y0, x1, y1, ln in rects:
            inside = [t for t in texts if x0 <= t[0] <= x1 and y0 <= t[1] <= y1]
            if len(inside) < 3:
                continue
            area = (x1 - x0) * (y1 - y0)
            if best is None or area < best[0]:
                best = (area, lay.name, ln, (x0, y0, x1, y1), inside)
    if best is None:
        return None
    _, lname, ln, (x0, y0, x1, y1), inside = best
    hs = Counter(r3(t[2]) for t in inside if t[2])
    return {"typ": "ramecek" if ln != "*tabulka" else "tabulka_z_car", "block": None, "layer": ln if ln != "*tabulka" else None, "layout": lname, "rozmer": [r3(x1 - x0), r3(y1 - y0)], "texty": len(inside),
            "vysky_textu": dict(hs.most_common(5)), "styly": dict(Counter(t[3] for t in inside).most_common(3)),
            "pole": [{"x": r3((t[0] - x0) / max(x1 - x0, 1e-9)), "y": r3((t[1] - y0) / max(y1 - y0, 1e-9)), "height": r3(t[2] or 0),
                      "style": t[3], "text": (t[4] or "")[:24]} for t in sorted(inside, key=lambda t: (-t[1], t[0]))[:20]]}


def _grid_title(lay, texts):
    """razítko jako tabulka z čar v papíru: souvislé skupiny vodorovných a svislých čar (dotýkají se do 0,5 mm),
    vybere se ta s nejvíc texty uvnitř, která je menší než 40 % listu; aspoň 4 čáry a 3 texty"""
    segs = []
    for e in lay.query("LINE"):
        a, b = e.dxf.start, e.dxf.end
        if (abs(a.x - b.x) < 1e-6 or abs(a.y - b.y) < 1e-6) and (a - b).magnitude >= 5.0:
            segs.append((min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y), e.dxf.get("layer", "0")))
    if len(segs) < 4:
        return None
    par = list(range(len(segs)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    tol = 0.5
    for i, a in enumerate(segs):
        for j in range(i + 1, len(segs)):
            b = segs[j]
            if a[0] - tol <= b[2] and b[0] - tol <= a[2] and a[1] - tol <= b[3] and b[1] - tol <= a[3]:
                par[find(i)] = find(j)
    groups = defaultdict(list)
    for i, sgm in enumerate(segs):
        groups[find(i)].append(sgm)
    xs = [v for sgm in segs for v in (sgm[0], sgm[2])] + [t[0] for t in texts]
    ys = [v for sgm in segs for v in (sgm[1], sgm[3])] + [t[1] for t in texts]
    sheet = max((max(xs) - min(xs)) * (max(ys) - min(ys)), 1e-9)
    try:                                       # list papíru (v papíru bývá jen razítko → obálka kresby by byla malá)
        pl = lay.dxf_layout.dxf
        sheet = max(sheet, float(pl.get("paper_width", 0)) * float(pl.get("paper_height", 0)))
    except Exception:  # noqa: BLE001
        pass
    best = None
    for g in groups.values():
        if len(g) < 4:
            continue
        x0, y0 = min(sgm[0] for sgm in g), min(sgm[1] for sgm in g)
        x1, y1 = max(sgm[2] for sgm in g), max(sgm[3] for sgm in g)
        area = (x1 - x0) * (y1 - y0)
        inside = [t for t in texts if x0 <= t[0] <= x1 and y0 <= t[1] <= y1]
        if len(inside) < 3 or area <= 0 or area > 0.4 * sheet:
            continue
        if best is None or len(inside) > len(best[4]):
            best = (area, lay.name, "*tabulka", (x0, y0, x1, y1), inside)
    return best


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
    # razítko: nejčastější podoba (blok, nebo rámeček / tabulka stejného rozměru) – ne první nalezené
    tbs = [s["razitko"] for s in styles if s.get("razitko")]
    tkey = lambda r: (r.get("block") or r.get("typ"), tuple(round(v) for v in (r.get("rozmer") or [])))  # noqa: E731
    tc = Counter(tkey(r) for r in tbs)
    tb = dict(next(r for r in tbs if tkey(r) == tc.most_common(1)[0][0]), vyskyt=tc.most_common(1)[0][1]) if tbs else None
    out = {"format": FORMAT, "version": VERSION, "zdroj": sorted({z for s in styles for z in s["zdroj"]}), "pocet_vykresu": len(styles),
           "jednotky": Counter(s["jednotky"] for s in styles).most_common(1)[0][0],
           "hladiny": layers, "koty": [dict(ds_rec[n], used=c) for n, c in ds.most_common()],
           "pisma": [p for s in styles for p in s["pisma"] if p.get("used")][:10],
           "bloky": [{"name": n, "inserts": c} for n, c in blocks.most_common(40)], "razitko": tb,
           "rozvrzeni": [l for s in styles for l in s["rozvrzeni"]][:10]}
    out["mapovani_hladin"] = suggest_mapping({"hladiny": layers})
    return out
