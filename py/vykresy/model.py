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
KEYS = ("drawing", "title_block", "scale_den", "scale_real", "scale_given", "sheet",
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
