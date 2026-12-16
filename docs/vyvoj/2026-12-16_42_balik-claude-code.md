# 42 – Balík pro Claude Code (čtení výkresu na PC)

Datum: 2026-12-16 · větev `claude/balik-claude-code-51122c` · vedlejší session (sdílené soubory slučuje hlavní)

## Cíl
Čtení výkresu jde udělat i ve vlastním Claude Code na PC – bez API klíče v appce a bez placení přes API:
appka po naskenování stáhne **balík** (sken, výřezy, zadání), Claude Code podle něj výkres přečte a zapíše `cteni.json`,
ten se nahraje zpět do appky (běžná rekonstrukce, kontrola, export), nebo se zpracuje rovnou na PC skriptem
`nastroje/z_balicku.py` (DXF + model JSON + PDF, pak AutoCAD přes MCP).

## Návrh (rozhodnutí během práce)
1. **Jeden zdroj zadání = `js/ai.js` za běhu.** Appka při exportu pošle jádru hotové texty: `AI.SYSTEM` (obsahuje
   i šablonu JSON), `AI.SCHEMA`, `AI.PASSES` a zadání každé úlohy z `jobText` (stejná funkce, jakou dostává API).
   Výřezy počítá `AI.planTiles` + `AI.fitSide` (stejné překryvy, stejná delší strana obrázku, JPEG q88, vyčištěný).
   Nic se nekopíruje do druhého souboru, takže se zadání pro API a pro Claude Code nemůže rozjet.
   Slepá ulička: přesunout prompt do .json/.md souboru, který čte appka i Python – prompt v sobě skládá šablonu ze SCHEMA
   (JS), takže by se buď schéma duplikovalo, nebo by appka musela soubor při startu stahovat (offline PWA, cache).
2. **Výstup Claude Code po částech v px výřezu** (`cteni/prehled.json`, `cteni/v03_dims.json`, …) – přesně jako odpověď API.
   Sloučení dělá **`py/vykresy/cteni.py`** – věrný port `AI.normalize`, `AI.transform` a `AI.merge` (spojení zdí,
   kót, os, čar přes hranice výřezů, vlastnictví podle jádra) do čistého Pythonu (jen stdlib). Do balíku jde jako
   `sloucit.py`, takže Claude Code na PC nepotřebuje repo ani numpy. Schéma jde do balíku jako `zadani/schema.json` (z JS).
   Shoda portu s JS ověřena testem v prohlížeči (stejné části → JS merge vs Python merge).
3. **`cteni.json`** = obálka `{format: "vykresy-cteni", verze, sken_id, list_px, zdroj: "Claude Code na PC", ai: {…}}`,
   kde `ai` je přesně to, co appka ukládá jako `project.ai` (px skenu). Appka přijme i holý objekt `ai`.
4. **Otisk skenu** `sken_id` = sha256 pixelů listu v jádře (+ rozměr). Při importu jiný otisk → varování (ne blok);
   jiný rozměr v px → důraznější varování (souřadnice by neseděly).

## Postup
1. Průzkum `js/ai.js`: SYSTEM (19 120 znaků, obsahuje šablonu z SCHEMA), PASSES, `planTiles` (A3 → 4×3, překryv ≥ 12 mm),
   `fitSide` (≤ 2576 px a ≤ 4784 obrazových tokenů), `tile_jpeg` (vyčištěný výřez, JPEG q88), `jobText`, `merge`.
2. Port `normalize` / `transform` / `merge` (+ `mergeWalls`, `mergeSegs`, `mergeDims`, ořezy Sutherland–Hodgman a
   Liang–Barsky, `joinPolylines`) do `py/vykresy/cteni.py`. Pořadí přednosti a tolerance beze změny (tol = 1,2 % úhlopříčky).
3. `api.c_export_claude` (balík), `c_sheet_id` (otisk), `c_cteni_sloucit` (sloučení pro test shody).
4. Appka: `AI.ccSpec` (zadání pro balík), `AI.fromCteni` (kontrola cteni.json), tlačítka a import v `js/app.js`,
   zdroj verze `claude_code` v `js/historie.js`.
5. `nastroje/z_balicku.py` (PC), testy, CI, návod.

Slepé uličky a nálezy:
- **Chyba v `Historie.create`** (stará, dosud skrytá): `{ id: fields.id || newId(), …, ...fields }` – když volající pošle
  `id: undefined`, spread nové id přepíše → verze se neuloží („No key or key range specified“). Čtení přes API ani test
  id vždy měly, takže se to neprojevilo; import z Claude Code ano. Opraveno (id se dosadí až po spreadu).
- `nastroje/server.ps1` posílá texty s CRLF → test v prohlížeči porovnává `sloucit.py` s `cteni.py` po sjednocení konců řádků
  (v Pyodide se soubor čte s univerzálními konci řádků, do balíku jde LF).
- `python -I sloucit.py` na Windows ignoruje `PYTHONUTF8` → výpis do roury padal na cp1250. `sloucit.py` si stdout
  přepne na UTF-8 sám.
- Prvotní venv v temp byl rozbitý (vyčištěné soubory PIL/ezdxf); testy běžely v jiném venv se stejnými verzemi
  (opencv 4.11.0.86, numpy 2.2.5, ezdxf 1.4.5, matplotlib 3.11.2). Playwright lokálně není → test appky běžel v panelu
  prohlížeče (dev server `app`, `?cloud=fake`); v CI ho spouští `nastroje/ci_appka.py balik_cc`.
- Plochy místností vyšly z balíku hůř než ze simulace bez výřezů (1,67 % vs 0,27 %): sloučení (stejně jako `AI.merge`
  při čtení přes API) srovná zašuměné šikmé zdi a kóty simulace na vodorovné/svislé. Je to chování appky, ne chyba portu
  (shoda s JS ověřena na 0 px). Pod limitem run_all (3 %).

## Výsledné řešení
### Balík `název_claude-code.zip` (Export → „Balík pro Claude Code (čtení na PC)“, hned po naskenování, bez klíče)
| soubor | obsah |
|---|---|
| `CLAUDE.md`, `CTENI.md` | zásady a postup pro Claude Code: tabulka úloh (obrázek, zadání, výstup), poloha výřezů, know-how, cesta zpět |
| `sken.png` | vyčištěný list (`normalize`) v plném rozlišení |
| `sken_info.json` | `format: vykresy-balik-cc`, `sken_id`, w, h, dpi, paper_mm, zdroj, projekt, měřítko (je-li), verze appky, režim, prázdné výřezy |
| `prehled.jpg`, `vyrezy/vNN.jpg` | přehled a výřezy = stejné bajty jako `tile_jpeg` při čtení přes API (prázdné výřezy `tile_ink` se nevytvoří a jsou označené) |
| `zadani/system.md`, `schema.json` | `AI.SYSTEM`, `AI.SCHEMA` |
| `zadani/ulohy.json`, `zadani/*.txt` | úlohy podle `AI.plan` (režim z Nastavení: přehled + průchody + kontrola), text = `AI.jobText` se skutečným rozměrem obrázku; výřez: crop, scale, jádro |
| `knowhow/*.md` | `docs/knowhow/cteni/` (10 souborů; jsou i v `APP_FILES`, takže balík je úplný i offline) |
| `sloucit.py` | = `py/vykresy/cteni.py` (jen stdlib) → `cteni.json` |
| `cteni/` | sem Claude Code zapisuje výsledky úloh (`prehled.json`, `v01_all.json`, `v01_check.json`, …) |

Kontrola úplnosti v Claude Code: seznam nalezeného = vlastní soubory téhož výřezu (místo `foundList` ze sloučeného
výsledku, který appka posílá API) – zadání úlohy na ně odkazuje.

### `cteni.json`
`{format: "vykresy-cteni", verze: 1, sken_id, list_px: [W, H], dpi, projekt, zdroj: "Claude Code na PC", vytvoreno,
casti: {hotovo, celkem, chybi}, ai: {…}}` – `ai` = `project.ai` (px skenu, osy i jako čáry `_from_axes`).
Chybějící nebo chybná část → upozornění + její jádro v `unreadable` („nepřečteno: …“), stejně jako nedočtená část přes API.

### Import do appky (Kontrola → „Načíst čtení z Claude Code“)
`AI.fromCteni`: obálka nebo holý `project.ai`; `toResult` (stejná kontrola šablonou jako odpověď API), osy znovu jako čáry;
odmítne neplatný JSON, `sken_info.json`, nesloučené části, prázdné čtení a souřadnice mimo list (> 10 % bodů → nejsou v px
skenu). Otisk: jiný rozměr listu → „POZOR … souřadnice nebudou sedět“, jiný `sken_id` → varování; obojí jde potvrdit.
Pak verze historie `zdroj: claude_code` („Claude Code na PC“, zapíše ji do cloudu historie sama), `project.usage.model =
"Claude Code na PC"`, běžná rekonstrukce, kontrola nejistých míst a export.

### PC: `python nastroje/z_balicku.py balik.zip|složka cteni.json|- vystup/ [--styl styl.json] [--bez-pdf] [--bez-vektorizace]`
set_sheet ze `sken.png` → `cteni.priprav_ai` + `kontrola_ai` → `c_reconstruct` → `c_export_package` (DXF, sken PNG + .scr,
PDF, protokol, model JSON, README) → audit ezdxf + náhled DXF do PNG → `název_souhrn.json`. Návratový kód 2 = chyby auditu.

## Naměřené výsledky (2026-12-16, syntetická fotka A3, 3791×2681 px, 229 DPI)
**`tests/test_balik_cc.py` – 25/25 OK, 19 s:**
- balík 6,55 MB, 58 souborů, export 1,9 s; 12 výřezů (prázdných 0), 25 úloh (přehled + 12× vše + 12× kontrola);
  výřezy ≈ 1061–1176 × 1002 px, přehled v limitech API.
- `sloucit.py` (samostatně, `python -I`) 0,4 s: zdí 7/7, kót 20/20 (bez „?“, kóty useknuté hranicí výřezu se spojily),
  textů 13/13, otvorů 9/9, místností 4/4, měřítko 1:100 a jednotky cm z přehledu.
- přesnost proti ground_truth.json (z cteni.json): **zdi max 11,0 mm, otvory max 30,0 mm, plochy max 1,67 %, kóta 345
  odhalena, 0 neprávem vyřazených, 0 nepřiřazených** (bez dělení na výřezy: 11,0 / 30,0 / 0,27 %).
- `z_balicku.py` 10,6 s: DXF 2847 entit, **audit 0 chyb, 0 oprav**, PDF, model JSON (vykresy-model v1), náhled DXF PNG;
  `--styl` (rozbalená složka, cteni.json z balíku) audit 0; chyby vstupu česky (souřadnice mimo list, sken_info místo
  cteni), jiný otisk = varování; chybějící + rozbitá část → upozornění a 2 oblasti „nepřečteno“.

**`nastroje/test_balik_cc.js` v appce (`?cloud=fake`) – 23/23 OK:**
- balík staženo bez čtení a bez klíče: 6,59 MB za 4,6 s; `system.md` = `AI.SYSTEM`, `schema.json` = `AI.SCHEMA`, výřezy =
  `planTiles` + `fitSide` (12, překryv 13 mm, strana 2400), 25 textů úloh = `AI.jobText`, obrázky = `tile_jpeg` (stejné bajty).
- **sloučení Python = `AI.merge`: max. rozdíl souřadnic 0 px**, stejné počty (zdí 7, kót 20, textů 5, šraf 14, izolací 2,
  os 2, čar 4), stejné texty kót, texty, drawing i warnings.
- import: verze #1 „claude_code“, měřítko 1:100, zdí 7, kót 20, 10 míst k potvrzení; DXF 158 kB, 463 entit, audit 0;
  projekt uložen; 5 chybných souborů → hláška „Čtení z Claude Code nejde načíst“, projekt beze změny; jiný otisk / rozměr
  → varování (Zrušit = beze změny, potvrzení = načte); holý `project.ai` se přijme.

**Skutečné čtení v Claude Code (ukázka, mimo git):** balík z `tests/data/vykres_300dpi.png` s jedním výřezem
(režim „vše najednou“) jsem přečetl sám jako Claude Code podle `CTENI.md` – ručně z obrázku `cteni/v01_all.json`
(zdí 7, otvorů 9, kót 27 včetně detailu 1:20, textů 17, místností 4, šraf 5, izolací 2, os 2). `sloucit.py` OK,
`z_balicku.py` 11,9 s: měřítko 1:100, místnosti 4/4, DXF 2958 entit, **audit 0 chyb / 0 oprav**. Proti ground_truth:
zdi max 18,0 mm, okna 0–3,5 mm, dveře 30 / 37,5 / 63,5 mm (poloha dveří jen z kresby, bez kóty), plochy max 1,14 %;
kóty detailu 1:20 (36, 156, 70) jádro označilo jako rozpor (správně – jiné měřítko), kóta 345 přečtena správně jako 315.

**Stávající testy (vše prošlo):** Python `run_all` PASS 6/6 (foto 0,3: zdi 11 mm, otvory 30 mm, plochy 0,27 %),
`test_export_velke` 8/8, `test_pdf` 6/6, `test_styl_kancelare`, `test_vystup_fakta`, `test_tile_content` 16/16,
`test_autocad_mcp`, `test_vecnost`; v prohlížeči (Browser pane, `nastroje/server.ps1`): historie 32/32, odolnost 63/63,
úspora 28/28, čtení 43/43, fewshot 21/21, spolehlivost 33/33. `ci_appka.py` (Playwright) lokálně neběžel – node ani
playwright tu nejsou; testy appky jsem pustil ručně v Browser pane se stejnými skripty.

## Příprava pro budoucí práci
- **Ověřit naostro** s Claude Code na skutečném výkresu (mimo git): kolik kontextu spotřebuje 25 úloh (12 výřezů ≈ 25
  obrázků po ~4,7 k tokenů) a zda je lepší svěřit výřezy podagentům (CTENI.md to doporučuje).
- Dočtení jen nejistých výřezů z appky (historie `focusRead`) pro Claude Code zatím není – balík vždy obsahuje všechny úlohy.
- `c_cteni_sloucit` umí sloučit části i v appce – appka by mohla přijmout i nesloučené části (`casti`) bez `sloucit.py`.
- Při změně `AI.merge` / `normalize` v `js/ai.js` je nutné upravit i `py/vykresy/cteni.py` – hlídá to test shody v CI
  (`ci_appka.py balik_cc`, krok 4).
