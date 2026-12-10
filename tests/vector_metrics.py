"""
Úplnost a přesnost kresby v DXF proti skenu.

DXF se načte znovu (ezdxf), entity z hladin kresby (KRESBA_*, TEXT_KRESBA) se převedou
zpět do px listu (inverze stejného převodu px→mm jako ve výkresu) a vykreslí s tloušťkou
podle lineweight (= tloušťka na papíře). Pak:
  pokrytí   = podíl pixelů inkoustu skenu, které leží pod vektory (tolerance 1 px ≈ 0,085 mm)
  falešné   = podíl vykreslených pixelů vektorů mimo inkoust (tolerance 1 px)
  odchylka  = vzdálenost osy vektorů od osy tahu ve skenu (kostra inkoustu), mm papíru – medián a 95. percentil
Ukládá srovnání sken | DXF vedle sebe do tests/data/out/.
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
from vykresy import vectorize as V  # noqa: E402
from vykresy.classify import VECTOR_LAYERS  # noqa: E402

# barvy BGR: zdi černě, šrafy šedě, izolace fialově, kóty oranžově, osy červeně, výšky tmavě zeleně, texty modře, nezařazené zeleně
COLORS = {"KRESBA_ZDI": (0, 0, 0), "KRESBA_OTVORY": (160, 120, 0), "SRAFA_KRESBA": (120, 120, 120), "IZOLACE_TEPELNA": (200, 0, 200),
          "IZOLACE_HYDRO": (200, 0, 120), "KOTY_KRESBA": (0, 140, 200), "OSY": (0, 0, 220), "OSY_ZNACKY": (0, 0, 220), "OSY_KRESBA": (0, 0, 220), "OZNACENI": (160, 0, 160),
          "HRANY_SKRYTE": (90, 90, 90), "HRANY_NAD": (60, 60, 60), "HRANY_POHLED": (0, 110, 70), "OTVORY_PROSTUPY": (200, 160, 0), "KOTY_VYSKOVE": (0, 100, 0), "RAZITKO": (80, 80, 80), "KRESBA_PLOCHY": (0, 0, 0),
          "KRESBA_NEZARAZENO": (0, 150, 0), "TEXT_KRESBA": (200, 80, 0)}


def _entities_px(doc, mapper, mm_paper):
    """[(vrstva, body px (n,2) | None, tloušťka px, typ, data)]"""
    from ezdxf import path as ezpath

    out = []
    S_flat = 0.02 / mm_paper * mapper.k          # 0,02 mm papíru v mm modelu
    for e in doc.modelspace():
        lay = e.dxf.layer
        # obtažená kresba ze skenu je od zápisu 25 jen ve vypnuté hladině PODKLAD (původní druh tahu nese XDATA);
        # starší soubory: hladiny kresby a KRESBA_NAHRAZENA
        if lay not in VECTOR_LAYERS and lay not in ("KRESBA_NAHRAZENA", "PODKLAD"):
            continue
        # jen kresba převzatá ze skenu (XDATA VYKRESY_SKEN); prvky od AI ve stejných hladinách se nepočítají
        if not e.has_xdata("VYKRESY_SKEN"):
            continue
        if lay == "PODKLAD":
            xd = [v for _, v in e.get_xdata("VYKRESY_SKEN")]
            if len(xd) < 2 or xd[0] != "kresba":
                continue                          # jen čáry ze skenu bez vektorizace – nejsou úplná kresba
            lay = xd[1] or lay
        t = e.dxftype()
        lw = e.dxf.get("lineweight", -1)
        w_px = (lw / 100.0 / mm_paper) if lw and lw > 0 else 1.0
        if t == "LWPOLYLINE" and e.dxf.get("const_width", 0) > 0 and len(e) == 2:
            pts = np.array([p[:2] for p in e.get_points("xy")])
            c = mapper.inv([pts.mean(0)])[0]
            r = e.dxf.const_width / mapper.k
            out.append((lay, c[None], r, "dot", None))
            continue
        if t == "HATCH":
            rings = []
            for p in ezpath.from_hatch(e):
                pts = np.array([(v.x, v.y) for v in p.flattening(S_flat)])
                if len(pts) >= 3:
                    rings.append(mapper.inv(pts))
            out.append((lay, None, 0, "fill", rings))
            continue
        if t in ("LWPOLYLINE", "LINE", "ARC", "CIRCLE", "POLYLINE"):
            p = ezpath.make_path(e)
            pts = np.array([(v.x, v.y) for v in p.flattening(S_flat)])
            if len(pts) >= 2:
                out.append((lay, mapper.inv(pts), w_px, "line", None))
    return out


def render(ents, shape, color=False):
    H, W = shape
    img = np.zeros((H, W, 3), np.uint8) + 255 if color else np.zeros((H, W), np.uint8)
    for lay, P, w, kind, data in ents:
        col = COLORS.get(lay, (0, 0, 0)) if color else 1
        if kind == "dot":
            cv2.circle(img, (int(round(P[0, 0] * 4)), int(round(P[0, 1] * 4))), max(1, int(round(w * 4))), col, -1, shift=2)
        elif kind == "fill":
            cv2.fillPoly(img, [np.round(r * 4).astype(np.int32) for r in data], col, cv2.LINE_8, shift=2)
        else:
            cv2.polylines(img, [np.round(P * 4).astype(np.int32)], False, col, max(1, int(round(w))), cv2.LINE_8, shift=2)
    return img


def measure(dxf_path, ink, mapper, dpi, out_prefix=None, sheet=None):
    import ezdxf

    mm_paper = 25.4 / dpi
    doc = ezdxf.readfile(dxf_path)
    ents = _entities_px(doc, mapper, mm_paper)
    ras = render(ents, ink.shape)
    k3 = np.ones((3, 3), np.uint8)
    ink = (ink > 0).astype(np.uint8)
    cov = float((ink & cv2.dilate(ras, k3)).sum() / max(1, ink.sum()))
    false = float((ras & (1 - cv2.dilate(ink, k3))).sum() / max(1, ras.sum()))
    # odchylka osy: vzdálenost bodů vektorů od kostry inkoustu
    skel = V.thin(ink)[1:-1, 1:-1]
    dt = cv2.distanceTransform((1 - skel).astype(np.uint8), cv2.DIST_L2, 5)
    H, W = ink.shape
    ds = []
    for lay, P, w, kind, data in ents:
        if kind != "line":
            continue
        # vzorky po ~1 px podél čáry
        seg = np.diff(P, axis=0)
        L = np.hypot(seg[:, 0], seg[:, 1])
        for k in range(len(seg)):
            n = max(1, int(L[k]))
            t = (np.arange(n) + 0.5) / n
            q = P[k] + seg[k] * t[:, None]
            xi = np.clip(np.round(q[:, 0]).astype(int), 0, W - 1)
            yi = np.clip(np.round(q[:, 1]).astype(int), 0, H - 1)
            ds.append(dt[yi, xi])
    ds = np.concatenate(ds) * mm_paper if ds else np.zeros(1)
    res = {"coverage_pct": cov * 100, "false_pct": false * 100, "dev_med_mm": float(np.median(ds)),
           "dev_p95_mm": float(np.percentile(ds, 95)), "dev_p99_mm": float(np.percentile(ds, 99)),
           "n_entities": len(ents)}
    if out_prefix is not None and sheet is not None:
        col = render(ents, ink.shape, color=True)
        sk = cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR) if sheet.ndim == 2 else sheet
        both = np.hstack([sk, np.full((H, 20, 3), 255, np.uint8), col])
        cv2.imwrite(out_prefix + "_cely.jpg", cv2.resize(both, None, fx=0.35, fy=0.35, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 88])
        miss = ink & (1 - cv2.dilate(ras, k3))
        fal = ras & (1 - cv2.dilate(ink, k3))
        ov = (cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR) if sheet.ndim == 2 else sheet.copy()) // 2 + 127
        ov[miss > 0] = (0, 0, 255)
        ov[fal > 0] = (255, 0, 0)
        cv2.imwrite(out_prefix + "_chyby.jpg", cv2.resize(ov, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 90])
        res["images"] = [out_prefix + "_cely.jpg", out_prefix + "_chyby.jpg"]
        res["_color"] = col
    return res


def crop_pair(sheet, col, box_mm, dpi, path, zoom=1.0):
    """výřez sken | DXF vedle sebe (box v mm papíru)"""
    px = dpi / 25.4
    x0, y0, x1, y1 = [int(v * px) for v in box_mm]
    a = sheet[y0:y1, x0:x1]
    a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR) if a.ndim == 2 else a
    b = col[y0:y1, x0:x1]
    both = np.hstack([a, np.full((a.shape[0], 12, 3), 255, np.uint8), b])
    if zoom != 1.0:
        both = cv2.resize(both, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
    cv2.imwrite(path, both)
    return path
