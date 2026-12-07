# 03 – Přesnost a robustnost jádra (session *presnost-jadra*)

**Datum:** 2026-12-07 · **Stav:** cíl splněn (6/6 PASS). Session přerušila chyba API při rozšiřování na σ 1,0 %.
*Zápis sestavila hlavní session z výsledků `tests/run_all.py` po přerušení session.*

## Změněné / nové soubory
- `py/vykresy/reconstruct.py`, `linework.py`, `dxfout.py`, `scan.py`: zpřesnění. Podrobný popis změn session nestihla zapsat; dohledat přes `git log -p` nebo diff proti zápisu [02](2026-12-07_02_mobilni-architektura-a-jadro.md).
- `tests/run_all.py`: spustí všechny varianty (zdroj × σ) a vypíše tabulku pass/fail.
- `tests/evaluate.py`: vyhodnocení modelu proti `ground_truth.json`.

## Výsledky (`python tests/run_all.py`, stav commitu `140adce`)
| Zdroj | σ AI | Zdi (max) | Otvory (max) | Plochy (max) | Kóta 345 odhalena | Audit DXF | Výsledek |
|---|---|---|---|---|---|---|---|
| dokonalý sken | 0,3 % | 10 mm | 32 mm | 0,25 % | ano | 0 chyb | PASS |
| dokonalý sken | 0,6 % | 10 mm | 32 mm | 0,25 % | ano | 0 chyb | PASS |
| fotka | 0,3 % | 10 mm | 29 mm | 0,26 % | ano | 0 chyb | PASS |
| fotka | 0,6 % | 10 mm | 29 mm | 0,26 % | ano | 0 chyb | PASS |
| průjezd | 0,3 % | 13 mm | 27 mm | 0,33 % | ano | 0 chyb | PASS |
| průjezd | 0,6 % | 13 mm | 27 mm | 0,33 % | ano | 0 chyb | PASS |

Pro srovnání před touto etapou: fotka σ 0,6 % měla zdi až 313 mm a plochy ±6 %, průjezd měl Y chybu až 143 mm.

## Otevřené problémy a jak navázat
1. Robustnost pro σ 1,0 % (zejména dveře). Session na tom pracovala, ale nedokončila.
2. Otvory mají max. chybu 27–32 mm, hranice testu je ~30 mm. Je tam malá rezerva.
3. Skvrny jasu ve složeném skenu (hlášeno ze session PWA).
4. Parametr průběhu v `scan.composite` místo obalování `_register_to_ref` v `api.py`.
5. Vše je ověřené jen na syntetickém výkresu. Potřeba skutečný sken a skutečné čtení Claudem.
