"""
Celý proces na testovacím výkrese:  sken → čáry → (simulovaný) Claude → rekonstrukce → DXF → kontrola.

python tests/test_pipeline.py [zdroj] [sigma_pct] [seed]
  zdroj: foto (výchozí) | pruchod | dokonaly
"""
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)
import fake_ai  # noqa: E402
import vector_metrics  # noqa: E402
from evaluate import evaluate  # noqa: E402
from vykresy import classify, dxfout, scan  # noqa: E402
from vykresy.linework import Linework  # noqa: E402
from vykresy.reconstruct import Reconstructor  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(D, "out")
os.makedirs(OUT, exist_ok=True)

_sheet_cache = {}


def load_sheet(src):
    """vrací (šedotónový sken listu, dpi, Linework) – výsledek se kešuje (pro více běhů v jednom procesu)"""
    if src in _sheet_cache:
        return _sheet_cache[src]
    if src == "foto":
        img = cv2.imread(os.path.join(D, "foto.jpg"))
        det = scan.detect_page(img)
        rec = scan.rectify(img, det["quad"], "A3")
        sheet, dpi = rec["image"], rec["dpi"]
    elif src == "pruchod":
        p = os.path.join(OUT, "pruchod_slozeny.png")
        if not os.path.exists(p):
            raise SystemExit("Chybí složený sken – nejdřív spusťte tests/test_scan.py")
        sheet = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        dpi = 300.0
    else:
        sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
        dpi = 300.0
    lw = Linework(sheet, dpi)
    _sheet_cache[src] = (sheet, dpi, lw)
    return _sheet_cache[src]


_vec_cache = {}


def run(src="foto", sigma=0.3, seed=1, verbose=True, render=True, write_dxf=True, vector=True):
    log = print if verbose else (lambda *a, **k: None)
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    t0 = time.time()
    sheet, dpi, lw = load_sheet(src)
    H, W = sheet.shape
    log(f"[1] sken {W}×{H} px, {dpi:.0f} DPI")
    log(f"[2] čáry: {lw.summary()}")

    ai = fake_ai.make(gt, dpi, sigma_pct=sigma, seed=seed)
    log(f"[3] AI (simulace, nepřesnost σ={sigma} % listu, seed {seed}): {len(ai['walls'])} zdí, {len(ai['openings'])} otvorů, {len(ai['dimensions'])} kót")

    t = time.time()
    r = Reconstructor(ai, lw, dpi, (W, H))
    model = r.run()
    log(f"[4] rekonstrukce ({time.time() - t:.2f}s): {model['stats']}")

    ev = {}
    if vector:
        t = time.time()
        vec = classify.attach(model, r, lw.ink, dpi, ai, vec=_vec_cache.get(src))
        t_vec = time.time() - t
        if src not in _vec_cache:
            ev["t_vectorize"] = t_vec
            _vec_cache[src] = vec
        else:
            ev["t_vectorize"] = _vec_cache[src].get("_t", t_vec)
        vec["_t"] = ev.get("t_vectorize")
        vs = model["vector"]["stats"]
        log(f"[4b] kresba ({t_vec:.2f}s): entit {vs['entities']}, šraf HATCH {vs['hatches']} {vs['hatch_kinds']}, "
            f"kóty v kresbě {vs.get('dims_detected_spans')} úseků, doplněno {vs.get('dims_missing_added')}")
        log(f"     hladiny: {vs['by_layer']}")
        ev["vector_stats"] = vs
    ev.update(evaluate(gt, r, model))
    log(f"[5] chyba líců zdí X (mm): {[round(v) for v in ev['wall_x']]}  Y: {[round(v) for v in ev['wall_y']]}")
    log("    otvory (max chyba hrany, mm):", ", ".join(f"{n} {e:.0f}" for n, e in ev["openings"]))
    log("    plochy místností (% rozdíl):", ", ".join(f"{n} {a:+.2f}" for n, a in ev["areas"]))
    log(f"    kóta 345 odhalena: {ev['dim345']}, neprávem vyřazené kóty: {ev['dims_false_reject']}, nepřiřazené: {ev['dims_unassigned']}")

    log("[6] upozornění:")
    for wn in model["warnings"]:
        log(f"    [{wn['level']}] {wn['text']}")

    ev["audit_errors"] = None
    if write_dxf:
        t = time.time()
        cv2.imwrite(os.path.join(OUT, "sken.png"), sheet)
        text, rep = dxfout.export(model, "sken.png", (W, H))
        path = os.path.join(OUT, "vystup.dxf")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        log(f"[7] DXF {len(text) / 1024:.0f} kB, entit {rep['entities']}, kontrola souboru: chyb {rep['errors']}, oprav {rep['fixes']} ({time.time() - t:.1f}s)")

        import ezdxf  # noqa: E402
        doc = ezdxf.readfile(path)
        aud = doc.audit()
        ev["audit_errors"] = len(aud.errors) + rep["errors"]
        cnt = {}
        for e in doc.modelspace():
            cnt[e.dxftype()] = cnt.get(e.dxftype(), 0) + 1
        log(f"[8] znovu načteno: verze {doc.dxfversion}, chyby auditu {len(aud.errors)}, entity {cnt}")
        import cistota  # noqa: E402
        ev["cistota"] = cistota.cleanliness(path, model)
        ev["cistota_ok"] = cistota.ok(ev["cistota"])
        c = ev["cistota"]
        log(f"[8a] čistota: ze skenu v tisku {c['sken_v_tisku']}, nepravoúhlé hrany zdí {c['zdi_nepravouhle']}/{c['zdi_hran']}, "
            f"DIMENSION {c['koty_dim']}/{c['koty_model']} (≠ napsané {c['koty_nesedi']}), asociativní šrafy {c['hatch_asoc']}/{c['hatch_zdi']}, "
            f"tiskne se {c['tisk_entit']} entit")
        if vector:
            t = time.time()
            vm = vector_metrics.measure(path, lw.ink, classify.Mapper(r), dpi, out_prefix=os.path.join(OUT, f"srovnani_{src}") if render else None, sheet=sheet)
            ev["vm"] = vm
            om = gt.get("extras", {}).get("omitted_dims", [])
            ev["dims_omitted"] = len(om)
            ev["dims_added"] = model["vector"]["stats"].get("dims_missing_added", 0)
            # párování doplněných kót s pravdou (kóty, které simulovaná AI vynechala): konce do 1,5 mm papíru
            mp = classify.Mapper(r)
            pxmm = dpi / 25.4
            extra = [mp.inv([d["p1"], d["p2"]]) / pxmm for d in model["vector"]["extra_dims"]]
            if src == "foto":
                extra = None                     # sken z fotky má jiné px než list (pravda je v px listu) – párování jen na listu
            hit, used = 0, set()
            if extra is not None:
                for o in om:
                    if o["o"] == "h":
                        q0, q1 = (o["a_paper"], o["pos_paper"]), (o["b_paper"], o["pos_paper"])
                    else:
                        q0, q1 = (o["pos_paper"], o["a_paper"]), (o["pos_paper"], o["b_paper"])
                    for k, e in enumerate(extra):
                        if k in used:
                            continue
                        d1 = max(np.hypot(*(e[0] - q0)), np.hypot(*(e[1] - q1)))
                        d2 = max(np.hypot(*(e[0] - q1)), np.hypot(*(e[1] - q0)))
                        if min(d1, d2) < 1.5:
                            hit += 1
                            used.add(k)
                            break
                ev["dims_found"] = hit
                ev["dims_false"] = len(extra) - len(used)
            log(f"[8b] kresba v DXF: pokrytí inkoustu {vm['coverage_pct']:.2f} %, falešná kresba {vm['false_pct']:.2f} %, odchylka osy medián {vm['dev_med_mm']:.3f} mm, "
                f"95 % {vm['dev_p95_mm']:.3f} mm, 99 % {vm['dev_p99_mm']:.3f} mm; kóty mimo AI: v kresbě {len(om)}, doplněno {ev['dims_added']}"
                f" (z toho správně {ev.get('dims_found', '?')}, navíc {ev.get('dims_false', '?')}) ({time.time() - t:.1f}s)")
            if render and "_color" in vm:
                col = vm.pop("_color")
                vector_metrics.crop_pair(sheet, col, (240, 30, 415, 215), dpi, os.path.join(OUT, f"srovnani_{src}_detail.png"), 0.6)
                vector_metrics.crop_pair(sheet, col, (60, 40, 240, 190), dpi, os.path.join(OUT, f"srovnani_{src}_pudorys.png"), 0.6)
                vector_metrics.crop_pair(sheet, col, (180, 100, 230, 140), dpi, os.path.join(OUT, f"srovnani_{src}_zoom.png"), 1.0)
            ev["dxf_kb"] = len(text) / 1024
            # zdi, otvory, osy z kresby (pravidla body 3 a 8)
            zs = model["vector"]["stats"].get("zdi", {})
            ev["axis_dev_max"] = zs.get("axis_dev_max_mm")
            ev["axes_paired"] = zs.get("axes_paired", 0)
            ev["openings_found"] = sum((zs.get("openings") or {}).values())
            ev["openings_gt"] = len(gt["windows"]) + len(gt["doors"])
            ev["prostupy"] = model["vector"]["stats"].get("prostupy", 0)
            ev["nezarazeno"] = model["vector"]["stats"].get("nezarazeno", 0)
            log(f"[8c] zdi z kresby {zs.get('walls')}, otvory {zs.get('openings')} (v kresbě {ev['openings_gt']}), prostupy {ev['prostupy']}, "
                f"osy spárované {ev['axes_paired']} (odchylka od středu zdi max {ev['axis_dev_max'] or 0:.3f} mm), nezařazeno {ev['nezarazeno']}")
        if render:
            from ezdxf.addons.drawing import matplotlib as ezmpl  # noqa: E402
            for lay in doc.layers:             # vykreslit jako tisk: jen tisknuté hladiny
                if lay.dxf.plot == 0:
                    lay.off()
            ezmpl.qsave(doc.modelspace(), os.path.join(OUT, "vystup_render.png"), bg="#FFFFFF", dpi=170, size_inches=(16, 11.3))
            log(f"[9] vykresleno: {os.path.join(OUT, 'vystup_render.png')}  (celkem {time.time() - t0:.1f}s)")
    return ev, model, r


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "foto"
    sigma = float(sys.argv[2]) if len(sys.argv) > 2 else 0.3
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    run(src, sigma, seed)
