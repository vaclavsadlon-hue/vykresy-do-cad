"""
Vyrobí py/vykresy/pismo.py – obrysy znaků pro PDF k tisku a náhled PNG (pdfout.py), bez souboru písma v telefonu.

    python nastroje/vyrob_pismo.py [cesta/k/DejaVuSans.ttf]

Zdroj: DejaVu Sans (matplotlib ji přibaluje v mpl-data/fonts/ttf). Licence Bitstream Vera dovoluje úpravy a šíření,
upravené písmo se ale nesmí jmenovat „Bitstream“ ani „Vera“ → v appce se jmenuje „VykresySans“; text licence je v pismo.py.
Potřebuje fontTools (jen tady na PC, v appce ne). Znaky: ASCII, Latin-1, Latin Extended-A (čeština, slovenština, …),
horní indexy (31⁵, m²) a pár typografických znaků. Složené znaky (á = a + ´) se rozloží na obrysy.
"""
import base64
import json
import os
import sys
import zlib

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "py", "vykresy", "pismo.py")

CHARS = ([chr(c) for c in range(32, 127)] + [chr(c) for c in range(0xA0, 0x180)]
         + list("⁰⁴⁵⁶⁷⁸⁹–—‘’‚“”„…‰€−≈⌀•‹›∅△▽"))


def _default_font():
    import matplotlib
    return os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf", "DejaVuSans.ttf")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else _default_font()
    lic = os.path.join(os.path.dirname(path), "LICENSE_DEJAVU")
    f = TTFont(path)
    upm = f["head"].unitsPerEm
    k = 1000.0 / upm
    gs = f.getGlyphSet()
    cmap = f.getBestCmap()
    q = lambda v: int(round(v * k))  # noqa: E731
    glyphs = {}
    missing = []
    for ch in CHARS:
        gn = cmap.get(ord(ch))
        if gn is None:
            missing.append(ch)
            continue
        pen = DecomposingRecordingPen(gs)
        gs[gn].draw(pen)
        toks = []
        for op, args in pen.value:
            if op == "moveTo":
                toks += ["M", q(args[0][0]), q(args[0][1])]
            elif op == "lineTo":
                toks += ["L", q(args[0][0]), q(args[0][1])]
            elif op == "qCurveTo":
                # TrueType: více řídicích bodů za sebou = implicitní body na křivce uprostřed
                pts = list(args)
                if pts[-1] is None:            # uzavřená smyčka jen z řídicích bodů (vzácné) – přeskočit
                    continue
                offs, end = pts[:-1], pts[-1]
                for i, c in enumerate(offs):
                    e = end if i == len(offs) - 1 else ((c[0] + offs[i + 1][0]) / 2, (c[1] + offs[i + 1][1]) / 2)
                    toks += ["Q", q(c[0]), q(c[1]), q(e[0]), q(e[1])]
            elif op == "curveTo":
                toks += ["C"] + [q(v) for p in args for v in p]
            elif op in ("closePath", "endPath"):
                toks.append("Z")
        glyphs[ch] = [q(gs[gn].width), " ".join(str(t) for t in toks)]
    hb = f["hhea"]
    os2 = f["OS/2"]
    cap = getattr(os2, "sCapHeight", 0) or 0
    if not cap:                                     # starší OS/2 bez sCapHeight → výška písmene H
        from fontTools.pens.boundsPen import BoundsPen
        b = BoundsPen(gs)
        gs[cmap[ord("H")]].draw(b)
        cap = b.bounds[3]
    meta = {"name": "VykresySans", "upm": 1000, "cap": q(cap), "ascent": q(hb.ascent), "descent": q(hb.descent)}
    blob = base64.b64encode(zlib.compress(json.dumps({"meta": meta, "glyphs": glyphs}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)).decode("ascii")
    license_text = open(lic, encoding="utf-8").read() if os.path.exists(lic) else "(LICENSE_DEJAVU nenalezen)"
    lines = [
        '"""',
        "Obrysy znaků písma „VykresySans“ pro pdfout.py (PDF k tisku a náhled PNG). VYGENEROVÁNO – neupravovat ručně,",
        "vyrábí nastroje/vyrob_pismo.py z DejaVu Sans (souřadnice v 1/1000 velikosti, složené znaky rozložené).",
        "",
        "Písmo je odvozené z DejaVu Sans, a proto se podle licence jmenuje jinak. Licence DejaVu / Bitstream Vera:",
        "",
        license_text.replace('"""', "'''").rstrip(),
        '"""',
        "import base64",
        "import json",
        "import zlib",
        "",
        f"CHARS = {len(glyphs)}",
        "_DATA = (",
    ]
    for i in range(0, len(blob), 100):
        lines.append(f'    "{blob[i:i + 100]}"')
    lines += [
        ")",
        "_cache = {}",
        "",
        "",
        "def load():",
        '    """→ {"meta": {...}, "glyphs": {znak: [šířka, "M x y L x y Q cx cy x y C … Z"]}}"""',
        '    if "d" not in _cache:',
        '        _cache["d"] = json.loads(zlib.decompress(base64.b64decode("".join(_DATA))).decode("utf-8"))',
        '    return _cache["d"]',
        "",
    ]
    with open(OUT, "w", encoding="utf-8", newline="\n") as fo:
        fo.write("\n".join(lines))
    print(f"{OUT}: {len(glyphs)} znaků, {os.path.getsize(OUT) / 1000:.1f} kB, chybí: {''.join(missing) or '–'}")


if __name__ == "__main__":
    main()
