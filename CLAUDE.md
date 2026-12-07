# Digitalizace výkresů – pokyny pro Claude

Appka pro digitalizaci starých ručně kreslených stavebních výkresů (hlavně A3): sken telefonem → Claude přečte význam → Python jádro vyrovná geometrii podle kót → DXF pro AutoCAD (šrafy, kóty, vše z výkresu). Komunikace s uživatelem **česky**.

## Vývojové zápisy (povinné, automaticky)
Uživatel chce, aby se o veškeré práci automaticky vedly zápisy v Markdownu ve složce `docs/vyvoj/` (viz `docs/vyvoj/README.md`):
- Každá etapa nebo session má vlastní soubor `docs/vyvoj/RRRR-MM-DD_NN_tema.md` (NN = další pořadové číslo). Obsah: cíl, postup včetně slepých uliček, výsledné řešení (soubory, funkce), naměřené výsledky, příprava pro budoucí práci. Psát **průběžně**, ne až na konci.
- Rozhodnutí zapisovat do `docs/vyvoj/ROZHODNUTI.md`. Stav, otevřené problémy a jak navázat zapisovat do `docs/vyvoj/DALSI_PRACE.md`. Aktualizovat i tabulku v `docs/vyvoj/README.md`.
- Když běží víc sessions najednou, vedlejší session píše jen do svého zápisu a sdílené soubory slučuje hlavní session.

## Struktura
- `py/vykresy/` – Python jádro (běží v telefonu přes Pyodide 0.28.3; lokálně CPython 3.12): `scan.py`, `linework.py`, `reconstruct.py`, `dxfout.py`, `api.py`
- `tests/` – syntetický ruční výkres, simulace fotky a průjezdu, simulace výstupu AI, testy celého toku
- `index.html`, `js/`, `css/`, `manifest.webmanifest`, `sw.js` – mobilní PWA
- `NAVOD.md` – návod pro uživatele

## Zásady
- Verze knihoven držet shodné s Pyodide 0.28.3: opencv 4.11.0.86, numpy 2.2.5, ezdxf 1.4.5.
- Každý vygenerovaný DXF ověřit přes `ezdxf` (`doc.audit()` bez chyb) a vykreslit do PNG ke kontrole. AutoCAD na tomto PC není.
- Přesnost se ověřuje proti `tests/data/ground_truth.json`. Výsledky uvádět čísly.
