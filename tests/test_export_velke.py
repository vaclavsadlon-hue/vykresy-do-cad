"""
Export pro e-mail u velkých výkresů: velikosti, komprese ZIP, volba obrázku, rozdělení, platnost souborů.

python tests/test_export_velke.py          # testy + tabulka naměřených velikostí
python -m pytest tests/test_export_velke.py

Ověřuje:
  - ZIP jde otevřít (testzip), obsahuje DXF + obrázek + protokol, DXF z něj projde ezdxf audit bez chyb,
  - DXF odkazuje na přiložený obrázek správným názvem a rozměrem v pixelech a podklad má stejnou velikost
    ve výkrese pro PNG i zmenšený JPEG,
  - 'auto' se vejde do bezpečného limitu (7 MB) i u velkého listu (A1, 600 DPI),
  - rozdělení do více e-mailů dodrží limit.
"""
import io
import json
import os
import sys
import zipfile

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)

import ezdxf  # noqa: E402

import fake_ai  # noqa: E402
from vykresy import api, balik  # noqa: E402
from vykresy.linework import normalize  # noqa: E402

D = os.path.join(HERE, "data")
MB = 1e6
_state = {}


def _setup():
    if _state:
        return
    sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    assert sheet is not None, "chybí tests/data/vykres_300dpi.png – spusťte python tests/make_synthetic.py"
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    api._set_sheet(sheet, 300.0, (420.0, 297.0), "test")
    api.c_reconstruct(fake_ai.make(gt, 300.0, sigma_pct=0.3, seed=1))
    _state["sheet"] = sheet


def _package(**kw):
    _setup()
    meta, b = api.c_export_package(name="vykres", **kw)
    files = {f["role"]: (f, b[f["offset"]:f["offset"] + f["size"]]) for f in meta["files"]}
    return meta, files


def _audit(dxf_bytes):
    doc = ezdxf.read(io.StringIO(dxf_bytes.decode("utf-8")))
    aud = doc.audit()
    imgs = [e for e in doc.modelspace() if e.dxftype() == "IMAGE"]
    return doc, len(aud.errors), imgs


def _scr_attach(scr_bytes):
    """Z .scr skriptu: (soubor, bod vložení, šířka) – sken se připojuje skriptem, DXF je bez rastru (zápis 25)."""
    L = scr_bytes.decode("utf-8").splitlines()
    i = L.index("_ATTACH")
    x, y = map(float, L[i + 2].split(","))
    return L[i + 1].strip('"'), (x, y), float(L[i + 3])


def _img_world(img_ent):
    u, v = img_ent.dxf.u_pixel, img_ent.dxf.v_pixel
    w, h = tuple(img_ent.dxf.image_size)[:2]
    return round(u.magnitude * w, 3), round(v.magnitude * h, 3)


# ------------------------------------------------------------------ testy
def test_cista_funkce():
    assert balik.mail_size(3_000_000) > 4_000_000            # base64 +33 %
    assert 1.33 < balik.mail_size(10_000_000) / 10_000_000 < 1.37
    assert balik.verdict(5 * 1_000_000) == "ok" and balik.verdict(10 * 1_000_000) == "big" and balik.verdict(20 * 1_000_000) == "too_big"
    parts = balik.split_parts([3, 9, 8, 1], limit_b=10)
    assert all(sum([3, 9, 8, 1][i] for i in p) <= 10 for p in parts) and 0 in parts[0]
    assert sorted(i for p in parts for i in p) == [0, 1, 2, 3]


def test_png_soubory():
    meta, f = _package(image="png", pack="files")
    assert meta["pack"] == "files" and set(f) == {"dxf", "img", "txt", "scr", "model", "readme"}   # scr = připojení skenu (DXF je bez rastru)
    doc, err, imgs = _audit(f["dxf"][1])
    assert err == 0 and meta["report"]["errors"] == 0
    png = cv2.imdecode(np.frombuffer(f["img"][1], np.uint8), cv2.IMREAD_GRAYSCALE)
    assert len(imgs) == 0                                        # bez rastru → AutoCAD nehlásí proxy ISM
    assert not any(c.dxf.name in ("IMAGE", "IMAGEDEF", "RASTERVARIABLES", "IMAGEDEF_REACTOR") for c in doc.classes)
    fn, ins, width = _scr_attach(f["scr"][1])
    assert fn == "vykres_sken.png" and width > 0
    assert "vykres_sken.png" in meta["protocol"]
    _state["world_png"] = (round(width, 3), round(width * png.shape[0] / png.shape[1], 3), ins)


def test_zip_jde_otevrit():
    meta, f = _package(image="png", pack="zip")
    assert meta["pack"] == "zip" and meta["share"] == ["vykres.zip"]
    z = zipfile.ZipFile(io.BytesIO(f["zip"][1]))
    assert z.testzip() is None
    assert sorted(z.namelist()) == ["vykres.dxf", "vykres_README.md", "vykres_model.json", "vykres_protokol.txt", "vykres_sken.png", "vykres_sken_pripojit.scr"]
    assert z.getinfo("vykres_sken.png").compress_type == zipfile.ZIP_STORED
    assert z.getinfo("vykres.dxf").compress_type == zipfile.ZIP_DEFLATED
    dxf = z.read("vykres.dxf")
    assert dxf == f["dxf"][1]
    assert z.read("vykres_model.json") == f["model"][1]          # model pro autocad/nakresli.py
    assert json.loads(f["model"][1])["format"] == "vykresy-model"
    _, err, _ = _audit(dxf)
    assert err == 0
    zi = z.getinfo("vykres.dxf")
    assert zi.compress_size < 0.3 * zi.file_size                 # DXF se zabalí na < 30 %
    _state["dxf_zip"] = (zi.file_size, zi.compress_size)


def test_maly_jpeg_stejna_velikost_podkladu():
    if "world_png" not in _state:
        test_png_soubory()
    meta, f = _package(image="jpg_small", pack="files")
    assert meta["image"]["fmt"] == "jpg" and abs(meta["image"]["dpi"] - 200) < 1
    _, err, imgs = _audit(f["dxf"][1])
    fn, ins, width = _scr_attach(f["scr"][1])
    assert err == 0 and not imgs and fn == "vykres_sken.jpg"
    jpg = cv2.imdecode(np.frombuffer(f["img"][1], np.uint8), cv2.IMREAD_GRAYSCALE)
    wp, wj = _state["world_png"], (width, width * jpg.shape[0] / jpg.shape[1])
    assert abs(wp[2][0] - ins[0]) < 1 and abs(wp[2][1] - ins[1]) < 1, (wp, ins)
    assert abs(wp[0] - wj[0]) < 0.01 * wp[0] and abs(wp[1] - wj[1]) < 0.01 * wp[1], (wp, wj)


def test_bez_obrazku():
    meta, f = _package(image="none", pack="files")
    assert "img" not in f and meta["image"] is None
    _, err, imgs = _audit(f["dxf"][1])
    assert err == 0 and not imgs


def test_auto_do_limitu():
    meta, _ = _package(image="auto", pack="auto")
    assert meta["total"] <= balik.SAFE_B and meta["verdict"] == "ok"
    meta2, _ = _package(image="auto", pack="auto", budget_b=1_000_000)   # malý limit → JPEG
    assert meta2["image"]["fmt"] == "jpg" and meta2["total"] <= 1_000_000 * 1.2


def test_velky_list_a1_600dpi():
    """A1 = 4× plocha A3; při 600 DPI 19 843×14 032 px. 'auto' musí zůstat pod bezpečným limitem."""
    _setup()
    clean = normalize(_state["sheet"], 300.0)
    a1 = np.block([[clean, clean], [clean, clean]])
    a1 = cv2.resize(a1, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)       # 600 DPI
    b, info = balik.choose_image(a1, 600.0, "auto", budget_b=balik.SAFE_B - 3_000_000)
    assert info["bytes"] <= balik.SAFE_B - 3_000_000
    _state["a1"] = {"px": a1.shape[::-1], "tried": info["auto_tried"]}


def test_rozdeleni():
    sizes = [2_500_000, 12_000_000, 9_000_000]
    parts = balik.split_parts(sizes, balik.MAX_B)
    assert len(parts) == 2 and all(sum(sizes[i] for i in p) <= balik.MAX_B for p in parts)


# ------------------------------------------------------------------ tabulka
def table():
    _setup()
    rows = []
    for image in ("png", "jpg", "jpg_small", "auto"):
        for pack in ("files", "zip"):
            meta, f = _package(image=image, pack=pack)
            rows.append((image, pack, meta["image"] and f"{meta['image']['fmt']} {meta['image']['dpi']:.0f} DPI",
                         meta["total"] / MB, meta["mail"] / MB, meta["verdict"]))
    print("\nobrázek    balení  skutečný obrázek   přílohy MB  v e-mailu MB  verdikt")
    for r in rows:
        print(f"{r[0]:<10} {r[1]:<7} {str(r[2]):<18} {r[3]:>9.2f}  {r[4]:>11.2f}  {r[5]}")
    if "dxf_zip" in _state:
        a, b = _state["dxf_zip"]
        print(f"\nDXF {a / MB:.2f} MB → v ZIP {b / MB:.2f} MB ({b / a * 100:.1f} %)")
    if "a1" in _state:
        print(f"A1 600 DPI {_state['a1']['px']}: auto zkoušel " +
              ", ".join(f"{t['fmt']} {t['dpi']:.0f} DPI {t['bytes'] / MB:.2f} MB" for t in _state["a1"]["tried"]))


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]
    ok = 0
    for t in tests:
        try:
            t()
            ok += 1
            print(f"OK    {t.__name__}")
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print(f"CHYBA {t.__name__}: {e}")
    table()
    print(f"\n{ok}/{len(tests)} testů prošlo")
    sys.exit(0 if ok == len(tests) else 1)
