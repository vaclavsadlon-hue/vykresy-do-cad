"""
Balík pro Claude Code + cteni.json → DXF, model JSON pro AutoCAD, PDF a protokol – na PC, stejným jádrem jako appka (zápis 42).

    python nastroje/z_balicku.py balik.zip cteni.json vystup/
    python nastroje/z_balicku.py rozbaleny_balik/ cteni.json vystup/ --styl styl_kancelare.json
    python nastroje/z_balicku.py rozbaleny_balik/ - vystup/        (cteni.json ze složky balíku)

Postup: list ze skenu balíku (sken.png, DPI a papír ze sken_info.json) → kontrola cteni.json (schéma z balíku =
AI.SCHEMA appky, otisk skenu) → rekonstrukce podle kót → export (DXF + obrázek skenu + skript připojení, model JSON,
README, PDF, protokol) → audit DXF v ezdxf a náhled DXF do PNG. Model JSON pak nakreslí AutoCAD přes MCP
`vykresy-autocad` (nakresli_dwg, viz autocad/README.md).

Návratový kód: 0 = hotovo, audit bez chyb; 1 = chyba vstupu nebo zpracování; 2 = DXF má chyby auditu.
Potřebuje Python 3.12 s requirements.txt (opencv, numpy, ezdxf; na náhled PNG matplotlib).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import zipfile

KOREN = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(KOREN, "py"))

from vykresy import api, cteni  # noqa: E402


class Balik:
    """čtení souborů z balíku – ZIP nebo rozbalená složka"""

    def __init__(self, path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if os.path.isfile(path) else None
        if self.zip is None and not os.path.isdir(path):
            raise ValueError(f"balík {path} neexistuje")

    def read(self, name):
        if self.zip is not None:
            try:
                return self.zip.read(name)
            except KeyError:
                raise ValueError(f"v balíku chybí {name} – je to balík pro Claude Code z appky?") from None
        p = os.path.join(self.path, *name.split("/"))
        if not os.path.exists(p):
            raise ValueError(f"v balíku chybí {name} – je to balík pro Claude Code z appky?")
        with open(p, "rb") as f:
            return f.read()

    def has(self, name):
        if self.zip is not None:
            return name in self.zip.namelist()
        return os.path.exists(os.path.join(self.path, *name.split("/")))

    def json(self, name):
        return json.loads(self.read(name).decode("utf-8-sig"))


def render_dxf_png(path):
    """náhled DXF do PNG (ezdxf + matplotlib) – kontrola, že se DXF vykreslí; None, když matplotlib chybí"""
    try:
        import ezdxf
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    except Exception:  # noqa: BLE001
        return None
    doc = ezdxf.readfile(path)
    fig = plt.figure(figsize=(16, 11), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(doc.modelspace(), finalize=True)
    png = path[:-4] + "_dxf.png"
    fig.savefig(png, dpi=100, facecolor="white")
    plt.close(fig)
    return png


def zpracuj(balik_path, cteni_path, vystup, styl=None, nazev=None, pdf=True, vektorizace=True, nahled=True, log=print):
    """celý tok; vrací souhrn (dict). Chyba vstupu → ValueError s českou zprávou."""
    t0 = time.time()
    b = Balik(balik_path)
    info = b.json("sken_info.json")
    if info.get("format") != "vykresy-balik-cc":
        raise ValueError("sken_info.json není z balíku pro Claude Code (format vykresy-balik-cc)")
    schema = b.json("zadani/schema.json")
    if cteni_path in (None, "", "-"):
        if not b.has("cteni.json"):
            raise ValueError("cteni.json není zadaný a v balíku není – nejdřív v balíku spusťte „python sloucit.py“")
        src = b.read("cteni.json").decode("utf-8-sig")
        cteni_path = os.path.join(balik_path, "cteni.json")
    else:
        with open(cteni_path, encoding="utf-8-sig") as f:
            src = f.read()
    try:
        raw, obal = cteni.nacti_cteni(src)
    except json.JSONDecodeError as e:
        raise ValueError(f"{cteni_path} není platný JSON ({e.msg}, řádek {e.lineno})") from None
    W, H = int(info["w"]), int(info["h"])
    var = []
    if obal:
        lp = obal.get("list_px") or [W, H]
        if int(round(lp[0])) != W or int(round(lp[1])) != H:
            var.append(f"POZOR: čtení je z listu {lp[0]}×{lp[1]} px, balík má {W}×{H} px – souřadnice nebudou sedět")
        elif obal.get("sken_id") and obal["sken_id"] != info.get("sken_id"):
            var.append("otisk skenu v cteni.json nesouhlasí s balíkem – čtení je nejspíš z jiného skenu")
    else:
        var.append("cteni.json je bez obálky (bez otisku skenu) – nejde ověřit, že patří k tomuto balíku")
    ai = cteni.priprav_ai(raw, schema)
    chyby, v2 = cteni.kontrola_ai(ai, W, H)
    if chyby:
        raise ValueError("; ".join(chyby))
    var += v2
    for v in var:
        log(f"Pozor: {v}")
    n = cteni.pocty(ai)
    log(f"[1] čtení: zdí {n.get('walls', 0)}, otvorů {n.get('openings', 0)}, kót {n.get('dimensions', 0)}, textů {n.get('texts', 0)}, "
        f"místností {n.get('rooms', 0)} (sken {W}×{H} px, {info['dpi']:.0f} DPI)")

    png = b.read("sken.png")
    si = api.c_set_sheet(png, encoded=True, dpi=float(info["dpi"]), paper_mm=info.get("paper_mm"), source=info.get("zdroj") or "claude_code")
    if (si["w"], si["h"]) != (W, H):
        raise ValueError(f"sken.png má {si['w']}×{si['h']} px, sken_info.json uvádí {W}×{H}")
    t = time.time()
    rec = api.c_reconstruct(ai, {"vectorize": bool(vektorizace)})
    log(f"[2] rekonstrukce ({time.time() - t:.1f} s): měřítko 1:{rec['scale_den']:.0f}, {rec['stats']}, upozornění {len(rec['warnings'])}, "
        f"nejistých míst {len(rec.get('uncertain') or [])}")

    styl_txt = None
    if styl:
        with open(styl, encoding="utf-8-sig") as f:
            styl_txt = f.read()
    name = nazev or _safe(info.get("projekt") or "vykres")
    os.makedirs(vystup, exist_ok=True)
    meta, data = api.c_export_package(name=name, image="png", pack="files", pdf=bool(pdf), styl=styl_txt)
    paths = {}
    for f in meta["files"]:
        p = os.path.join(vystup, f["name"])
        with open(p, "wb") as fh:
            fh.write(data[f["offset"]:f["offset"] + f["size"]])
        paths[f["role"]] = p
    log(f"[3] export: {', '.join(os.path.basename(p) for p in paths.values())}")

    import ezdxf
    doc = ezdxf.readfile(paths["dxf"])
    aud = doc.audit()
    cnt = {}
    for e in doc.modelspace():
        cnt[e.dxftype()] = cnt.get(e.dxftype(), 0) + 1
    audit = {"errors": len(aud.errors), "fixes": len(aud.fixes), "entities": sum(cnt.values()), "types": cnt, "version": doc.dxfversion}
    log(f"[4] audit DXF (ezdxf {ezdxf.__version__}): chyb {audit['errors']}, oprav {audit['fixes']}, entit {audit['entities']}")
    png_dxf = render_dxf_png(paths["dxf"]) if nahled else None
    if png_dxf:
        paths["dxf_png"] = png_dxf
        log(f"[5] náhled DXF: {os.path.basename(png_dxf)}")
    souhrn = {"vystup": os.path.abspath(vystup), "soubory": paths, "audit": audit, "rekonstrukce": rec, "varovani": var,
              "pocty": n, "sken_id": info.get("sken_id"), "s": round(time.time() - t0, 1), "ai": ai}
    with open(os.path.join(vystup, f"{name}_souhrn.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in souhrn.items() if k != "ai"}, f, ensure_ascii=False, indent=1, default=str)
    return souhrn


def _safe(s):
    import re
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "vykres"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"^_+|_+$", "", re.sub(r"[^\w-]+", "_", s)) or "vykres"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Balík pro Claude Code + cteni.json → DXF, model JSON pro AutoCAD, PDF (stejné jádro jako appka).")
    ap.add_argument("balik", help="ZIP z appky (Balík pro Claude Code) nebo rozbalená složka")
    ap.add_argument("cteni", help="cteni.json ze sloucit.py („-“ = cteni.json ve složce balíku)")
    ap.add_argument("vystup", help="složka pro výsledky")
    ap.add_argument("--styl", help="styl kanceláře (styl_kancelare.json z nastroje/uceni/uceni.py styl)")
    ap.add_argument("--nazev", help="název souborů (jinak podle projektu)")
    ap.add_argument("--bez-pdf", action="store_true", help="bez PDF k tisku")
    ap.add_argument("--bez-vektorizace", action="store_true", help="bez obtažení celé kresby do podkladu (rychlejší)")
    ap.add_argument("--bez-nahledu", action="store_true", help="bez náhledu DXF do PNG")
    a = ap.parse_args(argv)
    try:
        s = zpracuj(a.balik, a.cteni, a.vystup, styl=a.styl, nazev=_safe(a.nazev) if a.nazev else None, pdf=not a.bez_pdf,
                    vektorizace=not a.bez_vektorizace, nahled=not a.bez_nahledu)
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        print(f"CHYBA: {e}")
        return 1
    for w in s["rekonstrukce"]["warnings"]:
        if w.get("level") in ("error", "warn"):
            print(f"  [{w['level']}] {w['text']}")
    print(f"Hotovo za {s['s']} s → {s['vystup']}")
    print("Dál: model JSON nakreslí AutoCAD přes MCP vykresy-autocad (nakresli_dwg), viz autocad/README.md.")
    return 2 if s["audit"]["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
