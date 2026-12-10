# 19 – Know-how: druhy stavebních výkresů

Session `knowhow-druhy`, větev `claude/knowhow-druhy-fcc0e9`. Vedlejší session: píše jen sem, sdílené soubory v `docs/vyvoj/` slučuje hlavní session.

## Cíl
Zmapovat běžné druhy stavebních projektů a výkresů (ASŘ, konstrukce, TZB, situace a katastr, sítě, bourací práce, pasporty, typové projekty 1950–1990). Popsat, jak se kreslí a na co si dát pozor při čtení, a promítnout to do pravidel, výstupu DXF a návrhu pro čtení.

## Postup
1. Prošel jsem `docs/pravidla-vykresu.md`, `py/vykresy/dxfout.py` a šablonu v `js/ai.js` (jen čtení, prompt jsem neměnil).
2. Rešerše na webu: přehledy norem na tzb-info (ČSN 01 3420, ČSN EN ISO 7519:2024, ČSN 01 3406:2015, ČSN 01 3450/3452/3454, ČSN 73 6005), skripta FAST VUT (Hlavsa – čáry, písmo, šrafy; BH02 – schodiště, okna), ČVUT FSv (zásady kreslení tvaru a výztuže, BOKO – ocel, plošné základy), FA ČVUT (krovy, situace), ČÚZK (značkový klíč KN), tzb-info (značky ÚT), Graphisoft (barvy stavů při rekonstrukci), portál veřejné správy (pasport), NPÚ (zaměření historických staveb).
3. Slepé uličky:
   - PDF skript se přes web-fetch nepodařilo přečíst jako text (komprimované proudy). Lokálně je převedl `pdftotext`. Skriptum Hlavsa potvrdilo skupiny čar 0,25 / 0,35, poměr 4:2:1, písmo min. 2,5 mm a šrafy jen v řezu s legendou hmot. Skriptum VŠB je strojírenské, nepoužito,
   - úplná tabulka šraf ČSN 01 3406 není volně dostupná (norma je placená). V pravidlech zůstávají typické vzory jako výklad a přednost má legenda výkresu,
   - barvy stávající / bourané / nové ani barvy sítí nejsou normou. Jde o zvyklost a je tak v textech označena,
   - ČSN EN ISO 7519:2024 je účinná od 10/2024, ČSN 01 3420:2004 je v katalogu stále vedena. Vztah nahrazení nebyl potvrzen, uvádím obě.
4. Před prvním během testů bylo nutné vygenerovat testovací data (`tests/make_synthetic.py`, `tests/make_scan_data.py`). V čistém worktree chybí, protože `tests/data/` je v `.gitignore`. Jinak `test_scan.py` spadne.

## Výsledek

### Nové soubory `docs/knowhow/druhy-vykresu/`
- `README.md`: přehled, rychlá tabulka druhů (měřítko, nosná informace, pasti), struktura dokumentace A–E, společné zdroje,
- `01-architektonicko-stavebni.md`: půdorys, základy, řez, pohled, krov a střecha, schodiště, detaily, výplně otvorů, tabulky místností,
- `02-stavebne-konstrukcni.md`: výkres tvaru, výztuž, sestava dílců, ocel, dřevo, statika,
- `03-tzb.md`: ZTI, ÚT, VZT, elektro, plyn,
- `04-situace-katastr-site.md`: situace C.1–C.3, katastr, zaměření, inženýrské sítě a podélné profily,
- `05-stavebni-upravy-demolice-pasport.md`: stávající / bourané / nové, bourací výkres, pasport a zaměření,
- `06-stare-projekty-1950-1990.md`: typové projekty, ruční kresba, cm s horním indexem, tloušťky zdí, staré materiály, třídy, jednotky a zkratky, plány před r. 1950 (vídeňské míry),
- `pro-cteni.md`: strukturovaný souhrn pro session `knowhow-cteni` (A druh výkresu a obrazy s měřítky, B jednotky a čísla, která nejsou kóty, C významy čar, D šrafy a kolorování, E texty, značky a tabulky, F pořadí čtení podle druhu, G kontroly),
- `pro-dxf.md`: hotové změny DXF a návrhy (hladiny, typy čar, šrafy, kótovací styly).

### Změny `docs/pravidla-vykresu.md` (mezery a rozpory)
1. **Zdroje**: přidány ČSN EN ISO 7519:2024, TZB normy, ČSN EN 60617, ČSN EN ISO 2553, poznámka o zrušení ČSN EN ISO 8560, vyhláška 499/2006 → 131/2024 Sb., odkaz na know-how.
2. **Bod 2 (jednotky)**: řádky pro rozteč `á`, průřezy `b/h`, profily a dimenze (`I 16`, `DN`, `Js`, palce), situace v m, staré jednotky (kp, kcal/h, vídeňské míry). U sklonů doplněny ‰ a stupně, s upozorněním `35 %` ≠ `35°`.
3. **Bod 4.3 (výškové kóty)**: Bpv × Jadran, staré kóty na 2 desetinná místa a ±0,00 po podlažích, podélné profily s rozdílným měřítkem.
4. **Bod 5 (čáry) – oprava rozporu**: rovina řezu byla uvedena u tenké čerchované. Správně je to **tlustá čerchovaná** (krátké úseky na koncích a v lomech + šipky). Doplněna čerchovaná se dvěma tečkami (hranice pozemku, ve starších výkresech hrany nad řezem), tlustá plná (terén, výztuž), skupiny čar podle měřítka a odstavec o významech čárkované čáry podle druhu výkresu.
5. **Bod 6 (šrafy)**: dřevo napříč a podél, omítka, lomové / smíšené zdivo, svahové čárky (nejsou materiál), začerněné zdi. Ruční šrafa jen u líce, kolorování, stavy stávající / bourané / nové.
6. **Bod 7**: levé / pravé dveře (ČSN EN 12519), trojúhelník otevírání oken, seznam čísel, která nejsou kóty.
7. **Bod 8**: nepravoúhlé tvary starých domů se nenarovnávají, když to říkají kóty.
8. **Bod 9**: nové hladiny v tabulce, OSY = CENTER.
9. **Bod 10**: rozšířený seznam druhů výkresů, více obrazů s různými měřítky na listu, schémata bez měřítka.

### Změny `py/vykresy/dxfout.py` (malé, bezpečné)
- hladina `OSY`: typ čáry `DASHDOT` → `CENTER` (osa s dlouhými čárkami podle ČSN / ISO 128),
- nové hladiny: `REZY_ROVINY`, `TEREN`, `HRANICE_POZEMKU` (DIVIDE), `STAV_BOURANE` (DASHED), `STAV_NOVE`, `KROV`, `VYZTUZ`, `TZB_ZTI`, `TZB_UT`, `TZB_VZT`, `TZB_ELEKTRO`, `TZB_PLYN`, `SITE`,
- `lines.kind` od AI → hladina: `hidden_above` → `HRANY_NAD`, `section_line` → `REZY_ROVINY`, `terrain` → `TEREN`, `slab_diagonal` a `penetration_cross` → `OTVORY_PROSTUPY` (dřív vše v `CARY_OSTATNI`).

## Naměřené výsledky
- `PYTHONUTF8=1 tests/run_all.py`: **PASS 6/6**. Zdi 10–18 mm, otvory 26–34 mm, plochy 0,25–0,36 %, pokrytí 98,9–99,3 %, falešná kresba 0,75–0,80 %, odchylka (95. percentil) 0,085–0,111 mm, audit DXF bez chyb.
- `tests/data/out/vystup.dxf`: `doc.audit()` **0 chyb**, 67 hladin, `OSY` = CENTER.
- Zkušební export se všemi `lines.kind` (scratchpad `test_hladiny.py`): audit 0, každá čára ve správné hladině a typu čáry, vykresleno do PNG a zkontrolováno.

## Příprava pro budoucí práci
- `knowhow-cteni` (nebo jeho nástupce): převzít `pro-cteni.md`, hlavně A1–A3 (druh výkresu, obrazy s měřítky, schémata a profily bez vyrovnání), B2 (čísla, která nejsou kóty), C1–C3 (významy čar, nové `lines.kind`) a D1 (barvy a kolorování). Nové `lines.kind` se v DXF automaticky dostanou do připravených hladin, jakmile se doplní mapování v `dxfout.py` (`lay_of`).
- Jádro (`reconstruct.py`): `not_to_scale` a dvojí měřítko profilů vyžadují nevyrovnávat danou část. Pasporty: nenarovnávat nepravoúhlé tvary podle kót. Návrh kontrol je v `pro-cteni.md` G.
- DXF (`autocad-kontrola` nebo hlavní session): návrhy 1–14 v `pro-dxf.md`. Nejvíc pomůže desetinná čárka `DIMDSEP` u kót v m, kótovací styly se šipkou a tečkou a ověření `LTSCALE` v AutoCADu.
- Možný konflikt při slučování: `dxfout.py` (seznam `LAYERS`, `lay_of`) a `pravidla-vykresu.md` mohou měnit i jiné sessions. Změny jsou malé a lokální.
