"""
Spustí všechny varianty testu a vypíše souhrnnou tabulku pass/fail.

python tests/run_all.py                 # zdroje dokonaly/foto/pruchod × σ 0,3/0,6, seed 1
python tests/run_all.py --seeds 1-5     # navíc robustnost přes více náhodných „AI“ chyb
python tests/run_all.py --skip-scan     # nepřestavovat složený sken z průjezdu

Kritéria („hotovo“):
  líce zdí a okótované hrany oken ≤ 30 mm, neokótované dveře ≤ 40 mm (v tabulce je max. ze všech otvorů),
  plochy místností ≤ 3 %, kóta 345 odhalená,
  žádná správná kóta neprávem vyřazená, DXF bez chyb auditu.
  Kresba v DXF (úplná vektorizace): pokrytí inkoustu ≥ 98 %, falešná kresba ≤ 2 %,
  odchylka osy vektorů od skenu (95. percentil) ≤ 0,15 mm papíru – měří se na obtažené kresbě ve vypnuté hladině PODKLAD.
  Čistota (zápis 25, tests/cistota.py): v tisknutých hladinách 0 entit ze skenu, 0 nepravoúhlých hran zdí, všechny kóty jako
  DIMENSION, PODKLAD a SKEN vypnuté. Sloupec „čistota“ = ze skenu v tisku / nepravoúhlé hrany / kóty s geometrií ≠ napsané hodnotě.
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

LIM_WALL = 30.0
LIM_OPEN = 30.0      # okna – jejich hrany jsou okótované
LIM_DOOR = 40.0      # dveře bez kót: poloha jen z kresby (ruční čára ±0,15 mm papíru σ, tj. ~0,4 mm = 40 mm v 1:100 jako 3σ)
LIM_AREA = 3.0
LIM_COV = 98.0       # % pixelů inkoustu pokrytých vektory
LIM_FALSE = 2.0      # % vykreslených vektorů mimo inkoust
LIM_DEV = 0.15       # mm papíru, 95. percentil


def parse_seeds(s):
    out = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--sources", default="dokonaly,foto,pruchod")
    ap.add_argument("--sigmas", default="0.3,0.6")
    ap.add_argument("--skip-scan", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    sources = args.sources.split(",")
    sigmas = [float(s) for s in args.sigmas.split(",")]
    seeds = parse_seeds(args.seeds)

    if "pruchod" in sources and not args.skip_scan:
        print("Skládám sken z průjezdu (tests/test_scan.py)…", flush=True)
        t = time.time()
        res = subprocess.run([sys.executable, os.path.join(HERE, "test_scan.py")], capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            print(res.stdout[-2000:], res.stderr[-3000:])
            raise SystemExit("test_scan.py selhal")
        for line in res.stdout.splitlines():
            if line.startswith("[průjezd] složeno") or line.startswith("[průjezd] posun"):
                print("  " + line)
        print(f"  hotovo za {time.time() - t:.0f} s")

    import test_pipeline  # noqa: E402

    rows = []
    for src in sources:
        for sg in sigmas:
            for seed in seeds:
                first = seed == seeds[0] and sg == sigmas[-1] and src == sources[-1]
                ev, model, r = test_pipeline.run(src, sg, seed, verbose=args.verbose, render=first, write_dxf=True)
                ok_w = ev["wall_max"] <= LIM_WALL
                ok_o = all(e <= (LIM_DOOR if n.startswith("dveře") else LIM_OPEN) for n, e in ev["openings"])
                ok_a = ev["area_max"] <= LIM_AREA
                ok_d = ev["dim345"] and not ev["dims_false_reject"] and not ev["dims_unassigned"]
                ok_x = ev["audit_errors"] == 0
                vm = ev.get("vm") or {}
                ok_v = bool(vm) and vm["coverage_pct"] >= LIM_COV and vm["false_pct"] <= LIM_FALSE and vm["dev_p95_mm"] <= LIM_DEV
                ok_c = bool(ev.get("cistota_ok"))
                rows.append((src, sg, seed, ev, ok_w and ok_o and ok_a and ok_d and ok_x and ok_v and ok_c, (ok_w, ok_o, ok_a, ok_d, ok_x, ok_v, ok_c)))
                print(".", end="", flush=True)
    print()

    def mark(ok):
        return "ok " if ok else "XX "

    hdr = (f"{'zdroj':9} {'σ %':>4} {'seed':>4} | {'zdi mm':>7} {'otvory mm':>9} {'plochy %':>8} {'kóta345':>7} {'audit':>5} {'nezař.':>6} | "
           f"{'pokrytí %':>9} {'falešné %':>9} {'odch.95 mm':>10} {'kóty+':>6} | {'osy mm':>6} {'otvory':>6} {'nezař.':>6} | {'čistota':>14} | výsledek")
    print(hdr)
    print("-" * len(hdr))
    for src, sg, seed, ev, ok, parts in rows:
        print(f"{src:9} {sg:4.1f} {seed:4d} | {mark(parts[0])}{ev['wall_max']:4.0f} {mark(parts[1])}{ev['op_max']:6.0f} "
              f"{mark(parts[2])}{ev['area_max']:5.2f} {mark(parts[3]):>4}{'ano' if ev['dim345'] else 'NE':>3} "
              f"{ev['audit_errors']:5d} {ev['unexplained']:6d} | "
              f"{mark(parts[5])}{ev['vm']['coverage_pct']:6.2f} {ev['vm']['false_pct']:9.2f} {ev['vm']['dev_p95_mm']:10.3f} "
              f"{str(ev.get('dims_found', '-')) + '/' + str(ev.get('dims_omitted', '-')):>6} | "
              f"{(ev.get('axis_dev_max') or 0):6.3f} {str(ev.get('openings_found', '-')) + '/' + str(ev.get('openings_gt', '-')):>6} {ev.get('nezarazeno', 0):6d} | "
              f"{mark(parts[6])}{ev['cistota']['sken_v_tisku']:2d}/{ev['cistota']['zdi_nepravouhle']:2d}/{ev['cistota']['koty_nesedi']:2d} | "
              f"{'PASS' if ok else 'FAIL'}")
        if not ok:
            bad_ops = [f"{n} {e:.0f}" for n, e in ev["openings"] if e > (LIM_DOOR if n.startswith("dveře") else LIM_OPEN)]
            if bad_ops:
                print(f"{'':20}   otvory nad limit: {', '.join(bad_ops)}")
            if ev["dims_false_reject"] or ev["dims_unassigned"]:
                print(f"{'':20}   kóty: neprávem vyřazené {ev['dims_false_reject']}, nepřiřazené {len(ev['dims_unassigned'])}")
    tv = [r[3].get("t_vectorize") for r in rows if r[3].get("t_vectorize")]
    if tv:
        print(f"čas vektorizace + třídění kresby (CPython, A3 300 DPI): {min(tv):.1f}–{max(tv):.1f} s; DXF {max(r[3].get('dxf_kb', 0) for r in rows):.0f} kB")
    n_ok = sum(1 for r in rows if r[4])
    print("-" * len(hdr))
    print(f"PASS {n_ok}/{len(rows)}")
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
