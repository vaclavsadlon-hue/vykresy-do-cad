"""
Stažení skenu hned po naskenování, bez čtení (zápis 46): příkaz jádra export_sken (PDF 1:1 + PNG s DPI).

python tests/test_sken_export.py          # testy + souhrn (velikost, čas), soubory do tests/data/out/sken_*
python -m pytest tests/test_sken_export.py

Ověřuje:
  - PDF má jednu stranu přesně o rozměru listu v mm (A3 na šířku, A4 na výšku, A1), obrázek přes celou stranu
    a jeho rozlišení v PDF (px / palce strany) = DPI skenu,
  - obrázek v PDF jde dekódovat a odpovídá vyčištěnému listu (bezztrátově přesně, JPEG s malou odchylkou),
  - PNG má DPI v souboru (pHYs) a stejné pixely; velký list (A1 7000×9900) dá JPEG s DPI (JFIF) a PDF do 7 MB,
  - tok z fotky (load_photo → rectify) bez čtení: DPI v PDF = DPI srovnaného listu,
  - bez listu česká chyba; pypdf (je-li nainstalované) PDF přečte a najde rozměr i obrázek.
"""
import io
import json
import os
import re
import struct
import sys
import time
import zlib

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))

from vykresy import api, balik  # noqa: E402
from vykresy.linework import normalize  # noqa: E402

D = os.path.join(HERE, "data")
OUT = os.path.join(D, "out")
PT = 72.0 / 25.4
_sum = []


def _files(meta, b):
    return {f["role"]: (f, b[f["offset"]:f["offset"] + f["size"]]) for f in meta["files"]}


def parse_pdf(pdf: bytes):
    """minimální čtení PDF skenu: struktura + xref, MediaBox v mm, obrázek (rozměr, filtr, data) → dekódovaný obrázek"""
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    xref = int(pdf.rsplit(b"startxref", 1)[1].split()[0])
    assert pdf[xref:xref + 4] == b"xref"
    n = int(pdf[xref:].split(b"\n")[1].split()[1])
    offs = [int(l.split()[0]) for l in pdf[xref:].split(b"\n")[3:2 + n]]
    for i, o in enumerate(offs, 1):
        assert pdf[o:].startswith(f"{i} 0 obj".encode()), f"xref objektu {i} nesedí"
    assert pdf.count(b"/Type /Page ") == 1 and b"/Count 1" in pdf, "PDF nemá právě jednu stranu"
    mb = [float(v) for v in re.search(rb"/MediaBox \[([^\]]+)\]", pdf).group(1).split()]
    page_mm = ((mb[2] - mb[0]) / PT, (mb[3] - mb[1]) / PT)
    m = re.search(rb"/Subtype /Image /Width (\d+) /Height (\d+) /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter (/\w+)(.*?)/Length (\d+) >>\nstream\n", pdf, re.S)
    assert m, "v PDF chybí šedý obrázek"
    w, h, filt, length = int(m.group(1)), int(m.group(2)), m.group(3).decode(), int(m.group(5))
    data = pdf[m.end():m.end() + length]
    assert pdf[m.end() + length:m.end() + length + 10] == b"\nendstream"
    if filt == "/DCTDecode":
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    else:
        assert filt == "/FlateDecode" and b"/Predictor 15" in m.group(4) and f"/Columns {w}".encode() in m.group(4)
        raw = zlib.decompress(data)                     # řádky PNG: bajt filtru + w pixelů → složit zpět jako PNG
        assert len(raw) == h * (w + 1)

        def chunk(t, body):
            return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + b"".join(chunk(b"IDAT", z[i:i + (1 << 20)]) for z in [zlib.compress(raw, 1)] for i in range(0, len(z), 1 << 20)) + chunk(b"IEND", b"")
        img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    assert img is not None and img.shape == (h, w), "obrázek v PDF nejde dekódovat"
    # obsah strany kreslí obrázek přes celou stranu
    cm = re.search(rb"stream\n", pdf[offs[3]:])
    content = zlib.decompress(pdf[offs[3] + cm.end():offs[4]].rsplit(b"\nendstream", 1)[0])
    assert re.fullmatch(rb"q ([\d.]+) 0 0 ([\d.]+) 0 0 cm /Im1 Do Q\n", content), content
    return {"page_mm": page_mm, "w": w, "h": h, "filter": filt, "img": img, "dpi": w / (page_mm[0] / 25.4), "dpi_y": h / (page_mm[1] / 25.4)}


def png_phys_dpi(png: bytes):
    p = 8
    while p < len(png):
        n = int.from_bytes(png[p:p + 4], "big")
        if png[p + 4:p + 8] == b"pHYs":
            x, y, u = struct.unpack(">IIB", png[p + 8:p + 17])
            assert u == 1 and zlib.crc32(png[p + 4:p + 17]) & 0xFFFFFFFF == int.from_bytes(png[p + 17:p + 21], "big")
            return x * 0.0254, y * 0.0254
        p += 12 + n
    return None


def jfif_dpi(jpg: bytes):
    assert jpg[2:4] == b"\xff\xe0" and jpg[6:11] == b"JFIF\x00"
    assert jpg[13] == 1, "hustota JFIF není v DPI"
    return int.from_bytes(jpg[14:16], "big"), int.from_bytes(jpg[16:18], "big")


def _sheet(img, dpi, paper_mm):
    api._set_sheet(img, dpi, paper_mm, "test")


def _synth():
    s = cv2.imread(os.path.join(D, "vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    assert s is not None, "chybí tests/data/vykres_300dpi.png – spusťte python tests/make_synthetic.py"
    return s


def test_a3_bezztratove():
    s = _synth()
    h, w = s.shape
    _sheet(s, 300.0, (420.0, 297.0))
    t = time.time()
    meta, b = api.c_export_sken(name="vykres", pdf_mode="bezztratove")
    ms = (time.time() - t) * 1000
    f = _files(meta, b)
    assert set(f) == {"pdf", "img"} and f["pdf"][0]["name"] == "vykres_sken.pdf" and f["pdf"][0]["type"] == "application/pdf"
    p = parse_pdf(f["pdf"][1])
    assert abs(p["page_mm"][0] - 420.0) < 0.01 and abs(p["page_mm"][1] - 297.0) < 0.01, p["page_mm"]
    assert (p["w"], p["h"]) == (w, h) and p["filter"] == "/FlateDecode"
    assert abs(p["dpi"] - 300.0) < 0.5 and abs(p["dpi_y"] - 300.0) < 0.5, (p["dpi"], p["dpi_y"])
    ref = normalize(s, 300.0)
    assert np.array_equal(p["img"], ref), "bezztrátový obrázek v PDF se liší od vyčištěného listu"
    fi, png = f["img"]
    assert fi["name"] == "vykres_sken.png" and fi["type"] == "image/png" and png[:4] == b"\x89PNG"
    dx, dy = png_phys_dpi(png)
    assert abs(dx - 300.0) < 0.05 and abs(dy - 300.0) < 0.05, (dx, dy)
    assert np.array_equal(cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE), ref)
    assert meta["info"]["dpi"] == 300.0 and meta["info"]["paper_mm"] == [420.0, 297.0]
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "sken_a3.pdf"), "wb").write(f["pdf"][1])
    _sum.append(f"A3 300 DPI bezztrátově: PDF {len(f['pdf'][1]) / 1e6:.2f} MB, PNG {len(png) / 1e6:.2f} MB, {ms:.0f} ms")


def test_a3_auto_a_jpg():
    s = _synth()
    _sheet(s, 300.0, (420.0, 297.0))
    ref = normalize(s, 300.0)
    meta, b = api.c_export_sken(name="vykres", png=False)
    f = _files(meta, b)
    assert set(f) == {"pdf"}
    pi = meta["info"]["pdf"]
    assert len(f["pdf"][1]) <= balik.SAFE_B, "auto: PDF má projít e-mailem všude"
    assert pi["auto_tried"][0]["fmt"] == "png"               # bezztrátově se zkouší první
    p = parse_pdf(f["pdf"][1])
    assert abs(p["page_mm"][0] - 420.0) < 0.01 and abs(p["page_mm"][1] - 297.0) < 0.01
    if pi["fmt"] == "jpg":
        assert p["filter"] == "/DCTDecode"
        if p["w"] == s.shape[1]:
            assert float(np.mean(np.abs(p["img"].astype(np.int16) - ref.astype(np.int16)))) < 3.0
    assert abs(p["dpi"] - pi["dpi"]) < 0.5
    meta, b = api.c_export_sken(name="vykres", png=False, pdf_mode="jpg")
    p = parse_pdf(_files(meta, b)["pdf"][1])
    assert p["filter"] == "/DCTDecode" and (p["w"], p["h"]) == (s.shape[1], s.shape[0]) and abs(p["dpi"] - 300.0) < 0.5
    err = float(np.mean(np.abs(p["img"].astype(np.int16) - ref.astype(np.int16))))
    assert err < 3.0, err
    meta, b = api.c_export_sken(name="vykres", pdf=False)
    assert set(_files(meta, b)) == {"img"}
    _sum.append(f"A3 auto: {pi['fmt']} {pi['dpi']} DPI, PDF {pi['bytes'] / 1e6:.2f} MB (zkoušeno {[(t['fmt'], round(t['bytes'] / 1e6, 2)) for t in pi['auto_tried']]}); "
                f"JPEG v PDF průměrná odchylka {err:.2f} úrovní šedi")


def test_a4_na_vysku():
    s = _synth()
    a4 = cv2.resize(s, (2480, 3508), interpolation=cv2.INTER_AREA)   # A4 na výšku 300 DPI
    _sheet(a4, 300.0, (210.0, 297.0))
    meta, b = api.c_export_sken(name="a4", png=False, pdf_mode="bezztratove")
    p = parse_pdf(_files(meta, b)["pdf"][1])
    assert abs(p["page_mm"][0] - 210.0) < 0.01 and abs(p["page_mm"][1] - 297.0) < 0.01, p["page_mm"]
    assert abs(p["dpi"] - 300.0) < 0.5 and abs(p["dpi_y"] - 300.0) < 0.5
    _sum.append(f"A4 na výšku: strana {p['page_mm'][0]:.2f}×{p['page_mm'][1]:.2f} mm, {p['dpi']:.2f} DPI")


def test_z_fotky_bez_cteni():
    """tok appky: fotka → load_photo → rectify (A3) → export_sken bez čtení; DPI v PDF = DPI srovnaného listu"""
    foto = cv2.imread(os.path.join(D, "foto.jpg"), cv2.IMREAD_GRAYSCALE)
    assert foto is not None, "chybí tests/data/foto.jpg – spusťte python tests/make_synthetic.py"
    h, w = foto.shape
    det = api.c_load_photo(np.ascontiguousarray(foto).tobytes(), w, h)
    assert det["found"]
    info = api.c_rectify(det["quad"], paper="A3")
    assert "model" not in api.S                                   # nic přečteno, žádný model
    meta, b = api.c_export_sken(name="foto")
    f = _files(meta, b)
    p = parse_pdf(f["pdf"][1])
    pm = info["paper_mm"]
    assert abs(p["page_mm"][0] - pm[0]) < 0.01 and abs(p["page_mm"][1] - pm[1]) < 0.01
    assert (p["w"], p["h"]) == (info["w"], info["h"]) or meta["info"]["pdf"]["fmt"] == "jpg"
    if (p["w"], p["h"]) == (info["w"], info["h"]):
        assert abs(p["dpi"] - info["dpi"]) < 0.5, (p["dpi"], info["dpi"])
    fi, im = f["img"]
    d = png_phys_dpi(im) if im[:4] == b"\x89PNG" else jfif_dpi(im)
    assert abs(d[0] - info["dpi"]) < 0.6, (d, info["dpi"])
    open(os.path.join(OUT, "sken_foto.pdf"), "wb").write(f["pdf"][1])
    _sum.append(f"z fotky: list {info['w']}×{info['h']} px, {info['dpi']:.1f} DPI, strana {p['page_mm'][0]:.1f}×{p['page_mm'][1]:.1f} mm, "
                f"PDF {meta['info']['pdf']['fmt']} {len(f['pdf'][1]) / 1e6:.2f} MB, {fi['name']} {len(im) / 1e6:.2f} MB")


def test_velky_list_a1():
    s = _synth()
    big = cv2.resize(s, (7000, 9900), interpolation=cv2.INTER_LINEAR)
    paper = (7000 / 300 * 25.4, 9900 / 300 * 25.4)
    _sheet(big, 300.0, paper)
    t = time.time()
    meta, b = api.c_export_sken(name="a1")
    sec = time.time() - t
    f = _files(meta, b)
    pi, ii = meta["info"]["pdf"], meta["info"]["img"]
    assert len(f["pdf"][1]) <= balik.SAFE_B, pi
    p = parse_pdf(f["pdf"][1])
    assert abs(p["page_mm"][0] - paper[0]) < 0.01 and abs(p["page_mm"][1] - paper[1]) < 0.01
    assert abs(p["dpi"] - pi["dpi"]) < 0.5
    fi, im = f["img"]
    if ii["fmt"] == "jpg":                                       # PNG by bylo nad 14 MB → JPEG v plném rozlišení s DPI
        assert ii["png_bytes"] > balik.MAX_B and fi["name"] == "a1_sken.jpg" and fi["type"] == "image/jpeg"
        assert jfif_dpi(im) == (300, 300)
        assert cv2.imdecode(np.frombuffer(im, np.uint8), cv2.IMREAD_GRAYSCALE).shape == (9900, 7000)
    else:
        assert len(im) <= balik.MAX_B
    assert sec < 30, f"velký list trval {sec:.1f} s"
    _sum.append(f"A1 7000×9900: PDF {pi['fmt']} {pi['dpi']} DPI {pi['bytes'] / 1e6:.2f} MB, obrázek {ii['fmt']} {ii['bytes'] / 1e6:.2f} MB"
                f"{' (PNG by mělo ' + format(ii['png_bytes'] / 1e6, '.1f') + ' MB)' if ii.get('png_bytes') else ''}, {sec:.1f} s")


def test_pomocne_funkce():
    img = np.full((40, 60), 255, np.uint8)
    cv2.line(img, (5, 5), (50, 30), 0, 2)
    ok, png = cv2.imencode(".png", img)
    png2 = balik.png_dpi(png.tobytes(), 254.0)
    assert abs(png_phys_dpi(png2)[0] - 254.0) < 0.05
    assert balik.png_dpi(png2, 100.0).count(b"pHYs") == 1         # starý pHYs se nahradí
    assert np.array_equal(cv2.imdecode(np.frombuffer(png2, np.uint8), 0), img)
    ok, jpg = cv2.imencode(".jpg", img)
    assert jfif_dpi(balik.jpeg_dpi(jpg.tobytes(), 229.3)) == (229, 229)
    try:
        balik.sken_soubory(img, 300, (5, 3), pdf_mode="nic")
        raise AssertionError("neznámá volba prošla")
    except ValueError:
        pass


def test_bez_listu():
    api.S.pop("sheet", None)
    try:
        api.c_export_sken()
        raise AssertionError("bez listu má být chyba")
    except ValueError as e:
        assert "naskenujte" in str(e)


def test_pypdf():
    try:
        import pypdf
    except ImportError:
        _sum.append("pypdf není nainstalované – kontrola jen vlastním čtením PDF")
        return
    s = _synth()
    _sheet(s, 300.0, (420.0, 297.0))
    for mode in ("bezztratove", "jpg"):
        meta, b = api.c_export_sken(name="vykres", png=False, pdf_mode=mode)
        r = pypdf.PdfReader(io.BytesIO(_files(meta, b)["pdf"][1]))
        assert len(r.pages) == 1
        pg = r.pages[0]
        assert abs(float(pg.mediabox.width) / PT - 420.0) < 0.01 and abs(float(pg.mediabox.height) / PT - 297.0) < 0.01
        ims = list(pg.images)
        assert len(ims) == 1
        im = ims[0].image
        assert im.size == (s.shape[1], s.shape[0]), im.size
    _sum.append(f"pypdf {pypdf.__version__}: PDF (bezztrátové i JPEG) přečteno, strana 420×297 mm, obrázek {s.shape[1]}×{s.shape[0]} px")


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
    for line in _sum:
        print("  ", line)
    print(f"{len(tests) - bad}/{len(tests)} prošlo")
    sys.exit(1 if bad else 0)
