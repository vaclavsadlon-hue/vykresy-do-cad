"""Styl kanceláře (balík M, zápis 27 a 40): načtení a kontrola `styl_kancelare.json` a jeho použití.

`styl_kancelare.json` vytváří `nastroje/uceni/uceni.py styl` z hotových výkresů projektanta (nastroje/uceni/styl.py).
Tento modul je společný pro DXF z appky (dxfout.py, běží i v telefonu) a pro DWG z AutoCADu
(autocad/vykresy_acad/kancelar_acad.py). Bez stylu se nic nemění – výkres má standardní hladiny appky.

    st = kancelar.nacti(json_text_nebo_dict)     # ValueError s českou zprávou, když soubor není styl kanceláře
    st.hladina("ZDIVO_NOSNE")                     # → {"name", "color", "linetype", "lw", "plot"} nebo None (hladina zůstane)
    st.koty(50)                                   # → kótovací styl pro 1:50 (název M50, proměnné DIM… v mm papíru)
    st.pismo                                      # → {"name": "ISOCPEUR", "font": "isocpeur.ttf"} nebo None

Do stylu se berou jen hodnoty, které projdou kontrolou (jméno hladiny bez zakázaných znaků, barva ACI 1–255,
standardní tloušťka čáry, kótovací proměnné v rozumném rozsahu, písmo jako jméno souboru .ttf/.shx) – soubor
přichází od uživatele a jeho hodnoty jdou do AutoLISPu.
"""
from __future__ import annotations

import json
import re

FORMAT = "vykresy-styl-kancelare"

# standardní tloušťky čar (1/100 mm)
LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
# typy čar, které appka i AutoCAD generátor umí založit (jiné → Continuous)
LINETYPES = ("Continuous", "DASHED", "HIDDEN", "CENTER", "DASHDOT", "DIVIDE", "PHANTOM")
_LT_ALIAS = {"BYLAYER": None, "BYBLOCK": None, "CONTINUOUS": "Continuous"}

# hladina appky (dxfout.LAYERS i generator.LAYERS) → klíče v mapovani_hladin stylu, první nalezený platí
# (mapování ve stylu je podle hladin dxfout; hladiny AutoCAD generátoru se na ně převádějí tady)
APP_KLICE = {
    "ZDIVO": ("ZDIVO", "ZDIVO_NOSNE"),
    "ZDIVO_NOSNE": ("ZDIVO_NOSNE", "ZDIVO"),
    "KRESBA_ZDI": ("ZDIVO_NOSNE", "ZDIVO"),
    "SLOUPY": ("ZDIVO_NOSNE", "ZDIVO"),
    "ZDIVO_PRICKY": ("ZDIVO_PRICKY",),
    "ZDIVO_SRAFA": ("ZDIVO_SRAFA",),
    "OKNA": ("OKNA",),
    "DVERE": ("DVERE", "OKNA*"),          # * = jen když se hladina kanceláře jmenuje i po dveřích (DVERE_OKNA)
    "KOTY": ("KOTY",),
    "KOTY_VYSKOVE": ("KOTY_VYSKOVE", "KOTY"),
    "TEXT": ("TEXT",),
    "OZNACENI": ("OZNACENI", "TEXT"),
    "MISTNOSTI": ("MISTNOSTI", "TEXT"),
    "LEGENDA": ("TEXT",),
    "OSY": ("OSY",),
    "OSY_ZNACKY": ("OSY_ZNACKY", "OSY"),
    "SCHODY": ("SCHODY",),
    "SKRYTE": ("SKRYTE", "HRANY_SKRYTE"),
    "HRANY_SKRYTE": ("HRANY_SKRYTE", "SKRYTE"),
    "RAZITKO": ("RAZITKO",),
}
# šrafy materiálů → společná hladina šraf kanceláře
for _m in ("CIHLA", "TVARNICE", "KAMEN", "BETON", "ZELEZOBETON", "DREVO", "IZOLACE", "OSTATNI", "ZEMINA", "STERK", "PISEK", "OCEL"):
    APP_KLICE["SRAFA_" + _m] = ("SRAFA_" + _m, "ZDIVO_SRAFA")
# pomocné hladiny appky se nikdy nepřejmenovávají (kontrola, podklad, výřezy, sken)
NIKDY = {"0", "Defpoints", "KONTROLA", "VYREZY", "SKEN", "PODKLAD", "PODKLAD_NEZARAZENO", "PODKLAD_CARY", "KOTY_DOPLNENE",
         "KRESBA_NAHRAZENA", "RAM_LISTU", "MISTNOSTI_OBRYS"}

# kótovací proměnné: název → (min, max) v mm papíru / kód; přenáší se jen tyto
DIM_RANGES = {"dimtxt": (0.5, 20.0), "dimasz": (0.0, 20.0), "dimtsz": (0.0, 20.0), "dimexe": (0.0, 20.0), "dimexo": (0.0, 20.0),
              "dimgap": (0.0, 10.0), "dimdec": (0, 8), "dimtad": (0, 4), "dimtih": (0, 1), "dimtoh": (0, 1), "dimzin": (0, 15),
              "dimclrd": (0, 256), "dimclre": (0, 256), "dimclrt": (0, 256)}
DIM_LW = ("dimlwd", "dimlwe")           # tloušťka kótovací a pomocné čáry: −1 dle hladiny, −2 dle bloku nebo standardní
ARROWS = ("_OBLIQUE", "_ARCHTICK", "_DOT", "_DOTSMALL", "_CLOSED", "_CLOSEDBLANK", "_OPEN", "_OPEN30", "_OPEN90", "_INTEGRAL",
          "_NONE", "_SMALL", "_ORIGIN", "_ORIGIN2", "_BOXFILLED", "_BOXBLANK", "_DATUMFILLED", "_DATUMBLANK")

_BAD_NAME = re.compile(r'[<>/\\":;?*|=`\x00-\x1f]')
_FONT = re.compile(r"^[A-Za-z0-9_\-. ]{1,60}\.(ttf|shx|otf)$", re.I)


def jmeno_ok(n) -> bool:
    """jméno hladiny / stylu použitelné v AutoCADu i v DXF"""
    return isinstance(n, str) and 0 < len(n.strip()) <= 120 and n == n.strip() and not _BAD_NAME.search(n)


def _lw(mm):
    """tloušťka v mm → nejbližší standardní v 1/100 mm (None = ponechat tloušťku appky)"""
    if mm is None:
        return None
    try:
        v = float(mm) * 100.0
    except (TypeError, ValueError):
        return None
    if v < 0 or v > 211:
        return None
    return min(LINEWEIGHTS, key=lambda w: abs(w - v))


def _lt(name):
    if not isinstance(name, str):
        return None
    u = name.strip().upper()
    if u in _LT_ALIAS:
        return _LT_ALIAS[u]
    for lt in LINETYPES:
        if lt.upper() == u:
            return lt
    return None


class Styl:
    def __init__(self, data: dict):
        self.data = data
        self.varovani: list[str] = []
        self.zdroj = [z for z in (data.get("zdroj") or []) if isinstance(z, str)][:20]
        self.pocet_vykresu = data.get("pocet_vykresu") or len(self.zdroj) or 1
        self.hladiny: dict[str, dict] = {}
        for L in data.get("hladiny") or []:
            if not isinstance(L, dict) or not jmeno_ok(L.get("name")):
                continue
            col = L.get("color")
            col = int(col) if isinstance(col, (int, float)) and 1 <= int(col) <= 255 else 7
            self.hladiny[L["name"]] = {"name": L["name"], "color": col, "linetype": _lt(L.get("linetype")),
                                       "lw": _lw(L.get("lineweight_mm")), "plot": L.get("plot", True) is not False,
                                       "role": L.get("role") if isinstance(L.get("role"), str) else None}
        self.mapovani: dict[str, str] = {}
        for app, cil in (data.get("mapovani_hladin") or {}).items():
            if not isinstance(app, str) or cil is None:
                continue
            if not jmeno_ok(cil):
                self.varovani.append(f"mapování {app}: neplatné jméno hladiny, vynecháno")
                continue
            self.mapovani[app] = cil
        self._koty = [d for d in (data.get("koty") or []) if isinstance(d, dict) and jmeno_ok(d.get("name"))]
        self.pismo = self._najdi_pismo()

    # -------------------------------------------------- hladiny
    def hladina(self, app_layer: str, plot: bool = True) -> dict | None:
        """vlastnosti hladiny kanceláře pro hladinu appky; None = hladina appky zůstane.
        Netisknutá hladina kanceláře (např. RAMECEK) se nepoužije pro tisknutou hladinu appky."""
        if app_layer in NIKDY:
            return None
        for k in APP_KLICE.get(app_layer, (app_layer,)):
            jen_dvere = k.endswith("*")
            cil = self.mapovani.get(k.rstrip("*"))
            if not cil or (jen_dvere and "DVER" not in cil.upper()):
                continue
            L = self.hladiny.get(cil) or {"name": cil, "color": 7, "linetype": None, "lw": None, "plot": True, "role": None}
            if plot and not L["plot"]:
                continue
            return L
        return None

    def mapa(self, app_layers, plot=None) -> dict[str, dict]:
        """{hladina appky: hladina kanceláře} pro dané hladiny (plot: {hladina: tiskne se?})"""
        out = {}
        for n in app_layers:
            L = self.hladina(n, True if plot is None else plot.get(n, True))
            if L and L["name"] != n:
                out[n] = L
        return out

    # -------------------------------------------------- kóty
    def koty(self, S: float) -> dict | None:
        """kótovací styl kanceláře pro měřítko 1:S → {"name", "dimscale", proměnné…}; None = styl appky.
        Přednost má styl kanceláře se stejným DIMSCALE (M50 pro 1:50); jinak nejpoužívanější styl s měřítkem
        a jménem M{S}. Styly bez DIMSCALE (hodnoty v jednotkách výkresu, např. Standard s dimtxt 125) se neberou."""
        S = float(S or 100)
        scaled = [d for d in self._koty if isinstance(d.get("dimscale"), (int, float)) and d["dimscale"] > 0
                  and isinstance(d.get("dimtxt"), (int, float)) and d["dimtxt"] <= 20]
        if not scaled:
            return None
        same = [d for d in scaled if abs(float(d["dimscale"]) - S) < 1e-6]
        base = max(same or scaled, key=lambda d: d.get("used", 0) or 0)
        name = base["name"] if same else f"M{S:g}"
        if not jmeno_ok(name):
            name = f"M{S:g}"
        out = {"name": name, "dimscale": S}
        for k, (lo, hi) in DIM_RANGES.items():
            v = base.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi:
                out[k] = int(v) if isinstance(lo, int) else float(v)
        for k in DIM_LW:
            v = base.get(k)
            if isinstance(v, int) and (v in (-1, -2, -3) or v in LINEWEIGHTS):
                out[k] = v
        blk = base.get("dimblk")
        if isinstance(blk, str):
            b = blk.upper() if blk.startswith("_") else "_" + blk.upper()
            if b in ARROWS:
                out["dimblk"] = b
        ds = base.get("dimdsep")
        if isinstance(ds, int) and ds in (44, 46):
            out["dimdsep"] = chr(ds)
        elif isinstance(ds, str) and ds in (",", "."):
            out["dimdsep"] = ds
        return out

    # -------------------------------------------------- písmo
    def _najdi_pismo(self) -> dict | None:
        """textový styl kanceláře: ten z kótovacího stylu (DIMTXSTY), jinak nejpoužívanější s písmem .ttf/.shx"""
        styles: dict[str, dict] = {}
        for p in self.data.get("pisma") or []:
            if not isinstance(p, dict) or not jmeno_ok(p.get("name")) or not isinstance(p.get("font"), str):
                continue
            f = p["font"].replace("\\", "/").split("/")[-1]
            if not _FONT.match(f):
                continue
            cur = styles.setdefault(p["name"], {"name": p["name"], "font": f, "used": 0, "width": 1.0})
            cur["used"] += int(p.get("used") or 0)
            w = p.get("width")
            if isinstance(w, (int, float)) and 0.3 <= w <= 3.0:
                cur["width"] = float(w)
        if not styles:
            return None
        want = next((d.get("dimtxsty") for d in sorted(self._koty, key=lambda d: -(d.get("used") or 0))
                     if isinstance(d.get("dimscale"), (int, float)) and d.get("dimtxsty") in styles), None)
        cand = [s for s in styles.values() if s["name"].lower() != "standard"] or list(styles.values())
        best = styles[want] if want else max(cand, key=lambda s: s["used"])
        return {"name": best["name"], "font": best["font"], "width": best["width"]}

    # -------------------------------------------------- souhrn (pro appku a MCP)
    def souhrn(self, S: float = 100.0) -> dict:
        k = self.koty(S)
        return {"zdroj": self.zdroj[:5], "pocet_vykresu": self.pocet_vykresu, "hladin": len(self.hladiny),
                "mapovani": dict(sorted(self.mapovani.items())), "koty": k and k["name"],
                "pismo": self.pismo and self.pismo["name"], "varovani": self.varovani}

    def kompaktni(self) -> dict:
        """jen to, co se ze stylu používá (do modelu výkresu x.vk.json, aby ho měly i další kroky MCP serveru)"""
        return {"format": FORMAT, "version": 1, "zdroj": self.zdroj[:5], "pocet_vykresu": self.pocet_vykresu,
                "hladiny": [{"name": L["name"], "color": L["color"], "linetype": L["linetype"] or "Continuous",
                             "lineweight_mm": None if L["lw"] is None else L["lw"] / 100.0, "plot": L["plot"], "role": L["role"]}
                            for L in self.hladiny.values() if L["name"] in set(self.mapovani.values())],
                "mapovani_hladin": dict(self.mapovani), "koty": self._koty, "pisma": [self.pismo] if self.pismo else []}


def nacti(src) -> Styl | None:
    """styl z textu JSON, bytes nebo dict; None/prázdné = bez stylu; ValueError = soubor není styl kanceláře"""
    if src is None or src == "" or src == {}:
        return None
    if isinstance(src, Styl):
        return src
    if isinstance(src, (bytes, bytearray)):
        src = bytes(src).decode("utf-8-sig")
    if isinstance(src, str):
        try:
            src = json.loads(src)
        except json.JSONDecodeError as e:
            raise ValueError(f"styl kanceláře není platný JSON ({e.msg}, řádek {e.lineno})") from None
    if not isinstance(src, dict):
        raise ValueError("styl kanceláře musí být objekt JSON")
    if src.get("format") != FORMAT:
        raise ValueError(f"soubor není styl kanceláře (format „{src.get('format')}“, čekám „{FORMAT}“ z uceni.py styl)")
    if not isinstance(src.get("version"), int) or src["version"] > 1:
        raise ValueError(f"nepodporovaná verze stylu kanceláře: {src.get('version')}")
    st = Styl(src)
    if not st.mapovani and not st.koty(100) and not st.pismo:
        raise ValueError("styl kanceláře neobsahuje mapování hladin, kótovací styl ani písmo – nic by se nezměnilo")
    return st


def nacti_soubor(path: str) -> Styl | None:
    with open(path, encoding="utf-8-sig") as f:
        return nacti(f.read())


# ------------------------------------------------------------------ DXF (ezdxf) – použito v dxfout.export
def _dim_dxf(ds, k: dict):
    for key in list(DIM_RANGES) + list(DIM_LW):
        if key in k:
            ds.dxf.set(key, k[key])
    if "dimblk" in k:
        ds.dxf.dimblk = "" if k["dimblk"] == "_NONE" else k["dimblk"].lstrip("_")
    if "dimdsep" in k:
        ds.dxf.dimdsep = ord(k["dimdsep"])
    ds.dxf.dimscale = k["dimscale"]


def dxf_priprav(doc, st: Styl | None, S: float, dimstyle="KOTY", textstyle="CZ") -> None:
    """před kreslením: kótovací styl a písmo appky dostanou hodnoty kanceláře (kóty se pak vykreslí správně)"""
    if not st:
        return
    k = st.koty(S)
    if k and dimstyle in doc.dimstyles:
        _dim_dxf(doc.dimstyles.get(dimstyle), k)
    if st.pismo and textstyle in doc.styles:
        s = doc.styles.get(textstyle)
        s.dxf.font = st.pismo["font"]
        s.dxf.width = st.pismo["width"]


def dxf_dokonci(doc, st: Styl | None, S: float, dimstyle="KOTY", textstyle="CZ") -> dict:
    """po kreslení: hladiny, kótovací styl a písmo appky přejmenovat na kancelářské (entity, bloky i hlavička)"""
    if not st:
        return {}
    plot = {L.dxf.name: bool(L.dxf.get("plot", 1)) for L in doc.layers}
    mapa = st.mapa([n for n in plot if n not in NIKDY], plot)
    # hladiny kanceláře založit / nastavit
    for app, L in mapa.items():
        src = doc.layers.get(app)
        if L["name"] not in doc.layers:
            lay = doc.layers.add(L["name"])
            lay.dxf.color, lay.dxf.lineweight = src.dxf.get("color", 7), src.dxf.get("lineweight", -3)
            lay.dxf.linetype = src.dxf.get("linetype", "Continuous")
        lay = doc.layers.get(L["name"])
        lay.dxf.color = L["color"]
        if L["linetype"] and L["linetype"] in doc.linetypes:
            lay.dxf.linetype = L["linetype"]
        if L["lw"] is not None:
            lay.dxf.lineweight = L["lw"]
        lay.dxf.plot = 1 if L["plot"] else 0
        try:
            lay.description = "styl kanceláře"
        except Exception:  # noqa: BLE001
            pass
    k = st.koty(S)
    new_ds = k["name"] if k and dimstyle in doc.dimstyles else None
    if new_ds and new_ds != dimstyle and new_ds not in doc.dimstyles:
        doc.dimstyles.duplicate_entry(dimstyle, new_ds)
    new_ts = st.pismo["name"] if st.pismo and textstyle in doc.styles else None
    if new_ts and new_ts != textstyle and new_ts not in doc.styles:
        doc.styles.duplicate_entry(textstyle, new_ts)
    moved = 0
    for e in doc.entitydb.values():
        if not hasattr(e, "dxf") or e.dxftype() in ("LAYER", "STYLE", "DIMSTYLE", "LTYPE", "BLOCK_RECORD"):
            continue
        ln = e.dxf.get("layer") if e.dxf.is_supported("layer") else None
        if ln in mapa:
            e.dxf.layer = mapa[ln]["name"]
            moved += 1
        if new_ts and e.dxf.is_supported("style") and e.dxf.get("style") == textstyle:
            e.dxf.style = new_ts
        if new_ds and e.dxftype() in ("DIMENSION", "ARC_DIMENSION", "LEADER") and e.dxf.get("dimstyle") == dimstyle:
            e.dxf.dimstyle = new_ds
    if new_ts:
        for ds in doc.dimstyles:
            if ds.dxf.get("dimtxsty") == textstyle:
                ds.dxf.dimtxsty = new_ts
    h = doc.header
    if new_ds:
        h["$DIMSTYLE"] = new_ds
        h["$DIMSCALE"] = k["dimscale"]
        for key in DIM_RANGES:
            if key in k:
                try:
                    h["$" + key.upper()] = k[key]
                except Exception:  # noqa: BLE001
                    pass
        if "dimblk" in k:
            h["$DIMBLK"] = k["dimblk"] if k["dimblk"] != "_NONE" else ""
        if "dimdsep" in k:
            h["$DIMDSEP"] = ord(k["dimdsep"])
    if new_ts:
        h["$TEXTSTYLE"] = new_ts
        h["$DIMTXSTY"] = new_ts
    if h.get("$CLAYER") in mapa:
        h["$CLAYER"] = "0"
    # původní hladiny appky jsou prázdné → pryč (ve výkresu kanceláře nemají co dělat)
    for app in mapa:
        try:
            doc.layers.remove(app)
        except Exception:  # noqa: BLE001
            pass
    if new_ds and new_ds != dimstyle:
        try:
            doc.dimstyles.remove(dimstyle)
        except Exception:  # noqa: BLE001
            pass
    if new_ts and new_ts != textstyle and not any(ds.dxf.get("dimtxsty") == textstyle for ds in doc.dimstyles):
        try:
            doc.styles.remove(textstyle)
        except Exception:  # noqa: BLE001
            pass
    return {"hladiny": {a: L["name"] for a, L in mapa.items()}, "entit_presunuto": moved, "koty": new_ds, "pismo": new_ts,
            "zdroj": st.zdroj[:3]}
