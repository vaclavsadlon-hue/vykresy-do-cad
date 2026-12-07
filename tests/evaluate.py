"""
Vyhodnocení přesnosti rekonstrukce proti pravdě (ground_truth.json).

Všechny chyby jsou ve skutečných mm stavby. Model a pravda se srovnají jen posunem
(odhadnutým robustně ze všech líců), měřítko se NEdorovnává – to musí sedět samo z kót.
"""
from __future__ import annotations

import numpy as np

E = 450          # tloušťka obvodové zdi v testovacím výkrese


def _fit_offset(got, exp, init):
    """posun o, aby got ≈ exp + o (robustně, iterativně podle nejbližších bodů)"""
    got = np.asarray(got, float)
    o = init
    for _ in range(5):
        d = [got[np.argmin(np.abs(got - (e + o)))] - e for e in exp]
        o = float(np.median(d))
    return o


def gt_openings(gt):
    """[(orientace zdi, od, do)] – podél zdi, souřadnice pravdy (x doprava, y dolů)"""
    out = []
    for side, a, b in gt["windows"]:
        out.append(("h" if side in ("top", "bottom") else "v", a, b, f"okno {side} {a}-{b}"))
    for orient, c0, c1, a, b in gt["doors"]:
        out.append((orient, a, b, f"dveře {orient} {a}-{b}"))
    return out


def evaluate(gt, r, model):
    """r = Reconstructor po run(), model = jeho výstup → slovník metrik"""
    exp_x = sorted({v for w in gt["walls"] for v in (w["rect_mm"][0], w["rect_mm"][2])
                    if (w["rect_mm"][3] - w["rect_mm"][1]) > (w["rect_mm"][2] - w["rect_mm"][0])})
    exp_y = sorted({v for w in gt["walls"] for v in (w["rect_mm"][1], w["rect_mm"][3])
                    if (w["rect_mm"][2] - w["rect_mm"][0]) > (w["rect_mm"][3] - w["rect_mm"][1])})
    got_x = sorted({v for rr in r.rects if rr["o"] == "v" for v in (rr["x0"], rr["x1"])})
    # model má Y nahoru → převrátíme na "dolů" (−Y), posun se dopočítá
    got_y = sorted({-v for rr in r.rects if rr["o"] == "h" for v in (rr["y0"], rr["y1"])})
    ox = _fit_offset(got_x, exp_x, min(got_x))
    oy = _fit_offset(got_y, exp_y, min(got_y))
    ex = [float(np.min(np.abs(np.array(got_x) - (e + ox)))) for e in exp_x]
    ey = [float(np.min(np.abs(np.array(got_y) - (e + oy)))) for e in exp_y]

    # otvory
    ops = []
    for g in model["openings"]:
        x0, y0, x1, y1 = g["rect"]
        if g["wall_o"] == "h":
            ops.append(("h", x0 - ox, x1 - ox, g))
        else:
            a, b = sorted((-y1 - oy, -y0 - oy))
            ops.append(("v", a, b, g))
    op_err = []
    for o, a, b, name in gt_openings(gt):
        cands = [(abs((p[1] + p[2]) / 2 - (a + b) / 2), p) for p in ops if p[0] == o]
        if not cands:
            op_err.append((name, float("inf")))
            continue
        _, p = min(cands, key=lambda c: c[0])
        op_err.append((name, max(abs(p[1] - a), abs(p[2] - b))))

    # plochy místností (pravda = napsaná plocha v testovacím výkrese)
    areas = []
    for rm in model["rooms"]:
        true = rm.get("area_written")
        calc = rm.get("area_calc")
        areas.append((rm["number"], (calc - true) / true * 100 if (calc and true) else float("inf")))

    # špatně přečtená kóta 345 musí být odhalená (nepoužitá + upozornění)
    bad_dims = [d for d in r.dims if d.get("value") == 3450.0]
    caught = bool(bad_dims) and all(d.get("used") is False for d in bad_dims) and any(
        "345" in w["text"] and "rozpor" in w["text"] for w in model["warnings"])
    # ostatní (správné) kóty se nemají vyřazovat
    false_rej = [d.get("text") for d in r.dims if d.get("value") and d.get("value") != 3450.0 and d.get("used") is False]
    unassigned = [w["text"] for w in model["warnings"] if "nedá přiřadit" in w["text"]]

    return {
        "wall_x": ex, "wall_y": ey, "wall_max": max(ex + ey),
        "openings": op_err, "op_max": max(e for _, e in op_err),
        "areas": areas, "area_max": max(abs(a) for _, a in areas) if areas else float("inf"),
        "dim345": caught, "dims_false_reject": false_rej, "dims_unassigned": unassigned,
        "unexplained": len(model.get("unexplained", [])),
    }
