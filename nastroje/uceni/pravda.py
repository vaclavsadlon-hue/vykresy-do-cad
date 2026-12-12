"""DXF projektanta → „pravda“ ve formátu modelu výkresu (docs/model-vykresu.md, format vykresy-model).

Vytěží: osy, zdi a tloušťky (z dvojic rovnoběžných líců), otvory (bloky oken/dveří, jinak shluky čar),
kóty (DIMENSION – body, změřená délka i napsaný text), výškové kóty, texty a atributy, značky (ST1, F1…),
místnosti, razítko (z rozvržení) a seznam hladin s rolí. Souřadnice zůstávají v souřadnicích CAD výkresu,
převedené na mm (podle $INSUNITS nebo info.json). Zarovnání na čtení appky dělá porovnej.py.

Role hladin se odhadují z názvů (spolecne.ROLE_PATTERNS). Když odhad nesedí, dejte do složky projektu
mapovani.json, např. {"hladiny": {"zdi": ["STENY_1"], "pricky": ["P"]}, "materialy": {"ANSI31": "brick"}}.
"""
from __future__ import annotations

import math
import os
import re
from collections import defaultdict

import ezdxf
from ezdxf import recover
from ezdxf.math import Vec3

from spolecne import UNIT_NAMES, UNIT_TO_MM, block_role, layer_role, r3

TMIN, TMAX = 40.0, 1000.0           # rozsah tloušťek zdí (mm)
PATTERN_MATERIAL = {"ANSI31": "brick", "ANSI32": "brick", "ANSI37": "reinforced_concrete", "AR-CONC": "concrete",
                    "ANSI33": "stone", "ANSI36": "wood", "INSUL": "insulation", "AR-B816": "brick", "AR-BRSTD": "brick"}
LEVEL_RE = re.compile(r"^[±+\-]\s?\d{1,3}[,.]\d{2,3}$")
MARK_RE = re.compile(r"^[A-ZŽŠČŘĎŤŇ]{1,4}\s?\d{1,3}[a-z]?$")
AREA_RE = re.compile(r"^\d{1,4}[,.]\d{1,2}\s?m(2|²)?$", re.I)
TB_TAGS = [("project", r"AKCE|STAVBA|PROJEKT|OBJEKT"), ("investor", r"INVEST|STAVEBNIK"), ("location", r"MISTO|LOKAL|ADRES|OBEC"),
           ("author", r"VYPRAC|AUTOR|PROJEKTANT|ZODP"), ("drawn_by", r"KRESL"), ("date", r"DATUM|DATE"),
           ("drawing_number", r"CISLO|C_V|CIS_"), ("title", r"NAZEV|OBSAH|TITLE"), ("scale_text", r"MERIT|SCALE"),
           ("stage", r"STUPEN|FAZE"), ("part", r"CAST|PROFESE")]


def _plain(s: str) -> str:
    try:
        from ezdxf.tools.text import plain_mtext
        s = plain_mtext(s)
    except Exception:
        pass
    return re.sub(r"\s+", " ", s.replace("%%p", "±").replace("%%P", "±").replace("%%c", "Ø").replace("%%d", "°")).strip()


def _num(s: str):
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?", s or "")
    return float(m.group(0).replace(",", ".")) if m else None


class Extractor:
    def __init__(self, path: str, units: str | None = None, mapping: dict | None = None):
        try:
            self.doc = ezdxf.readfile(path)
        except Exception:
            self.doc, _ = recover.readfile(path)
        self.path = path
        self.mapping = (mapping or {}).get("hladiny") or {}
        self.mat_map = dict(PATTERN_MATERIAL, **((mapping or {}).get("materialy") or {}))
        ins = int(self.doc.header.get("$INSUNITS", 0) or 0)
        if units:
            self.f = {"mm": 1.0, "cm": 10.0, "m": 1000.0}[units]
            self.units_src = f"{units} (info.json)"
        elif ins in UNIT_TO_MM:
            self.f = UNIT_TO_MM[ins]
            self.units_src = f"{UNIT_NAMES[ins]} ($INSUNITS)"
        else:
            self.f = None                    # určí se z kót
            self.units_src = "odhad z kót"
        # palce / stopy v hlavičce bývají omyl šablony (zápis 38: 10 z 11 DWG mělo $INSUNITS = 1 a kóty 2500, 7500 …)
        self.imperial = not units and ins in (1, 2)
        self.segs = defaultdict(list)       # role → [(p, q, layer)]
        self.circles, self.arcs, self.hatches, self.dims, self.texts, self.inserts = [], [], [], [], [], []
        self.layer_counts = defaultdict(lambda: defaultdict(int))
        self.role_cache = {}
        self._skip = {}

    # ------------------------------------------------------------ sběr entit
    def _skip_layer(self, layer: str) -> bool:
        """netisknuté a vypnuté hladiny a pomocné hladiny (kontrola, podklad, sken, výřezy) do pravdy nepatří"""
        if layer not in self._skip:
            L = self.doc.layers.get(layer) if self.doc.layers.has_entry(layer) else None
            off = bool(L is not None and (L.dxf.get("plot", 1) == 0 or L.is_frozen() or not L.is_on()))
            self._skip[layer] = off or bool(re.search(r"KONTROL|PODKLAD|^SKEN|DEFPOINTS|VIEWPORT|VYREZ", layer.upper()))
        return self._skip[layer]

    def role(self, layer: str) -> str:
        if layer not in self.role_cache:
            self.role_cache[layer] = layer_role(layer, self.mapping)
        return self.role_cache[layer]

    def collect(self):
        for e in self.doc.modelspace():
            self._entity(e, None, 0)
        ms = sorted(d["raw_len"] for d in self.dims if d["raw_len"] > 0)
        if self.imperial and ms and ms[len(ms) // 2] > 100:
            # stavební kóty v palcích by měly medián nejvýš desítky (100 in = 2,5 m je už velká místnost) → hlavička lže
            ins_name = self.units_src
            self.f = None
            self.units_src = f"{ins_name} nesedí na kóty"
        if self.f is None:
            med = ms[len(ms) // 2] if ms else 1000
            self.f = 1.0 if med > 300 else 10.0 if med > 30 else 1000.0
            self.units_src = (f"{self.units_src}; " if self.imperial else "") + \
                f"odhad z kót (medián {med:g} → {'mm' if self.f == 1 else 'cm' if self.f == 10 else 'm'})"
        return self

    def _entity(self, e, parent_layer, depth):
        t = e.dxftype()
        layer = e.dxf.get("layer", "0")
        if layer == "0" and parent_layer:
            layer = parent_layer
        self.layer_counts[layer][t] += 1
        if self._skip_layer(layer):
            return
        role = self.role(layer)
        if t == "LINE":
            self.segs[role].append((e.dxf.start, e.dxf.end, layer))
        elif t in ("LWPOLYLINE", "POLYLINE"):
            try:
                for v in e.virtual_entities():
                    if v.dxftype() == "LINE":
                        self.segs[role].append((v.dxf.start, v.dxf.end, layer))
                    elif v.dxftype() == "ARC":
                        self.arcs.append((v, layer, role))
            except Exception:
                pass
        elif t == "CIRCLE":
            self.circles.append((Vec3(e.dxf.center), e.dxf.radius, layer, role))
        elif t == "ARC":
            self.arcs.append((e, layer, role))
        elif t == "HATCH":
            self.hatches.append((e, layer, role))
        elif t == "DIMENSION":
            self._dim(e, layer)
        elif t in ("TEXT", "MTEXT"):
            self._text(e, layer, role, None)
        elif t == "INSERT":
            self._insert(e, layer, role, depth)

    def _insert(self, e, layer, role, depth):
        name = e.dxf.name
        brole = block_role(name)
        kind = brole if brole in ("okna", "dvere") else role if role in ("okna", "dvere") else None
        attribs = {a.dxf.tag: _plain(a.dxf.text) for a in e.attribs if a.dxf.text}
        for a in e.attribs:
            if a.dxf.text and not a.is_invisible:
                self._text(a, layer, role, name, grp=e.dxf.handle)
        if kind:
            self.inserts.append({"kind": kind, "e": e, "name": name, "layer": layer, "attribs": attribs})
            return
        if brole == "razitko":
            return
        if depth < 4:                        # obecný blok (zdi v bloku, xref…) – rozložit
            try:
                for v in e.virtual_entities():
                    if v.dxftype() != "ATTDEF":
                        self._entity(v, layer, depth + 1)
            except Exception:
                pass

    def _dim(self, e, layer):
        dt = e.dimtype & 7
        rec = {"layer": layer, "dimtype": dt, "e": e}
        if dt in (0, 1):
            p2, p3 = Vec3(e.dxf.defpoint2), Vec3(e.dxf.defpoint3)
            base = Vec3(e.dxf.defpoint)
            if dt == 0:
                ang = math.radians(e.dxf.get("angle", 0.0))
                u = Vec3(math.cos(ang), math.sin(ang), 0)
            else:
                u = (p3 - p2).normalize() if (p3 - p2).magnitude > 1e-9 else Vec3(1, 0, 0)
            nrm = Vec3(-u.y, u.x, 0)
            off = (base - p2).dot(nrm)
            q1, q2 = p2 + nrm * off, p3 + nrm * off
            rec.update(p1=q1, p2=q2, base=base, u=u, raw_len=abs((p3 - p2).dot(u)))
        else:
            rec.update(raw_len=0.0)
        txt = e.dxf.get("text", "") or ""
        try:
            ds = e.dimstyle
            lfac = float(e.get_dim_style().get("dimlfac", 1.0) or 1.0) if hasattr(e, "get_dim_style") else 1.0
            dec = int(e.get_dim_style().get("dimdec", 0) or 0) if hasattr(e, "get_dim_style") else 0
        except Exception:
            ds, lfac, dec = "", 1.0, 0
        try:
            ov = e.override()
            lfac = float(ov.get("dimlfac", lfac) or lfac)
            dec = int(ov.get("dimdec", dec) or dec)
        except Exception:
            pass
        rec.update(text_raw=txt, lfac=lfac, dec=dec, dimstyle=getattr(ds, "dxf", None) and ds.dxf.name)
        self.dims.append(rec)

    def _text(self, e, layer, role, block, grp=None):
        t = e.dxftype()
        if t == "MTEXT":                     # víceřádkový text → řádky zvlášť (na papíře i ve čtení appky jsou to samostatné texty)
            try:
                lines = [ln for ln in e.plain_text().split("\n") if ln.strip()]
            except Exception:
                lines = []
            if len(lines) > 1:
                p0, h, rot = Vec3(e.dxf.insert), e.dxf.get("char_height", 2.5), e.dxf.get("rotation", 0.0)
                step = h * float(e.dxf.get("line_spacing_factor", 1.0) or 1.0) * 5 / 3
                d = Vec3.from_deg_angle(rot - 90.0, step)
                for i, ln in enumerate(lines):
                    self.texts.append({"text": _plain(ln), "p": p0 + d * i, "h": h, "rot": rot, "layer": layer, "role": role, "block": block,
                                       "tag": None, "grp": grp})
                return
        try:
            s = _plain(e.plain_text() if t == "MTEXT" else e.dxf.text)
        except Exception:
            s = ""
        if not s:
            return
        if t == "MTEXT":
            p, h, rot = Vec3(e.dxf.insert), e.dxf.get("char_height", 2.5), e.dxf.get("rotation", 0.0)
        else:
            al = e.dxf.get("halign", 0) or e.dxf.get("valign", 0)
            p = Vec3(e.dxf.align_point if al and e.dxf.hasattr("align_point") else e.dxf.insert)
            h, rot = e.dxf.get("height", 2.5), e.dxf.get("rotation", 0.0)
        self.texts.append({"text": s, "p": p, "h": h, "rot": rot, "layer": layer, "role": role, "block": block,
                           "tag": e.dxf.tag if t == "ATTRIB" else None, "grp": grp})

    # ------------------------------------------------------------ zdi
    def _faces(self):
        """líce zdí: vodorovné {y: [(x0,x1,layer)]}, svislé {x: [(y0,y1,layer)]} v mm"""
        f = self.f
        roles = [r for r in ("zdi", "pricky") if self.segs.get(r)]
        H, V, diag = [], [], 0
        for role in roles:
            for p, q, layer in self.segs[role]:
                x1, y1, x2, y2 = p[0] * f, p[1] * f, q[0] * f, q[1] * f
                L = math.hypot(x2 - x1, y2 - y1)
                if L < 20:
                    continue
                if abs(y2 - y1) <= L * 0.009:
                    H.append(((y1 + y2) / 2, min(x1, x2), max(x1, x2), layer))
                elif abs(x2 - x1) <= L * 0.009:
                    V.append(((x1 + x2) / 2, min(y1, y2), max(y1, y2), layer))
                else:
                    diag += 1
        return _merge_faces(H), _merge_faces(V), diag

    def walls(self, openings):
        H, V, diag = self._faces()
        hp = self._hatch_polys()
        pieces = []
        for o, faces in (("h", H), ("v", V)):
            pieces += [dict(p, o=o) for p in _pair_faces(faces, hp, o)]
        items = _merge_pieces(pieces, openings)
        _extend_corners(items)
        _snap_openings(openings, items)
        out = []
        for i, w in enumerate(sorted(items, key=lambda w: (w["o"], w["c"], w["a"]))):
            c, a, b, t = w["c"], w["a"], w["b"], w["t"]
            if w["o"] == "h":
                p1, p2, rect = [a, c], [b, c], [a, c - t / 2, b, c + t / 2]
            else:
                p1, p2, rect = [c, a], [c, b], [c - t / 2, a, c + t / 2, b]
            mat = self._material(w)
            out.append({"id": i, "o": w["o"], "material": mat, "thickness": r3(t), "thickness_given": r3(t),
                        "p1": [r3(v) for v in p1], "p2": [r3(v) for v in p2], "rect": [r3(v) for v in rect],
                        "evidence": "cad", "label": "", "layer": w["layer"]})
        return out, diag

    def _hatch_polys(self):
        """obrysy šraf na hladinách zdí/šraf: [(polygon v mm, vzor)]"""
        out = []
        f = self.f
        for h, layer, role in self.hatches:
            if role not in ("zdi", "pricky", "srafy"):
                continue
            pat = h.dxf.pattern_name if not h.dxf.solid_fill else "SOLID"
            try:
                for path in h.paths:
                    if hasattr(path, "vertices"):
                        pts = [(v[0] * f, v[1] * f) for v in path.vertices]
                    else:
                        pts = []
                        for ed in path.edges:
                            if hasattr(ed, "start"):
                                pts.append((ed.start[0] * f, ed.start[1] * f))
                    if len(pts) >= 3:
                        out.append((pts, pat, layer))
            except Exception:
                pass
        return out

    def _material(self, w):
        role = self.role(w["layer"])
        u = w["layer"].upper()
        if role == "pricky" or "PRICK" in u:
            return "partition"
        if re.search(r"ZELEZOB|(^|[-_ ])ZB([-_ ]|$)", u):
            return "reinforced_concrete"
        if "BETON" in u:
            return "concrete"
        pat = w.get("pattern")
        if pat:
            return self.mat_map.get(pat.upper(), "unknown")
        return "unknown"

    # ------------------------------------------------------------ otvory
    def openings(self):
        f = self.f
        out = []
        for ins in self.inserts:
            e = ins["e"]
            try:
                blk = self.doc.blocks.get(ins["name"])
                xs, ys = [], []
                for be in blk:
                    if be.dxftype() in ("ATTDEF", "TEXT", "MTEXT"):
                        continue
                    for pt in _ent_points(be):
                        xs.append(pt[0])
                        ys.append(pt[1])
                if not xs:
                    continue
                lx0, lx1, ly0, ly1 = min(xs), max(xs), min(ys), max(ys)
                m = e.matrix44()
                corners = [m.transform(Vec3(x, y, 0)) for x, y in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1))]
            except Exception:
                continue
            cx = sum(c.x for c in corners) / 4 * f
            cy = sum(c.y for c in corners) / 4 * f
            rot = (e.dxf.get("rotation", 0.0) % 180)
            o = "h" if rot < 45 or rot > 135 else "v"
            width = (lx1 - lx0) * abs(e.dxf.get("xscale", 1.0)) * f
            X = [c.x * f for c in corners]
            Y = [c.y * f for c in corners]
            label = next((v for k, v in ins["attribs"].items() if v), "")
            kind = "window" if ins["kind"] == "okna" else "door"
            out.append({"j": len(out), "kind": kind, "wall_o": o, "rect": [r3(min(X)), r3(min(Y)), r3(max(X)), r3(max(Y))],
                        "c": [r3(cx), r3(cy)], "label": label, "width_mm": r3(width), "height_mm": _height(label),
                        "block": ins["name"], "layer": ins["layer"]})
        if not out:
            out = self._openings_from_lines()
        return out

    def _openings_from_lines(self):
        """okna a dveře kreslené čarami (bez bloků): shluky čar a oblouků na hladinách oken/dveří"""
        f = self.f
        boxes = []
        for role, kind in (("okna", "window"), ("dvere", "door")):
            items = [((p[0] * f, p[1] * f), (q[0] * f, q[1] * f)) for p, q, _ in self.segs.get(role, [])]
            for a, layer, r in self.arcs:
                if r == role:
                    c, rad = Vec3(a.dxf.center) * f, a.dxf.radius * f
                    items.append(((c.x - rad, c.y - rad), (c.x + rad, c.y + rad)))
            bb = [[min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])] for p, q in items]
            for g in _cluster_boxes(bb, 30.0):
                boxes.append((kind, g))
        out = []
        for kind, (x0, y0, x1, y1) in boxes:
            w, h = x1 - x0, y1 - y0
            if max(w, h) < 300:
                continue
            o = "h" if w >= h else "v"
            out.append({"j": len(out), "kind": kind, "wall_o": o, "rect": [r3(x0), r3(y0), r3(x1), r3(y1)],
                        "c": [r3((x0 + x1) / 2), r3((y0 + y1) / 2)], "label": "", "width_mm": r3(max(w, h) if kind == "window" else max(w, h)),
                        "height_mm": None})
        return out

    # ------------------------------------------------------------ kóty, texty, osy
    def dims_out(self):
        f = self.f
        out, other = [], 0
        for d in self.dims:
            if d["dimtype"] not in (0, 1) or "p1" not in d:
                other += 1
                continue
            meas = d["raw_len"] * f
            shown = d["raw_len"] * d["lfac"]
            shown_txt = f"{shown:.{max(0, d['dec'])}f}"
            raw = d["text_raw"]
            if raw in ("", "<>"):
                text, override = shown_txt, False
            else:
                text = _plain(raw.replace("<>", shown_txt))
                override = True
            num = _num(text)
            text_mm = num / d["lfac"] * f if (num is not None and d["lfac"]) else None
            ang = math.degrees(math.atan2(d["u"].y, d["u"].x)) % 180
            typ = "linear" if d["dimtype"] == 0 else "aligned"
            p1, p2, base = d["p1"] * f, d["p2"] * f, d["base"] * f
            rec = {"type": typ, "angle": r3(ang), "p1": [r3(p1.x), r3(p1.y)], "p2": [r3(p2.x), r3(p2.y)], "base": [r3(base.x), r3(base.y)],
                   "text": text, "value": r3(text_mm if (override and text_mm) else meas), "measured": r3(meas), "used": True,
                   "layer": d["layer"], "dimstyle": d["dimstyle"]}
            if override and text_mm is not None and abs(text_mm - meas) > max(1.0, 0.002 * meas):
                rec["text_override"] = True         # text přepsaný projektantem, nesedí s geometrií
            out.append(rec)
        return out, other

    def texts_out(self):
        f = self.f
        texts, marks, levels = [], [], []
        for t in self.texts:
            s, p = t["text"], t["p"] * f
            cat = _text_category(t)
            rec = {"text": s, "p": [r3(p.x), r3(p.y)], "h": r3(t["h"] * f), "rot": r3(t["rot"]), "category": cat, "confidence": "high",
                   "layer": t["layer"]}
            if t["block"]:
                rec["block"], rec["tag"], rec["grp"] = t["block"], t["tag"], t["grp"]
            if cat == "level":
                levels.append({"text": s, "value_m": _num(s.replace("±", "")), "p": rec["p"]})
            elif cat == "mark":
                marks.append({"text": s, "frame": "none", "p": rec["p"], "leader": None, "h": rec["h"]})
            texts.append(rec)
        return texts, marks, levels

    def rooms_out(self, texts):
        """místnosti z bloků s atributy (číslo, název, plocha) nebo z textů na hladině místností"""
        groups = defaultdict(list)
        for t in texts:
            if t.get("block") and (t["category"] in ("room_number", "room_name", "area") or self.role(t["layer"]) == "mistnosti"):
                groups[t.get("grp") or (round(t["p"][0] / 500), round(t["p"][1] / 1500))].append(t)
        rooms = []
        for g in groups.values():
            num = next((t["text"] for t in g if t["category"] == "room_number"), "")
            area = next((_num(t["text"]) for t in g if t["category"] == "area"), None)
            name = next((t["text"] for t in g if t["category"] == "room_name"), "")
            if num or area:
                xs, ys = [t["p"][0] for t in g], [t["p"][1] for t in g]
                rooms.append({"number": num, "name": name, "area_written": area, "p": [r3(sum(xs) / len(xs)), r3(sum(ys) / len(ys))]})
        return rooms

    def axes(self):
        f = self.f
        lines = [(p, q) for p, q, _ in self.segs.get("osy", [])]
        out = []
        for p, q in lines:
            x1, y1, x2, y2 = p[0] * f, p[1] * f, q[0] * f, q[1] * f
            L = math.hypot(x2 - x1, y2 - y1)
            if L < 2000:
                continue
            o = "h" if abs(y2 - y1) < abs(x2 - x1) else "v"
            out.append({"label": "", "o": o, "p1": [r3(x1), r3(y1)], "p2": [r3(x2), r3(y2)], "bubble": None, "r": None})
        for c, rad, layer, role in self.circles:
            if role != "osy":
                continue
            cc = c * f
            best = min(out, key=lambda a: _dist_point_seg(cc, a["p1"], a["p2"]), default=None)
            if best and _dist_point_seg(cc, best["p1"], best["p2"]) < rad * f * 3 + 500:
                best["bubble"], best["r"] = [r3(cc.x), r3(cc.y)], r3(rad * f)
                lab = min((t for t in self.texts), key=lambda t: (t["p"] * f - cc).magnitude, default=None)
                if lab and (lab["p"] * f - cc).magnitude < rad * f * 1.5:
                    best["label"] = lab["text"]
        return out

    def title_block(self):
        tb = {k: "" for k, _ in TB_TAGS}
        tb["other"] = []
        found = False
        for lay in self.doc.layouts:
            if lay.name == "Model":
                continue
            for e in lay:
                if e.dxftype() != "INSERT":
                    continue
                if not e.attribs:
                    continue
                if block_role(e.dxf.name) != "razitko" and len(e.attribs) < 4:
                    continue
                found = True
                for a in e.attribs:
                    tag, val = a.dxf.tag, _plain(a.dxf.text)
                    key = next((k for k, pat in TB_TAGS if re.search(pat, tag.upper())), None)
                    if key and not tb.get(key):
                        tb[key] = val
                    elif val:
                        tb["other"].append({"key": tag, "value": val})
        return tb if found else None

    def layers_out(self):
        out = []
        for lay in self.doc.layers:
            n = lay.dxf.name
            cnt = dict(self.layer_counts.get(n, {}))
            out.append({"name": n, "role": self.role(n), "entities": cnt, "n": sum(cnt.values())})
        return sorted(out, key=lambda r: -r["n"])

    # ------------------------------------------------------------ celek
    def run(self) -> dict:
        self.collect()
        ops = self.openings()
        walls, diag = self.walls(ops)
        dims, dims_other = self.dims_out()
        texts, marks, levels = self.texts_out()
        rooms = self.rooms_out(texts)
        axes = self.axes()
        tb = self.title_block()
        walls_by_mat = defaultdict(list)
        for w in walls:
            x0, y0, x1, y1 = w["rect"]
            walls_by_mat[w["material"]].append([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        allx = [v for w in walls for v in (w["rect"][0], w["rect"][2])] + [v for d in dims for v in (d["p1"][0], d["p2"][0])]
        ally = [v for w in walls for v in (w["rect"][1], w["rect"][3])] + [v for d in dims for v in (d["p1"][1], d["p2"][1])]
        return {
            "format": "vykresy-model", "version": 1, "units": "mm",
            "coords": "souřadnice CAD výkresu projektanta převedené na mm (pravda pro porovnání)",
            "pravda": {"zdroj": os.path.basename(self.path), "jednotky": self.units_src, "faktor_na_mm": self.f,
                       "dxfversion": self.doc.dxfversion, "sikme_cary_zdi": diag, "koty_jine": dims_other,
                       "rozsah": [r3(min(allx)), r3(min(ally)), r3(max(allx)), r3(max(ally))] if allx else None,
                       "hladiny": self.layers_out()},
            "title_block": tb or {},
            "axes": axes, "walls": dict(walls_by_mat), "wall_items": walls, "openings": ops, "dims": dims, "levels": levels,
            "texts": texts, "marks": marks, "rooms": rooms,
            "stats": {"walls": len(walls), "openings": len(ops), "dims": len(dims), "texts": len(texts), "marks": len(marks),
                      "rooms": len(rooms), "axes": len(axes), "levels": len(levels)},
        }


# ---------------------------------------------------------------- geometrie
def _merge_faces(F):
    """spojí kolineární překrývající se líce: [(c, a, b, layer)] → {c: [(a, b, layer)]}"""
    F = sorted(F)
    out = []
    for c, a, b, layer in F:
        if out and abs(out[-1][0] - c) <= 1.0 and a <= out[-1][2] + 1.0 and out[-1][3] == layer:
            pc, pa, pb, pl = out[-1]
            out[-1] = (pc, pa, max(pb, b), pl)
        else:
            # najdi poslední se stejným c (seřazeno podle c, pak a)
            out.append((c, a, b, layer))
    return out


def _point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _pair_faces(faces, hatch_polys, o):
    """dvojice líců → kusy zdí {c (osa), a, b, t, layer, pattern}. Sken po elementárních intervalech:
    na každém intervalu se líce seřadí a páruje se střídáním vnitřek/venek (hranice sjednocení zdí);
    se šrafou rozhoduje bod uprostřed (je ve šrafě?)."""
    if not faces:
        return []
    ends = sorted({v for c, a, b, _ in faces for v in (a, b)})
    pieces = []
    for lo, hi in zip(ends, ends[1:]):
        if hi - lo < 1.0:
            continue
        mid = (lo + hi) / 2
        cov = sorted((c, layer) for c, a, b, layer in faces if a <= mid <= b)
        if len(cov) < 2:
            continue
        pairs = []
        if hatch_polys:
            for (c1, l1), (c2, l2) in zip(cov, cov[1:]):
                t = c2 - c1
                if TMIN <= t <= TMAX:
                    cm = (c1 + c2) / 2
                    pat = _hatch_at(mid, cm, hatch_polys) if o == "h" else _hatch_at(cm, mid, hatch_polys)
                    if pat:
                        pairs.append((c1, c2, l1, pat))
        if not pairs:
            for k in range(0, len(cov) - 1, 2):
                (c1, l1), (c2, l2) = cov[k], cov[k + 1]
                if TMIN <= c2 - c1 <= TMAX:
                    pairs.append((c1, c2, l1, None))
        for c1, c2, l1, pat in pairs:
            pieces.append({"c": (c1 + c2) / 2, "a": lo, "b": hi, "t": c2 - c1, "layer": l1, "pattern": pat})
    return pieces


def _hatch_at(x, y, hatch_polys):
    """vzor šrafy v bodě [x, y] mm, nebo None"""
    for poly, pat, _l in hatch_polys:
        if _point_in_poly(x, y, poly):
            return pat
    return None


def _merge_pieces(pieces, openings):
    """kusy na stejné ose a se stejnou tloušťkou → zdi; přes mezeru s otvorem nebo malou mezeru"""
    groups = defaultdict(list)
    for p in pieces:
        groups[(p["o"], round(p["c"] / 5), round(p["t"] / 5))].append(p)
    out = []
    for (o, _, _), ps in groups.items():
        ps.sort(key=lambda p: p["a"])
        cur = None
        for p in ps:
            if cur and p["a"] - cur["b"] <= 1.0:
                cur["b"] = max(cur["b"], p["b"])
                continue
            if cur and p["a"] - cur["b"] <= 3000 and (_opening_in_gap(o, cur["c"], cur["t"], cur["b"], p["a"], openings)
                                                       or _cross_wall_in_gap(o, cur["c"], cur["t"], cur["b"], p["a"], pieces)):
                cur["b"] = max(cur["b"], p["b"])
                continue
            if cur:
                out.append(cur)
            cur = dict(p)
        if cur:
            out.append(cur)
    # krátké kousky (ostění otvorů, styky) zahodit
    return [w for w in out if (w["b"] - w["a"]) >= max(w["t"] * 0.9, 100)]


def _opening_in_gap(o, c, t, a, b, openings):
    """v mezeře a..b na ose c leží otvor (blok dveří bývá vložený na líc a obsahuje i křídlo → tolerance t)"""
    for op in openings:
        x0, y0, x1, y1 = op["rect"]
        if o == "h" and y0 - t - 50 <= c <= y1 + t + 50 and x0 < b + 50 and x1 > a - 50:
            return True
        if o == "v" and x0 - t - 50 <= c <= x1 + t + 50 and y0 < b + 50 and y1 > a - 50:
            return True
    return False


def _cross_wall_in_gap(o, c, t, a, b, pieces):
    """mezera a..b je vyplněná kolmou zdí (T-styk: líce se v místě styku přeruší)"""
    for p in pieces:
        if p["o"] == o:
            continue
        lo, hi = p["c"] - p["t"] / 2, p["c"] + p["t"] / 2
        if lo <= a + 5 and hi >= b - 5 and p["a"] - 5 <= c + t / 2 and c - t / 2 <= p["b"] + 5:
            return True
    return False


def _snap_openings(openings, walls):
    """otvor → výřez ve zdi: střed na ose nejbližší zdi stejné orientace, obdélník přes celou tloušťku"""
    for op in openings:
        x0, y0, x1, y1 = op["rect"]
        o = op["wall_o"]
        a, b = (x0, x1) if o == "h" else (y0, y1)
        lo, hi = (y0, y1) if o == "h" else (x0, x1)
        best = None
        for w in walls:
            if w["o"] != o or w["b"] < a or w["a"] > b:
                continue
            d = 0 if lo - w["t"] / 2 <= w["c"] <= hi + w["t"] / 2 else min(abs(w["c"] - lo), abs(w["c"] - hi))
            if d <= w["t"] and (best is None or d < best[0]):
                best = (d, w)
        if not best:
            continue
        w = best[1]
        if op["kind"] == "door":       # blok dveří: šířka = rozpětí podél zdi
            pass
        c, t = w["c"], w["t"]
        op["c"] = [r3((a + b) / 2), r3(c)] if o == "h" else [r3(c), r3((a + b) / 2)]
        op["rect"] = [r3(a), r3(c - t / 2), r3(b), r3(c + t / 2)] if o == "h" else [r3(c - t / 2), r3(a), r3(c + t / 2), r3(b)]


def _extend_corners(items):
    """L-rohy: obě zdi prodloužit k vnějšímu rohu (jako v modelu appky); T-styk nechat"""
    H = [w for w in items if w["o"] == "h"]
    V = [w for w in items if w["o"] == "v"]
    for A, B in ((H, V), (V, H)):
        for w in A:
            for end in ("a", "b"):
                e = w[end]
                for v in B:
                    lo, hi = v["c"] - v["t"] / 2, v["c"] + v["t"] / 2
                    touches = abs(e - lo) <= 5 if end == "a" else abs(e - hi) <= 5
                    touches = touches or (abs(e - hi) <= 5 if end == "a" else abs(e - lo) <= 5)
                    if not touches:
                        continue
                    wlo, whi = w["c"] - w["t"] / 2, w["c"] + w["t"] / 2
                    # konec svislé zdi leží v pásu vodorovné → roh L
                    v_end_in = (wlo - 5 <= v["a"] <= whi + 5) or (wlo - 5 <= v["b"] <= whi + 5)
                    if not v_end_in:
                        continue
                    if end == "a" and abs(e - hi) <= 5:
                        w["a"] = lo
                    elif end == "b" and abs(e - lo) <= 5:
                        w["b"] = hi


def _cluster_boxes(bb, gap):
    out = []
    for b in bb:
        b = list(b)
        merged = True
        while merged:
            merged = False
            for o in out:
                if b[0] <= o[2] + gap and o[0] <= b[2] + gap and b[1] <= o[3] + gap and o[1] <= b[3] + gap:
                    b = [min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3])]
                    out.remove(o)
                    merged = True
                    break
        out.append(b)
    return out


def _ent_points(e):
    t = e.dxftype()
    if t == "LINE":
        return [e.dxf.start, e.dxf.end]
    if t in ("ARC", "CIRCLE"):
        c, r = Vec3(e.dxf.center), e.dxf.radius
        if t == "ARC":
            pts = [c + Vec3.from_deg_angle(a, r) for a in (e.dxf.start_angle, e.dxf.end_angle)]
            for a in (0, 90, 180, 270):
                s, en = e.dxf.start_angle % 360, e.dxf.end_angle % 360
                if (s <= a <= en) if s <= en else (a >= s or a <= en):
                    pts.append(c + Vec3.from_deg_angle(a, r))
            return pts + [c]
        return [c - Vec3(r, r), c + Vec3(r, r)]
    if t == "LWPOLYLINE":
        return [Vec3(p[0], p[1]) for p in e.get_points("xy")]
    if t == "POLYLINE":
        return [Vec3(v.dxf.location) for v in e.vertices]
    return []


def _dist_point_seg(p, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy or 1.0
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _height(label):
    m = re.search(r"/\s*(\d{2,3})", label or "")
    return float(m.group(1)) * 10 if m else None


def _text_category(t):
    s, tag = t["text"].strip(), (t.get("tag") or "").upper()
    role = t["role"]
    if LEVEL_RE.match(s):
        return "level"
    if AREA_RE.match(s) or "PLOCH" in tag:
        return "area"
    if "CISLO" in tag or (role == "mistnosti" and re.match(r"^[A-Z]?\d{2,4}[a-z]?$", s)):
        return "room_number"
    if re.search(r"PODLAH|POVRCH|FLOOR", tag):
        return "note"
    if "NAZEV" in tag or role == "mistnosti":
        return "room_name"
    if MARK_RE.match(s) and len(s) <= 6:
        return "mark"
    if role == "osy":
        return "axis"
    if re.search(r"^M\s?1\s?:\s?\d+", s):
        return "label"
    return "label" if role in ("text", "jine") else "note"


def extract(path: str, units: str | None = None, mapping: dict | None = None) -> dict:
    return Extractor(path, units, mapping).run()


if __name__ == "__main__":
    import sys
    from spolecne import write_json
    m = extract(sys.argv[1])
    print(m["stats"], m["pravda"]["jednotky"])
    if len(sys.argv) > 2:
        write_json(sys.argv[2], m)
