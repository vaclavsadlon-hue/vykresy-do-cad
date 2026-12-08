"""
Kontroly konzistence kót a výšek (docs/pravidla-vykresu.md, bod 4.4) → upozornění do hladiny KONTROLA.

Pracuje s kótami modelu (model["dims"], mm modelu, po rekonstrukci): napsaná hodnota d["value"],
poloha p1/p2 (podél kótované osy) a kótovací čára (angle 0 = vodorovná, 90 = svislá).
  1  součet řetězce = celková kóta se stejnými krajními body (±2 mm)
  2  celkové kóty stejného rozsahu (protilehlé strany) mají stejnou hodnotu
  6  výškové kóty: znaménko a 3 desetinná místa
  8  žádná kóta dvakrát (stejné body i poloha)
Kontroly 3 (kóta proti geometrii), 4 a 7 dělá rekonstrukce (reconstruct.py).
"""
from __future__ import annotations

import re

TOL_SUM = 2.0          # mm stavby


def _span(d):
    """(orientace, začátek, konec, poloha čáry) v mm modelu, nebo None"""
    if d.get("type") != "linear" or not d.get("value"):
        return None
    (x1, y1), (x2, y2) = d["p1"], d["p2"]
    if d.get("angle") == 0:
        return "h", min(x1, x2), max(x1, x2), y1
    if d.get("angle") == 90:
        return "v", min(y1, y2), max(y1, y2), x1
    return None


def _chains(dims, tol):
    """kóty na stejné kótovací čáře (stejná orientace a poloha čáry) seřazené podél"""
    rows = [(i, s) for i, s in ((i, _span(d)) for i, d in enumerate(dims)) if s]
    chains = []
    for i, s in sorted(rows, key=lambda r: (r[1][0], r[1][3])):
        for ch in chains:
            if ch["o"] == s[0] and abs(ch["pos"] - s[3]) < tol:
                ch["items"].append((i, s))
                break
        else:
            chains.append({"o": s[0], "pos": s[3], "items": [(i, s)]})
    for ch in chains:
        ch["items"].sort(key=lambda r: r[1][1])
        ch["a"] = min(s[1] for _, s in ch["items"])
        ch["b"] = max(s[2] for _, s in ch["items"])
    return chains


def check(model: dict, ai: dict | None = None) -> list:
    """vrací seznam upozornění {level, text, p, kind}"""
    S = float(model.get("scale_den") or 100)
    tol = 1.5 * S                                   # 1,5 mm papíru v mm modelu
    dims = model.get("dims") or []
    out = []

    def warn(text, p, kind):
        out.append({"level": "warn", "text": text, "p": p, "x": None, "y": None, "kind": kind})

    chains = _chains(dims, tol)
    # 8 – duplicitní kóty
    seen = []
    for i, d in enumerate(dims):
        s = _span(d)
        if not s:
            continue
        for j, t in seen:
            if s[0] == t[0] and abs(s[1] - t[1]) < tol and abs(s[2] - t[2]) < tol and abs(s[3] - t[3]) < tol:
                warn(f"Kóta „{d.get('text')}“ je ve výkresu dvakrát (stejné body i poloha) – jednu smažte.", d["p1"], "dim_duplicate")
                break
        seen.append((i, s))
    # 1 – součet řetězce = celková kóta se stejnými krajními body
    totals = [c for c in chains if len(c["items"]) == 1]
    multi = [c for c in chains if len(c["items"]) >= 2]
    for ch in multi:
        vals = [dims[i]["value"] for i, _ in ch["items"]]
        ssum = sum(vals)
        for tt in totals:
            if tt["o"] != ch["o"] or abs(tt["a"] - ch["a"]) > tol or abs(tt["b"] - ch["b"]) > tol:
                continue
            total = dims[tt["items"][0][0]]
            if abs(ssum - total["value"]) > TOL_SUM:
                # podezřelá kóta: ta, kterou rekonstrukce nepoužila, jinak ta s největším rozdílem proti kresbě
                sus = [dims[i] for i, _ in ch["items"] if dims[i].get("used") is False]
                if not sus:
                    sus = sorted((dims[i] for i, _ in ch["items"]), key=lambda d: -abs((d.get("measured") or d["value"]) - d["value"]))
                name = sus[0].get("text") if sus else "?"
                mid = ((ch["a"] + ch["b"]) / 2, ch["pos"]) if ch["o"] == "h" else (ch["pos"], (ch["a"] + ch["b"]) / 2)
                warn(f"Řetězec kót ({' + '.join(str(dims[i].get('text')) for i, _ in ch['items'])}) = {ssum:.0f} mm, celková kóta "
                     f"„{total.get('text')}“ = {total['value']:.0f} mm (rozdíl {ssum - total['value']:+.0f} mm). Podezřelá kóta: „{name}“.",
                     mid, "dim_chain_sum")
    # 2 – celkové kóty stejného rozsahu (protilehlé strany)
    for k, ta in enumerate(totals):
        for tb in totals[k + 1:]:
            if ta["o"] != tb["o"] or abs(ta["a"] - tb["a"]) > tol or abs(ta["b"] - tb["b"]) > tol or abs(ta["pos"] - tb["pos"]) < 3 * tol:
                continue
            da, db = dims[ta["items"][0][0]], dims[tb["items"][0][0]]
            if abs(da["value"] - db["value"]) > TOL_SUM:
                warn(f"Celkové kóty na protilehlých stranách nesouhlasí: „{da.get('text')}“ = {da['value']:.0f} mm a „{db.get('text')}“ = "
                     f"{db['value']:.0f} mm.", da["p1"], "dim_opposite")
    # 6 – formát výškových kót
    for lv in (ai or {}).get("levels", []) or []:
        t = str(lv.get("text") or "").replace("−", "-").replace(" ", "")
        if not re.fullmatch(r"(±0,000|[+-]\d+,\d{3})", t):
            p = None
            if lv.get("_p"):
                p = lv["_p"]
            warn(f"Výšková kóta „{lv.get('text')}“ nemá předepsaný tvar (znaménko a 3 desetinná místa, např. +2,800 / ±0,000).", p, "level_format")
    return out
