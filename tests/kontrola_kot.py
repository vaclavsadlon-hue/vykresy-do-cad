"""
Kontrola kót: měřená hodnota každé kóty v DXF / DWG se musí rovnat zapsané hodnotě, nebo musí být kóta
v modelu označená jako rozpor (zápis 28).

python tests/kontrola_kot.py model.json [--dxf vykres.dxf] [--dwg vykres.dwg] [--json vysledek.json]

model.json je model výkresu z appky (formát vykresy-model, py/vykresy/model.py). Kóty v souboru se k
modelu přiřadí podle směru, polohy kótovací čáry a rozsahu podél kóty. Měřená hodnota = průmět
definičních bodů (13, 14) do směru kóty; u DWG navíc skupina 42, kterou spočítal AutoCAD.

Stav kóty:  OK      měřená = zapsaná (do 0,01 mm)
            ROZPOR  měřená ≠ zapsaná, ale model ji hlásí jako rozpor kót (nejisté místo, hladina KONTROLA)
            CHYBA   měřená ≠ zapsaná a model o tom neví  → kontrola neprošla
            CHYBI   kóta z modelu v souboru není        → kontrola neprošla
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
TOL = 0.01


def _along(p, horiz):
    return p[0] if horiz else p[1]


def _across(p, horiz):
    return p[1] if horiz else p[0]


def model_dims(model):
    out = []
    for i, d in enumerate(model.get("dims", [])):
        if d.get("type") != "linear" or d.get("angle") not in (0, 90) or not d.get("value"):
            continue
        h = d["angle"] == 0
        a, b = sorted((_along(d["p1"], h), _along(d["p2"], h)))
        out.append({"i": i, "h": h, "lo": a, "hi": b, "line": _across(d["p1"], h), "value": float(d["value"]),
                    "text": d.get("text"), "conflict": bool(d.get("conflict")) or d.get("used") is False})
    return out


def file_dims_dxf(path):
    import ezdxf
    doc = ezdxf.readfile(path)
    out = []
    for e in doc.modelspace().query("DIMENSION"):
        ang = float(e.dxf.get("angle", 0.0)) % 180.0
        out.append({"p13": tuple(e.dxf.defpoint2)[:2], "p14": tuple(e.dxf.defpoint3)[:2], "p10": tuple(e.dxf.defpoint)[:2],
                    "angle": ang, "text": e.dxf.get("text", ""), "measured42": None})
    return out


def file_dims_dwg(path):
    sys.path.insert(0, os.path.join(ROOT, "autocad"))
    from vykresy_acad import kontrola
    out = []
    for d in kontrola.dims_dwg(path):
        out.append({"p13": d["p13"], "p14": d["p14"], "p10": d["p10"], "angle": d["angle"] % 180.0, "text": d["text"],
                    "measured42": d["measured"], "assoc": d["assoc"]})
    return out


def compare(model, fdims, S):
    md = model_dims(model)
    rows = []
    used = set()
    for m in md:
        best, bc = None, 1e18
        for j, f in enumerate(fdims):
            if j in used:
                continue
            h = abs(f["angle"]) < 1 or abs(f["angle"] - 180) < 1
            v = abs(f["angle"] - 90) < 1
            if (m["h"] and not h) or (not m["h"] and not v):
                continue
            a, b = sorted((_along(f["p13"], m["h"]), _along(f["p14"], m["h"])))
            if abs(_across(f["p10"], m["h"]) - m["line"]) > 2.0 * S:
                continue
            c = abs(a - m["lo"]) + abs(b - m["hi"])
            if c < bc:
                best, bc = j, c
        if best is None or bc > 0.25 * (m["hi"] - m["lo"]) + 20:
            rows.append({**m, "measured": None, "stav": "CHYBI"})
            continue
        used.add(best)
        f = fdims[best]
        meas = abs(_along(f["p14"], m["h"]) - _along(f["p13"], m["h"]))
        if f.get("measured42") is not None:
            meas = f["measured42"]
        ok = abs(meas - m["value"]) <= TOL
        stav = "OK" if ok else ("ROZPOR" if m["conflict"] else "CHYBA")
        rows.append({**m, "measured": meas, "stav": stav, "file_text": f.get("text"), "assoc": f.get("assoc")})
    return rows, len(fdims) - len(used)


def report(name, rows, extra):
    cnt = {}
    for r in rows:
        cnt[r["stav"]] = cnt.get(r["stav"], 0) + 1
    print(f"{name}: kót v modelu {len(rows)}, " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())) + f", navíc v souboru {extra}")
    for r in rows:
        if r["stav"] != "OK":
            ms = "—" if r["measured"] is None else f"{r['measured']:.3f}"
            print(f"   {r['stav']:6s} „{r['text']}“ zapsáno {r['value']:.0f}, měřeno {ms}")
    return cnt.get("CHYBA", 0) == 0 and cnt.get("CHYBI", 0) == 0


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    model = json.load(open(args[0], encoding="utf-8"))
    S = float(model.get("scale_den") or 100)
    opt = {k: args[i + 1] for i, k in enumerate(args) if k.startswith("--") and i + 1 < len(args)}
    ok = True
    res = {}
    if "--dxf" in opt:
        rows, extra = compare(model, file_dims_dxf(opt["--dxf"]), S)
        ok &= report("DXF " + os.path.basename(opt["--dxf"]), rows, extra)
        res["dxf"] = rows
    if "--dwg" in opt:
        rows, extra = compare(model, file_dims_dwg(opt["--dwg"]), S)
        ok &= report("DWG " + os.path.basename(opt["--dwg"]), rows, extra)
        res["dwg"] = rows
    if "--json" in opt:
        json.dump(res, open(opt["--json"], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("KÓTY:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
