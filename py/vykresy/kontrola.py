"""
Kontroly konzistence kót a výšek (docs/pravidla-vykresu.md, bod 4.4) → upozornění do hladiny KONTROLA.

Pracuje s kótami modelu (model["dims"], mm modelu, po rekonstrukci): napsaná hodnota d["value"],
poloha p1/p2 (podél kótované osy) a kótovací čára (angle 0 = vodorovná, 90 = svislá).
  1  součet řetězce = celková kóta se stejnými krajními body (±2 mm)
  2  celkové kóty stejného rozsahu (protilehlé strany) mají stejnou hodnotu
  6  výškové kóty: znaménko a 3 desetinná místa
  8  žádná kóta dvakrát (stejné body i poloha)
Kontroly 3 (kóta proti geometrii), 4 a 7 dělá rekonstrukce (reconstruct.py).
Navíc plausibility(): věrohodnost přečteného (tloušťky zdí, otvory, schodiště, výšky, místnosti, převod kót na mm)
podle docs/knowhow/cteni/06_kontrolni-pravidla.md.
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
    out.extend(plausibility(model, ai))
    return out


# ============================================================================ věrohodnost
# Kontroly „co je nesmysl“ podle docs/knowhow/cteni/05_projekcni-minimum.md a 06_kontrolni-pravidla.md.
# Nic neopravují (číslo z papíru má přednost) – jen upozorní na pravděpodobnou chybu čtení nebo jednotky.
# level "warn" = téměř jistě chyba, "info" = netypické, ověřit.

SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
SUP_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
WALL_TYP = [50, 60, 65, 75, 80, 90, 100, 110, 115, 120, 125, 140, 150, 160, 175, 180, 190, 200, 220, 240, 250, 270, 290, 300,
            350, 365, 375, 380, 390, 400, 440, 450, 500, 550, 600, 650, 700, 750, 800, 900, 1000, 1200]
WALL_TYP += [v + d for v in (150, 240, 300, 375, 440, 450, 600, 750, 900) for d in (20, 30, 40, 50)]     # s omítkou
MAX_ITEMS = 8                     # víc upozornění téhož druhu se shrne do jednoho


def _num(s):
    return float(s.replace(",", "."))


def dim_text_mm(text, unit):
    """možné hodnoty v mm podle zápisu kóty a jednotky výkresu; None = zápis není prosté číslo (nekontroluje se)"""
    t = str(text or "").split("(")[0].replace(" ", "").replace(" ", "").strip()
    m = re.fullmatch(r"(\d+)(?:[,.](\d+))?([" + SUP_CHARS + r"]*)", t)
    if not m:
        return None
    whole, dec, sup = m.group(1), m.group(2), m.group(3).translate(SUP)
    if sup and not dec:                                   # horní index = mm k hodnotě v cm: 31⁵ = 315 mm
        return [float(whole + "." + sup) * 10]
    v = float(whole + ("." + dec if dec else ""))
    if dec is not None:
        return {"m": [v * 1000], "cm": [v * 10], "mm": [v, v * 1000]}.get(unit, [v, v * 10, v * 1000])
    return {"m": [v * 1000], "cm": [v * 10], "mm": [v]}.get(unit, [v])


def _len_mm(s, unit, small_m=10.0):
    """hodnota rozměru z textu (parapet, světlá výška): s čárkou a malá → m, v cm výkresu → ×10, jinak mm"""
    v = _num(s)
    if ("," in s or "." in s) and v < small_m:
        return v * 1000
    if unit == "cm" and v < 1000:
        return v * 10
    if unit == "m" and v < small_m:
        return v * 1000
    return v


def plausibility(model: dict, ai: dict | None) -> list:
    ai = ai or {}
    out = []
    k = float(model.get("mm_per_px") or 0) or None
    Hpx = ((model.get("sheet") or {}).get("px") or [0, 0])[1]
    dr = ai.get("drawing") or model.get("drawing") or {}
    unit = dr.get("dimension_unit") or "mm"
    dtype = dr.get("type") or ""

    def P(x, y):
        """px listu → přibližně mm modelu (jen pro polohu značky v KONTROLA)"""
        if k is None or x is None or y is None:
            return None
        return (float(x) * k, float(Hpx - y) * k)

    def add(level, text, p, kind):
        out.append({"level": level, "text": text, "p": p, "x": None, "y": None, "kind": kind})

    def capped(items, kind, level, summary):
        for text, p in items[:MAX_ITEMS]:
            add(level, text, p, kind)
        if len(items) > MAX_ITEMS:
            add(level, summary.format(n=len(items) - MAX_ITEMS), None, kind)

    dims = [d for d in ai.get("dimensions", []) or [] if isinstance(d, dict)]

    # --- kóty: převod zápisu na mm podle jednotky
    bad = []
    for d in dims:
        v = d.get("value_mm")
        if v is None:
            continue
        cands = dim_text_mm(d.get("value_text"), unit)
        if not cands:
            continue
        if not any(abs(v - c) <= max(1.0, 0.002 * c) for c in cands):
            bad.append((f"Kóta „{d.get('value_text')}“ převedena na {v:g} mm, ale podle zápisu a jednotek výkresu ({unit}) má být "
                        f"{' nebo '.join(f'{c:g}' for c in cands)} mm – zkontrolujte číslo a jednotku.", P(d.get("text_x"), d.get("text_y"))))
    capped(bad, "vec_dim_convert", "warn", "… a dalších {n} kót s nesouhlasným převodem na mm.")

    # --- kóty: jednotka celého výkresu
    vals = sorted(d["value_mm"] for d in dims if isinstance(d.get("value_mm"), (int, float)) and d["value_mm"] > 0
                  and d.get("chain_role") != "thickness")
    if len(vals) >= 5 and dtype not in ("detail", "vyztuz"):
        med = vals[len(vals) // 2]
        if med < 120:
            add("warn", f"Kóty vycházejí podezřele malé (medián {med:g} mm) – nejsou ve skutečnosti v cm nebo m? Jednotka výkresu: {unit}.",
                None, "vec_dim_unit")
        elif med > 30000:
            add("warn", f"Kóty vycházejí podezřele velké (medián {med:g} mm) – zkontrolujte jednotku kót ({unit}).", None, "vec_dim_unit")

    # --- kóty: celková kóta se musí v měřítku vejít na list
    sh = model.get("sheet") or {}
    lim = 1.3 * max(float(sh.get("w") or 0), float(sh.get("h") or 0))
    if lim > 0:
        big = [(f"Kóta „{d.get('value_text')}“ = {d['value_mm']:g} mm se v měřítku 1:{float(model.get('scale_den') or 0):g} na list nevejde "
                f"(list odpovídá nejvýš ~{lim / 1.3:.0f} mm) – chyba čtení (přidaná číslice), jednotky nebo měřítka.",
                P(d.get("text_x"), d.get("text_y")))
               for d in dims if isinstance(d.get("value_mm"), (int, float)) and d["value_mm"] > lim]
        capped(big, "vec_dim_sheet", "warn", "… a dalších {n} kót větších než list.")

    # --- kóty: spodní údaj otvoru výška(parapet) vložený jako délka (jen půdorys)
    if dtype == "pudorys":
        oh = []
        for d in dims:
            v, a = d.get("value_mm"), d.get("value_alt_mm")
            if isinstance(v, (int, float)) and isinstance(a, (int, float)) and 300 <= v <= 3000 and 0 <= a <= 2000 and 1800 <= v + a <= 3400:
                oh.append((f"Kóta „{d.get('value_text')}“ může být údaj otvoru pod kótovací čarou (výška {v:g} + parapet {a:g} = nadpraží "
                           f"{v + a:g} mm), ne délka v řetězci – ověřte na papíře.", P(d.get("text_x"), d.get("text_y"))))
        capped(oh, "vec_dim_opening_height", "info", "… a dalších {n} podobných kót.")

    # --- zdi: tloušťky
    atyp, nons, scl = set(), [], []
    for w in ai.get("walls", []) or []:
        t = w.get("thickness_mm")
        if not isinstance(t, (int, float)) or t <= 0:
            continue
        p = P((w.get("x1", 0) + w.get("x2", 0)) / 2, (w.get("y1", 0) + w.get("y2", 0)) / 2) if "x1" in w else None
        if t < 50 or t > 1500:
            nons.append((f"Tloušťka zdi {t:g} mm je nesmyslná (běžně 65–900 mm) – chyba čtení nebo jednotky ({unit}).", p))
            continue
        if not any(abs(t - v) <= 6 for v in WALL_TYP):
            atyp.add(round(t))
        tp = w.get("thickness_px") or 0
        if k and tp > 0 and tp * k > 30:
            r = t / (tp * k)
            if r > 2.5 or r < 0.4:
                scl.append((f"Tloušťka zdi {t:g} mm nesouhlasí s kresbou (ve skenu ~{tp * k:.0f} mm) – kóta patří jiné zdi, nebo je chyba jednotky.", p))
    capped(nons, "vec_wall_thickness", "warn", "… a dalších {n} zdí s nesmyslnou tloušťkou.")
    capped(scl, "vec_wall_scale", "warn", "… a dalších {n} zdí, jejichž tloušťka nesouhlasí s kresbou.")
    if atyp:
        add("info", f"Netypické tloušťky zdí: {', '.join(str(v) for v in sorted(atyp))} mm (obvyklé 65–150 příčky, 240–600 nosné) – "
                    f"ověřte, zda nejde o záměnu číslic.", None, "vec_wall_atypical")

    # --- otvory: rozměry, prohozená čísla, parapet
    osz, swp, sill = [], [], []
    for o in ai.get("openings", []) or []:
        kind, wd, ht = o.get("kind"), o.get("width_mm"), o.get("height_mm")
        p = P((o.get("x1", 0) + o.get("x2", 0)) / 2, (o.get("y1", 0) + o.get("y2", 0)) / 2) if "x1" in o else None
        name = f"„{o.get('label')}“" if o.get("label") else ("dveří" if kind in ("door", "double_door") else "okna")
        if kind in ("door", "double_door"):
            if isinstance(wd, (int, float)) and isinstance(ht, (int, float)) and 0 < ht < wd:
                swp.append((f"Otvor {name}: výška {ht:g} mm je menší než šířka {wd:g} mm – nejsou čísla prohozená (š/v)?", p))
            elif isinstance(wd, (int, float)) and not 500 <= wd <= 2600:
                osz.append((f"Otvor {name}: šířka dveří {wd:g} mm je mimo běžný rozsah 500–2600 mm.", p))
            elif isinstance(ht, (int, float)) and not 1700 <= ht <= 3200:
                osz.append((f"Otvor {name}: výška dveří {ht:g} mm je mimo běžný rozsah 1700–3200 mm.", p))
        elif kind == "window":
            if isinstance(wd, (int, float)) and not 250 <= wd <= 5000:
                osz.append((f"Otvor {name}: šířka okna {wd:g} mm je mimo běžný rozsah 250–5000 mm.", p))
            elif isinstance(ht, (int, float)) and not 250 <= ht <= 3500:
                osz.append((f"Otvor {name}: výška okna {ht:g} mm je mimo běžný rozsah 250–3500 mm.", p))
        m = re.search(r"(?:^|[\s,;(])(?:p|P|par\.?|parapet)\s*[=:]?\s*\+?(\d+(?:[,.]\d+)?)", f"{o.get('note', '')} {o.get('label', '')}")
        if m:
            sv = _len_mm(m.group(1), unit)
            if not 0 <= sv <= 2500:
                sill.append((f"Parapet „{m.group(0).strip()}“ = {sv:g} mm je mimo rozsah 0–2500 mm – zkontrolujte jednotku.", p))
    capped(osz, "vec_open_size", "warn", "… a dalších {n} otvorů s neobvyklým rozměrem.")
    capped(swp, "vec_open_swap", "warn", "… a dalších {n} dveří s prohozenými rozměry.")
    capped(sill, "vec_open_sill", "warn", "… a dalších {n} parapetů mimo rozsah.")

    # --- schodiště: n× h/b → 2h + b ≈ 630
    seen, st = set(), []
    srcs = [(s.get("label"), None) for s in ai.get("stairs", []) or []]
    srcs += [(t.get("text"), P(t.get("x"), t.get("y"))) for t in ai.get("texts", []) or []]
    for txt, p in srcs:
        for m in re.finditer(r"(\d{1,2})\s*[x×X]\s*(\d+(?:[,.]\d+)?)\s*/\s*(\d+(?:[,.]\d+)?)", str(txt or "")):
            key = m.group(0).replace(" ", "")
            if key in seen:
                continue
            seen.add(key)
            h, b = _num(m.group(2)), _num(m.group(3))
            if h < 40 and b < 60:                          # zápis v cm: 17,5/28
                h, b = h * 10, b * 10
            s2 = 2 * h + b
            if not (590 <= s2 <= 670 and 120 <= h <= 220 and 200 <= b <= 400):
                st.append((f"Schodiště „{m.group(0)}“: výška stupně {h:g} mm, šířka {b:g} mm, 2h + b = {s2:g} mm (běžně ≈ 630, h 150–200) – "
                           f"zkontrolujte čtení.", p))
    capped(st, "vec_stair", "warn", "… a další {n} schodiště.")

    # --- výškové kóty: hodnota proti textu, rozsah
    lv_bad = []
    for lv in ai.get("levels", []) or []:
        t = str(lv.get("text") or "").replace("−", "-").replace("–", "-").replace(" ", "")
        vm = lv.get("value_m")
        p = P(lv.get("x"), lv.get("y"))
        if "±0" in t:
            tv = 0.0
        else:
            m = re.search(r"([+-]?)(\d+(?:[,.]\d+)?)", t)
            if not m:
                continue
            tv = _num(m.group(2)) * (-1 if m.group(1) == "-" else 1)
        if isinstance(vm, (int, float)) and abs(vm - tv) > 0.0015:
            lv_bad.append((f"Výšková kóta „{lv.get('text')}“: hodnota {vm:g} m neodpovídá textu ({tv:g} m).", p))
        elif abs(tv) > 150 and not re.search(r"m\.?n|bpv", t, re.I):
            lv_bad.append((f"Výšková kóta „{lv.get('text')}“ = {tv:g} m je na relativní výšku příliš velká – není to absolutní výška "
                           f"(m n. m.) nebo chyba čtení?", p))
    capped(lv_bad, "vec_level_value", "warn", "… a dalších {n} výškových kót.")

    # --- místnosti: plocha, světlá výška, číslo podle podlaží
    rm_bad = []
    rooms = ai.get("rooms", []) or []
    for r in rooms:
        p = P(r.get("label_x"), r.get("label_y"))
        nm = f"{r.get('number') or ''} {r.get('name') or ''}".strip() or "?"
        a = r.get("area_m2")
        if isinstance(a, (int, float)) and not 0.3 <= a <= 1000:
            rm_bad.append((f"Místnost „{nm}“: plocha {a:g} m² je nesmyslná – ztracená desetinná čárka?", p))
        m = re.search(r"(\d+(?:[,.]\d+)?)", str(r.get("height_text") or ""))
        if m:
            hv = _len_mm(m.group(1), unit)
            if not 1800 <= hv <= 6000:
                rm_bad.append((f"Místnost „{nm}“: světlá výška „{r.get('height_text')}“ = {hv:g} mm je mimo rozsah 1800–6000 mm.", p))
    capped(rm_bad, "vec_room", "warn", "… a dalších {n} místností.")
    fl = str(dr.get("floor_or_level") or "")
    mf = re.search(r"(\d+)\s*\.?\s*NP", fl, re.I)
    nfl = int(mf.group(1)) if mf else (1 if re.search(r"přízem", fl, re.I) else None)
    if nfl is not None and nfl < 10:
        nums = [re.fullmatch(r"(\d)[.\-]?\d{2}", str(r.get("number") or "").strip()) for r in rooms]
        nums = [int(m.group(1)) for m in nums if m]
        wrong = [n for n in nums if n != nfl]
        if len(nums) >= 3 and len(wrong) * 2 > len(nums):
            add("info", f"Čísla místností ({', '.join(str(r.get('number')) for r in rooms[:6])}) nezačínají číslem podlaží {nfl}NP – "
                        f"jiné podlaží, nebo chybně přečtená čísla?", None, "vec_room_floor")
    return out
