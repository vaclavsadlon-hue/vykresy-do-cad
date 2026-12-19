"""
Rozhraní jádra pro webovou appku (běží v Pyodide ve Web Workeru).

Všechny příkazy jdou přes dispatch(cmd, args_json, buf):
  - args_json: JSON s parametry
  - buf: volitelný binární vstup (obraz v šedotónu w×h, nebo PNG/JPEG bajty)
  - vrací (JSON text, bytes | None)

Stav (fotka, srovnaný list, tracker průjezdu, keyframy, linework, model) drží modul.
Průběh dlouhých operací hlásí přes set_progress(cb) → cb(JSON text).
"""
from __future__ import annotations

import json
import math
import time

import cv2
import numpy as np

from . import scan
from .linework import Linework, normalize

S: dict = {}            # stav
_progress = None


# ------------------------------------------------------------------ pomocné
def set_progress(cb):
    global _progress
    _progress = cb


def _report(stage, done=0, total=0, text=""):
    if _progress is not None:
        try:
            _progress(json.dumps({"stage": stage, "done": done, "total": total, "text": text}, ensure_ascii=False))
        except Exception:
            pass


def _np(buf):
    if buf is None:
        return None
    if hasattr(buf, "to_py"):
        buf = buf.to_py()
    return np.frombuffer(buf, np.uint8)


def _gray(buf, w, h):
    a = _np(buf)
    if a.size == w * h:
        return a.reshape(h, w).copy()
    if a.size == w * h * 4:
        return cv2.cvtColor(a.reshape(h, w, 4), cv2.COLOR_RGBA2GRAY)
    raise ValueError(f"Velikost obrazu nesedí: {a.size} B pro {w}×{h}")


def _jdef(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        v = float(o)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


def _clean(o):
    """NaN/inf → None (JSON je neumí)"""
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def _preview(img, max_side):
    h, w = img.shape[:2]
    s = min(1.0, max_side / max(h, w))
    if s < 1:
        img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    return img


def _straighten(img, dpi):
    """dorovnání listu podle čar kresby (pootočení, zbytková perspektiva, tmavé okraje fotky) – zápis 25"""
    _report("straighten", 0, 1, "Rovnám list podle čar výkresu…")
    try:
        r = scan.straighten(img, dpi)
    except Exception as e:                       # dorovnání nesmí zablokovat skenování
        return img, {"applied": False, "error": str(e)}
    return r["image"], {"applied": r["applied"], "deg_before": round(r["deg_before"], 2), "deg_after": round(r["deg_after"], 2),
                        "n_lines": r["n_lines"], "masked_pct": r["masked_pct"]}


def _set_sheet(img, dpi, paper_mm, source):
    S["sheet"] = img
    S["dpi"] = float(dpi)
    S["paper_mm"] = [float(paper_mm[0]), float(paper_mm[1])]
    S["source"] = source
    S["sheet_ver"] = S.get("sheet_ver", 0) + 1
    S.pop("lw", None)
    S.pop("model", None)
    h, w = img.shape
    return {"w": w, "h": h, "dpi": S["dpi"], "paper_mm": S["paper_mm"], "source": source}


def _need_sheet():
    if S.get("sheet") is None:
        raise ValueError("Není načtený žádný list – nejdřív naskenujte nebo otevřete výkres.")
    return S["sheet"]


# ------------------------------------------------------------------ příkazy
def c_ping():
    import sys
    return {"python": sys.version.split()[0], "numpy": np.__version__, "opencv": cv2.__version__}


def c_load_photo(_buf, w, h, paper="A3"):
    """fotka (šedotón) → detekce rohů listu, odhad zkreslení objektivu a kontrola kvality fotky"""
    img = _gray(_buf, w, h)
    S["photo"] = img
    t = time.time()
    det = scan.detect_page(img)
    S["lens"] = det.get("lens") if det.get("found") else None
    det["w"], det["h"] = w, h
    det["ms"] = int((time.time() - t) * 1000)
    if det.get("found"):
        try:
            det["quality"] = scan.photo_quality(img, det["quad"], paper, det.get("lens"), det.get("partial", False))
        except Exception as e:                     # kontrola nesmí zablokovat skenování
            det["quality"] = {"ok": True, "issues": [], "error": str(e)}
    return _clean(det)


def c_rectify(quad, paper="A3", role="sheet", custom_mm=None):
    """srovná fotku podle 4 rohů. role=sheet → list pro čtení, role=reference → přehled pro průjezd"""
    img = S.get("photo")
    if img is None:
        raise ValueError("Chybí fotka.")
    rec = scan.rectify(img, quad, paper, custom_mm, lens=S.get("lens"))
    S.pop("lens", None)
    if role == "reference":
        t0 = time.time()
        S["ref"] = rec
        S["tracker"] = scan.Tracker(rec["image"], rec["paper_mm"])
        S["kfs"] = []
        S["prior"] = None
        S["pending"] = None
        S.pop("photo", None)
        tr = S["tracker"]
        cm = tr.content_mask()
        S["content"] = cm
        h, w = rec["image"].shape
        prev = _preview(rec["image"], 420)
        ph, pw = prev.shape
        return ({"w": w, "h": h, "dpi": rec["dpi"], "native_dpi": rec["native_dpi"], "paper_mm": rec["paper_mm"], "lens_k1": rec["lens_k1"],
                 "grid": list(cm.shape), "content": cm.astype(np.uint8).ravel().tolist(), "prev_w": pw, "prev_h": ph,
                 "n_kp": len(tr.kp), "ms": int((time.time() - t0) * 1000)}, prev.tobytes())
    img, st = _straighten(rec["image"], rec["dpi"])
    info = _set_sheet(img, rec["dpi"], rec["paper_mm"], "foto")
    info["straighten"] = st
    info["native_dpi"] = rec["native_dpi"]
    info["lens_k1"] = rec["lens_k1"]
    S.pop("photo", None)
    return info


def c_set_sheet(_buf, w=0, h=0, dpi=300.0, paper_mm=None, encoded=False, source="import", straighten=False):
    """hotový list: šedotón w×h, nebo zakódovaný PNG/JPEG (encoded=True).
    straighten=True jen u nového importu (fotka/sken) – uložený list projektu se už nerovná (souřadnice čtení by se posunuly)."""
    if encoded:
        img = cv2.imdecode(_np(_buf), cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise ValueError("Obrázek nejde načíst.")
    else:
        img = _gray(_buf, w, h)
    hh, ww = img.shape
    if not paper_mm:
        paper_mm = [ww / dpi * 25.4, hh / dpi * 25.4]
    st = None
    if straighten:
        img, st = _straighten(img, dpi)
    info = _set_sheet(img, dpi, paper_mm, source)
    if st is not None:
        info["straighten"] = st
    return info


def c_sheet_preview(max_side=1600, clean=False):
    img = _need_sheet()
    if clean:
        img = normalize(img, S["dpi"])
    p = _preview(img, max_side)
    h, w = p.shape
    H, W = S["sheet"].shape
    return {"w": w, "h": h, "full_w": W, "full_h": H, "dpi": S["dpi"], "paper_mm": S["paper_mm"]}, p.tobytes()


def c_sheet_png(clean=True):
    img = _need_sheet()
    if clean:
        img = normalize(img, S["dpi"])
    ok, enc = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    return {"bytes": int(enc.size)}, enc.tobytes()


def c_tile_jpeg(x, y, w, h, max_side=2000, quality=88, clean=True):
    """výřez listu jako JPEG pro Claude (souřadnice v px listu)"""
    img = _need_sheet()
    H, W = img.shape
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(W, int(round(x + w))), min(H, int(round(y + h)))
    crop = img[y0:y1, x0:x1]
    if clean:
        crop = normalize(crop, S["dpi"])
    s = min(1.0, max_side / max(crop.shape))
    if s < 1:
        crop = cv2.resize(crop, (max(1, int(round(crop.shape[1] * s))), max(1, int(round(crop.shape[0] * s)))),
                          interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "scale": s, "out_w": crop.shape[1], "out_h": crop.shape[0]}, enc.tobytes()


def c_tile_ink(tiles):
    """kolik kresby je ve výřezech (prázdné výřezy se Claudovi neposílají) – viz linework.tile_content"""
    from .linework import tile_content
    return {"tiles": tile_content(_need_sheet(), S["dpi"], tiles)}


# ---- průjezd
def _cov_list():
    tr = S["tracker"]
    cm = S.get("content")
    return {"coverage": (tr.coverage > 0.5).astype(np.uint8).ravel().tolist(),
            "covered": tr.coverage_fraction(cm), "n_kf": len(S.get("kfs", []))}


def c_track(_buf, w, h, t, min_new=0.25, motion=None):
    """zmenšený snímek z kamery → poloha na listu, rada, zda uložit plný snímek.
    motion: rychlost pohybu změřená v prohlížeči (šířek záběru za sekundu) – rozhoduje o uložení snímku."""
    tr = S.get("tracker")
    if tr is None:
        raise ValueError("Nejdřív vyfoťte přehled celého listu.")
    img = _gray(_buf, w, h)
    t0 = time.time()
    loc = tr.locate(img, float(t), S.get("prior"))
    cap = tr.should_capture(loc, min_new, motion=None if motion is None else float(motion))
    if loc["ok"]:
        S["prior"] = np.array(loc["H"])
        S["fails"] = 0
    else:
        S["fails"] = S.get("fails", 0) + 1
        if S["fails"] > 1:
            S["prior"] = None
    S["pending"] = {"H": loc["H"], "corners_mm": loc.get("corners_mm"), "small_w": w} if cap else None
    keys = ("ok", "advice", "level", "why", "sharp_rel", "sharpness", "content", "rel_speed", "speed_mm_s", "frac_sheet",
            "corners_mm", "center_mm", "new_area", "footprint_mm", "inliers", "n_kp", "n_good", "ms_prep", "ms_match")
    out = {k: loc.get(k) for k in keys}
    out["capture"] = cap
    out["ms"] = int((time.time() - t0) * 1000)
    out["n_kf"] = len(S.get("kfs", []))
    return _clean(out)


def c_add_keyframe(_buf, w, h):
    """plné rozlišení snímku, který track() označil k uložení"""
    p = S.get("pending")
    if not p:
        return {"added": False, **_cov_list()}
    img = _gray(_buf, w, h)
    S["kfs"].append({"image": img, "H_small": p["H"], "small_scale": p["small_w"] / w})
    if p.get("corners_mm"):
        S["tracker"].mark_covered(p["corners_mm"])
    S["pending"] = None
    return {"added": True, **_cov_list()}


def c_add_photo(_buf, w, h, rect_mm=None, max_dpi=650.0):
    """
    Detailní sken z více fotek: fotka části listu v plném rozlišení → hned se napasuje na přehled
    (rect_mm = plánovaná oblast [x0, y0, x1, y1] v mm z navádění). Uloží se jen napasovaná fotka,
    zmenšená na max_dpi (víc detailu by výsledek stejně nevyužil a šetří se paměť).
    """
    tr = S.get("tracker")
    if tr is None:
        raise ValueError("Nejdřív vyfoťte přehled celého listu.")
    img = _gray(_buf, w, h)
    st = {}
    t0 = time.time()
    H, n_in = scan._register_to_ref(img, tr, stats=st, hint_rect_mm=rect_mm)
    out = {"ok": H is not None, "ms": int((time.time() - t0) * 1000), "w": w, "h": h,
           **{k: st.get(k) for k in ("method", "inliers", "ncc", "ecc", "tried", "reason")}}
    if H is None:
        out.update(_cov_list())
        return _clean(out)
    corners = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), H).reshape(4, 2)
    mm = corners / tr.px_per_mm
    px_per_mm = math.sqrt(w * h / max(1.0, cv2.contourArea(mm.astype(np.float32))))
    dpi = px_per_mm * 25.4
    if dpi > max_dpi * 1.1:
        f = max_dpi / dpi
        img = cv2.resize(img, (int(round(w * f)), int(round(h * f))), interpolation=cv2.INTER_AREA)
        H = H @ np.diag([1 / f, 1 / f, 1.0])
    S["kfs"].append({"image": img, "H_ref": H, "inliers": n_in})
    tr.mark_covered(mm.tolist())
    try:
        out["quality"] = scan.part_quality(img, dpi / 25.4 * (img.shape[1] / w))
    except Exception as e:
        out["quality"] = {"ok": True, "issues": [], "error": str(e)}
    out.update({"corners_mm": mm.tolist(), "photo_dpi": round(dpi), "stored_px": list(img.shape[::-1]), **_cov_list()})
    return _clean(out)


def c_remove_photo(index=-1):
    """zahodí detail (např. když ho uživatel fotí znovu); pokrytí se přepočítá"""
    kfs = S.get("kfs") or []
    if kfs:
        kfs.pop(int(index))
    tr = S.get("tracker")
    if tr is not None:
        tr.coverage[:] = 0
        for k in kfs:
            img = k["image"]
            h, w = img.shape
            c = cv2.perspectiveTransform(np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]]), np.asarray(k["H_ref"]))
            tr.mark_covered((c.reshape(4, 2) / tr.px_per_mm).tolist())
    return _cov_list()


def c_sweep_status():
    return _cov_list()


def c_composite(out_dpi=300.0, max_px=7000, source="pruchod"):
    ref, tr, kfs = S.get("ref"), S.get("tracker"), S.get("kfs") or []
    if ref is None:
        raise ValueError("Chybí přehledový snímek.")
    n = len(kfs)

    def prog(i, total):
        _report("composite", i, total, f"Skládám snímek {i} z {total}")

    t = time.time()
    comp = scan.composite(ref["image"], ref["dpi"], ref["paper_mm"], kfs, tr, out_dpi=out_dpi, max_px=int(max_px), progress=prog)
    used = sum(1 for r in comp["report"] if r.get("used"))
    img, st = _straighten(comp["image"], comp["dpi"])
    info = _set_sheet(img, comp["dpi"], ref["paper_mm"], source)
    info["straighten"] = st
    info.update({"coverage": comp["coverage"], "used": used, "keyframes": n, "s": round(time.time() - t, 1),
                 "report": [{k: r.get(k) for k in ("index", "used", "reason", "method", "inliers", "ncc", "ms")} for r in comp["report"]]})
    S["kfs"] = []
    return _clean(info)


def c_sweep_reset():
    for k in ("ref", "tracker", "kfs", "prior", "pending", "content"):
        S.pop(k, None)
    return {"ok": True}


# ---- čtení a rekonstrukce
def _linework():
    lw = S.get("lw")
    if lw is None or S.get("lw_ver") != S.get("sheet_ver"):
        _report("linework", 0, 1, "Hledám čáry ve skenu…")
        lw = Linework(_need_sheet(), S["dpi"])
        S["lw"], S["lw_ver"] = lw, S.get("sheet_ver")
    return lw


def c_linework():
    lw = _linework()
    segs = [[round(s["x1"]), round(s["y1"]), round(s["x2"]), round(s["y2"])] for s in lw.segments()]
    return {"summary": lw.summary(), "segments": segs}


def c_reconstruct(ai, options=None):
    from .reconstruct import Reconstructor

    sheet = _need_sheet()
    lw = _linework()
    H, W = sheet.shape
    _report("reconstruct", 0, 1, "Skládám model…")
    t = time.time()
    r = Reconstructor(json.loads(json.dumps(ai)), lw, S["dpi"], (W, H), options=options or {})
    model = r.run()
    if (options or {}).get("vectorize", True):
        from . import classify
        _report("vectorize", 0, 5, "Převádím celou kresbu na vektory…")
        vec = S.get("vec") if S.get("vec_ver") == S.get("sheet_ver") else None
        vec = classify.attach(model, r, lw.ink, S["dpi"], json.loads(json.dumps(ai)), vec=vec, progress=_report)
        S["vec"], S["vec_ver"] = vec, S.get("sheet_ver")
    S["model"] = model
    S["ai"] = ai
    warns = []
    for wn in model["warnings"]:
        warns.append({"level": wn.get("level"), "text": wn.get("text"), "x": wn.get("x"), "y": wn.get("y"), "kind": wn.get("kind")})
    dims = [{"text": d.get("text"), "value": d.get("value"), "check": d.get("check")} for d in model["dims"]]
    rooms = [{"number": rm.get("number"), "name": rm.get("name"), "area_written": rm.get("area_written"),
              "area_calc": rm.get("area_calc"), "area_diff_pct": rm.get("area_diff_pct")} for rm in model["rooms"]]
    unexpl = [[round(v, 1) for v in (a[0], a[1], b[0], b[1])] for a, b in model.get("unexplained", [])]
    return _clean({"warnings": warns, "uncertain": model.get("uncertain", []), "stats": model["stats"], "scale_den": model["scale_den"],
                   "scale_real": model.get("scale_real"), "mm_per_px": model["mm_per_px"],
                   "sheet_mm": [model["sheet"]["w"], model["sheet"]["h"]], "dims": dims, "rooms": rooms,
                   "n_unexplained": len(unexpl), "s": round(time.time() - t, 2)})


def _protocol(name, rep, image_name=None):
    m = S["model"]
    tb = m.get("title_block") or {}
    dr = m.get("drawing") or {}
    st = m["stats"]
    L = [f"PROTOKOL DIGITALIZACE – {name}", "=" * 60,
         f"Datum zpracování: {time.strftime('%d.%m.%Y %H:%M')}",
         f"Zdroj: {S.get('source', '?')}, list {S['paper_mm'][0]:.0f}×{S['paper_mm'][1]:.0f} mm, sken {S['dpi']:.0f} DPI",
         f"Měřítko: 1:{m['scale_den']:.0f} ({dr.get('scale_text', '')}), jednotky kót: {dr.get('dimension_unit', '')}",
         f"Výkres: {dr.get('title', '')} – {dr.get('summary', '')}", ""]
    if any(v for k, v in tb.items() if k != "other"):
        L.append("RAZÍTKO")
        names = {"project": "Stavba", "investor": "Investor", "location": "Místo", "author": "Projektant", "drawn_by": "Kreslil",
                 "date": "Datum", "drawing_number": "Číslo výkresu", "part": "Část", "stage": "Stupeň"}
        for k, lab in names.items():
            if tb.get(k):
                L.append(f"  {lab}: {tb[k]}")
        L.append("")
    L += ["VÝSLEDEK",
          f"  zdi: {st['walls']} (potvrzeno ve skenu {st['walls_with_evidence']})",
          f"  otvory: {st['openings']}",
          f"  kóty: {st['dims']} (použito pro geometrii {st['dims_used']}, v rozporu {st['dims_conflict']})",
          f"  místnosti s kontrolou plochy: {st['rooms_checked']} (sedí {st['rooms_ok']})",
          f"  nezařazené čáry ze skenu: {st['unexplained']}",
          f"  DXF: {rep.get('entities')} entit, kontrola souboru: chyb {rep.get('errors')}, oprav {rep.get('fixes')}", ""]
    for rm in m["rooms"]:
        ac = rm.get("area_calc")
        L.append(f"  místnost {rm.get('number', '')} {rm.get('name', '')}: napsáno {rm.get('area_written')} m², vypočteno "
                 f"{'' if ac is None else round(ac, 2)} m²")
    unc = m.get("uncertain") or []
    if unc:
        L += ["", "NEJISTÁ MÍSTA (výkres se nehádá – potvrzuje uživatel)"]
        for u in unc:
            L.append(f"  [{'potvrzeno' if u.get('confirmed') else 'NEPOTVRZENO'}] {u.get('text')}")
    L += ["", "CO ZKONTROLOVAT (hladina KONTROLA v DXF)"]
    for wn in m["warnings"]:
        mark = {"error": "!!", "warn": "! ", "info": "  "}.get(wn.get("level"), "  ")
        L.append(f" {mark} {wn.get('text')}")
    L += ["", "Pozn.: Výkres je čistě překreslený podle porozumění: zdi, otvory a osy pravoúhle podle napsaných kót (nejmenší čtverce),",
          "      sken slouží jen k přiřazení a ověření. Čáry ze skenu jsou jen ve vypnuté hladině PODKLAD (netiskne se)."]
    att = rep.get("attach")
    if image_name and att:
        scr = image_name.rsplit(".", 1)[0] + "_pripojit.scr"
        L += [f"Sken ({image_name}) není přímo v DXF – rastr v DXF vyvolává v AutoCADu hlášku o chybějící aplikaci ISM.",
              f"Připojení skenu přesně pod výkres: uložte {image_name} a {scr} do složky s DXF a přetáhněte {scr} do okna AutoCADu",
              f"(nebo příkaz SCRIPT). Ručně: PŘIPOJIT/IMAGEATTACH → {image_name}, bod vložení {att['insert'][0]:.1f},{att['insert'][1]:.1f},",
              f"měřítko {att['width']:.1f}, natočení 0, hladina SKEN (netiskne se)."]
    elif image_name:
        L += [f"Sken je v DXF jako podklad (hladina SKEN) – soubor {image_name} musí ležet ve stejné složce jako DXF."]
    else:
        L += ["Sken není přiložený (export bez obrázku) – hladina SKEN je prázdná."]
    return "\n".join(L)


def c_export(name="vykres", image_name=None, styl=None):
    from . import dxfout

    if S.get("model") is None:
        raise ValueError("Nejdřív spusťte rekonstrukci.")
    H, W = S["sheet"].shape
    _report("export", 0, 1, "Zapisuji DXF…")
    text, rep = dxfout.export(S["model"], image_name or f"{name}_sken.png", (W, H), styl=styl)
    proto = _protocol(name, rep, image_name or f"{name}_sken.png")
    return _clean({"report": rep, "protocol": proto, "chars": len(text)}), text.encode("utf-8")


def c_export_package(name="vykres", image="auto", pack="auto", budget_b=None, quality=85, pdf=False, styl=None, styl_vystupu=None):
    """
    Celý export pro sdílení e-mailem: DXF (odkaz na obrázek se správným názvem a rozměrem), obrázek skenu
    ve zvolené kvalitě, protokol a případně ZIP. Binární výstup = soubory za sebou, offsety v meta["files"].
      image: auto | png | jpg | jpg_small | none   (auto = nejlepší kvalita, která se vejde do limitu e-mailu)
      pack:  auto | files | zip                     (auto = ZIP, když samostatné soubory přesáhnou bezpečný limit)
      pdf:   True = přiložit i PDF k tisku (pdfout.py, kreslí z modelu; zápis 32)
      styl:  styl kanceláře (styl_kancelare.json z uceni.py styl, zápis 40) – hladiny, kóty a písmo DXF; jde i do modelu pro AutoCAD
      styl_vystupu: volitelně styl výstupu do bloku popis.styl, např. {"pricky_srafa": False} (zápis 39)
    """
    from . import balik, dxfout

    if S.get("model") is None:
        raise ValueError("Nejdřív spusťte rekonstrukci.")
    _popis(styl_vystupu)                               # styl výstupu řídí i DXF (příčky bez šrafy)
    if pack not in ("auto", "files", "zip"):
        raise ValueError(f"Neznámé balení {pack}")
    from . import kancelar
    styl = kancelar.nacti(styl)          # chybný styl → česká chyba ještě před prací
    budget = int(budget_b or balik.SAFE_B)
    sheet = _need_sheet()
    H, W = sheet.shape
    _report("export", 0, 3, "Připravuji obrázek skenu…")
    clean = normalize(sheet, S["dpi"])
    sq = dxfout.square_size(S["model"], (W, H))         # čtvercové pixely – AutoCAD připojuje rastr jedním měřítkem
    if sq[1] != H:
        clean = cv2.resize(clean, sq, interpolation=cv2.INTER_AREA if sq[1] < H else cv2.INTER_LINEAR)
    # rozpočet pro obrázek: zbytek limitu po DXF (zabaleném, ~18 % původní velikosti) a protokolu
    est_dxf = S.get("_dxf_len") or 600_000
    other = (est_dxf if pack == "files" else est_dxf // 5) + 5_000
    img_b, img = balik.choose_image(clean, S["dpi"], image, budget_b=max(200_000, budget - other), quality=quality)
    del clean
    img_name = f"{name}_sken.{img['ext']}" if img else None
    _report("export", 1, 3, "Zapisuji DXF…")
    text, rep = dxfout.export(S["model"], img_name, (img["w"], img["h"]) if img else None, styl=styl)
    dxf_b = text.encode("utf-8")
    del text
    S["_dxf_len"] = len(dxf_b)
    proto = _protocol(name, rep, img_name)
    txt_b = proto.encode("utf-8")
    files = [("dxf", f"{name}.dxf", "application/dxf", dxf_b)]
    if img:
        files.append(("img", img_name, img["mime"], img_b))
        if rep.get("attach"):
            files.append(("scr", f"{name}_sken_pripojit.scr", "text/plain", (rep["attach"]["script"] + "\r\n").encode("utf-8")))
    if pdf:
        from . import pdfout
        _report("export", 1, 3, "Kreslím PDF k tisku…")
        pr = pdfout.render(S["model"], name, png=False)
        files.append(("pdf", f"{name}.pdf", "application/pdf", pr["pdf"]))
    files.append(("txt", f"{name}_protokol.txt", "text/plain", txt_b))
    total_files = sum(len(f[3]) for f in files)
    # model pro AutoCAD (autocad/nakresli.py → DWG): jde ke stažení a do ZIP, mezi samostatné přílohy e-mailu ne
    from . import model as mdl
    model_file = ("model", f"{name}_model.json", "application/json", c_model_json(styl=styl, styl_vystupu=styl_vystupu)[1])
    readme_file = ("readme", f"{name}_README.md", "text/markdown", mdl.readme(S["model"], name).encode("utf-8"))
    zip_b = None
    if pack == "zip" or (pack == "auto" and total_files > budget):
        _report("export", 2, 3, "Balím ZIP…")
        zip_b = balik.make_zip([(n, b) for _, n, _, b in files + [model_file, readme_file]])
    shared = [(f"{name}.zip", "application/zip", zip_b)] if zip_b is not None else [f[1:] for f in files]
    sizes = [len(b) for _, _, b in shared]
    total = sum(sizes)
    out, meta, off = [], [], 0
    for role, n, mime, b in files + [model_file, readme_file]:
        meta.append({"role": role, "name": n, "type": mime, "offset": off, "size": len(b)})
        out.append(b)
        off += len(b)
    if zip_b is not None:
        meta.append({"role": "zip", "name": f"{name}.zip", "type": "application/zip", "offset": off, "size": len(zip_b)})
        out.append(zip_b)
    _report("export", 3, 3, "Hotovo")
    res = {
        "report": rep, "protocol": proto, "files": meta, "image": img, "pack": "zip" if zip_b is not None else "files",
        "share": [f[0] for f in shared], "total": total, "mail": balik.mail_size(total), "verdict": balik.verdict(total),
        "parts": balik.split_parts(sizes, balik.MAX_B) if total > balik.MAX_B else [list(range(len(shared)))],
        "limits": {"safe": balik.SAFE_B, "max": balik.MAX_B},
    }
    return _clean(res), b"".join(out)


def c_export_pdf(name="vykres", dpi=100.0, kontrola=False, fmt=None, pdf=True, png=True):
    """
    PDF k tisku + náhled PNG z modelu výkresu (pdfout.py, zápis 32). Nepotřebuje ezdxf.
    Binární výstup = soubory za sebou (PDF, PNG), offsety v meta["files"] jako u export_package.
      kontrola: náhled s nepotvrzenými místy (červeně; do PDF se nikdy netisknou)
    """
    from . import pdfout

    if S.get("model") is None:
        raise ValueError("Nejdřív spusťte rekonstrukci.")
    _report("export", 0, 1, "Kreslím PDF k tisku…")
    r = pdfout.render(S["model"], name, fmt=fmt, pdf=bool(pdf), png=bool(png), dpi=float(dpi), kontrola=bool(kontrola))
    files = []
    if r["pdf"] is not None:
        files.append(("pdf", f"{name}.pdf", "application/pdf", r["pdf"]))
    if r["png"] is not None:
        files.append(("png", f"{name}_nahled.png", "image/png", r["png"]))
    out, meta, off = [], [], 0
    for role, n, mime, b in files:
        meta.append({"role": role, "name": n, "type": mime, "offset": off, "size": len(b)})
        out.append(b)
        off += len(b)
    _report("export", 1, 1, "Hotovo")
    return _clean({"info": r["info"], "files": meta, "total": off}), b"".join(out)


def c_doklad_pdf(doklad=None):
    """Doklad o přijaté platbě (faktura) jako PDF A4 – zápis 43 (doklad.py). Data dokladu z tabulky public.doklady."""
    from . import doklad as _doklad

    b = _doklad.to_pdf(doklad or {})
    name = "faktura_" + "".join(c for c in str((doklad or {}).get("cislo") or "doklad") if c.isalnum() or c in "-_") + ".pdf"
    return {"files": [{"role": "pdf", "name": name, "type": "application/pdf", "offset": 0, "size": len(b)}], "total": len(b)}, b


def c_export_podklad(name="vykres", image="auto", quality=85):
    """
    Bez čtení Claudem: PODKLAD K PŘEKRESLENÍ (ne hotový výkres) – čáry ze skenu v hladině PODKLAD, sken jako obrázek,
    zřetelné označení. Rozměry nejsou podle kót (měřítko neznámé → 1:100 jen orientačně). Zápis 25.
    """
    from . import balik, dxfout

    sheet = _need_sheet()
    lw = _linework()
    H, W = sheet.shape
    clean = normalize(sheet, S["dpi"])
    img_b, img = balik.choose_image(clean, S["dpi"], image, budget_b=balik.SAFE_B - 400_000, quality=quality)
    del clean
    img_name = f"{name}_podklad_sken.{img['ext']}" if img else None
    S_ = 100.0
    sheet_mm = (S["paper_mm"][0] * S_, S["paper_mm"][1] * S_)
    segs = [(s["x1"], s["y1"], s["x2"], s["y2"]) for s in lw.segments()]
    text, rep = dxfout.export_podklad(sheet_mm, (W, H), segs, img_name, (img["w"], img["h"]) if img else None, S_)
    dxf_b = text.encode("utf-8")
    files = [("dxf", f"{name}_PODKLAD.dxf", "application/dxf", dxf_b)]
    if img:
        files.append(("img", img_name, img["mime"], img_b))
        if rep.get("attach"):
            files.append(("scr", f"{name}_podklad_sken_pripojit.scr", "text/plain", (rep["attach"]["script"] + "\r\n").encode("utf-8")))
    out, meta, off = [], [], 0
    for role, n, mime, b in files:
        meta.append({"role": role, "name": n, "type": mime, "offset": off, "size": len(b)})
        out.append(b)
        off += len(b)
    return _clean({"report": rep, "files": meta, "share": [f[1] for f in files], "total": off, "kind": "podklad"}), b"".join(out)


def c_export_sken(name="vykres", pdf=True, png=True, pdf_mode="auto", clean=True):
    """
    Sken listu ke stažení HNED po naskenování – bez čtení a bez modelu (zápis 46).
      PDF: jedna strana ve skutečné velikosti listu (paper_mm), obrázek přes celou stranu → tisk 1:1, PDFATTACH v AutoCADu.
      PNG: plné rozlišení s DPI v souboru (pHYs); když by bylo nad balik.MAX_B, JPEG v plném rozlišení.
    clean=True: vyrovnané osvětlení (bílý papír) jako „vyčištěný sken“ v exportu; False = list tak, jak je uložený.
    Binární výstup = soubory za sebou, offsety v meta["files"] (jako export_pdf).
    """
    from . import balik

    sheet = _need_sheet()
    dpi, paper = S["dpi"], S["paper_mm"]
    _report("export", 0, 2, "Připravuji sken…")
    img = normalize(sheet, dpi) if clean else sheet
    files, info = [], {"w": int(sheet.shape[1]), "h": int(sheet.shape[0]), "dpi": round(float(dpi), 2),
                       "paper_mm": [round(paper[0], 2), round(paper[1], 2)], "clean": bool(clean)}
    _report("export", 1, 2, "Kóduji sken…")
    pdf_b, pi, img_b, ii = balik.sken_soubory(img, dpi, paper, pdf=bool(pdf), png=bool(png), pdf_mode=pdf_mode, title=f"{name} – sken 1:1")
    del img
    if pdf_b is not None:
        files.append(("pdf", f"{name}_sken.pdf", "application/pdf", pdf_b))
        info["pdf"] = pi
    if img_b is not None:
        files.append(("img", f"{name}_sken.{ii['ext']}", ii["mime"], img_b))
        info["img"] = ii
    out, meta, off = [], [], 0
    for role, n, mime, b in files:
        meta.append({"role": role, "name": n, "type": mime, "offset": off, "size": len(b)})
        out.append(b)
        off += len(b)
    info["verdict"] = balik.verdict(off)
    _report("export", 2, 2, "Hotovo")
    return _clean({"info": info, "files": meta, "total": off}), b"".join(out)


def _sheet_id(img=None):
    """otisk listu (pixely + rozměr) – pozná, že cteni.json z Claude Code patří k tomuto skenu (zápis 42)"""
    import hashlib

    img = _need_sheet() if img is None else img
    h, w = img.shape[:2]
    return hashlib.sha256(np.ascontiguousarray(img).tobytes() + f"|{w}x{h}".encode()).hexdigest()[:16]


def c_sheet_id():
    img = _need_sheet()
    h, w = img.shape[:2]
    return {"sken_id": _sheet_id(img), "w": w, "h": h}


def c_export_claude(name="vykres", spec=None, projekt="", app_version="", scale_den=None, knowhow=None):
    """
    Balík pro čtení výkresu ve vlastním Claude Code na PC (zápis 42): vyčištěný sken, přehled a výřezy přesně jako
    při čtení přes API, zadání (SYSTEM, šablona, schéma a text každé úlohy – vše z js/ai.js, posílá appka ve `spec`),
    know-how, sloucit.py (= cteni.py) a návod CTENI.md / CLAUDE.md. Nepotřebuje čtení ani API klíč.
    Binární výstup = ZIP, meta["files"] jako u export_podklad.
    """
    import os

    from . import balik, cteni

    if not spec or not spec.get("ulohy"):
        raise ValueError("Chybí zadání čtení (spec) – balík sestavuje appka.")
    sheet = _need_sheet()
    H, W = sheet.shape
    sid = _sheet_id(sheet)
    files = []
    _report("export", 0, 3, "Připravuji vyčištěný sken…")
    clean = normalize(sheet, S["dpi"])
    ok, enc = cv2.imencode(".png", clean, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    del clean
    files.append(("sken.png", enc.tobytes()))
    del enc

    def render(t, side, fname):
        meta, jpg = c_tile_jpeg(t["x"], t["y"], t["w"], t["h"], max_side=side, quality=88)
        files.append((fname, jpg))
        return {"soubor": fname, "crop": [meta["x"], meta["y"], meta["w"], meta["h"]], "scale": meta["scale"],
                "out_w": meta["out_w"], "out_h": meta["out_h"], "side": side}

    vyrezy = []
    pre = spec.get("prehled")
    prehled = None
    if pre:
        prehled = {**render(pre["tile"], pre["side"], "prehled.jpg"), "tile": pre["tile"], "index": -1, "popis": "celý list (zmenšený)"}
    n = len(spec.get("vyrezy") or [])
    for i, v in enumerate(spec.get("vyrezy") or []):
        _report("export", 1, 3, f"Výřez {i + 1} z {n}…")
        t = v["tile"]
        r = {"index": v["index"], "popis": t.get("label", ""), "tile": t, "prazdny": bool(v.get("prazdny"))}
        if not v.get("prazdny"):
            r.update(render(t, v["side"], f"vyrezy/v{v['index'] + 1:02d}.jpg"))
        vyrezy.append(r)
    by_i = {v["index"]: v for v in vyrezy}
    ulohy = []
    for u in spec["ulohy"]:
        img = prehled if u["vyrez"] < 0 else by_i.get(u["vyrez"])
        if img is None or not img.get("soubor"):
            continue
        txt = str(u["zadani"]).replace("{OUT_W}", str(img["out_w"])).replace("{OUT_H}", str(img["out_h"]))
        zfile = f"zadani/{u['soubor'].rsplit('.', 1)[0]}.txt"
        files.append((zfile, txt.encode("utf-8")))
        ulohy.append({"poradi": u["poradi"], "pruchod": u["pruchod"], "vyrez": u["vyrez"], "obrazek": img["soubor"], "zadani": zfile,
                      "soubor": u["soubor"], "popis": u["popis"], "faze": u.get("faze", 1)})
    info = {"format": "vykresy-balik-cc", "verze": 1, "sken_id": sid, "projekt": projekt or name, "w": W, "h": H, "dpi": S["dpi"],
            "paper_mm": S["paper_mm"], "zdroj": S.get("source"), "meritko": scale_den, "verze_appky": app_version,
            "vytvoreno": time.strftime("%Y-%m-%dT%H:%M:%S"), "rezim": spec.get("rezim"), "pocet_vyrezu": len(vyrezy),
            "prazdne_vyrezy": [v["index"] for v in vyrezy if v["prazdny"]]}
    files.append(("sken_info.json", json.dumps(info, ensure_ascii=False, indent=1).encode("utf-8")))
    files.append(("zadani/system.md", str(spec.get("system", "")).encode("utf-8")))
    files.append(("zadani/schema.json", json.dumps(spec.get("schema"), ensure_ascii=False).encode("utf-8")))
    files.append(("zadani/ulohy.json", json.dumps({"prehled": prehled, "vyrezy": vyrezy, "ulohy": ulohy, "pruchody": spec.get("pruchody")},
                                                  ensure_ascii=False, indent=1).encode("utf-8")))
    kh = [k for k in (knowhow or []) if k.get("name") and k.get("text")]
    for k in kh:
        files.append((f"knowhow/{os.path.basename(k['name'])}", str(k["text"]).encode("utf-8")))
    with open(cteni.__file__, encoding="utf-8") as f:
        files.append(("sloucit.py", f.read().encode("utf-8")))
    files.append(("cteni/README.txt", "Sem zapisuj výsledky jednotlivých úloh (prehled.json, v01_all.json, …) – viz CTENI.md.\n".encode("utf-8")))
    md = _cteni_md(info, prehled, vyrezy, ulohy, spec, [os.path.basename(k["name"]) for k in kh])
    files.append(("CTENI.md", md.encode("utf-8")))
    files.append(("CLAUDE.md", _claude_md(info).encode("utf-8")))
    _report("export", 2, 3, "Balím ZIP…")
    zip_b = balik.make_zip(files)
    fname = f"{name}_claude-code.zip"
    _report("export", 3, 3, "Hotovo")
    return _clean({"files": [{"role": "zip", "name": fname, "type": "application/zip", "offset": 0, "size": len(zip_b)}],
                   "total": len(zip_b), "sken_id": sid, "ulohy": len(ulohy), "vyrezy": len(vyrezy),
                   "prazdne": len(info["prazdne_vyrezy"]), "obsah": [n for n, _ in files]}), zip_b


def _claude_md(info):
    return f"""# Čtení výkresu pro appku Výkresy do CAD

Tato složka je balík z appky „Výkresy do CAD“ (projekt **{info['projekt']}**, sken {info['w']}×{info['h']} px, {info['dpi']:.0f} DPI).
Úkol: přečíst stavební výkres ze skenu a zapsat výsledek do `cteni.json`.

**Postupuj přesně podle [CTENI.md](CTENI.md).** Komunikuj česky.

Zásady:
- Zadání každé úlohy je v `zadani/` – je to totéž zadání, jaké appka posílá Claudovi přes API. Nic v něm neměň a nezkracuj.
- Výsledek každé úlohy = jeden soubor v `cteni/` (souřadnice v px obrázku té úlohy). Sloučení a přepočet na px skenu dělá
  `python sloucit.py` – nepočítej to ručně.
- Nic nevymýšlej: co nejde přečíst jistě, patří do `unreadable` a `confidence: low`.
- Neposílej sken ani výsledky nikam mimo tento počítač.
"""


def _cteni_md(info, prehled, vyrezy, ulohy, spec, knowhow):
    L = [f"# Postup čtení výkresu – {info['projekt']}", "",
         f"Sken: `sken.png` – vyčištěný list v plném rozlišení {info['w']}×{info['h']} px, {info['dpi']:.0f} DPI, "
         f"papír {info['paper_mm'][0]:.0f}×{info['paper_mm'][1]:.0f} mm" + (f", měřítko 1:{info['meritko']:.0f}" if info.get("meritko") else "") + ".",
         f"Otisk skenu (sken_id): `{info['sken_id']}` – `sloucit.py` ho zapíše do `cteni.json`, appka podle něj pozná, že čtení patří k tomuto skenu.",
         f"Režim čtení z appky: {spec.get('rezim_popis') or spec.get('rezim') or '?'}; úloh {len(ulohy)}, výřezů {len(vyrezy)}"
         + (f" (prázdné bez kresby, nečtou se: {', '.join(str(i + 1) for i in info['prazdne_vyrezy'])})" if info["prazdne_vyrezy"] else "") + ".", "",
         "## Jak číst",
         "1. Přečti `zadani/system.md` – systémové zadání (pravidla čtení a šablona JSON). Platí pro KAŽDOU úlohu.",
         "2. Projdi úlohy v tabulce níže **v uvedeném pořadí**. Pro každou: otevři obrázek (Read), přečti její zadání "
         "`zadani/….txt` a výsledek zapiš jako **jeden objekt JSON** do souboru ve sloupci „výstup“ (složka `cteni/`).",
         "   - Souřadnice jsou v **px toho obrázku** (počátek vlevo nahoře, y dolů) – přesně jako odpověď API. Nepřepočítávej je.",
         "   - Vrať jen klíče, které zadání úlohy jmenuje. Hodnoty podle šablony v `zadani/system.md`.",
         "   - Výřezy se překrývají; prvky přesahující okraj zakresli k okraji (sloučení je spojí).",
         "   - Úlohy můžeš svěřit podagentům (každý dostane obrázek, `zadani/system.md`, zadání úlohy a cestu výstupu) – šetří to kontext. "
         "Obrázek musí podagent otevřít sám (Read), jinak ho neuvidí.",
         "3. **Kontrola úplnosti** (úlohy „check“, jsou-li v tabulce): seznam už nalezeného = obsah tvých souborů téhož výřezu "
         "(`cteni/vNN_*.json`). Do `vNN_check.json` zapiš JEN to, co v nich chybí.",
         "4. Sloučení: `python sloucit.py` (ve složce balíku, stačí čistý Python 3.9+). Zkontroluje každou část podle schématu, "
         "přepočítá souřadnice na px skenu, sloučí výřezy stejně jako appka a zapíše `cteni.json`. Vypíše, co chybí – chybějící "
         "nebo chybné části dočti a pusť ho znovu. `python sloucit.py --kontrola` jen vypíše stav.",
         "5. Hotovo: `cteni.json`. Nakonec stručně česky shrň (měřítko, jednotky kót, počty zdí/kót/textů, nejistá místa).", "",
         "## Úlohy", "", "| # | úloha | obrázek | zadání | výstup |", "|---|---|---|---|---|"]
    for u in ulohy:
        L.append(f"| {u['poradi'] + 1} | {u['popis']} | `{u['obrazek']}` | `{u['zadani']}` | `cteni/{u['soubor']}` |")
    L += ["", "## Výřezy (poloha v px skenu)", "", "| výřez | poloha | jádro (vlastní oblast) | obrázek | měřítko obrázku |", "|---|---|---|---|---|"]
    if prehled:
        L.append(f"| přehled | celý list | – | `{prehled['soubor']}` {prehled['out_w']}×{prehled['out_h']} | {prehled['scale']:.4f} |")
    for v in vyrezy:
        c = v["tile"]["core"]
        if v["prazdny"]:
            L.append(f"| {v['index'] + 1} | {v['popis']} | x {c['x0']:.0f}–{c['x1']:.0f}, y {c['y0']:.0f}–{c['y1']:.0f} | prázdný (bez kresby) – nečte se | – |")
        else:
            x, y, w, h = v["crop"]
            L.append(f"| {v['index'] + 1} | {v['popis']}: x {x}–{x + w}, y {y}–{y + h} | x {c['x0']:.0f}–{c['x1']:.0f}, y {c['y0']:.0f}–{c['y1']:.0f} | "
                     f"`{v['soubor']}` {v['out_w']}×{v['out_h']} | {v['scale']:.4f} |")
    L += ["", "px skenu = poloha výřezu + px obrázku / měřítko obrázku (to počítá `sloucit.py`).", ""]
    if knowhow:
        L += ["## Know-how ke čtení", "", "Při nejistotě nahlédni (přednost má vždy to, co je na papíře):", ""]
        L += [f"- [`knowhow/{k}`](knowhow/{k})" for k in knowhow]
        L.append("")
    L += ["## Co dál s `cteni.json`", "",
          "**a) Zpět do appky** (telefon i PC): otevřete projekt → Kontrola → „Načíst čtení z Claude Code (cteni.json)“. Appka čtení "
          "zkontroluje, uloží jako novou verzi (zdroj „Claude Code na PC“), přepočítá model podle kót a ukáže místa k potvrzení; pak běžný Export.", "",
          "**b) Rovnou na PC** (v repu appky, Python s requirements.txt):", "",
          "```", "python nastroje/z_balicku.py <balik.zip nebo složka> cteni.json vystup/ [--styl styl_kancelare.json]", "```", "",
          "Vznikne DXF (ověřené auditem ezdxf), model JSON pro AutoCAD, PDF k tisku, náhled PNG a protokol. Model JSON pak nakreslí "
          "AutoCAD přes MCP server `vykresy-autocad` (nástroj `nakresli_dwg`, viz `autocad/README.md` v repu). Nejistá místa "
          "z protokolu (NEPOTVRZENO) zkontrolujte v AutoCADu nebo v appce.", ""]
    return "\n".join(L)


def c_cteni_sloucit(sources, W, H, schema):
    """sloučení částí čtení v Pythonu (cteni.merge) – kontrola shody s AI.merge v prohlížeči (zápis 42)"""
    from . import cteni

    return {"ai": cteni.merge(sources, float(W), float(H), schema)}


def _popis(styl=None):
    """blok `popis` modelu z aktuálního stavu (zdroj, styl, nejistá místa, kontroly) – zápis 39"""
    from . import model as mdl

    pm = S.get("paper_mm") or (None, None)
    zdroj = {"druh": S.get("source", "?"), "datum": time.strftime("%Y-%m-%d"),
             "list_mm": f"{pm[0]:.0f}×{pm[1]:.0f}" if pm[0] else "?", "dpi": round(float(S.get("dpi") or 0))}
    S["model"]["popis"] = mdl.popis(S["model"], zdroj, styl)
    return S["model"]["popis"]


def c_model_json(underlay=False, styl=None, styl_vystupu=None):
    """model výkresu jako samostatný JSON (docs/model-vykresu.md) – pro kreslení jinde než v DXF (AutoCAD → DWG).
    styl: styl kanceláře → model ho nese v klíči styl_kancelare (AutoCAD ho pak použije sám, zápis 40);
    styl_vystupu: blok popis.styl (zápis 39)"""
    from . import kancelar
    from . import model as mdl

    if not S.get("model"):
        raise ValueError("Nejdřív spusťte rekonstrukci.")
    _popis(styl_vystupu)
    text = mdl.dumps(S["model"], underlay=bool(underlay))
    st = kancelar.nacti(styl)
    if st:
        d = json.loads(text)
        d["styl_kancelare"] = st.kompaktni()
        text = json.dumps(d, ensure_ascii=False, indent=1, allow_nan=False)
    return {"chars": len(text), "format": mdl.FORMAT, "version": mdl.VERSION}, text.encode("utf-8")


def c_styl_info(styl=None, scale=100):
    """kontrola nahraného stylu kanceláře (Nastavení) → souhrn (mapování hladin, kótovací styl, písmo)
    a „kompaktni“ = jen používané části stylu, které appka uloží v zařízení"""
    from . import kancelar

    st = kancelar.nacti(styl)
    if not st:
        raise ValueError("styl kanceláře je prázdný")
    S_ = float((S.get("model") or {}).get("scale_den") or scale or 100)
    return dict(st.souhrn(S_), kompaktni=st.kompaktni())


def c_check_dxf(_buf):
    """nezávislé načtení DXF a audit (pro ověření)"""
    import io

    import ezdxf

    txt = bytes(_np(_buf)).decode("utf-8")
    doc = ezdxf.read(io.StringIO(txt))
    aud = doc.audit()
    cnt = {}
    for e in doc.modelspace():
        cnt[e.dxftype()] = cnt.get(e.dxftype(), 0) + 1
    return {"version": doc.dxfversion, "errors": len(aud.errors), "fixes": len(aud.fixes), "entities": cnt,
            "layers": [l.dxf.name for l in doc.layers]}


COMMANDS = {k[2:]: v for k, v in dict(globals()).items() if k.startswith("c_") and callable(v)}


def dispatch(cmd, args_json="{}", buf=None):
    fn = COMMANDS.get(cmd)
    if fn is None:
        raise ValueError(f"Neznámý příkaz {cmd}")
    args = json.loads(args_json) if args_json else {}
    if buf is not None and type(buf).__name__ not in ("JsNull", "NoneType"):   # JS null → pyodide jsnull
        args["_buf"] = buf
    res = fn(**args)
    if isinstance(res, tuple):
        obj, b = res
    else:
        obj, b = res, None
    return json.dumps(_clean(obj), default=_jdef, ensure_ascii=False), b
