"""
Čtení výkresu mimo appku (Claude Code na PC, zápis 42): kontrola a sloučení částí čtení do `cteni.json`.

Věrný port funkcí z js/ai.js – `normalize` (kontrola odpovědi podle SCHEMA), `transform` (px výřezu → px listu)
a `merge` (sloučení výřezů: vlastnictví podle jádra výřezu, spojení zdí, kót, os a čar přes hranice).
Schéma se NEopisuje: přichází z appky (AI.SCHEMA) jako zadani/schema.json v balíku.

Jen standardní knihovna Pythonu – soubor jde do balíku jako `sloucit.py` a běží i bez repa, numpy a opencv:
    python sloucit.py                 (ve složce rozbaleného balíku) → cteni.json
    python sloucit.py --kontrola      jen vypíše, co chybí a co je špatně (nic nezapíše)
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time

FORMAT = "vykresy-cteni"
VERZE = 1
ZDROJ = "Claude Code na PC"
NAN = float("nan")

# ------------------------------------------------------------------ kontrola podle schématu (AI.normalize)
XK = ("x", "x1", "x2", "text_x", "label_x", "hinge_x", "swing_x", "x0", "bubble_x", "leader_x")
YK = ("y", "y1", "y2", "text_y", "label_y", "hinge_y", "swing_y", "y0", "bubble_y", "leader_y")
LK = ("thickness_px", "height_px", "spacing_px")
PK = ("polygon", "polyline")


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _to_num(v):
    if _is_num(v):
        return v
    if isinstance(v, str) and v.strip() != "":
        try:
            n = float(v.replace(",", ".", 1))
        except ValueError:
            return NAN
        return n if math.isfinite(n) else NAN
    return NAN


def _finite(n):
    return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)


def _js_str(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _nullable(s):
    return "anyOf" in s or isinstance(s.get("type"), list)


def normalize(v, s):
    """doplní chybějící pole, opraví typy; prvek s chybějící povinnou hodnotou zahodí (vrací None) – jako AI.normalize"""
    if "anyOf" in s:
        if v is None:
            return None
        return normalize(v, next(x for x in s["anyOf"] if x.get("type") != "null"))
    if s.get("point"):
        p = v if isinstance(v, list) else ([v.get("x"), v.get("y")] if isinstance(v, dict) else [])
        x = _to_num(p[0] if len(p) > 0 else None)
        y = _to_num(p[1] if len(p) > 1 else None)
        return [x, y] if _finite(x) and _finite(y) else None
    if "enum" in s:
        en = s["enum"]
        if isinstance(v, str) and v in en:
            return v
        return "cm" if "cm" in en else en[-1]
    t = s.get("type")
    if isinstance(t, list):
        n = _to_num(v)
        return n if _finite(n) else None
    if t == "number":
        n = _to_num(v)
        return n if _finite(n) else (s["def"] if "def" in s else NAN)
    if t == "string":
        if v is None:
            return ""
        if isinstance(v, (dict, list)):
            return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        return _js_str(v)
    if t == "boolean":
        return v is True or v == "true"
    if t == "array":
        a = [normalize(x, s["items"]) for x in (v if isinstance(v, list) else [])]
        a = [x for x in a if x is not None]
        return None if s.get("minItems") and len(a) < s["minItems"] else a
    if t == "object":
        src = v if isinstance(v, dict) else {}
        o = {}
        for k, ps in s["properties"].items():
            o[k] = normalize(src.get(k), ps)
            if ps.get("type") == "number" and isinstance(o[k], float) and math.isnan(o[k]):
                return None
            if o[k] is None and not _nullable(ps):
                return None
        return o
    return v


def to_result(raw, schema):
    if not isinstance(raw, dict):
        raise ValueError("odpověď neodpovídá šabloně (čeká se objekt JSON)")
    r = normalize(raw, schema)
    if r is None:
        raise ValueError("odpověď neodpovídá šabloně")
    return r


def transform(o, s, ox=0.0, oy=0.0):
    """px = v * s + off (rekurzivně pro souřadnicové klíče a seznamy bodů) – jako AI.transform"""
    if isinstance(o, list):
        return [transform(v, s, ox, oy) for v in o]
    if not isinstance(o, dict):
        return o
    r = {}
    for k, v in o.items():
        if _is_num(v):
            r[k] = v * s + ox if k in XK else v * s + oy if k in YK else v * s if k in LK else v
        elif k in PK and isinstance(v, list):
            r[k] = [[p[0] * s + ox, p[1] * s + oy] if isinstance(p, list) else p for p in v]
        else:
            r[k] = transform(v, s, ox, oy)
    return r


# ------------------------------------------------------------------ geometrie (port z ai.js)
def _norm(s):
    return re.sub(r"[\s.,:;–—-]+", "", str(s or "").lower())


def _in_rect(p, r):
    return r["x0"] <= p[0] < r["x1"] and r["y0"] <= p[1] < r["y1"]


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


RANK = {"high": 3, "medium": 2, "low": 1}


def _rank(c):
    return RANK.get(c, 0)


def _bbox(P):
    xs = [p[0] for p in P]
    ys = [p[1] for p in P]
    if not P:
        return {"x0": math.inf, "y0": math.inf, "x1": -math.inf, "y1": -math.inf}
    return {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)}


def _iou(a, b):
    ix = max(0.0, min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]))
    iy = max(0.0, min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]))
    inter = ix * iy
    u = (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter
    return inter / u if u > 0 else 0.0


def clip_poly(P, r):
    """Sutherland–Hodgman: polygon oříznutý obdélníkem"""
    def cx(x):
        return lambda a, b: [x, a[1] + (x - a[0]) / (b[0] - a[0]) * (b[1] - a[1])]

    def cy(y):
        return lambda a, b: [a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0]), y]

    edges = [(lambda p: p[0] >= r["x0"], cx(r["x0"])), (lambda p: p[0] <= r["x1"], cx(r["x1"])),
             (lambda p: p[1] >= r["y0"], cy(r["y0"])), (lambda p: p[1] <= r["y1"], cy(r["y1"]))]
    out = P
    for inside, cut in edges:
        src, out = out, []
        n = len(src)
        for i in range(n):
            a, b = src[(i + n - 1) % n], src[i]
            if inside(b):
                if not inside(a):
                    out.append(cut(a, b))
                out.append(b)
            elif inside(a):
                out.append(cut(a, b))
        if not out:
            break
    return out


def clip_seg(x1, y1, x2, y2, r):
    """Liang–Barsky: úsečka oříznutá obdélníkem → [x1,y1,x2,y2] nebo None"""
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    for p, q in ((-dx, x1 - r["x0"]), (dx, r["x1"] - x1), (-dy, y1 - r["y0"]), (dy, r["y1"] - y1)):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            if t > t1:
                return None
            if t > t0:
                t0 = t
        else:
            if t < t0:
                return None
            if t < t1:
                t1 = t
    return [x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy]


def clip_polyline(P, r):
    pieces, cur = [], None
    for i in range(1, len(P)):
        c = clip_seg(P[i - 1][0], P[i - 1][1], P[i][0], P[i][1], r)
        if not c:
            cur = None
            continue
        a, b = [c[0], c[1]], [c[2], c[3]]
        if cur and _dist(cur[-1], a) < 1e-6:
            cur.append(b)
        else:
            cur = [a, b]
            pieces.append(cur)
        if _dist(b, P[i]) > 1e-6:
            cur = None
    return [p for p in pieces if len(p) >= 2 and _dist(p[0], p[-1]) > 0.5]


def _join_polylines(items, key, same, tol):
    out = list(items)
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(len(out)):
                if i == j or not same(out[i], out[j]):
                    continue
                a, b = out[i][key], out[j][key]
                m = None
                if _dist(a[-1], b[0]) < tol:
                    m = a + b[1:]
                elif _dist(a[-1], b[-1]) < tol:
                    m = a + list(reversed(b[:-1]))
                elif _dist(a[0], b[0]) < tol:
                    m = list(reversed(a)) + b[1:]
                if m:
                    out[i][key] = m
                    out.pop(j)
                    changed = True
                    break
            if changed:
                break
    return out


def _orient(w):
    dx, dy = abs(w["x2"] - w["x1"]), abs(w["y2"] - w["y1"])
    return "h" if dy < dx * 0.07 else "v" if dx < dy * 0.07 else "d"


def _merge_walls(walls, tol):
    out = []
    for w0 in walls:
        w = dict(w0)
        o = _orient(w)
        if o == "h":
            y = (w["y1"] + w["y2"]) / 2
            w["x1"], w["x2"] = min(w["x1"], w["x2"]), max(w["x1"], w["x2"])
            w["y1"] = w["y2"] = y
        if o == "v":
            x = (w["x1"] + w["x2"]) / 2
            w["y1"], w["y2"] = min(w["y1"], w["y2"]), max(w["y1"], w["y2"])
            w["x1"] = w["x2"] = x
        merged = False
        for u in out:
            if _orient(u) != o or o == "d":
                continue
            t = max(tol, (u["thickness_px"] + w["thickness_px"]) / 2)
            if o == "h" and abs(u["y1"] - w["y1"]) < t and w["x1"] <= u["x2"] + tol and w["x2"] >= u["x1"] - tol:
                L1, L2 = u["x2"] - u["x1"], w["x2"] - w["x1"]
                u["y1"] = u["y2"] = (u["y1"] * L1 + w["y1"] * L2) / ((L1 + L2) or 1)
                u["x1"], u["x2"] = min(u["x1"], w["x1"]), max(u["x2"], w["x2"])
                merged = True
            elif o == "v" and abs(u["x1"] - w["x1"]) < t and w["y1"] <= u["y2"] + tol and w["y2"] >= u["y1"] - tol:
                L1, L2 = u["y2"] - u["y1"], w["y2"] - w["y1"]
                u["x1"] = u["x2"] = (u["x1"] * L1 + w["x1"] * L2) / ((L1 + L2) or 1)
                u["y1"], u["y2"] = min(u["y1"], w["y1"]), max(u["y2"], w["y2"])
                merged = True
            if merged:
                u["thickness_px"] = max(u["thickness_px"], w["thickness_px"])
                if u.get("thickness_mm") is None:
                    u["thickness_mm"] = w.get("thickness_mm")
                if u.get("material") == "unknown":
                    u["material"] = w.get("material")
                u["exterior"] = bool(u.get("exterior") or w.get("exterior"))
                if _rank(w.get("confidence")) > _rank(u.get("confidence")):
                    u["confidence"] = w["confidence"]
                break
        if not merged:
            if o == "d" and any(math.hypot((u["x1"] + u["x2"] - w["x1"] - w["x2"]) / 2, (u["y1"] + u["y2"] - w["y1"] - w["y2"]) / 2) < tol
                                for u in out):
                continue
            out.append(w)
    return out


def _merge_segs(segs, tol):
    out = []
    for s0 in segs:
        s = dict(s0)
        L = math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])
        if L < 1:
            continue
        merged = False
        for u in out:
            if u.get("kind") != s.get("kind"):
                continue
            Lu = math.hypot(u["x2"] - u["x1"], u["y2"] - u["y1"])
            ux, uy = (u["x2"] - u["x1"]) / Lu, (u["y2"] - u["y1"]) / Lu
            sx, sy = (s["x2"] - s["x1"]) / L, (s["y2"] - s["y1"]) / L
            if abs(ux * sy - uy * sx) > 0.05:
                continue

            def off(p):
                return abs((p[0] - u["x1"]) * uy - (p[1] - u["y1"]) * ux)
            if off((s["x1"], s["y1"])) > tol or off((s["x2"], s["y2"])) > tol:
                continue

            def pr(p):
                return (p[0] - u["x1"]) * ux + (p[1] - u["y1"]) * uy
            a, b = pr((s["x1"], s["y1"])), pr((s["x2"], s["y2"]))
            lo, hi = min(a, b), max(a, b)
            if lo > Lu + tol or hi < -tol:
                continue
            n0, n1 = min(0.0, lo), max(Lu, hi)
            bx, by = u["x1"], u["y1"]
            u["x1"], u["y1"], u["x2"], u["y2"] = bx + ux * n0, by + uy * n0, bx + ux * n1, by + uy * n1
            merged = True
            break
        if not merged:
            out.append(s)
    return out


def _merge_dims(entries, tol, warn, unread):
    edge_tol = tol * 0.6

    def clipped_ends(d, t):
        if not t:
            return (False, False)

        def near(x, y):
            return ((abs(x - t["x"]) < edge_tol and t["x"] > 0.5) or (abs(x - (t["x"] + t["w"])) < edge_tol and t["x"] + t["w"] < t["W"] - 0.5)
                    or (abs(y - t["y"]) < edge_tol and t["y"] > 0.5) or (abs(y - (t["y"] + t["h"])) < edge_tol and t["y"] + t["h"] < t["H"] - 0.5))
        return (near(d["x1"], d["y1"]), near(d["x2"], d["y2"]))

    def orient_d(d):
        dx, dy = abs(d["x2"] - d["x1"]), abs(d["y2"] - d["y1"])
        return "h" if dy < dx * 0.15 else "v" if dx < dy * 0.15 else "d"

    recs = []
    for it, s in entries:
        d = dict(it)
        o = orient_d(d)
        c = clipped_ends(d, (s or {}).get("tile"))
        a0 = a1 = perp = None
        if o == "h":
            a0, a1, perp = min(d["x1"], d["x2"]), max(d["x1"], d["x2"]), (d["y1"] + d["y2"]) / 2
        elif o == "v":
            a0, a1, perp = min(d["y1"], d["y2"]), max(d["y1"], d["y2"]), (d["x1"] + d["x2"]) / 2
        vt = str(d.get("value_text", "")).strip()
        unknown = vt == "?" or (vt == "" and d.get("value_mm") is None)
        recs.append({"d": d, "o": o, "a0": a0, "a1": a1, "perp": perp, "clipped": c[0] or c[1], "unknown": unknown})

    def same_val(p, q):
        return _norm(p["d"]["value_text"]) == _norm(q["d"]["value_text"]) or (p["d"]["value_mm"] is not None and p["d"]["value_mm"] == q["d"]["value_mm"])

    def same_ends(p, q):
        P, Q = p["d"], q["d"]
        return min(max(_dist((P["x1"], P["y1"]), (Q["x1"], Q["y1"])), _dist((P["x2"], P["y2"]), (Q["x2"], Q["y2"]))),
                   max(_dist((P["x1"], P["y1"]), (Q["x2"], Q["y2"])), _dist((P["x2"], P["y2"]), (Q["x1"], Q["y1"])))) < tol

    out = []
    for r in recs:
        done = False
        for u in out:
            if not u["unknown"] and not r["unknown"] and same_val(u, r) and same_ends(u, r):
                if _rank(r["d"].get("confidence")) > _rank(u["d"].get("confidence")):
                    u["d"]["confidence"] = r["d"]["confidence"]
                done = True
                break
            if u["o"] != r["o"]:
                continue
            if r["o"] == "d":
                if same_val(u, r) and _dist((u["d"]["text_x"], u["d"]["text_y"]), (r["d"]["text_x"], r["d"]["text_y"])) < tol:
                    done = True
                    break
                continue
            if abs(u["perp"] - r["perp"]) > tol * 0.6:
                continue
            ov = min(u["a1"], r["a1"]) - max(u["a0"], r["a0"])
            short = min(u["a1"] - u["a0"], r["a1"] - r["a0"])
            strong = ov > min(tol, 0.5 * short) and ov > 0.2 * short
            piece = (u["clipped"] or r["clipped"]) and strong
            wild = (u["unknown"] or r["unknown"]) and piece
            if (same_val(u, r) and not u["unknown"] and (ov > 0.5 * short or piece)) or wild:
                L1, L2 = u["a1"] - u["a0"], r["a1"] - r["a0"]
                u["perp"] = (u["perp"] * L1 + r["perp"] * L2) / ((L1 + L2) or 1)
                u["a0"], u["a1"] = min(u["a0"], r["a0"]), max(u["a1"], r["a1"])
                if u["unknown"] and not r["unknown"]:
                    u["d"] = dict(r["d"])
                    u["unknown"] = False
                elif _rank(r["d"].get("confidence")) > _rank(u["d"].get("confidence")) and not r["unknown"]:
                    u["d"]["confidence"] = r["d"]["confidence"]
                if not r["unknown"] and r["d"].get("note") and not u["d"].get("note"):
                    u["d"]["note"] = r["d"]["note"]
                if not r["unknown"] and r["d"].get("value_alt_mm") is not None and u["d"].get("value_alt_mm") is None:
                    u["d"]["value_alt_mm"] = r["d"]["value_alt_mm"]
                u["clipped"] = u["clipped"] and r["clipped"]
                done = True
                break
            same_span = abs(u["a0"] - r["a0"]) < tol and abs(u["a1"] - r["a1"]) < tol
            if (not same_val(u, r) and not u["unknown"] and not r["unknown"] and same_span
                    and _dist((u["d"]["text_x"], u["d"]["text_y"]), (r["d"]["text_x"], r["d"]["text_y"])) < tol * 1.5):
                better = _rank(r["d"].get("confidence")) > _rank(u["d"].get("confidence"))
                a, b = u["d"]["value_text"], r["d"]["value_text"]
                if better:
                    u["d"] = {**r["d"], "x1": u["d"]["x1"], "y1": u["d"]["y1"], "x2": u["d"]["x2"], "y2": u["d"]["y2"]}
                if not better or u["d"].get("confidence") != "high":
                    u["d"]["confidence"] = "low"
                warn.append(f"Kóta přečtena různě: „{a}“ / „{b}“ – použito „{u['d']['value_text']}“, zkontrolujte.")
                tx, ty, R = u["d"]["text_x"], u["d"]["text_y"], tol
                unread.append({"x0": tx - R, "y0": ty - R, "x1": tx + R, "y1": ty + R, "what": "kóta", "note": f"přečteno různě: {a} / {b}"})
                done = True
                break
        if not done:
            out.append(r)
    res = []
    for r in out:
        if r["unknown"]:
            continue
        d = r["d"]
        if r["o"] == "h":
            left = d["x1"] <= d["x2"]
            d["x1"], d["x2"] = (r["a0"], r["a1"]) if left else (r["a1"], r["a0"])
            d["y1"] = d["y2"] = r["perp"]
        if r["o"] == "v":
            up = d["y1"] <= d["y2"]
            d["y1"], d["y2"] = (r["a0"], r["a1"]) if up else (r["a1"], r["a0"])
            d["x1"] = d["x2"] = r["perp"]
        res.append(d)
    return res


def _fix(items, fn):
    """spojování závisí na pořadí → opakovat, dokud ubývá"""
    while True:
        n = len(items)
        items = fn(items)
        if len(items) >= n:
            return items


def merge(sources, W, H, schema):
    """
    Sloučení výsledků (port AI.merge). sources = [{kind:'overview'|'tile'|'check', pass, tile, data}] (data v px listu).
    Pořadí přednosti: prvky z jádra výřezu → z překryvu → z kontroly úplnosti → z přehledu.
    """
    tol = math.hypot(W, H) * 0.012
    warn, unread = [], []
    sources = [dict(s, tile=(dict(s["tile"], W=W, H=H) if s.get("tile") else None)) for s in sources]

    def is_tile(s):
        return s["kind"] != "overview"

    def items(s, key):
        return s["data"].get(key) or []

    def ordered(key, anchor):
        core, rest, chk, ov = [], [], [], []
        for s in sources:
            for it in items(s, key):
                e = (it, s)
                if s["kind"] == "overview":
                    ov.append(e)
                elif s["kind"] == "check":
                    chk.append(e)
                elif not s.get("tile") or _in_rect(anchor(it), s["tile"]["core"]):
                    core.append(e)
                else:
                    rest.append(e)
        return core + rest + chk + ov

    def dedupe(entries, same):
        out = []
        for e in entries:
            if not any(same(o[0], e[0]) for o in out):
                out.append(e)
        return [e[0] for e in out]

    def mid(o):
        return ((o["x1"] + o["x2"]) / 2, (o["y1"] + o["y2"]) / 2)

    def box_mid(o):
        return ((o["x0"] + o["x1"]) / 2, (o["y0"] + o["y1"]) / 2)

    def near_edge(p, t):
        return bool(t) and ((p[0] - t["x"] < t["w"] * 0.15 and t["x"] > 0.5) or (t["x"] + t["w"] - p[0] < t["w"] * 0.15 and t["x"] + t["w"] < W - 0.5)
                            or (p[1] - t["y"] < t["h"] * 0.15 and t["y"] > 0.5) or (t["y"] + t["h"] - p[1] < t["h"] * 0.15 and t["y"] + t["h"] < H - 0.5))

    texts = []
    for e in ordered("texts", lambda t: (t["x"], t["y"])):
        a = _norm(e[0]["text"])
        if not a:
            continue
        skip = False
        for i in range(len(texts)):
            o = texts[i]
            b = _norm(o[0]["text"])
            d = _dist((o[0]["x"], o[0]["y"]), (e[0]["x"], e[0]["y"]))
            if a == b and d < tol:
                skip = True
                break
            if len(a) >= 3 and len(b) >= 3 and d < tol * 3 and a != b:
                if a in b and near_edge((e[0]["x"], e[0]["y"]), e[1].get("tile")):
                    skip = True
                    break
                if b in a and near_edge((o[0]["x"], o[0]["y"]), o[1].get("tile")):
                    texts[i] = e
                    skip = True
                    break
        if not skip:
            texts.append(e)

    hatches = []
    for s in sources:
        for h in items(s, "hatch_regions"):
            P = clip_poly(h["polygon"], s["tile"]["core"]) if s.get("tile") and is_tile(s) else h["polygon"]
            if len(P) < 3:
                continue
            b = _bbox(P)
            if (b["x1"] - b["x0"]) < 1 or (b["y1"] - b["y0"]) < 1:
                continue
            if any(o["pattern"] == h["pattern"] and _iou(_bbox(o["polygon"]), b) > 0.5 for o in hatches):
                continue
            hatches.append({**h, "polygon": P})

    def pad(r):
        return {"x0": r["x0"] - tol / 2, "y0": r["y0"] - tol / 2, "x1": r["x1"] + tol / 2, "y1": r["y1"] + tol / 2}

    insul = []
    for s in sources:
        for z in items(s, "insulation"):
            pieces = clip_polyline(z["polyline"], s["tile"]["core"]) if s.get("tile") and is_tile(s) else [z["polyline"]]
            for P in pieces:
                b = _bbox(P)
                if any(o["kind"] == z["kind"] and _iou(pad(_bbox(o["polyline"])), pad(b)) > 0.6 for o in insul):
                    continue
                insul.append({**z, "polyline": P})
    insul = _join_polylines(insul, "polyline", lambda a, b: a["kind"] == b["kind"], tol * 0.5)

    segs = []
    for s in sources:
        for ln in items(s, "lines"):
            c = clip_seg(ln["x1"], ln["y1"], ln["x2"], ln["y2"], s["tile"]["core"]) if s.get("tile") and is_tile(s) else [ln["x1"], ln["y1"], ln["x2"], ln["y2"]]
            if c:
                segs.append({**ln, "x1": c[0], "y1": c[1], "x2": c[2], "y2": c[3]})

    tile_walls = [w for s in sources if is_tile(s) for w in items(s, "walls")]
    dims_merged = _fix(_merge_dims(ordered("dimensions", lambda d: (d["text_x"], d["text_y"])), tol, warn, unread),
                       lambda ds: _merge_dims([(it, {}) for it in ds], tol, warn, unread))

    ax_pieces = []
    for s in sources:
        for a in items(s, "axes"):
            c = clip_seg(a["x1"], a["y1"], a["x2"], a["y2"], s["tile"]["core"]) if s.get("tile") and is_tile(s) else [a["x1"], a["y1"], a["x2"], a["y2"]]
            if c:
                ax_pieces.append({"kind": "axis", "x1": c[0], "y1": c[1], "x2": c[2], "y2": c[3]})
    all_ax = [a for s in sources for a in items(s, "axes")]
    axes = []
    for g in _fix(ax_pieces, lambda ss: _merge_segs(ss, tol * 0.3)):
        L = math.hypot(g["x2"] - g["x1"], g["y2"] - g["y1"]) or 1
        ux, uy = (g["x2"] - g["x1"]) / L, (g["y2"] - g["y1"]) / L

        def on(a, g=g, ux=ux, uy=uy):
            return (abs(((a["x1"] + a["x2"]) / 2 - g["x1"]) * uy - ((a["y1"] + a["y2"]) / 2 - g["y1"]) * ux) < tol * 0.3
                    and abs((a["x2"] - a["x1"]) * uy - (a["y2"] - a["y1"]) * ux) < 0.05 * math.hypot(a["x2"] - a["x1"], a["y2"] - a["y1"]) + 1)
        mine = [a for a in all_ax if on(a)]
        lab = next((a for a in mine if a.get("label")), {})
        bub = next((a for a in mine if a.get("bubble_x") is not None), {})
        axes.append({"label": lab.get("label") or "", "x1": g["x1"], "y1": g["y1"], "x2": g["x2"], "y2": g["y2"],
                     "bubble_x": bub.get("bubble_x"), "bubble_y": bub.get("bubble_y")})

    notes = []
    for it, _s in ordered("notes", lambda n: ((n["x0"] + n["x1"]) / 2, (n["y0"] + n["y1"]) / 2)):
        b = {"x0": it["x0"], "y0": it["y0"], "x1": it["x1"], "y1": it["y1"]}
        t = _norm(it["text"])
        if not t:
            continue
        i = next((k for k, o in enumerate(notes) if _iou(o, b) > 0.3 or _norm(o["text"]) == t or (len(t) > 20 and t in _norm(o["text"]))), -1)
        if i < 0:
            notes.append(it)
        elif len(t) > len(_norm(notes[i]["text"])):
            notes[i] = it

    def st_anchor(st):
        ln = st["lines"][0] if st.get("lines") else {"x1": 0, "y1": 0}
        return (ln["x1"], ln["y1"])

    m = {
        "drawing": None, "title_block": None, "title_block_bbox": None,
        "walls": _fix(tile_walls if tile_walls else [w for s in sources for w in items(s, "walls")], lambda ws: _merge_walls(ws, tol)),
        "openings": dedupe(ordered("openings", mid), lambda a, b: a["kind"] == b["kind"] and _dist(mid(a), mid(b)) < tol * 1.5),
        "dimensions": dims_merged,
        "axes": axes,
        "element_marks": dedupe(ordered("element_marks", lambda e: (e["x"], e["y"])),
                                lambda a, b: _norm(a["text"]) == _norm(b["text"]) and _dist((a["x"], a["y"]), (b["x"], b["y"])) < tol),
        "notes": notes,
        "levels": dedupe(ordered("levels", lambda lv: (lv["x"], lv["y"])),
                         lambda a, b: _norm(a["text"]) == _norm(b["text"]) and _dist((a["x"], a["y"]), (b["x"], b["y"])) < tol * 1.5),
        "texts": [e[0] for e in texts],
        "rooms": dedupe(ordered("rooms", lambda r: (r["label_x"], r["label_y"])),
                        lambda a, b: ((_norm(a["number"] + a["name"]) == _norm(b["number"] + b["name"]) or (a["number"] and _norm(a["number"]) == _norm(b["number"])))
                                      and _dist((a["label_x"], a["label_y"]), (b["label_x"], b["label_y"])) < tol * 3)),
        "hatch_regions": hatches,
        "insulation": insul,
        "stairs": dedupe(ordered("stairs", st_anchor),
                         lambda a, b: _norm(a["label"]) == _norm(b["label"]) and _dist(st_anchor(a), st_anchor(b)) < tol * 3),
        "symbols": dedupe(ordered("symbols", box_mid), lambda a, b: a["kind"] == b["kind"] and _dist(box_mid(a), box_mid(b)) < tol),
        # osy navíc i jako čáry kind 'axis' (jako v appce: `_from_axes`)
        "lines": _fix(segs, lambda ss: _merge_segs(ss, tol * 0.3)) + [{"kind": "axis", "x1": a["x1"], "y1": a["y1"], "x2": a["x2"], "y2": a["y2"], "_from_axes": True} for a in axes],
        "unreadable": [],
        "warnings": [],
    }
    m["unreadable"] = dedupe(ordered("unreadable", box_mid) + [(it, {}) for it in unread], lambda a, b: _dist(box_mid(a), box_mid(b)) < tol)

    with_d = [s for s in sources if s["data"].get("drawing")]
    base = next((s for s in sources if s["kind"] == "overview"), None) \
        or next((s for s in with_d if s["data"]["drawing"].get("title") or s["data"]["drawing"].get("scale_denominator")), None) \
        or (with_d[0] if with_d else None)
    props = schema["properties"]
    m["drawing"] = dict(base["data"]["drawing"]) if base and base["data"].get("drawing") else normalize({}, props["drawing"])
    m["title_block"] = {**(base["data"]["title_block"] if base and base["data"].get("title_block") else normalize({}, props["title_block"])), "other": []}
    for s in [x for x in [base] + sources if x]:
        d = s["data"].get("drawing") or {}
        tb = s["data"].get("title_block") or {}
        for k, v in d.items():
            if v and not m["drawing"].get(k) and k != "type":
                m["drawing"][k] = v
        if m["drawing"].get("type") == "jiny" and d.get("type") and d["type"] != "jiny":
            m["drawing"]["type"] = d["type"]
        if not m["drawing"].get("scale_denominator") and d.get("scale_denominator"):
            m["drawing"]["scale_denominator"] = d["scale_denominator"]
            m["drawing"]["scale_text"] = d.get("scale_text") or m["drawing"].get("scale_text")
        for k, v in tb.items():
            if k != "other" and v and not m["title_block"].get(k):
                m["title_block"][k] = v
        for o in tb.get("other") or []:
            if not any(_norm(x["key"]) == _norm(o["key"]) for x in m["title_block"]["other"]):
                m["title_block"]["other"].append(o)
    ue = next((s for s in [base] + sources if s and s["data"].get("drawing") and s["data"]["drawing"].get("unit_evidence")), None)
    if ue:
        m["drawing"]["dimension_unit"] = ue["data"]["drawing"]["dimension_unit"]
        m["drawing"]["unit_evidence"] = ue["data"]["drawing"]["unit_evidence"]
    tb_tile = next((s for s in sources if is_tile(s) and s["data"].get("title_block_bbox")), None)
    tb_any = next((s for s in sources if s["data"].get("title_block_bbox")), None)
    m["title_block_bbox"] = (tb_tile or tb_any)["data"]["title_block_bbox"] if (tb_tile or tb_any) else None
    seen, ws = set(), []
    for w in [w for s in sources for w in (s["data"].get("warnings") or [])] + warn:
        if w not in seen:
            seen.add(w)
            ws.append(w)
    m["warnings"] = ws
    return m


# ------------------------------------------------------------------ cteni.json: příprava pro rekonstrukci
def priprav_ai(ai, schema):
    """
    `ai` z cteni.json → data pro Reconstructor (jako project.ai v appce): kontrola podle schématu
    a osy znovu i jako čáry kind 'axis' s `_from_axes` (stejně jako AI.merge; kontrola schématu tento klíč zahodí).
    """
    if not isinstance(ai, dict):
        raise ValueError("čtení není objekt JSON")
    src = dict(ai)
    src["lines"] = [ln for ln in (ai.get("lines") or []) if not (isinstance(ln, dict) and ln.get("_from_axes"))]
    r = to_result(src, schema)
    r["lines"] = r["lines"] + [{"kind": "axis", "x1": a["x1"], "y1": a["y1"], "x2": a["x2"], "y2": a["y2"], "_from_axes": True} for a in r["axes"]]
    if isinstance(ai.get("confirmed"), list):
        r["confirmed"] = ai["confirmed"]
    return r


def pocty(ai):
    return {k: len(v) for k, v in ai.items() if isinstance(v, list) and k not in ("confirmed",)}


def kontrola_ai(ai, W, H):
    """věcná kontrola načteného čtení → (chyby, varování) česky"""
    chyby, var = [], []
    n = pocty(ai)
    hlavni = sum(n.get(k, 0) for k in ("walls", "dimensions", "texts", "openings", "lines", "notes"))
    if hlavni == 0:
        chyby.append("čtení neobsahuje žádné zdi, kóty, texty ani čáry")
    pts = []
    for k in ("walls", "dimensions", "openings", "lines", "axes"):
        for o in ai.get(k) or []:
            pts += [(o["x1"], o["y1"]), (o["x2"], o["y2"])]
    for o in ai.get("texts") or []:
        pts.append((o["x"], o["y"]))
    if pts:
        out = sum(1 for x, y in pts if x < -0.05 * W or y < -0.05 * H or x > 1.05 * W or y > 1.05 * H)
        if out > 0.1 * len(pts):
            chyby.append(f"{out} z {len(pts)} bodů leží mimo list {W}×{H} px – souřadnice nejsou v px skenu "
                         "(nejsou to px výřezu? sloučit je má sloucit.py)")
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if len(pts) > 20 and (max(xs) - min(xs)) < 0.2 * W and (max(ys) - min(ys)) < 0.2 * H:
            var.append("všechny prvky leží v malé části listu – nejsou souřadnice v px výřezu místo px skenu?")
    if not (ai.get("drawing") or {}).get("scale_denominator"):
        var.append("v čtení chybí měřítko (drawing.scale_denominator) – appka ho odhadne z kót")
    return chyby, var


# ------------------------------------------------------------------ části z Claude Code → cteni.json
def nacti_json(path):
    """JSON ze souboru Claude Code; drobné chyby (čárka před } ], konce řádků v textu) opraví jako appka"""
    with open(path, encoding="utf-8-sig") as f:
        t = f.read().strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"```\s*$", "", t)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("v souboru není objekt JSON")
    s = t[a:b + 1]
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        try:
            return json.loads(_repair_json(s))
        except json.JSONDecodeError:
            raise ValueError(f"neplatný JSON ({e.msg}, řádek {e.lineno}, sloupec {e.colno})") from None


def _repair_json(s):
    out, in_str, esc = [], False, False
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            if esc:
                esc = False
                out.append(c)
            elif c == "\\":
                esc = True
                out.append(c)
            elif c == '"':
                in_str = False
                out.append(c)
            else:
                out.append("\\n" if c == "\n" else "" if c == "\r" else "\\t" if c == "\t" else c)
            i += 1
            continue
        if c == '"':
            in_str = True
        elif c == ",":
            k = i + 1
            while k < len(s) and s[k].isspace():
                k += 1
            if k < len(s) and s[k] in "}]":
                i += 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def sloucit_balik(slozka, zapsat=True, log=print):
    """
    Rozbalený balík (sken_info.json, zadani/ulohy.json, zadani/schema.json) + části v cteni/*.json
    → cteni.json. Vrací (obálka cteni.json, zpráva {hotovo, chybi, chyby}).
    """
    info = json.load(open(os.path.join(slozka, "sken_info.json"), encoding="utf-8"))
    ulohy = json.load(open(os.path.join(slozka, "zadani", "ulohy.json"), encoding="utf-8"))
    schema = json.load(open(os.path.join(slozka, "zadani", "schema.json"), encoding="utf-8"))
    W, H = info["w"], info["h"]
    tiles = {t["index"]: t for t in ulohy["vyrezy"]}
    ok1, ok2, chybi, chyby = [], [], [], []
    for u in ulohy["ulohy"]:
        p = os.path.join(slozka, "cteni", u["soubor"])
        if not os.path.exists(p):
            chybi.append(u)
            continue
        try:
            raw = nacti_json(p)
            data = to_result(raw, schema)
        except (ValueError, OSError) as e:
            chyby.append(f"{u['soubor']}: {e}")
            chybi.append(u)
            continue
        img = tiles[u["vyrez"]] if u["vyrez"] >= 0 else ulohy["prehled"]
        data = transform(data, 1 / img["scale"], img["crop"][0], img["crop"][1])
        kind = "overview" if u["pruchod"] == "overview" else "check" if u["pruchod"] == "check" else "tile"
        src = {"kind": kind, "pass": u["pruchod"], "tile": img["tile"], "data": data}
        (ok2 if kind == "check" else ok1).append((u["poradi"], src))
    if not ok1:
        raise ValueError("ve složce cteni/ není žádná přečtená část (prehled.json, v01_….json) – nejdřív přečtěte výřezy podle CTENI.md"
                         + (f"; chyby: {'; '.join(chyby)}" if chyby else ""))
    srcs = [s for _, s in sorted(ok1 + ok2, key=lambda x: x[0])]
    merged = merge(srcs, W, H, schema)
    if chybi:
        names = [f"{u['popis']} ({u['soubor']})" for u in chybi]
        merged["warnings"].insert(0, f"{len(chybi)} z {len(ulohy['ulohy'])} částí čtení chybí nebo je chybných: {'; '.join(names[:6])}{' …' if len(names) > 6 else ''}.")
        for u in chybi:
            if u["vyrez"] < 0:
                continue
            c = tiles[u["vyrez"]]["tile"]["core"]
            merged["unreadable"].append({"x0": c["x0"], "y0": c["y0"], "x1": c["x1"], "y1": c["y1"], "what": f"nepřečteno: {u['popis']}",
                                         "note": "část čtení chybí – zkontrolujte tuto oblast nebo ji dočtěte"})
    obal = {"format": FORMAT, "verze": VERZE, "sken_id": info.get("sken_id"), "list_px": [W, H], "dpi": info.get("dpi"),
            "projekt": info.get("projekt"), "zdroj": ZDROJ, "vytvoreno": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "casti": {"hotovo": len(ok1) + len(ok2), "celkem": len(ulohy["ulohy"]), "chybi": [u["soubor"] for u in chybi]},
            "ai": merged}
    if zapsat:
        with open(os.path.join(slozka, "cteni.json"), "w", encoding="utf-8") as f:
            json.dump(obal, f, ensure_ascii=False, indent=1, allow_nan=False)
    return obal, {"hotovo": len(ok1) + len(ok2), "celkem": len(ulohy["ulohy"]), "chybi": chybi, "chyby": chyby}


def nacti_cteni(src):
    """cteni.json (obálka nebo holý objekt ai) → (ai, obálka|None)"""
    d = json.loads(src) if isinstance(src, (str, bytes, bytearray)) else src
    if not isinstance(d, dict):
        raise ValueError("cteni.json není objekt JSON")
    if d.get("format") == FORMAT:
        if not isinstance(d.get("ai"), dict):
            raise ValueError("cteni.json nemá část „ai“ s přečteným výkresem")
        return d["ai"], d
    if "casti" in d and "ai" not in d:
        raise ValueError("soubor obsahuje jen části čtení – nejdřív spusťte sloucit.py")
    if any(k in d for k in ("walls", "dimensions", "texts", "drawing")):
        return d, None
    raise ValueError("soubor není čtení výkresu (chybí format „vykresy-cteni“ i klíče walls/dimensions/texts)")


def _main(argv):
    import argparse
    for st in (sys.stdout, sys.stderr):           # Windows: výpis česky i do souboru / roury (jinak cp1250)
        try:
            if (st.encoding or "").lower().replace("-", "") != "utf8":
                st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Sloučí části čtení z Claude Code (cteni/*.json) do cteni.json pro appku Výkresy do CAD.")
    ap.add_argument("slozka", nargs="?", default=os.path.dirname(os.path.abspath(__file__)), help="rozbalený balík (výchozí: složka skriptu)")
    ap.add_argument("--kontrola", action="store_true", help="jen vypsat stav, nic nezapsat")
    a = ap.parse_args(argv)
    try:
        obal, rep = sloucit_balik(a.slozka, zapsat=not a.kontrola)
    except (ValueError, OSError, KeyError) as e:
        print(f"CHYBA: {e}")
        return 1
    info = json.load(open(os.path.join(a.slozka, "sken_info.json"), encoding="utf-8"))
    ch, var = kontrola_ai(obal["ai"], info["w"], info["h"])
    print(f"Části: {rep['hotovo']} z {rep['celkem']} hotových.")
    for u in rep["chybi"]:
        print(f"  chybí: {u['soubor']} – {u['popis']}")
    for c in rep["chyby"]:
        print(f"  CHYBA: {c}")
    print("Prvky:", ", ".join(f"{k} {v}" for k, v in pocty(obal["ai"]).items() if v))
    for c in ch:
        print(f"CHYBA: {c}")
    for v in var:
        print(f"Pozor: {v}")
    if not a.kontrola:
        print(f"Zapsáno: {os.path.join(a.slozka, 'cteni.json')}")
    return 1 if ch else 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
