# 11 – Sloučení tří větví a nasazení

**Datum:** 2026-12-08 · **Stav:** nasazeno na https://vaclavsadlon-hue.github.io/vykresy-do-cad/, čeká na test v telefonu

## Sloučené větve (do `main`, souhlas uživatele)
| Větev | Commity | Zápis |
|---|---|---|
| `claude/detailni-cteni-ai-ce0010` | 6fd4b78, 42b6b50, e6b6d86, 3f1694b | [09](2026-12-07_09_detailni-cteni-ai.md) |
| `claude/skenovani-presnost-f1d565` | 98f3fa1, 825fc92 | [10](2026-12-07_10_skenovani-presnost.md) |
| `claude/vektorizace-1-1-71e78a` | 29ff46c, ac37e63, ec8c58a | [08](2026-12-07_08_vektorizace-1-1.md) |

- Kolize jen v `sw.js` (`VERSION`). Vyřešeno novou verzí, `index.html` → `js/app.js?v=4`.
- **Oprava po sloučení (7ac09b5):** `js/worker.js` nenačítal nové moduly `vectorize.py`, `classify.py`, `kontrola.py` (seznam `PY_FILES`), takže vektorizace by na webu nefungovala. Doplněno do `PY_FILES` i do `APP_FILES` v `sw.js`, `PY_VERSION = '2026-12-08-slouceni'`, `VERSION = 'v6-2026-12-08-slouceni'`.

## Testy po sloučení
- `tests/run_all.py` (s `PYTHONUTF8=1`, jinak padá výpis na kódování). Předtím `python tests/make_scan_data.py`.
  | Zdroj | Zdi | Otvory | Plochy | Kóta 345 | Pokrytí kresby | Falešná kresba | Odchylka 95 % |
  |---|---|---|---|---|---|---|---|
  | dokonalý sken | 10 mm | 32 mm | 0,25 % | ano | 99,36 % | 0,91 % | 0,085 mm |
  | fotka | 10 mm | 29 mm | 0,26 % | ano | 99,35 % | 0,76 % | 0,111 mm |
  | průjezd | 14 mm | 25 mm | 0,32 % | ano | 98,90 % | 0,88 % | 0,085 mm |

  6/6 PASS. Vektorizace + třídění A3 300 DPI: 1,8–2,3 s (CPython), DXF 545 kB.
- `tests/test_real.py` na `testovaci-vykresy/IMG_3255.jpeg`:
  - srovnáno na 279 DPI,
  - 4 030 entit, z toho HATCH 49 (cihla, beton, zemina) a 45 úseků kót z kresby,
  - audit 0 chyb, pokrytí inkoustu 99,17 %, falešná kresba 1,22 %, odchylka 95 % 0,18 mm,
  - nezařazeno 446 entit.
  Vizuální srovnání v `tests/data/out/real_srovnani_*.png`.
- Prohlížeč (localhost, testovací režim): testovací fotka → rohy → čtení → rekonstrukce s vektorizací → Export.
  - DXF 1 392 entit, audit 0 chyb.
  - Sdílení předalo 3 soubory (DXF 524 kB, PNG, protokol).
  - Konzole bez chyb, tok trval 17 s.
- GitHub Pages: nové soubory (`classify.py`, `vectorize.py`, `kontrola.py`, `multishot.js`, `flow.js`, `diag.js`) vrací HTTP 200. Soubory z `testovaci-vykresy/` v gitu nejsou.

## Otevřené / jak navázat
1. Vektorizace: pravidla 3 (osa zdi uprostřed) a 8 (zdi/otvory) pro kresbu přímo ze skenu, velký prostup 360×1160 se zatím nerozpozná, 446 nezařazených entit na `IMG_3255`.
2. Detailní čtení Claudem: ověřit se skutečným API klíčem v telefonu (cena, čas, úplnost).
3. Skenování: ověřit na telefonu „Detailní sken z více fotek“ a průjezd s naváděním. Diagnostický protokol ze skutečného telefonu.
4. `tests/run_all.py` spouštět s `PYTHONUTF8=1` (nebo opravit dekódování výstupu podprocesů).
