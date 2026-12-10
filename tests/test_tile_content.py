"""
Test vynechání prázdných výřezů (linework.tile_content) – úspora čtení Claudem bez ztráty přesnosti.

Kritéria:
  1. syntetický list a realistický list (slabá tužka ~30 %, skvrny, přehyb): žádný výřez, ve kterém je
     jakákoli kresba (inkoust z pravdy = tmavší než papír), se nesmí vynechat;
  2. čistý papír s rámečkem listu → všechny výřezy prázdné; rámeček + razítko → výřez s razítkem není prázdný;
  3. na prázdném papíře jedna malá slabá kóta (výška písma 2,5 mm, kontrast 15 %, 10 %) → výřez není prázdný;
  3b. samotné kritérium „pravdy“ (truth_ink): skvrna, přehyb a stín se nepočítají jako kresba, slabý tah tužky ano;
  4. syntetický list zmenšený do rohu (velké okraje) → prázdné výřezy se najdou (úspora), plné se nevynechají.

python tests/test_tile_content.py
"""
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "py"))
from vykresy.linework import tile_content, mm2px  # noqa: E402


def plan_tiles(W, H, dpi, cols=None, rows=None):
    """kopie AI.planTiles (js/ai.js) pro režim auto: ≈ 105 mm papíru na výřez, překryv ≥ 12 mm"""
    if cols is None:
        mmW, mmH = W / dpi * 25.4, H / dpi * 25.4
        cols = min(5, max(1, round(mmW / 105)))
        rows = min(5, max(1, round(mmH / 105)))
    tw, th = W / cols, H / rows
    ovx = max(0.12 * tw, 12 / 25.4 * dpi) if cols > 1 else 0
    ovy = max(0.12 * th, 12 / 25.4 * dpi) if rows > 1 else 0
    tiles = []
    for r in range(rows):
        for c in range(cols):
            x0, y0 = max(0, c * tw - ovx), max(0, r * th - ovy)
            x1, y1 = min(W, (c + 1) * tw + ovx), min(H, (r + 1) * th + ovy)
            tiles.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "r": r, "c": c})
    return tiles


_BG = {}


def truth_ink(gray, t, contrast=0.08, dpi=300.0):
    """pravda: počet pixelů TAHŮ (čáry, písmo) ve výřezu – tmavších než MÍSTNÍ papír o víc než `contrast`.

    Místní papír = morfologické uzavření s jádrem 3 mm: tenké tmavé tahy (≤ ~1,5 mm) zmizí, plošné skvrny,
    přehyby, stíny a zažloutnutí zůstanou → do pravdy se nepočítají (dřívější verze je počítala a hlásila
    falešně „ztracené“ výřezy, přestože v nich žádná kresba nebyla). Tečky menší než 0,5 mm se nepočítají
    (prach, zrno papíru – nejsou prvkem výkresu)."""
    key = (id(gray), gray.shape, float(dpi))
    if key not in _BG:
        k = max(5, int(mm2px(3.0, dpi)) | 1)
        bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(np.float32)
        ink = (gray.astype(np.float32) < bg * (1 - contrast)).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        mn = mm2px(0.5, dpi)
        keep = np.zeros(n, np.uint8)
        keep[1:] = (np.maximum(st[1:, cv2.CC_STAT_WIDTH], st[1:, cv2.CC_STAT_HEIGHT]) >= mn).astype(np.uint8)
        _BG.clear()
        _BG[key] = keep[lab]
    m = _BG[key]
    x0, y0, x1, y1 = int(t["x"]), int(t["y"]), int(t["x"] + t["w"]), int(t["y"] + t["h"])
    return int(m[y0:y1, x0:x1].sum())


def blank(W, H, paper=238, seed=0):
    rng = np.random.default_rng(seed)
    img = np.full((H, W), paper, np.float32) + rng.normal(0, 3, (H, W))
    return np.clip(img, 0, 255).astype(np.uint8)


def frame(img, dpi, ink=40):
    m = int(mm2px(10, dpi))
    th = max(2, int(mm2px(0.5, dpi)))
    H, W = img.shape
    cv2.rectangle(img, (m, m), (W - m, H - m), ink, th)
    return img


def text(img, s, x, y, dpi, h_mm=2.5, level=40):
    scale = mm2px(h_mm, dpi) / 22.0
    cv2.putText(img, s, (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, scale, int(level), max(1, int(round(scale * 2))), cv2.LINE_AA)
    return img


def main():
    rows, fails = [], []

    def ok(name, cond, detail=""):
        rows.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)

    dpi = 300.0
    # 1. syntetický a realistický list
    for name, path in [("syntetický list", "data/vykres_300dpi.png"), ("realistický list", "data/real/list_realny.jpg")]:
        img = cv2.imread(os.path.join(HERE, path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            ok(name, False, f"chybí {path} – spusťte make_synthetic.py / make_scan_data.py")
            continue
        H, W = img.shape
        d = dpi * W / (420 / 25.4 * 300)
        tiles = plan_tiles(W, H, d)
        res = tile_content(img, d, tiles)
        lost = [i for i, (t, r) in enumerate(zip(tiles, res)) if r["blobs"] == 0 and truth_ink(img, t, dpi=d) > 200]
        empty = [i for i, r in enumerate(res) if r["blobs"] == 0]
        ok(f"{name}: žádný výřez s kresbou se nevynechá", not lost, f"{len(tiles)} výřezů, prázdných {len(empty)}, ztracených {lost}")

    # 2. čistý papír s rámečkem / + razítko
    W, H = int(420 / 25.4 * dpi), int(297 / 25.4 * dpi)
    tiles = plan_tiles(W, H, dpi)
    img = frame(blank(W, H), dpi)
    res = tile_content(img, dpi, tiles)
    ok("čistý papír s rámečkem → všechny výřezy prázdné", all(r["blobs"] == 0 for r in res), f"neprázdné: {[i for i, r in enumerate(res) if r['blobs']]}")
    img2 = img.copy()
    x0, y0 = W - int(mm2px(10 + 180, dpi)), H - int(mm2px(10 + 40, dpi))
    cv2.rectangle(img2, (x0, y0), (W - int(mm2px(10, dpi)), H - int(mm2px(10, dpi))), 40, 4)
    text(img2, "STAVBA: RODINNY DUM", x0 + 30, y0 + 120, dpi, 4)
    res2 = tile_content(img2, dpi, tiles)
    ok("rámeček + razítko → výřez s razítkem není prázdný", res2[-1]["blobs"] > 0 and sum(r["blobs"] == 0 for r in res2) >= len(tiles) - 3,
       f"prázdných {sum(r['blobs'] == 0 for r in res2)} z {len(tiles)}")

    # 3. jedna malá slabá kóta na prázdném papíře (i u okraje listu v pásu rámečku)
    for contrast in (0.30, 0.15, 0.10, 0.08):
        for where, (x, y) in [("uprostřed", (W * 0.45, H * 0.5)), ("u okraje", (mm2px(14, dpi), H * 0.5))]:
            im = frame(blank(W, H, seed=3), dpi)
            lvl = 238 * (1 - contrast)
            text(im, "31", x, y, dpi, 2.5, lvl)
            res3 = tile_content(im, dpi, tiles)
            hit = [i for i, t in enumerate(tiles) if t["x"] <= x < t["x"] + t["w"] and t["y"] <= y < t["y"] + t["h"]]
            ok(f"kóta „31“ 2,5 mm, kontrast {int(contrast * 100)} %, {where} → výřezy s ní nejsou prázdné",
               all(res3[i]["blobs"] > 0 for i in hit), f"výřezy {hit}: blobs {[res3[i]['blobs'] for i in hit]}")

    # 3b. kontrola samotného kritéria: skvrna / přehyb / stín NENÍ kresba, slabý tah tužky ano
    im = blank(W, H, seed=7).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    im -= 60 * np.exp(-(((xx - W * 0.3) / mm2px(25, dpi)) ** 2 + ((yy - H * 0.4) / mm2px(18, dpi)) ** 2))    # skvrna −25 %
    im -= 12 * np.exp(-(((xx - W * 0.7) / mm2px(2.5, dpi)) ** 2))                                          # přehyb: úzký mělký (−5 %)
    im -= 35 * np.exp(-(((xx - W * 0.6) / mm2px(8, dpi)) ** 2))                                            # přehyb: široký hluboký (−15 %)
    # (úzký A hluboký pruh – pod ~3 mm a přes 8 % – je od čáry tužky nerozeznatelný; skutečný přehyb má ~2 %, viz make_scan_data.py)
    im -= 25 * (xx > W * 0.85)                                                                                 # stín u okraje
    im = np.clip(im, 0, 255).astype(np.uint8)
    stain = [truth_ink(im, t, dpi=dpi) for t in tiles]
    ok("kritérium: skvrna, přehyb ani stín se nepočítají jako kresba", max(stain) <= 200, f"max {max(stain)} px")
    im2 = im.copy()
    cv2.line(im2, (int(W * 0.3), int(H * 0.4)), (int(W * 0.3) + int(mm2px(60, dpi)), int(H * 0.4)), int(178 * 0.7), max(2, int(mm2px(0.3, dpi))))   # tužka 30 % přes skvrnu
    hit = [i for i, t in enumerate(tiles) if t["x"] <= W * 0.3 + 5 < t["x"] + t["w"] and t["y"] <= H * 0.4 < t["y"] + t["h"]]
    ok("kritérium: slabý tah tužky přes skvrnu se pozná jako kresba", all(truth_ink(im2, tiles[i], dpi=dpi) > 200 for i in hit),
       f"výřezy {hit}: {[truth_ink(im2, tiles[i], dpi=dpi) for i in hit]} px")
    syn0 = cv2.imread(os.path.join(HERE, "data/vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    if syn0 is not None:
        t0 = plan_tiles(syn0.shape[1], syn0.shape[0], dpi)
        r0 = tile_content(syn0, dpi, t0)
        miss = [i for i, (t, r) in enumerate(zip(t0, r0)) if r["blobs"] > 0 and truth_ink(syn0, t, dpi=dpi) <= 200]
        ok("kritérium: každý výřez syntetického listu, kde detektor vidí kresbu, ji má i v pravdě", not miss, f"rozpor {miss}")

    # 4. kresba jen v části listu → úspora
    syn = cv2.imread(os.path.join(HERE, "data/vykres_300dpi.png"), cv2.IMREAD_GRAYSCALE)
    if syn is not None:
        im = blank(W, H, seed=5)
        small = cv2.resize(syn, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
        sx, sy = int(mm2px(20, dpi)), int(mm2px(20, dpi))
        im[sy:sy + small.shape[0], sx:sx + small.shape[1]] = np.minimum(im[sy:sy + small.shape[0], sx:sx + small.shape[1]], small)
        res4 = tile_content(frame(im.copy(), dpi), dpi, tiles)                 # pravda bez rámečku, čte se s rámečkem
        lost = [i for i, (t, r) in enumerate(zip(tiles, res4)) if r["blobs"] == 0 and truth_ink(im, t, dpi=dpi) > 200]
        ne = sum(r["blobs"] == 0 for r in res4)
        ok("kresba v levé horní čtvrtině → prázdné výřezy nalezeny, žádný s kresbou nevynechán", ne >= 4 and not lost,
           f"prázdných {ne} z {len(tiles)}, ztracených {lost}")

    for n, c, d in rows:
        print(("OK    " if c else "CHYBA ") + n + (f" – {d}" if d else ""))
    print(f"\n{len(rows) - len(fails)}/{len(rows)} OK")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
