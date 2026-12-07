# 2026-12-07 / 10 – Přesnost a navádění skenování telefonem

Větev `claude/skenovani-presnost-f1d565`. Podnět uživatele (iPhone): pomalý průjezd telefonem nedává pokyny, „nechytá se“ výkresu, výsledný sken není dobrý. Jedna fotka list najde a srovná správně.

## Výchozí stav (měřeno před změnami)
`python tests/make_synthetic.py && python tests/test_scan.py` (syntetická data, kontrastní kresba):
- fotka: rohy < 1 px
- průjezd: z 36 snímků poloha nalezena jen u části, mnoho „Ztráta polohy“ / „Prázdný papír“; vybráno 8 detailů, pokrytí kresby 48 %, složeno 7/8, posun kresby 0,04–0,12 mm.

Realistická data (`tests/make_scan_data.py`: slabá tužka ~30 %, stín, zvlnění 0,6 mm, šum): původní tracker našel polohu jen u 11/70 snímků (přehled z videa), 23× chybně „Prázdný papír“ – detekce kresby a body ORB počítaly s kontrastní kresbou.

## Změny
- `py/vykresy/scan.py`: nová `normalize_contrast` (vyrovnání světla, práh šumu papíru, zesílení tužky; statistiky jen z papíru, ne ze stolu); `Tracker` používá normalizovaný obraz, rychlejší `_detect_grid` (jedna detekce + výběr po buňkách), `_match` s návratem na celý list, diagnostika (`n_kp`, `n_good`, `inliers`, `ms_prep`, `ms_match`, `why`), `should_capture(motion=)` přijímá rychlost z prohlížeče; `_register_to_ref` zkouší kandidáty (ORB s nápovědou / plánem → SIFT v oblasti → SIFT celý list), každý ověří korelací po ECC (`_refine_ecc` hrubě 1× + jemně 2×, snímek předem zmenšen INTER_AREA); `hint_from_rect`; `composite(progress=, max_px=)`, předem napasované snímky (`H_ref`), váhy uint8 (600 DPI by jinak bralo 280 MB).
- `py/vykresy/api.py`: `track(motion)`, nové `add_photo` (fotka části → hned napasovat, uložit max. 650 DPI), `remove_photo`, `composite(max_px, source)` bez obalování funkce.
- `js/flow.js` (nový): odhad posunu mezi snímky v JS (pyramida 48/96/192 px, SAD, subpixel) + gyroskop.
- `js/sweep.js`: rychlá smyčka (requestVideoFrameCallback/rAF) s pokyny podle priority (náklon > rychlost > světlo > poloha > pokrytí), hystereze, velká šipka k nepokryté části, minimapa s mrtvým výpočtem polohy; Python jen jeden požadavek najednou s nejnovějším snímkem; přehled přes `ImageCapture.takePhoto` nebo tlačítko „📷 Fotoaparát“ (`<input capture>`), po návratu se stream znovu spustí; simulovaná kamera nad `tests/data/real/list_realny.jpg`.
- `js/multishot.js` (nový): režim „Detailní sken z více fotek“ (přehled + části 3×2 pro A3, části bez kresby přeskočeny, okamžité lícování, opakování části, 300/400/600 DPI).
- `js/diag.js` (nový): diagnostický protokol (Nastavení → Diagnostika → Poslat protokol / Stáhnout; TXT souhrn + JSON).
- `index.html`, `css/style.css`, `js/app.js` (jen vazby skenování + `Sweep.prime()` pro povolení senzorů v klepnutí), `sw.js` VERSION v4, `js/worker.js` PY_VERSION.
- `tests/test_scan.py` přepsán (synt + realistická data, souhrnná tabulka), `tests/make_scan_data.py` nový.

## Výsledky (`python tests/test_scan.py`, realistická data, CPython 1 vlákno)
| režim | posun kresby medián / p90 / max | ostrost* | čas |
|---|---|---|---|
| Jedna fotka 12 Mpx | 0,11 / 0,15 / 0,26 mm | 35 % | 1,3 s |
| Průjezd, přehled z videa 1920×1080 | 0,08 / 0,18 / 6,7 mm | 6 % | 8 s |
| Průjezd, přehled fotkou 12 Mpx | 0,04 / 0,12 / 0,28 mm | 51 % | 15 s |
| Více fotek 400 DPI (5/6 částí) | 0,13 / 0,18 / 0,22 mm | 98 % | 21 s |
| Více fotek 600 DPI | 0,09 / 0,13 / 0,17 mm | 81 % | 24 s |
*ostrost proti ideálnímu listu – v poslední verzi testu se přepočítává na 300 DPI (čísla výše jsou ze starší metriky v cílovém DPI; znovu změřit).

Sledování: poloha správně 35/44 snímků s kresbou při přehledu fotkou (dříve 20/70 celkem), jen 14/44 při přehledu z videa → přehled z videa je hlavní příčina „nechytá se“. Lícování ~45–90 ms/snímek nativně.
Detektory (1600 px reference, 70 snímků): ORB+normalizace 36/49 ok 126 ms, SIFT 42/49 300 ms, AKAZE 16/49 → ORB pro sledování, SIFT jen pro fotky bez nápovědy.

## Nefungovalo
- Normalizace s ziskem podle 99,7 percentilu bez prahu šumu: prázdný papír dával „kresbu“ (content 0,6 všude).
- Maskování stolu podle jasu: v tmavém rohu se zahodil i papír (detail 5 nenapasován).
- Ostrost podle poměru Laplacián/gradient rozmazání pohybem 17 px skoro nerozliší (0,29 vs 0,36) → o uložení snímku rozhoduje hlavně rychlost z JS.

## Otevřené
- Neověřeno v prohlížeči: simulace průjezdu a více fotek (stránka se načte bez chyb v konzoli, interakce neproběhly), rychlost v Pyodide na telefonu.
- Části listu bez kresby (detail_2) se nenapasují – UI je přeskakuje podle mapy kresby.
- Absolutní přesnost více fotek omezuje přesnost rohů přehledu (~2 px) a zvlnění papíru.
