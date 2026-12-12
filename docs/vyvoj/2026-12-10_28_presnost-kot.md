# 28 – Kóty přesně podle zápisu a popisky bez kolizí

Datum: 2026-12-10 až 12 · větev `claude/presnost-kot-ce5166` · vedlejší session (sdílené soubory slučuje hlavní session)

## Cíl
Hlavní session našla v DWG ze skutečného výkresu IMG_3255 dvě vady čistého výkresu:
1. **Kóty neukazují zapsané hodnoty.** Asociativní kóty měří geometrii, a ta měla po vyrovnání nejmenšími čtverci odchylky 0,1–7 mm. AutoCAD proto psal 9631, 1703, 4793, 10947, 2404, 851, 6779 místo 9630, 1700, 4790, 10945, 2400, 850, 6780. Projektant to nepřijme.
2. **Překrývající se popisy.** Výškové kóty +5,600, +5,830 a +5,960, kóty 60/170/230 u zdi a značky ST1 a F1 ležely přes sebe.

Kritérium: v DWG z `autocad/nakresli.py --kontrola` i v DXF se měřená hodnota každé kóty rovná zapsané, nebo je kóta označená jako rozpor. Ověřuje se skriptem. Na syntetice se nesmí zhoršit přesnost (`tests/run_all.py` 6/6).

## Postup (včetně slepých uliček)
1. **Kontrolní skript nejdřív** (`tests/kontrola_kot.py`). Přiřadí kóty v DXF/DWG ke kótám modelu podle směru, kótovací čáry a rozsahu. U DXF měří průmět definičních bodů, u DWG bere skupinu 42 (měření AutoCADu) přes nový `kontrola.dims_dwg`. Výchozí stav: **DXF 52 z 53 kót nesedí, DWG 43 z 53**.
2. **Přesné dorovnání v `solve_axis`** (`Reconstructor._exact_snap`). Po nejmenších čtvercích se přijaté kóty skládají do stromu (sjednocení s posunem, „weighted union-find“), od nejlépe sedících. Kóta, která uzavře smyčku s jiným součtem, je rozpor. Pak se stejným pravidlem přidají vazby kóta → hrana zdi/otvoru (`link`), sloučené body (`merge`) a nakonec jmenovité šířky otvorů z popisu. Zbylé stupně volnosti (poloha každé skupiny, body bez kót, převod ze skenu) se dopočítají nejmenšími čtverci ze stejných rovnic a zaokrouhlí na celé mm.
   - **Slepá ulička 1:** rozporná vazba kóta → hrana se nejdřív jen tiše vynechala. Rozpor se tím schoval a konec kóty mohl viset vedle zdi. Opraveno: ve smyčce se najde cesta stromem a rozpor nese jedna kóta ze smyčky; vazba s rozdílem > 15 mm je spíš špatně přiřazená a jen se vynechá.
   - **Slepá ulička 2:** rozpor nesla kóta s největší odchylkou nejmenších čtverců. Při zkoušce s podvrženou kótou 4790 → 4797 to padlo na 1955, protože vyrovnání rozdíl rozpočítá. Teď rozpor nese kóta, jejíž zapsaná hodnota se **nejvíc liší od délky v kresbě**: ruční kresba v měřítku je nezávislý svědek. Zkouška pak správně označí 4797.
   - Okno vlevo mělo 902 mm (ostění 2 mm nad lícem zdi, zářez v obrysu). Jmenovitá šířka 900 z popisu se proto po kótách přidá jako tvrdá vazba, když s ničím nekoliduje. Hran zdí bylo 58, teď 54 (zmizely 2mm zářezy).
3. **Celé mm i v absolutních souřadnicích.** `X(px) = fx(px) − fx(0)` dávalo neceločíselný počátek. `_whole_edges` upraví sklon prodloužení mřížky za krajní body tak, aby okraje listu padly na celé mm. `classify.py` (vlastní `fx(0)`) se tím nemusel měnit. Přesné polohy (`mm_exact`) jsou oddělené od rostoucí převodní tabulky (`mm` s +0,001 u shodných bodů).
4. **Rozpor místo rozpočítání.** Měkké nejisté místo ze zápisu 25 („kóty spolu nesouhlasí, rozdíl rozpočítaný“) je pryč. Místo něj je u každé rozporné kóty:
   - příznak `conflict: true` v modelu,
   - nejisté místo `rozpor_kota:…` (druh `dim_conflict`) s délkou podle ostatních kót,
   - varování s polohou, tedy kroužek v hladině KONTROLA v DXF a rámeček v KONTROLA v DWG,
   - v DXF i DWG text z papíru (rozporná kóta ukazuje zapsané číslo, ale měří jinou délku).

   Varování se zapisuje až po konečném řešení (v `run`), ne v každém pokusném `solve_axis`. Jinak by zůstalo i od varianty, kterou `_tiny_dims` zahodí.
5. **AutoCAD** (`vk_knihovna.lsp`, `z_appky.py`):
   - `vk:najdi` dává přednost vrcholu se **stejnou** souřadnicí podél kóty (do 0,01 mm). Vrchol do 3 mm vedle jen určí, kam vede pomocná čára; souřadnice kóty zůstane přesná.
   - `vk:kbod` uchopí `_end`/`_int` jen při přesné shodě (dřív do 0,5 mm). Kóta 360 se dřív chytala nepřesného rohu symbolu prostupu a měřila 359,919.
   - `z_appky`: tloušťka zdi podle skutečných líců, ne zaokrouhlená ani „zadaná“ (jinak se líce posunou o půl rozdílu). Otvor se nevystřeďuje na jmenovitou šířku, když jsou jeho ostění okótovaná. „<>“ (změřená hodnota) jen při shodě do 0,5 mm, u rozporu text z papíru.
6. **Popisky bez kolizí** (`py/vykresy/popisky.py`, čistý Python bez závislostí, sdílí ho `dxfout.py` i `autocad/vykresy_acad/generator.py`).
   - Pevné překážky: texty dlouhých kót, bubliny os, místnosti, obyčejné texty (a v DWG popisy otvorů).
   - Pohyblivé popisky se rozmisťují postupně. Každý zkusí výchozí místo, pak kandidáty po kružnicích (krok 0,5–1 mm papíru) a obsadí první volné:
     - texty krátkých kót: výchozí poloha podle řetězce, druhá strana, pod čarou, max. 3 mm,
     - popisy otvorů v DXF: jen podél nebo kolmo, max. 4 mm,
     - značky prvků a výškové kóty: max. 14 mm, s odkazovou čarou ke svému místu.
   - DXF: plán `plan_labels(model, S)` používají `_dims` (poloha textu), `_openings`, `_marks` a `_levels`. Zpráva exportu má nové `popisky_posunute` a `popisky_kolize`.
   - DWG: `Generator.plan_labels()` před kreslením. Texty krátkých kót se posunou `DIMTEDIT` (`vk:*poloha-textu*` → `vk:kota-text`). Výškové kóty jsou nově trojúhelník + čárka + text (jako blok v DXF, nový prvek modelu `vyskove`). Značky mají rámeček kruh nebo **obdélník** (dřív ST1 bez rámečku) a odkazovou čáru (`odkaz`).
   - Slepá ulička: seznam bodů pro `vk:*poloha-textu*` se v LISPu vyhodnotil jako volání funkce (`(list (x y) …)` → „chybná funkce: 1167.75“). Body musí být s apostrofem.

## Výsledné řešení (soubory)
- `py/vykresy/reconstruct.py`: `_exact_snap`, `_whole_edges`, `_map` (`kk_lo`/`kk_hi`), `mm_exact`, `axis_val`, příznak `conflict`, nejisté místo `rozpor_kota`, varování po `build_maps`; volba `exact_dims` (výchozí zapnuto)
- `py/vykresy/popisky.py` (nový): `text_box`, `Rozmisteni` (`prekazka`, `kandidati`, `umisti`, `odkaz`), `kolize`
- `py/vykresy/dxfout.py`: `plan_labels`, `_dim_chain_neighbors`, `_opening_label`, `_mark_box`; `_dims`/`_openings`/`_marks`/`_levels` s plánem
- `autocad/vykresy_acad/generator.py`: `plan_labels`, `_dim_segments`, `opening_label_box`, `mark_box`, `levels`; rámeček obdélník a odkazy značek
- `autocad/vykresy_acad/z_appky.py`: tloušťka podle líců, ostění okótovaných otvorů, `_dim_text`, `vyskove`, rámečky a odkazy značek
- `autocad/lisp/vk_knihovna.lsp`: `vk:najdi` (přesná shoda), `vk:kbod` (0,01 mm), `vk:kota-text`, vynechání hladin KOTY_VYSKOVE a OZNACENI z vrcholů
- `autocad/vykresy_acad/kontrola.py`: `dims_dwg` (body, měření 42, text, asociativita všech kót v DWG)
- `tests/kontrola_kot.py` (nový): kontrola kót DXF/DWG proti modelu (stav OK / ROZPOR / CHYBA / CHYBI)
- `docs/model-vykresu.md` (`conflict`), `docs/model-acad.md` (`vyskove`, rámečky, rozmístění, hledání počátků)
- verze:
  - `PY_VERSION 2026-12-12-presnost-kot` (+ `popisky.py` v `PY_FILES`)
  - `worker.js?v=19`, `pyrt.js?v=14`
  - `sw.js v22` (+ precache `popisky.py`)

## Výsledky
**IMG_3255** (ruční čtení `tests/data/real/`, výstupy jen ve scratchpadu, necommitují se):

| | před | po |
|---|---|---|
| DXF: kóty měřená = zapsaná (`kontrola_kot.py`) | **1/53** (52 CHYBA) | **53/53** |
| DWG (`nakresli.py --kontrola`): kóty měřená = zapsaná | **10/53** (43 CHYBA: 9631, 851, 6779, 1703, 4793, 10947, 2404 …) | **53/53** |
| kóty s geometrií ≠ napsané > 5 mm (`cistota`) | 5 | 0 |
| rozpory kót | 0 tvrdých, 1+1 měkký souhrn (rozpočítáno) | 0 (žádná smyčka kót s jiným součtem) |
| souřadnice zdí v celých mm | ne (např. 5255,41) | ano, všech 7 zdí a 5 otvorů |
| hrany obrysu zdí | 58 | 54 (bez 2mm zářezů u okna) |
| DWG asociativní kóty | 45/53 | 42/53 (kóty k nepřesným rohům symbolů/šikmých čar se nenaváží, ale měří přesně) |
| DWG šrafy asociativní, AUDIT | 4/4, 0 chyb | 4/4, 0 chyb |
| DXF audit, `test_real` | 0, PASS | 0, PASS |
| popisky v DXF | překryvy +5,600/+5,830 (2×), 230 přes DOB | 4 posunuté (DOB 6 mm s odkazem, výškové kóty 2–7 mm), zbývá 1 odhadovaný dotyk 0,2 mm (otočený text „1000“ × text kóty 1500(870), obojí pevné) |

Dřívější „měkké rozpory“ 900/907, 1150/1157, 2330/2324, 230/236 a 30/24 nebyly rozpory **mezi kótami**. Byly to rozdíly kót proti kresbě, které vyrovnání rozpočítalo. Kóty samy žádnou smyčku s jiným součtem netvoří, takže teď platí všechny přesně a geometrie se řídí kótami.

**Zkouška rozporu** (kopie čtení, kóta 4790 přepsaná na 4797): model označí `4797` jako `conflict`. Nejisté místo zní „podle nich je délka 4790 mm, napsáno 4797 mm (rozdíl −7 mm)“ a v KONTROLA je značka. `kontrola_kot.py`: DXF i DWG **OK 52, ROZPOR 1**, PASS. DWG ukazuje text 4797, měří 4790, v KONTROLA přibyly 2 entity.

**Syntetika `tests/run_all.py`: PASS 6/6** (před → po):

| zdroj σ | zdi mm | otvory mm | plochy % |
|---|---|---|---|
| dokonalý 0,3 | 10 → 10 | 34 → 34 | 0,25 → 0,25 |
| dokonalý 0,6 | 14 → 14 | 26 → 25 | 0,30 → 0,32 |
| foto 0,3 | 10 → 11 | 29 → 30 | 0,26 → 0,27 |
| foto 0,6 | 11 → 11 | 29 → 30 | 0,26 → 0,27 |
| průchod 0,3 | 18 → 18 | 30 → 30 | 0,36 → 0,36 |
| průchod 0,6 | 18 → 18 | 30 → 30 | 0,35 → 0,36 |

Kóta 345 je dál odhalená, žádná správná kóta neprávem vyřazená. Čistota 0/0/1 beze změny. Odchylky ±1 mm odpovídají zaokrouhlení na celé mm a tvrdému dodržení kót místo rozpočítání. Limity (30/40 mm, 3 %) drží.

Další testy:
- `tests/test_export_velke.py` 8/8
- `tests/test_tile_content.py` 16/16
- syntetický model AutoCADu (`autocad/priklady/synteticky_model.json`): kóty 20/20 asociativní, šrafy 2/2, AUDIT 0 (beze změny)

## Snímky
Syntetický příklad (zeď 230, řetězec 60/170 + 230, tři výškové kóty u sebe, ST1 a F1), DXF z `dxfout.export`:
- před: [`snimky/28_popisky_pred.png`](snimky/28_popisky_pred.png)
- po: [`snimky/28_popisky_po.png`](snimky/28_popisky_po.png)

Snímky skutečného výkresu (tisk DWG do PNG a PDF přes `kontrola.plot_png`/`plot_pdf`, před a po) jsou jen ve scratchpadu session (`pred/dwg.png`, `po/dwg.png`, `po/dwg.pdf`). Repo je veřejné. Na tisku „po“ jsou všechny řetězce se zapsanými čísly (9630, 1955/1500/1700/1000/4790, 10945, 2400 ×4, 850, 6780 …). Výškové kóty, 60/170/230 a ST1 (teď s rámečkem a odkazem) se nepřekrývají.

## Příprava pro další práci
- **Kóty k nepřesným prvkům:** kóta, jejíž konec leží na prvku umístěném jen podle kresby (symbol prostupu, úhlopříčka), měří přesně, ale v DWG není asociativní (42/53). Takové prvky (`symbols`, `lines`) by šlo přichytit k bodům mřížky.
- **Výběr rozporné kóty** ve smyčce stojí na shodě s kresbou. U přesně nakreslených výkresů s více chybnými kótami může označit jinou z nich, potvrzení v appce to dořeší. V textu nejistého místa by šlo vyjmenovat celou smyčku.
- **Popisky přes šrafu zdi:** zdi nejsou překážky (výškové kóty na zdi k ní patří). Kdyby vadilo, přidat obdélníky zdí jako slabší překážky.
- Odkazová čára posunuté výškové kóty může splývat s lícem zdi, když se posouvá svisle podél něj. Šlo by preferovat šikmé nebo vodorovné posuny.
- Do appky (UI Kontroly) se nová nejistá místa `rozpor_kota:*` dostanou samy. Staré potvrzené klíče `rozpor_mekky:*` se už negenerují.
