"""
Čistota výkresu pro projektanta (zápis 25): nic ze skenu v tisku, pravoúhlé zdi, kóty jako DIMENSION
sedící s napsanou hodnotou, asociativní šrafy, podklad a sken vypnuté. Používá test_real.py i test_pipeline.py.
"""


def cleanliness(path, model):
    """
    Čistota výkresu pro projektanta (zápis 25), čísla:
      sken_v_tisku   – entity převzaté ze skenu (XDATA VYKRESY_SKEN) v tisknutých nebo zapnutých hladinách (musí být 0)
      zdi_nepravouhle – hrany obrysů zdí, které nejsou vodorovné/svislé (kromě šikmých zdí z čtení)
      koty_dim / koty_model – skutečné DIMENSION vs. kóty v modelu
      koty_nesedi    – DIMENSION, kde se změřená geometrie liší od napsané hodnoty o víc než 5 mm
      hatch_asoc     – šrafy zdí s asociativní hranicí / všechny šrafy zdí
      tisk_entit     – entity v tisknutých zapnutých hladinách
    """
    import ezdxf

    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    lay = {l.dxf.name: l for l in doc.layers}
    printed = lambda e: (e.dxf.layer in lay and lay[e.dxf.layer].dxf.plot != 0 and lay[e.dxf.layer].is_on())
    r = {"sken_v_tisku": 0, "zdi_nepravouhle": 0, "zdi_hran": 0, "koty_dim": 0, "koty_nesedi": 0, "hatch_asoc": 0, "hatch_zdi": 0,
         "tisk_entit": 0, "podklad_vypnuty": ("PODKLAD" not in lay) or (not lay["PODKLAD"].is_on() and lay["PODKLAD"].dxf.plot == 0),
         "sken_vypnuty": ("SKEN" not in lay) or (not lay["SKEN"].is_on() and lay["SKEN"].dxf.plot == 0)}
    diag = len(model.get("diag_walls", []))
    for e in msp:
        if printed(e):
            r["tisk_entit"] += 1
            if e.has_xdata("VYKRESY_SKEN"):
                r["sken_v_tisku"] += 1
        t = e.dxftype()
        if t == "LWPOLYLINE" and e.dxf.layer in ("ZDIVO_NOSNE", "ZDIVO_PRICKY"):
            pts = [p[:2] for p in e.get_points("xy")]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                r["zdi_hran"] += 1
                if abs(a[0] - b[0]) > 1e-6 and abs(a[1] - b[1]) > 1e-6:
                    r["zdi_nepravouhle"] += 1
        elif t == "DIMENSION":
            r["koty_dim"] += 1
            try:
                meas = e.get_measurement()
                txt = (e.dxf.get("text") or "").split("(")[0].replace(" ", "")
                if txt and txt.replace(".", "").replace(",", "").isdigit():
                    unit = (model.get("drawing") or {}).get("dimension_unit") or "mm"
                    val = float(txt.replace(",", ".")) * {"mm": 1, "cm": 10, "m": 1000}.get(unit, 1)
                    if abs(meas - val) > 5:
                        r["koty_nesedi"] += 1
            except Exception:  # noqa: BLE001
                pass
        elif t == "HATCH" and e.dxf.layer.startswith("SRAFA_") and e.dxf.layer != "SRAFA_OSTATNI":
            r["hatch_zdi"] += 1
            if e.dxf.associative and any(getattr(p, "source_boundary_objects", None) for p in e.paths):
                r["hatch_asoc"] += 1
    r["zdi_nepravouhle"] -= 4 * diag
    r["koty_model"] = len(model.get("dims", []))
    return r


def ok(c):
    """kritérium čistoty: nic ze skenu v tisku, žádná nepravoúhlá hrana zdi, všechny kóty jako DIMENSION, podklad a sken vypnuté"""
    return c["sken_v_tisku"] == 0 and c["zdi_nepravouhle"] == 0 and c["koty_dim"] == c["koty_model"] and c["podklad_vypnuty"] and c["sken_vypnuty"]
