"""Porovnání čtení appky (model výkresu) s pravdou z CAD výkresu projektanta → skóre kót, zdí, otvorů a textů.

Model appky má počátek v levém dolním rohu listu, CAD výkres libovolný → nejdřív se najde posun
(hlasování: kóty se stejnou hodnotou dávají posun podél kóty, zdi se stejnou tloušťkou posun kolmo).
Měřítko se nedorovnává: obojí je v mm stavby. Otočení listu se nepředpokládá.

Skóre (0–100 %):
  kóty   – podíl kót pravdy, které appka má na správném místě SE SPRÁVNOU hodnotou
  zdi    – podíl délky zdí pravdy pokrytý zdí appky (stejná orientace, osa do tolerance), tloušťka zvlášť
  otvory – podíl otvorů pravdy nalezených (druh, místo), šířka zvlášť
  texty  – podíl textů pravdy přečtených přesně (po normalizaci), podobně zvlášť
  celkem – 0,4 kóty + 0,3 zdi + 0,15 otvory + 0,15 texty
"""
from __future__ import annotations

import difflib
import math
import re
from collections import Counter

from spolecne import norm_text, r3

W_TOTAL = {"koty": 0.4, "zdi": 0.3, "otvory": 0.15, "texty": 0.15}


def _orient(angle):
    a = (angle or 0) % 180
    return "h" if a < 10 or a > 170 else "v" if 80 < a < 100 else "d"


def _mid(p, q):
    return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)


def _vote(values, bin_mm=20.0):
    """nejčastější posun (histogram + medián okolí nejsilnějšího koše)"""
    if not values:
        return None, 0
    c = Counter(round(v / bin_mm) for v in values)
    best = max(c, key=lambda k: c[k] + 0.5 * (c.get(k - 1, 0) + c.get(k + 1, 0)))
    near = sorted(v for v in values if abs(v - best * bin_mm) <= 2 * bin_mm)
    return near[len(near) // 2], len(near)


def align(app: dict, truth: dict) -> dict:
    """posun (dx, dy): bod appky + posun = bod pravdy"""
    vx, vy = [], []
    for a in app.get("dims", []):
        for t in truth.get("dims", []):
            oa, ot = _orient(a.get("angle")), _orient(t.get("angle"))
            if oa != ot or oa == "d":
                continue
            va, vt = float(a.get("value") or 0), float(t.get("value") or 0)
            if vt <= 0 or abs(va - vt) > max(2.0, 0.002 * vt):
                continue
            ma, mt = _mid(a["p1"], a["p2"]), _mid(t["p1"], t["p2"])
            (vx if oa == "h" else vy).append(mt[0] - ma[0] if oa == "h" else mt[1] - ma[1])
    for a in app.get("wall_items", []):
        for t in truth.get("wall_items", []):
            if a["o"] != t["o"] or a["o"] == "d" or abs(a["thickness"] - t["thickness"]) > 30:
                continue
            if a["o"] == "h":
                vy.append(t["p1"][1] - a["p1"][1])
            else:
                vx.append(t["p1"][0] - a["p1"][0])
    dx, nx = _vote(vx)
    dy, ny = _vote(vy)
    return {"dx": r3(dx or 0.0), "dy": r3(dy or 0.0), "hlasy_x": nx, "hlasy_y": ny, "ok": bool(nx >= 2 and ny >= 2)}


def _shift_model(m: dict, dx: float, dy: float) -> dict:
    """kopie potřebných částí modelu appky posunutá do souřadnic pravdy"""
    S = lambda p: [p[0] + dx, p[1] + dy] if p else p  # noqa: E731
    out = {}
    out["dims"] = [dict(d, p1=S(d["p1"]), p2=S(d["p2"])) for d in m.get("dims", [])]
    out["wall_items"] = [dict(w, p1=S(w["p1"]), p2=S(w["p2"])) for w in m.get("wall_items", [])]
    out["openings"] = [dict(o, rect=[o["rect"][0] + dx, o["rect"][1] + dy, o["rect"][2] + dx, o["rect"][3] + dy]) for o in m.get("openings", [])]
    txt = []
    for t in m.get("texts", []):
        txt.append({"text": t["text"], "p": S(t["p"]), "src": "texts"})
    for t in m.get("marks", []):
        txt.append({"text": t["text"], "p": S(t["p"]), "src": "marks"})
    for t in m.get("notes", []):
        for line in str(t.get("text", "")).split("\n"):
            txt.append({"text": line, "p": S(t["p"]), "src": "notes"})
    for r in m.get("rooms", []):
        for k in ("number", "name", "floor"):
            if r.get(k):
                txt.append({"text": str(r[k]), "p": S(r["p"]), "src": "rooms." + k})
        if r.get("area_written"):
            txt.append({"text": f"{r['area_written']:.2f} m²".replace(".", ","), "p": S(r["p"]), "src": "rooms.area"})
    for o in out["openings"]:
        if o.get("label"):
            x0, y0, x1, y1 = o["rect"]
            txt.append({"text": o["label"], "p": [(x0 + x1) / 2, (y0 + y1) / 2], "src": "openings.label"})
    out["texts"] = txt
    out["rooms"] = [dict(r, p=S(r["p"])) for r in m.get("rooms", [])]
    return out


# ---------------------------------------------------------------- kóty
def compare_dims(app, truth, scale):
    tol_perp = 8.0 * scale            # kótovací čára do 8 mm papíru
    res, used = [], set()
    pairs = []
    for i, t in enumerate(truth):
        ot = _orient(t.get("angle"))
        tl = math.dist(t["p1"], t["p2"])
        tol_al = max(60.0, 0.03 * tl)
        ax = 0 if ot == "h" else 1
        t_lo, t_hi = sorted((t["p1"][ax], t["p2"][ax]))
        for j, a in enumerate(app):
            if _orient(a.get("angle")) != ot:
                continue
            a_lo, a_hi = sorted((a["p1"][ax], a["p2"][ax]))
            e_al = max(abs(a_lo - t_lo), abs(a_hi - t_hi))
            e_pp = abs(a["p1"][1 - ax] - t["p1"][1 - ax])
            if e_al <= tol_al and e_pp <= tol_perp:
                pairs.append((e_al + 0.1 * e_pp, i, j, e_al, e_pp))
    pairs.sort()
    got = {}
    for _, i, j, e_al, e_pp in pairs:
        if i in got or j in used:
            continue
        got[i] = (j, e_al, e_pp)
        used.add(j)
    n_ok = n_bad = 0
    for i, t in enumerate(truth):
        rec = {"text": t["text"], "value": t["value"], "p1": t["p1"], "p2": t["p2"]}
        if i not in got:
            rec["stav"] = "chybi"
        else:
            j, e_al, e_pp = got[i]
            a = app[j]
            ok = abs(float(a.get("value") or 0) - float(t["value"])) <= max(1.0, 0.001 * float(t["value"]))
            rec.update(stav="spravne" if ok else "spatna_hodnota", app_text=a.get("text"), app_value=a.get("value"),
                       chyba_polohy_mm=r3(e_al), conflict=bool(a.get("conflict")))
            n_ok += ok
            n_bad += not ok
        res.append(rec)
    extra = [{"text": a.get("text"), "value": a.get("value"), "p1": a["p1"], "p2": a["p2"]} for j, a in enumerate(app) if j not in used]
    n = len(truth)
    return {"pravda": n, "app": len(app), "spravne": n_ok, "spatna_hodnota": n_bad, "chybi": n - n_ok - n_bad, "navic": len(extra),
            "skore": r3(100.0 * n_ok / n) if n else None,
            "presnost": r3(100.0 * n_ok / len(app)) if app else None,
            "polozky": res, "navic_polozky": extra}


# ---------------------------------------------------------------- zdi
def _interval_cover(iv, segs):
    """délka intervalu iv pokrytá sjednocením segs"""
    lo, hi = iv
    cs = sorted((max(lo, a), min(hi, b)) for a, b in segs if b > lo and a < hi)
    tot, cur = 0.0, None
    for a, b in cs:
        if cur is None or a > cur[1]:
            if cur:
                tot += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    if cur:
        tot += cur[1] - cur[0]
    return tot


def _wall_line(w, ext=False):
    """osa zdi (souřadnice kolmo) a interval podél; ext = konce prodloužené o tloušťku – zeď v rohu může končit
    u líce kolmé zdi (wall_items appky) nebo až na vnějším rohu (CAD), obojí je správně"""
    if w["o"] == "h":
        c, (a, b) = w["p1"][1], sorted((w["p1"][0], w["p2"][0]))
    else:
        c, (a, b) = w["p1"][0], sorted((w["p1"][1], w["p2"][1]))
    e = float(w.get("thickness") or 0) if ext else 0.0
    return c, (a - e, b + e)


def compare_walls(app, truth, tol_axis=100.0):
    L_t = L_cov = L_thk = 0.0
    errs, items = [], []
    for t in truth:
        if t["o"] == "d":
            continue
        ct, iv = _wall_line(t)
        cands = []
        for a in app:
            if a["o"] != t["o"]:
                continue
            ca, ia = _wall_line(a, ext=True)
            if abs(ca - ct) <= max(tol_axis, 0.5 * t["thickness"]):
                cands.append((a, ca, ia))
        L = iv[1] - iv[0]
        cov = _interval_cover(iv, [ia for _, _, ia in cands])
        thk = _interval_cover(iv, [ia for a, _, ia in cands if abs(a["thickness"] - t["thickness"]) <= max(20.0, 0.05 * t["thickness"])])
        e_ax = [abs(ca - ct) for _, ca, _ in cands]
        e_th = [abs(a["thickness"] - t["thickness"]) for a, _, _ in cands]
        if e_ax:
            errs.append(min(e_ax))
        L_t += L
        L_cov += cov
        L_thk += thk
        items.append({"o": t["o"], "p1": t["p1"], "p2": t["p2"], "tloustka": t["thickness"], "material": t.get("material"),
                      "pokryto_pct": r3(100 * cov / L) if L else None,
                      "tloustka_app": r3(min(cands, key=lambda c: abs(c[1] - ct))[0]["thickness"]) if cands else None,
                      "chyba_osy_mm": r3(min(e_ax)) if e_ax else None, "chyba_tloustky_mm": r3(min(e_th)) if e_th else None})
    # přesnost: délka zdí appky, které odpovídají nějaké zdi pravdy
    L_a = L_a_ok = 0.0
    for a in app:
        if a["o"] == "d":
            continue
        ca, ia = _wall_line(a)
        L_a += ia[1] - ia[0]
        L_a_ok += _interval_cover(ia, [_wall_line(t, ext=True)[1] for t in truth if t["o"] == a["o"]
                                       and abs(_wall_line(t)[0] - ca) <= max(tol_axis, 0.5 * t["thickness"])])
    errs.sort()
    return {"pravda": len(truth), "app": len(app), "delka_pravdy_m": r3(L_t / 1000), "skore": r3(100 * L_cov / L_t) if L_t else None,
            "tloustka_spravne_pct": r3(100 * L_thk / L_t) if L_t else None, "presnost": r3(100 * L_a_ok / L_a) if L_a else None,
            "chyba_osy_median_mm": r3(errs[len(errs) // 2]) if errs else None, "chyba_osy_max_mm": r3(errs[-1]) if errs else None,
            "polozky": items}


# ---------------------------------------------------------------- otvory
KIND = {"window": "window", "door": "door", "double_door": "door", "gate": "door", "opening": "opening", "other": "opening"}


def compare_openings(app, truth):
    used, res = set(), []
    n_found = n_w = 0
    for t in truth:
        tx0, ty0, tx1, ty1 = t["rect"]
        tc = ((tx0 + tx1) / 2, (ty0 + ty1) / 2)
        best = None
        for j, a in enumerate(app):
            if j in used or KIND.get(a["kind"], "opening") != KIND.get(t["kind"], "opening"):
                continue
            ax0, ay0, ax1, ay1 = a["rect"]
            d = math.dist(tc, ((ax0 + ax1) / 2, (ay0 + ay1) / 2))
            if d <= max(300.0, 0.5 * (t.get("width_mm") or 0)) and (best is None or d < best[0]):
                best = (d, j)
        rec = {"kind": t["kind"], "c": [r3(tc[0]), r3(tc[1])], "width_mm": t.get("width_mm"), "label": t.get("label", "")}
        if best:
            used.add(best[1])
            a = app[best[1]]
            aw = a.get("width_mm") or (max(a["rect"][2] - a["rect"][0], a["rect"][3] - a["rect"][1]))
            wok = t.get("width_mm") is not None and abs(float(aw) - float(t["width_mm"])) <= max(30.0, 0.03 * float(t["width_mm"]))
            n_found += 1
            n_w += wok
            rec.update(stav="nalezen", chyba_polohy_mm=r3(best[0]), sirka_app=aw, sirka_ok=wok, label_app=a.get("label", ""))
        else:
            rec["stav"] = "chybi"
        res.append(rec)
    n = len(truth)
    return {"pravda": n, "app": len(app), "nalezeno": n_found, "sirka_spravne": n_w, "navic": len(app) - len(used),
            "skore": r3(100 * n_found / n) if n else None, "sirka_pct": r3(100 * n_w / n) if n else None, "polozky": res}


# ---------------------------------------------------------------- texty
def _area(s):
    m = re.match(r"^\s*(\d{1,4})[,.](\d{1,2})\s*m(2|²)?\s*$", s or "", re.I)
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def compare_texts(app, truth, scale):
    tol = 15.0 * scale
    pairs = []
    for i, t in enumerate(truth):
        nt, at = norm_text(t["text"]), _area(t["text"])
        for j, a in enumerate(app):
            d = math.dist(t["p"], a["p"])
            if d > tol:
                continue
            na = norm_text(a["text"])
            if nt == na or (at is not None and at == _area(a["text"])):
                sim = 1.0
            else:
                sim = difflib.SequenceMatcher(None, nt, na).ratio()
            if sim >= 0.6:
                pairs.append((-sim, d, i, j, sim))
    pairs.sort()
    got, used = {}, set()
    for _, d, i, j, sim in pairs:
        if i in got or j in used:
            continue
        got[i] = (j, sim, d)
        used.add(j)
    n_exact = n_sim = 0
    res = []
    for i, t in enumerate(truth):
        rec = {"text": t["text"], "p": t["p"], "category": t.get("category")}
        if i in got:
            j, sim, d = got[i]
            rec.update(app=app[j]["text"], shoda=r3(sim), stav="presne" if sim >= 0.999 else "podobne" if sim >= 0.8 else "jinak")
            n_exact += sim >= 0.999
            n_sim += 0.8 <= sim < 0.999
        else:
            rec["stav"] = "chybi"
        res.append(rec)
    n = len(truth)
    return {"pravda": n, "app": len(app), "presne": n_exact, "podobne": n_sim, "navic": len(app) - len(used),
            "skore": r3(100 * n_exact / n) if n else None, "skore_vcetne_podobnych": r3(100 * (n_exact + n_sim) / n) if n else None,
            "polozky": res}


def compare_title(app_tb: dict, truth_tb: dict):
    out, n, ok = {}, 0, 0
    for k, v in (truth_tb or {}).items():
        if k == "other" or not v:
            continue
        a = (app_tb or {}).get(k, "")
        if k == "scale_text":                # „M 1:100“ i „1:100“ je totéž
            v, a = re.sub(r"^\s*m\s*", "", v, flags=re.I), re.sub(r"^\s*m\s*", "", a or "", flags=re.I)
        s = difflib.SequenceMatcher(None, norm_text(v), norm_text(a)).ratio() if a else 0.0
        out[k] = {"pravda": v, "app": a, "shoda": r3(s)}
        n += 1
        ok += s >= 0.9
    return {"poli": n, "spravne": ok, "skore": r3(100 * ok / n) if n else None, "pole": out}


def compare(app_model: dict, truth: dict, scale: float | None = None) -> dict:
    scale = float(scale or app_model.get("scale_den") or 100)
    al = align(app_model, truth)
    A = _shift_model(app_model, al["dx"], al["dy"])
    out = {
        "zarovnani": al,
        "meritko": scale,
        "koty": compare_dims(A["dims"], truth.get("dims", []), scale),
        "zdi": compare_walls(A["wall_items"], truth.get("wall_items", [])),
        "otvory": compare_openings(A["openings"], truth.get("openings", [])),
        "texty": compare_texts(A["texts"], [t for t in truth.get("texts", [])], scale),
        "razitko": compare_title(dict(app_model.get("title_block") or {}, title=(app_model.get("title_block") or {}).get("title")
                                      or (app_model.get("drawing") or {}).get("title", ""),
                                      scale_text=(app_model.get("drawing") or {}).get("scale_text", "")), truth.get("title_block")),
    }
    tot = wsum = 0.0
    for k, w in W_TOTAL.items():
        s = out[k]["skore"]
        if s is not None and out[k]["pravda"]:
            tot += w * s
            wsum += w
    out["celkem"] = r3(tot / wsum) if wsum else None
    return out


def summary(r: dict) -> str:
    k, z, o, t = r["koty"], r["zdi"], r["otvory"], r["texty"]
    lines = [
        f"zarovnání: posun {r['zarovnani']['dx']:.0f} / {r['zarovnani']['dy']:.0f} mm (hlasů {r['zarovnani']['hlasy_x']}/{r['zarovnani']['hlasy_y']})"
        + ("" if r["zarovnani"]["ok"] else "  ⚠ NEJISTÉ – výsledky neplatí"),
        f"kóty:   {k['spravne']}/{k['pravda']} správně ({_p(k['skore'])}), špatná hodnota {k['spatna_hodnota']}, chybí {k['chybi']}, navíc {k['navic']}",
        f"zdi:    pokryto {_p(z['skore'])} délky ({z['delka_pravdy_m']} m), tloušťka správně {_p(z['tloustka_spravne_pct'])}, "
        f"přesnost {_p(z['presnost'])}, chyba osy medián {z['chyba_osy_median_mm']} mm / max {z['chyba_osy_max_mm']} mm",
        f"otvory: {o['nalezeno']}/{o['pravda']} nalezeno ({_p(o['skore'])}), šířka správně {o['sirka_spravne']}, navíc {o['navic']}",
        f"texty:  {t['presne']}/{t['pravda']} přesně ({_p(t['skore'])}), podobně {t['podobne']}, navíc {t['navic']}",
        f"razítko: {r['razitko']['spravne']}/{r['razitko']['poli']} polí",
        f"CELKEM: {_p(r['celkem'])}",
    ]
    bad = [d for d in k["polozky"] if d["stav"] == "spatna_hodnota"]
    for d in bad[:10]:
        lines.append(f"   ✗ kóta {d['text']} přečtena jako {d.get('app_text')}" + (" (appka ji hlásí jako rozpor)" if d.get("conflict") else ""))
    for d in [d for d in k["polozky"] if d["stav"] == "chybi"][:10]:
        lines.append(f"   – chybí kóta {d['text']}")
    return "\n".join(lines)


def _p(v):
    return "–" if v is None else f"{v:.1f} %"
