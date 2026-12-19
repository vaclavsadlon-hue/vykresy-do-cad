"""Zpětné dekódování QR plateb z testu nastroje/test_platba_qr.html (zápis 44).

Důkaz, že vykreslený kód přečte čtečka: obrázek PNG se dekóduje přes OpenCV (cv2.QRCodeDetector,
stejná verze jako jádro) a text se porovná s řetězcem SPAYD. Kromě původního obrázku se zkouší
i zmenšený (jako vyfocený z displeje) a rozmazaný.

Použití:
  python nastroje/dekoduj_qr.py vysledek.json     # JSON s polem qr: [{nazev, spayd, png: 'data:image/png;base64,…'}]
                                                  # (TEST_VYSLEDEK nebo {"result": TEST_VYSLEDEK} z ci_appka.py)
Volá ho i nastroje/ci_appka.py u testu platba_qr.
"""
from __future__ import annotations

import base64
import json
import sys


def dekoduj(png: bytes) -> dict[str, str]:
    """{varianta: dekódovaný text} pro původní, zmenšený a rozmazaný obrázek"""
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError("obrázek nejde načíst")
    det = cv2.QRCodeDetector()
    var = {"puvodni": img}
    h, w = img.shape
    # zvětšený bez vyhlazení (obrázek na displeji), zmenšený a rozmazaný (fotka z dálky)
    var["zvetseny"] = cv2.resize(img, (w * 2, h * 2), interpolation=cv2.INTER_NEAREST)
    # 3/4: u nejmenšího testovaného modulu 4 px vyjde 3 px na modul (2/3 → 2,7 px už OpenCV nepřečte, zápis 44)
    var["zmenseny"] = cv2.resize(img, (max(60, w * 3 // 4), max(60, h * 3 // 4)), interpolation=cv2.INTER_AREA)
    var["rozmazany"] = cv2.GaussianBlur(var["zvetseny"], (5, 5), 1.2)
    out = {}
    for k, im in var.items():
        text, _, _ = det.detectAndDecode(im)
        out[k] = text
    return out


def over(qr: list[dict]) -> list[str]:
    """seznam chyb (prázdný = všechny kódy se přečetly a sedí se SPAYD)"""
    chyby = []
    for q in qr:
        png = base64.b64decode(q["png"].split(",", 1)[1])
        try:
            vysl = dekoduj(png)
        except Exception as e:  # noqa: BLE001
            chyby.append(f"QR {q['nazev']}: {e}")
            continue
        for var, text in vysl.items():
            if text != q["spayd"]:
                chyby.append(f"QR {q['nazev']} ({var}): přečteno {text!r}, čekáno {q['spayd']!r}")
    return chyby


def main(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data = data.get("result", data) or {}
    qr = data.get("qr") or []
    if not qr:
        print("V souboru nejsou žádné QR obrázky (pole qr).")
        return 1
    for q in qr:
        png = base64.b64decode(q["png"].split(",", 1)[1])
        vysl = dekoduj(png)
        stav = "OK   " if all(t == q["spayd"] for t in vysl.values()) else "CHYBA"
        print(f"{stav} {q['nazev']}: {len(png)} B, varianty {', '.join(k + ('=ok' if t == q['spayd'] else '=X') for k, t in vysl.items())}")
        print(f"      {vysl['puvodni']}")
    chyby = over(qr)
    for c in chyby:
        print(" -", c)
    print(f"PŘEČTENO {len(qr) - len({c.split(' ')[1] for c in chyby})}/{len(qr)} kódů")
    return 1 if chyby else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
