# 12 – Osa zdi, zdi a otvory z kresby: sloučení a nasazení

**Datum:** 2026-12-08 · **Stav:** nasazeno (commit f801469), zdi z kresby zatím rozpoznané jen částečně

## Co se sloučilo
- Větev `claude/vektorizace-1-1-71e78a`, commit d7aeced. Detaily jsou v [08](2026-12-07_08_vektorizace-1-1.md).
- Nový modul `py/vykresy/zdi.py`: zdi, otvory, prostupy ⊠, sloupy a osy přímo z kresby (pravidla 3 a 8). Osy se umisťují do středu zdí a rozpory jdou do KONTROLA.
- Modul je v `js/worker.js` (`PY_FILES`, `PY_VERSION = '2026-12-08-zdi-osy'`) i v `sw.js` (`VERSION = 'v7-2026-12-08-zdi-osy'`). Na Pages vrací HTTP 200.

## Výsledky
- `tests/run_all.py`: 6/6 PASS, nová metrika „osy od středu zdi“ 0,000 mm.
  - Otvory nalezené z kresby: 2–5 z 9 (dveře na syntetice se nenajdou).
  - Nezařazeno 2. Vektorizace + třídění trvá 2,4–2,9 s.
- `tests/test_real.py` na `IMG_3255.jpeg`:
  - DXF 4 111 entit, audit 0 chyb, pokrytí inkoustu 99,17 %,
  - zdi 14 (žádná kótovaná), prostupy 3 (včetně 360×1160), sloupy 6, označení 4,
  - osy 32, spárované se zdí nebo sloupem 8, odchylka od středu průměr 0,50 mm, max 1,16 mm, 3× „osa mimo střed“ v KONTROLA,
  - **nezařazeno 57 (předtím 446)**.
- Vizuální kontrola `tests/data/out/real_zdi_osy.png`:
  - prostupy sedí,
  - zdi se najdou po kusech: levá a pravá obvodová zeď a rohy chybí, celý pilíř se nenajde,
  - osy se párují se zdmi jen místy.
- Prohlížeč (testovací režim): DXF 1 397 entit, audit 0, sdílení 3 souborů, konzole bez chyb, 18 s.

## Otevřené / jak navázat
1. Zdi z kresby: spojit kusy do souvislých zdí, najít obvodové zdi a rohy (L a T napojení) a celé pilíře.
2. Spárovat víc os se zdmi (teď 8 z 32).
3. Tloušťky zdí z kót (teď 0 kótovaných).
4. Dveře na syntetickém výkresu: křídlo a oblouk.
