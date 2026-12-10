# Pro výstup DXF (`py/vykresy/dxfout.py`)

Co z druhů výkresů plyne pro hladiny, typy čar, šrafy a kótovací styl. Část je hotová v této session (malé bezpečné změny), zbytek je návrh pro session, která DXF upravuje (`autocad-kontrola`) nebo pro hlavní session.

## Hotovo (session knowhow-druhy, 2026-12-09)

| Změna | Proč |
|---|---|
| Hladina `OSY` má typ čáry `CENTER` místo `DASHDOT` | ČSN / ISO 128: osa je tenká čerchovaná čára **s dlouhými čárkami**. `DASHDOT` má krátké čárky a v AutoCADu vypadá jinak než papír. |
| Nové hladiny `REZY_ROVINY` (CENTER, 0,50), `TEREN` (0,50), `HRANICE_POZEMKU` (DIVIDE = čerchovaná se dvěma tečkami, 0,35), `STAV_BOURANE` (DASHED, oranžově žlutá 40), `STAV_NOVE` (červená 10, 0,50), `KROV`, `VYZTUZ` (0,50), `TZB_ZTI`, `TZB_UT`, `TZB_VZT`, `TZB_ELEKTRO`, `TZB_PLYN`, `SITE` | Druhy výkresů z [README](README.md) a pravidla bod 9. Hladiny jsou připravené, aby je mohlo začít plnit čtení (viz [pro-cteni.md](pro-cteni.md) C3, A1). Prázdné hladiny nevadí, jako dosud `SRAFA_PISEK` apod. |
| `lines.kind` od AI → hladina: `hidden_above` → `HRANY_NAD`, `section_line` → `REZY_ROVINY`, `terrain` → `TEREN`, `slab_diagonal` a `penetration_cross` → `OTVORY_PROSTUPY` | Dřív padalo vše kromě `hidden`, `axis` a `stairs` do `CARY_OSTATNI`. Typ a tloušťka čáry teď odpovídají významu (pravidla bod 5). |

Ověření: `tests/run_all.py` PASS 6/6, `doc.audit()` 0 chyb. Zkušební export se všemi druhy čar má audit 0 a byl vykreslen do PNG (každý `kind` ve správné hladině a typu čáry).

## Návrhy (neprovedeno, vyžadují změnu čtení nebo jádra)

### Hladiny a druhy
1. **Prefix hladin podle druhu výkresu** u TZB a sítí: plnit `TZB_*` podle `drawing.tzb_profese` a `lines.tzb_medium` (např. `TZB_ZTI` pro K / Dš / SV / TV). Podklad stavební části v TZB výkresu dát do běžných hladin s barvou 8 (šedá), aby instalace vynikly jako na papíře.
2. **Stavy u stavebních úprav**: entity s `kind: demolished` → `STAV_BOURANE`, `kind: new` → `STAV_NOVE`. HATCH bouraných ploch ve stejné hladině. Legenda stavů do `LEGENDA` (stávající / bourané / nové).
3. **Výztuž**: pruty do `VYZTUZ` (tlustá), řezy prutů jako vyplněné kroužky (DONUT) ve `VYZTUZ`, zápisy prutů do `OZNACENI`, výpis do `TABULKY`.
4. **Více obrazů na listu** (`views`): každé view jako blok nebo skupina s vlastním měřítkem textu a kót (DIMSCALE podle view). Detail 1:10 nesmí mít kóty o velikosti pro 1:100.

### Typy čar
5. Hladiny pro **čerchovanou se dvěma tečkami** (`DIVIDE`) jsou jen u `HRANICE_POZEMKU`. Starší výkresy ji používají i pro konstrukce nad rovinou řezu. Pokud legenda výkresu říká, přepnout typ čáry `HRANY_NAD` u konkrétního výkresu (ne globálně).
6. `$LTSCALE = S × 0,5` a `PSLTSCALE = 0` ověřit v AutoCADu: u 1:50 a 1:100 má čárkování na tisku délky čárek 3–6 mm a mezery 1–2 mm jako na papíře. AutoCAD na PC není, potřeba kontrola uživatelem nebo `autocad-kontrola`.

### Šrafy
7. **Barva / kolorování** (`hatch_regions.color`): nová HATCH s `SOLID` výplní v barvě podle papíru (červená 1, žlutá 2, šedá 8) **pod** čárovou šrafou, s průhledností. Jen když to čtení dodá.
8. Nové vzory k `HATCH_PATTERNS`: `wood_cross` (průřez: kříž úhlopříček → dvě úsečky v obdélníku průřezu, ne HATCH), `wood_long` (vlastní vzor vlnovek nebo `ANSI36`), `plaster` (`AR-SAND` jemně), `masonry_mixed` (vlastní nepravidelný vzor nebo `GRAVEL` hrubě + legenda), `fill_earth` (`EARTH` s jiným úhlem než rostlá zemina), `solid_black` (`SOLID` ve hladině zdi).
9. `HATCH["stone"] = ANSI33`. ČSN 01 3406 kreslí kamenné zdivo jinak než ANSI33 (záleží na legendě). Ponechat, dokud čtení nedodá změřenou šrafu (vektorová šrafa `_user_hatch` je 1:1 se skenem a má přednost).

### Kótování
10. **Kótovací styly podle druhu**:
    - `KOTY` (stavební, ARCHTICK) zůstává,
    - `KOTY_SIPKY` (šipky) pro konstrukční a strojírensky laděné výkresy (ocel, výztuž, detaily s poloměry), když papír má šipky,
    - `KOTY_TECKA` (tečka `DOT` / `DOTSMALL`) pro staré výkresy s tečkami jako hraničními značkami,
    - `KOTY_M` pro situace (`DIMLFAC` 0,001, `DIMDEC` 2, desetinná čárka `DIMDSEP = ","`).
11. **Desetinná čárka**: u kót v m a cm s desetinami nastavit `DIMDSEP = 44` (`,`). Dnes je `DIMDEC = 0` pro mm (bez problému), ale pro `m` (`DIMDEC = 2`) se vypíše tečka.
12. **Horní index půlcentimetrů** (`31⁵`): text kóty jako MTEXT se zápisem `31\H0.6x;\S5^;` nebo s Unicode `⁵` (font Arial ho má). Dnes se přenáší text kóty z papíru (override), je potřeba ověřit, že `⁵` přežije DXF R2013 a font `arial.ttf`.

### Kontrolní výstupy
13. Pro `not_to_scale` obrazy (schémata) přidat do `KONTROLA` popisek „schéma – bez měřítka, nevyrovnáno“, aby uživatel neměřil v AutoCADu.
14. Pro podélné profily dvě měřítka: kreslit v měřítku délek a výšky převýšit (blok se `yscale`) + poznámka v `KONTROLA`.
