"""Složka jednoho páru „ruční výkres + CAD výkres“ v knihovně projektů (viz docs/NAHRANI_PROJEKTU.md).

  projekty-uceni/<název>/
    sken.jpg | sken.png | *_sken.png    ruční výkres; pro few-shot „vyčištěný sken“ z appky (<název>_sken.png = srovnaný list)
    vykres.dwg | vykres.dxf | *.dwg     CAD výkres téhož listu od projektanta
    cteni_model.json | *_model.json     model z appky („Stáhnout model pro AutoCAD (JSON)“), volitelné
    cteni.json                          nebo čtení Claude (JSON z appky) – model se dopočítá jádrem
    info.json, mapovani.json            volitelné doplňky
    _vystup/                            vytvoří nástroje: vykres.dxf (z DWG), pravda.json, styl.json, porovnani.json, náhledy
"""
from __future__ import annotations

import glob
import os
import time

from spolecne import out_dir, read_json, write_json

SCAN_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff")


def find_scan(project: str) -> str | None:
    for pat in ("sken_list.png", "*_sken.png", "sken.png", "sken.jpg", "sken.jpeg", "sken*.*"):
        for p in sorted(glob.glob(os.path.join(project, pat))):
            if p.lower().endswith(SCAN_EXT) and "_nahled" not in p:
                return p
    return None


def find_cad(project: str) -> str | None:
    for pat in ("vykres.dwg", "vykres.dxf", "*.dwg", "*.dxf"):
        c = [p for p in sorted(glob.glob(os.path.join(project, pat))) if not os.path.basename(p).startswith("_")]
        if c:
            return c[0]
    return None


def info(project: str) -> dict:
    p = os.path.join(project, "info.json")
    return read_json(p) if os.path.isfile(p) else {}


def mapping(project: str, lib: str | None = None) -> dict:
    """mapovani.json projektu, jinak společné mapovani.json v kořeni knihovny"""
    for base in (project, lib):
        if base and os.path.isfile(os.path.join(base, "mapovani.json")):
            return read_json(os.path.join(base, "mapovani.json"))
    return {}


def cad_dxf(project: str, log=print) -> str:
    """DXF k vytěžení: DXF přímo, nebo DWG převedený AutoCADem bez okna do _vystup/vykres.dxf"""
    src = find_cad(project)
    if not src:
        raise FileNotFoundError(f"{project}: chybí vykres.dwg nebo vykres.dxf")
    if src.lower().endswith(".dxf"):
        return src
    dst = os.path.join(out_dir(project), "vykres.dxf")
    if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    import dwg
    if not dwg.available():
        raise RuntimeError("DWG nejde převést: AutoCAD (accoreconsole.exe) není k dispozici. Uložte z AutoCADu DXF, nebo nastavte VYKRESY_ACAD_DIR.")
    r = dwg.dwg_to_dxf(src, dst)
    if not r["ok"]:
        raise RuntimeError(f"převod DWG → DXF selhal (rc {r['rc']}), log: {r.get('workdir')}")
    log(f"    DWG → DXF přes AutoCAD: {r['seconds']} s")
    return dst


def app_model(project: str, log=print) -> dict | None:
    """model appky: cteni_model.json, nebo dopočítaný z cteni.json + skenu (jádro py/vykresy)"""
    p = os.path.join(project, "cteni_model.json")
    if os.path.isfile(p):
        return read_json(p)
    stah = sorted(glob.glob(os.path.join(project, "*_model.json")))       # „Stáhnout model pro AutoCAD (JSON)“ z appky
    if stah:
        return read_json(stah[0])
    q = os.path.join(project, "cteni.json")
    if not os.path.isfile(q):
        return None
    import cv2
    from vykresy import model as M
    from vykresy.linework import Linework
    from vykresy.reconstruct import Reconstructor
    sk = find_scan(project)
    if not sk:
        raise FileNotFoundError(f"{project}: k cteni.json chybí srovnaný list (sken_list.png)")
    ai = read_json(q)
    ai = ai.get("ai", ai)                     # projekt z appky má čtení pod klíčem "ai"
    img = cv2.imread(sk, cv2.IMREAD_GRAYSCALE)
    dpi = float(info(project).get("dpi_skenu") or 300.0)
    t = time.time()
    m = Reconstructor(ai, Linework(img, dpi), dpi, (img.shape[1], img.shape[0])).run()
    with open(p, "w", encoding="utf-8") as f:
        f.write(M.dumps(m, underlay=False))
    log(f"    model z cteni.json dopočítán jádrem ({time.time() - t:.1f} s)")
    return read_json(p)


def save(project: str, name: str, data):
    write_json(os.path.join(out_dir(project), name), data)


def projects(lib: str) -> list[str]:
    if not os.path.isdir(lib):
        return []
    return [os.path.join(lib, d) for d in sorted(os.listdir(lib))
            if os.path.isdir(os.path.join(lib, d)) and d not in ("_knihovna", "_vysledky") and find_cad(os.path.join(lib, d))]
