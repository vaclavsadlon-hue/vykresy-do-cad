# Znalostní báze: čtení a překreslování českých stavebních projektů

Cíl: co je na papíře a na skenu, má být v AutoCADu **1:1, totožné a přesné**. Tato báze vysvětluje, *jak* výkres číst a *jak poznat*, že přečtené dává smysl. Je psaná vlastními slovy; zdroje jsou v [zdroje.md](zdroje.md). Normy ČSN nejsou obecně závazné a staré výkresy se od nich liší – **přednost má vždy konkrétní papír**, báze slouží k výkladu nejasností a ke kontrole.

| Soubor | Obsah | Kde se používá |
|---|---|---|
| [01_struktura-dokumentace.md](01_struktura-dokumentace.md) | složky dokumentace (vyhláška 499/2006 Sb., dnes 131/2024 Sb.), pořadí výkresů, razítko, číslování místností a výkresů | přehled listu, razítko |
| [02_slovnik-zkratek-a-znacek.md](02_slovnik-zkratek-a-znacek.md) | zkratky (NP, PP, ŽB, CP, CDm, Bpv, sv. v., …) a grafické značky | čtení textů, `material`, `symbols` |
| [03_koty-a-jednotky.md](03_koty-a-jednotky.md) | mm / cm / m, horní indexy, zápis otvorů `šířka` nad / `výška(parapet)` pod čarou, výšky, řetězce | `dimensions`, `levels`, `openings` |
| [04_srafy-a-materialy.md](04_srafy-a-materialy.md) | materiálové šrafy podle ČSN 01 3406 a starých zvyklostí | `hatch_regions`, `walls.material` |
| [05_projekcni-minimum.md](05_projekcni-minimum.md) | typické rozměry: zdi podle materiálu a doby, otvory, parapety, výšky podlaží, schodiště, moduly | kontrola věrohodnosti |
| [06_kontrolni-pravidla.md](06_kontrolni-pravidla.md) | co je nesmysl – pravidla a jejich napojení na kód | `py/vykresy/kontrola.py` |
| [07_typicke-chyby-cteni.md](07_typicke-chyby-cteni.md) | typické chyby čtení a jak je poznat | prompt, kontrola výstupu |
| [08_postup-cteni.md](08_postup-cteni.md) | postup čtení výkresu krok za krokem | prompt (POSTUP), ruční kontrola |
| [09_druhy-vykresu.md](09_druhy-vykresu.md) | co čekat na jednotlivých druzích výkresů (místo pro sloučení se `docs/knowhow/druhy-vykresu/pro-cteni.md`) | `drawing.type` |

## Napojení na appku
- **System prompt** (`js/ai.js`, konstanta `SYSTEM`): kompaktní výtah – oddíl *VĚCNÁ KONTROLA* a upřesněné *OTVORY / KÓTY*. Délka promptu se měří (viz zápis [20](../../vyvoj/2026-12-09_20_knowhow-cteni.md)).
- **Kontroly v kódu** (`py/vykresy/kontrola.py`, funkce `plausibility`): převod zápisu kóty na mm, tloušťky zdí, rozměry otvorů, parapety, schodiště (2h+b), výškové kóty, plochy a světlé výšky místností. Výsledek jde do upozornění v appce a do hladiny `KONTROLA` v DXF.
- Závazné obecné zadání zůstává v [`docs/pravidla-vykresu.md`](../../pravidla-vykresu.md); tato báze ho doplňuje o věcnou znalost.

## Údržba
- Nová zjištění z reálných výkresů (`testovaci-vykresy/`, necommitují se) zapisovat do [07](07_typicke-chyby-cteni.md) a, je-li to kontrolovatelné, do [06](06_kontrolni-pravidla.md) + test `tests/test_vecnost.py`.
- Do promptu přenášet jen to, co mění chování modelu; každá změna = změření tokenů.
