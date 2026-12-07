# Vývojové zápisy

Průběžný deník vývoje appky **Digitalizace výkresů** (ruční stavební výkres → telefon → Claude → AutoCAD):
jak se pracovalo, jaká byla řešení a slepé uličky, a příprava pro budoucí práci.

## Pravidla
- Každá etapa nebo session má vlastní zápis `RRRR-MM-DD_NN_tema.md` (NN = pořadí). Píše se průběžně, ne až na konci.
- Obsah zápisu je věcný technický changelog: cíl, změněné soubory a funkce, výsledky testů, co nefungovalo (krátce, s naměřeným důvodem), otevřené problémy a jak navázat. Nepíše se o myšlenkovém postupu modelu.
- [`ROZHODNUTI.md`](ROZHODNUTI.md): záznam rozhodnutí (kdo a proč).
- [`DALSI_PRACE.md`](DALSI_PRACE.md): živý stav, otevřené problémy, co čekáme od uživatele, jak spustit testy.
- Vedlejší sessions píšou jen do svého zápisu. Index, rozhodnutí a další práci slučuje hlavní session.

## Zápisy
| # | Datum | Téma | Stav |
|---|---|---|---|
| [01](2026-12-07_01_prvni-verze-desktop.md) | 2026-12-07 | První verze – desktopová webová appka (čisté JS, DXF R12) | nahrazeno |
| [02](2026-12-07_02_mobilni-architektura-a-jadro.md) | 2026-12-07 | Mobilní architektura (PWA + Pyodide) a Python jádro: sken, čáry, rekonstrukce podle kót, DXF se šrafami | hotovo, ladí se |
| [03](2026-12-07_03_presnost-jadra.md) | 2026-12-07 | Přesnost a robustnost jádra (session *presnost-jadra*) | cíl splněn (6/6 PASS), σ 1,0 nedokončeno |
| [04](2026-12-07_04_mobilni-pwa.md) | 2026-12-07 | Mobilní PWA: kamera, průjezd, Pyodide, Claude, export (session *mobilni-pwa*) | hotovo, čeká na test na telefonu |
| [05](2026-12-07_05_nasazeni-github-pages.md) | 2026-12-07 | Git a nasazení na GitHub Pages | nasazeno |
| [06](2026-12-07_06_oprava-schematu-ai.md) | 2026-12-07 | Oprava čtení Claudem (schéma příliš velké → šablona + kontrola) | nasazeno, čeká na test |
| [07](2026-12-07_07_oprava-sdileni-exportu.md) | 2026-12-07 | Oprava sdílení exportu (e-mail bez příloh) | nasazeno, čeká na test |

> Poznámka 2026-12-07: obě sessions zastavil bezpečnostní filtr API (`reasoning_extraction`) hned poté, co dostaly pokyn psát „co zkoušely a proč“. Zápisy se proto zadávají jen jako věcný changelog (soubory, výsledky, otevřené problémy).
