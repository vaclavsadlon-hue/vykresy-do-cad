"""Model výkresu jako samostatný JSON – oddělený od kreslení (DXF, AutoCAD, …).

Model vzniká v `reconstruct.Reconstructor.run()` z čtení Claude + geometrie srovnané podle kót.
Tady se jen převádí do přenositelného JSON (verzovaný formát) a zpět. Kreslí z něj:
- `dxfout.export(model)` – DXF v appce,
- jiný kreslič (např. AutoCAD přes nativní příkazy → DWG).
Formát je popsaný v docs/model-vykresu.md.
"""
from __future__ import annotations

import json
import math

FORMAT = "vykresy-model"
VERSION = 1

# klíče modelu v pořadí, v jakém se zapisují (ostatní se zahodí)
KEYS = ("popis", "drawing", "title_block", "scale_den", "scale_real", "scale_given", "sheet",
        "axes", "walls", "wall_items", "diag_walls", "outlines", "openings", "dims", "levels",
        "texts", "marks", "notes", "rooms", "hatches", "insulation", "lines", "symbols", "stairs",
        "unreadable", "uncertain", "warnings",
        "mm_per_px", "dpi", "px_affine", "podklad", "unexplained", "stats")
UNDERLAY = ("podklad", "unexplained")   # obtažení ze skenu – jen pro vypnutou hladinu PODKLAD


def _clean(o):
    """numpy, n-tice, NaN → čisté JSON hodnoty"""
    if hasattr(o, "tolist"):
        o = o.tolist()
    if isinstance(o, bool) or o is None or isinstance(o, str):
        return o
    if isinstance(o, int):
        return int(o)
    if isinstance(o, float):
        if math.isnan(o) or math.isinf(o):
            return None
        return round(o, 3)
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    try:
        return float(o)
    except (TypeError, ValueError):
        return str(o)


def to_dict(model: dict, underlay: bool = True) -> dict:
    """model z Reconstructor.run() → slovník pro JSON (s hlavičkou formátu)"""
    out = {"format": FORMAT, "version": VERSION, "units": "mm",
           "coords": "x doprava, y nahoru, počátek levý dolní roh listu; skutečné mm stavby"}
    for k in KEYS:
        if k in model and (underlay or k not in UNDERLAY):
            out[k] = _clean(model[k])
    for u in out.get("uncertain") or []:
        u.setdefault("confirmed", False)
    return out


def dumps(model: dict, underlay: bool = True, indent: int | None = 1) -> str:
    return json.dumps(to_dict(model, underlay), ensure_ascii=False, indent=indent, allow_nan=False)


def from_dict(d: dict) -> dict:
    """JSON modelu → model, ze kterého kreslí dxfout.export (kontrola formátu a verze)"""
    if d.get("format") != FORMAT:
        raise ValueError(f"Není to model výkresu ({FORMAT}).")
    if int(d.get("version", 0)) > VERSION:
        raise ValueError(f"Model je novější verze ({d.get('version')}) než tato appka ({VERSION}).")
    m = {k: v for k, v in d.items() if k not in ("format", "version", "units", "coords")}
    for k in ("walls",):
        m.setdefault(k, {})
    for k in ("axes", "wall_items", "diag_walls", "outlines", "openings", "dims", "levels", "texts", "marks", "notes",
              "rooms", "hatches", "insulation", "lines", "symbols", "stairs", "unreadable", "uncertain", "warnings",
              "podklad", "unexplained"):
        m.setdefault(k, [])
    m.setdefault("scale_den", 100)
    return m


def loads(text: str) -> dict:
    return from_dict(json.loads(text))


# ------------------------------------------------------------------ informace o výkresu (blok „popis“, zápis 39)
# co čtení v appce zatím nezachytí – agent na PC to nemá dokreslovat podle zvyklostí, jen podle podkladu (sken)
NECTENO = ["rám okna v půdorysu", "zárubně (jen odvozené z popisu dveří a otvoru)", "práh a symbol N",
           "dělená značka dveří (D1/P)", "překlady (čáry, uložení)", "tvar výškové kóty (šipka, rámeček)",
           "obklad", "druh šrafy zdi na papíře"]


def popis(model: dict, zdroj: dict | None = None, styl: dict | None = None) -> dict:
    """Blok `popis`: odkud výkres je, styl výstupu, co se nečetlo, nejistá místa a výsledky kontrol.
    Nese ho model (strojově čitelné, jde s DWG); `<nazev>_README.md` je jen výpis z něj (readme())."""
    st = model.get("stats") or {}
    a = model.get("px_affine")
    nejista = []
    for u in model.get("uncertain") or []:
        p = None
        if a and u.get("x") is not None and u.get("y") is not None:
            p = [round(a["x0"] + a["kx"] * u["x"], 1), round(a["y0"] + a["ky"] * u["y"], 1)]
        nejista.append({"co": u.get("kind", ""), "duvod": u.get("text", ""), "p": p, "potvrzeno": bool(u.get("confirmed"))})
    st_out = {k: st.get(k) for k in ("walls", "walls_with_evidence", "openings", "dims", "dims_used", "dims_conflict",
                                     "rooms_checked", "rooms_ok", "uncertain") if k in st}
    return {"zdroj": dict(zdroj or {}, format=FORMAT, verze_formatu=VERSION),
            "styl": dict({"nazev": "predloha"}, **(styl or {})),
            "necteno": list(NECTENO), "nejista": nejista, "kontroly": st_out,
            "znalosti": ["postup"]}


def readme(model: dict, name: str) -> str:
    """čitelný výpis bloku `popis` pro člověka a pro agenta bez MCP serveru (ruční úpravy dělat v modelu)"""
    p = model.get("popis") or {}
    z, st, k = p.get("zdroj") or {}, p.get("styl") or {}, p.get("kontroly") or {}
    dr = model.get("drawing") or {}
    L = [f"# {name} – model výkresu z appky", "",
         "Tento soubor je jen výpis z bloku `popis` v souboru "
         f"`{name}_model.json`. Upravuje se model, ne tento text.", "",
         "## Odkud výkres je",
         f"- zdroj: {z.get('druh', '?')}, list {z.get('list_mm', '?')} mm, {z.get('dpi', '?')} DPI, zpracováno {z.get('datum', '?')}",
         f"- výkres: {dr.get('title', '')} – měřítko 1:{model.get('scale_den', '?')}",
         f"- formát modelu: {z.get('format')} verze {z.get('verze_formatu')}", "",
         "## Jak ho nakreslit v AutoCADu",
         f"- MCP server `vykresy-autocad`: `nakresli_dwg` s `model_cesta` = `{name}_model.json` (nejdřív nástroj `znalosti`, téma `postup`)",
         f"- bez MCP: `python autocad/nakresli.py {name}_model.json {name}.dwg --kontrola`", "",
         "## Styl výstupu",
         f"- {st.get('nazev', 'predloha')}: " + ("kreslí se jen to, co je přečtené z papíru"
                                                  if st.get("nazev", "predloha") == "predloha" else "styl kanceláře"),
         *(f"- {kk}: {vv}" for kk, vv in st.items() if kk != "nazev"), "",
         "## Co appka nečte (nedokreslovat podle zvyklostí, jen podle skenu)",
         *(f"- {x}" for x in p.get("necteno") or []), "",
         "## Kontroly při čtení",
         f"- zdi {k.get('walls', '?')} (potvrzeno ve skenu {k.get('walls_with_evidence', '?')}), otvory {k.get('openings', '?')}",
         f"- kóty {k.get('dims', '?')} (pro geometrii {k.get('dims_used', '?')}, v rozporu {k.get('dims_conflict', '?')})",
         f"- místnosti s kontrolou plochy {k.get('rooms_checked', '?')}, sedí {k.get('rooms_ok', '?')}", ""]
    nej = [u for u in p.get("nejista") or [] if not u.get("potvrzeno")]
    L.append(f"## Nejistá místa ({len(nej)} nepotvrzených)")
    for u in nej:
        pos = f" [{u['p'][0]:.0f}, {u['p'][1]:.0f}] mm" if u.get("p") else ""
        L.append(f"- {u.get('co', '')}{pos}: {u.get('duvod', '')}")
    if not nej:
        L.append("- žádná")
    return "\n".join(L) + "\n"

