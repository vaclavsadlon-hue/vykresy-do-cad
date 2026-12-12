"""
PDF k tisku a náhled PNG z modelu výkresu (py/vykresy/pdfout.py, zápis 32).

python tests/test_pdf.py                       # testy + souhrn (velikost, čas), PDF a PNG do tests/out/
python tests/test_pdf.py model.json [out]      # navíc nakreslí zadaný model (např. lokální IMG_3255_model.json)
python -m pytest tests/test_pdf.py

Ověřuje:
  - PDF je platné (pypdf ho přečte, je-li nainstalované; jinak kontrola struktury a tabulky xref), jedna strana A3 na šířku,
    text jde z PDF vytáhnout i s diakritikou (ToUnicode), kóty jsou napsané hodnoty,
  - tloušťky čar podle hladin se shodují s dxfout.LAYERS, KONTROLA se do PDF netiskne,
  - náhled PNG má rozměr listu v DPI a kresbu uvnitř rámečku,
  - příkaz jádra export_pdf a PDF jako volitelný soubor exportního balíku (i v ZIPu).
"""
import io
import json
import os
import re
import sys
import time
import zipfile
import zlib

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
sys.path.insert(0, HERE)

import fake_ai  # noqa: E402
from vykresy import api, dxfout, pdfout  # noqa: E402
from vykresy import model as mdl  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "out")
_state = {}


def _setup():
    if _state:
        return _state
    sheet = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    assert sheet is not None, "chybí tests/data/vykres_300dpi.png – spusťte python tests/make_synthetic.py"
    gt = json.load(open(os.path.join(D, "ground_truth.json"), encoding="utf-8"))
    api._set_sheet(sheet, 300.0, (420.0, 297.0), "test")
    api.c_reconstruct(fake_ai.make(gt, 300.0, sigma_pct=0.3, seed=1))
    _state["model"] = api.S["model"]
    return _state


def _pdf_text(pdf: bytes) -> str:
    """text z PDF přes ToUnicode (bez knihoven): kódy z obsahu → znaky podle CMap"""
    streams = []
    for m in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", pdf):
        n = int(m.group(1))
        streams.append(zlib.decompress(pdf[m.end():m.end() + n]))
    cmap = {}
    for s in streams:
        if b"beginbfchar" in s:
            sec = s.split(b"beginbfchar", 1)[1].split(b"endbfchar", 1)[0]
            for a, b in re.findall(rb"<([0-9A-F]{2})> <([0-9A-F]+)>", sec):
                cmap[int(a, 16)] = bytes.fromhex(b.decode()).decode("utf-16-be")
    out = []
    content = streams[0].decode("latin-1")
    for hx in re.findall(r"<([0-9A-F]+)> Tj", content):
        out.append("".join(cmap.get(int(hx[i:i + 2], 16), "?") for i in range(0, len(hx), 2)))
    return "\n".join(out)


def _check_pdf(pdf: bytes):
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    xref = int(pdf.rsplit(b"startxref", 1)[1].split()[0])
    assert pdf[xref:xref + 4] == b"xref"
    n = int(pdf[xref:].split(b"\n")[1].split()[1])
    offs = [int(l.split()[0]) for l in pdf[xref:].split(b"\n")[3:2 + n]]
    for i, o in enumerate(offs, 1):
        assert pdf[o:].startswith(f"{i} 0 obj".encode()), f"xref objektu {i} nesedí"
    try:
        import pypdf
        r = pypdf.PdfReader(io.BytesIO(pdf))
        assert len(r.pages) == 1
        return r
    except ImportError:
        return None


# ------------------------------------------------------------------ testy
def test_tloustky_podle_hladin():
    lw = {name: w / 100.0 for name, _, _, w, _ in dxfout.LAYERS}
    for name, w in pdfout.LW.items():
        if name in lw:
            assert abs(lw[name] - w) < 1e-9, f"{name}: PDF {w} ≠ DXF {lw[name]}"
    assert pdfout.LW["ZDIVO_NOSNE"] == 0.70 and pdfout.LW["ZDIVO_PRICKY"] == 0.35 and pdfout.LW["KOTY"] == 0.18


def test_pismo_cestina():
    g = pdfout._glyphs()
    for ch in "ěščřžýáíéúůťďňĚŠČŘŽÝÁÍÉÚŮŤĎŇ²⁵–„“°±×":
        assert ch in g, ch
    assert pdfout._norm("Ǆ★") == "D?" or pdfout._norm("Ǆ★").endswith("?")
    assert abs(pdfout.text_width("1000", 2.5) - 4 * 636 * 2.5 / 729) < 0.01     # číslice DejaVu 636/1000, verzálky 729


def test_pdf_synteticky():
    st = _setup()
    t = time.time()
    r = pdfout.render(st["model"], "vykres", dpi=100)
    ms = (time.time() - t) * 1000
    pdf, info = r["pdf"], r["info"]
    rd = _check_pdf(pdf)
    assert info["format"] == "A3" and info["fits"], info
    if rd is not None:
        box = rd.pages[0].mediabox
        assert abs(float(box.width) - 420 * 72 / 25.4) < 0.5 and abs(float(box.height) - 297 * 72 / 25.4) < 0.5
    txt = _pdf_text(pdf)
    assert "Měřítko" in txt and "Výkres" in txt and "1:100" in txt
    used = {str(d.get("text")) for d in st["model"]["dims"] if d.get("text")}
    found = sum(1 for u in used if u in txt)
    assert found >= 0.9 * len(used), f"kóty v PDF {found}/{len(used)}"
    # tloušťky v obsahu: nosné zdi 0,7 i kóty 0,18
    streams = re.findall(rb"stream\n(.*?)\nendstream", pdf, re.S)
    c0 = zlib.decompress(streams[0]).decode("latin-1")
    assert "0.7 w" in c0 and "0.18 w" in c0
    assert "0.35 w" in c0                                         # šikmé čárky kót
    assert info["unconfirmed"] >= 0
    png = cv2.imdecode(np.frombuffer(r["png"], np.uint8), cv2.IMREAD_UNCHANGED)
    assert png.shape == (int(round(297 / 25.4 * 100)), int(round(420 / 25.4 * 100)))
    k = 100 / 25.4
    inner = png[int(12 * k):int((297 - 12) * k), int(27 * k):int((420 - 12) * k)]
    assert (inner < 128).mean() > 0.01, "náhled je prázdný"
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "synteticky.pdf"), "wb").write(pdf)
    open(os.path.join(OUT, "synteticky.png"), "wb").write(r["png"])
    _state["summary"] = f"syntetika: {info['format']} {info['scale']}, PDF {len(pdf) / 1000:.1f} kB, náhled {len(r['png']) / 1000:.0f} kB, {ms:.0f} ms"


def test_kontrola_jen_v_nahledu():
    st = _setup()
    m = dict(st["model"])
    m["unreadable"] = [{"box": [1000, 1000, 3000, 2000], "what": "skvrna", "note": ""}]
    sh, _ = pdfout.compose(m, kontrola=True)
    assert "KONTROLA" in sh.layers()
    pdf = pdfout.to_pdf(sh)
    assert "NEČITELNÉ" not in _pdf_text(pdf)
    img, _ = pdfout.to_png(sh, 60, kontrola=True)
    assert img.ndim == 3 and ((img[..., 2] > 180) & (img[..., 0] < 100)).sum() > 20     # červeně


def test_horni_index_a_hranice():
    m = {"scale_den": 50, "sheet": {"w": 10000, "h": 7000, "px": [100, 70]},
         "walls": {"brick": [[[0, 0], [5000, 0], [5000, 300], [0, 300]]]},
         "dims": [{"type": "linear", "angle": 0, "p1": [0, 800], "p2": [3150, 800], "base": [0, 800], "text": "31⁵", "value": 315}],
         "texts": [{"text": "Plocha 12 m² – „sklep“ ±0,000 Ř", "p": [2000, 2000], "h": 175, "rot": 30}],
         "drawing": {"title": "Řez A–A"}}
    m = mdl.from_dict({"format": mdl.FORMAT, "version": 1, **m})
    r = pdfout.render(m, "t", dpi=60)
    _check_pdf(r["pdf"])
    txt = _pdf_text(r["pdf"])
    assert "31⁵" in txt and "m²" in txt and "„sklep“" in txt and "Řez A–A" in txt
    assert r["info"]["format"] == "A4"


def test_api_export_pdf_a_balik():
    _setup()
    meta, b = api.c_export_pdf(name="vykres", dpi=80)
    files = {f["role"]: b[f["offset"]:f["offset"] + f["size"]] for f in meta["files"]}
    assert files["pdf"].startswith(b"%PDF") and files["png"][:4] == b"\x89PNG"
    meta, b = api.c_export_package(name="vykres", image="jpg_small", pack="zip", pdf=True)
    roles = {f["role"]: f for f in meta["files"]}
    assert "pdf" in roles and roles["pdf"]["name"] == "vykres.pdf"
    z = zipfile.ZipFile(io.BytesIO(b[roles["zip"]["offset"]:roles["zip"]["offset"] + roles["zip"]["size"]]))
    assert z.testzip() is None and "vykres.pdf" in z.namelist()
    _check_pdf(z.read("vykres.pdf"))
    meta, _ = api.c_export_package(name="vykres", image="none", pack="files")
    assert "pdf" not in {f["role"] for f in meta["files"]}           # bez volby se PDF nepřikládá
    meta, _ = api.c_export_package(name="vykres", image="none", pack="files", pdf=True)
    assert "vykres.pdf" in meta["share"]                              # PDF jde i do sdílení e-mailem


def draw_file(path, out_base):
    m = mdl.loads(open(path, encoding="utf-8").read())
    t = time.time()
    r = pdfout.render(m, os.path.splitext(os.path.basename(path))[0], dpi=150)
    _check_pdf(r["pdf"])
    open(out_base + ".pdf", "wb").write(r["pdf"])
    open(out_base + ".png", "wb").write(r["png"])
    print(f"{path}: {json.dumps(r['info'], ensure_ascii=False)} ({(time.time() - t) * 1000:.0f} ms) → {out_base}.pdf/.png")


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    bad = 0
    for fn in tests:
        try:
            fn()
            print(f"ok   {fn.__name__}")
        except AssertionError as e:
            bad += 1
            print(f"FAIL {fn.__name__}: {e}")
    if "summary" in _state:
        print(_state["summary"])
    if len(sys.argv) > 1:
        draw_file(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.path.join(OUT, "model"))
    print(f"{len(tests) - bad}/{len(tests)} prošlo")
    sys.exit(1 if bad else 0)
