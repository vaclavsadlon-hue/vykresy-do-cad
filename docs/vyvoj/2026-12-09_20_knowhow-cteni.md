# 20 – Znalostní báze pro čtení českých stavebních výkresů

Datum: 2026-12-09 · větev `claude/knowhow-cteni-5a361c` · vedlejší session (sdílené soubory v `docs/vyvoj/` neupravuje)

## Cíl
Aby Claude při čtení výkresu nejen přepisoval, ale i *rozuměl* tomu, co čte, a appka uměla poznat nesmysly: co je na papíře, má být v AutoCADu 1:1. Znalostní báze v `docs/knowhow/cteni/`, kompaktní výtah do system promptu (`js/ai.js`) a kontroly věrohodnosti v kódu (`py/vykresy/kontrola.py`).

## Postup (průběžně)
1. Průzkum stávajícího stavu: `docs/pravidla-vykresu.md` už pokrývá kótování, čáry, šrafy a hladiny DXF. System prompt (`AI.SYSTEM`) už má jednotky, osy, zdi, otvory, kóty, šrafy. **Chybělo:** věcná znalost (co je normální rozměr), konvence zápisu otvorů `šířka nad čarou / výška(parapet) pod čarou`, struktura dokumentace, kontroly věrohodnosti mimo součty řetězců.
2. Sběr podkladů (web): výukové materiály FAST VUT (čáry, šrafy, modulová koordinace, návrh schodiště), FSV ČVUT, FA ČVUT, MU; vyhláška 499/2006 Sb. (nahrazena 131/2024 Sb.); Bpv. **Slepá ulička:** stahování PDF přes web-fetch vrátilo binární data; vyřešeno lokálním `pdftotext` na uložené kopie (jen do scratchpadu, nic necommitováno).
3. Nejdůležitější nález pro čtení: v půdorysu se u otvoru píše **nad kótovací čáru šířka otvoru a pod ni výška otvoru, v závorce výška parapetu** (např. `1750(850)` → výška 1750, parapet 850, nadpraží 2600). Dosavadní prompt bral závorku jako „druhou variantu“ a spodní číslo jako možnou délkovou kótu → riziko vložení falešné kóty do řetězce.

4. **Pozor na rozpor s reálným výkresem:** na skutečném výkresu tvaru stropu (zápis 09) jsou `1500(870)` a `750(1620)` *skutečné dvojí kóty* na úseku mezi hraničními značkami. Pravidlo proto platí jen pro údaj **pod čarou u otvoru v půdorysu**; dvojí kóta na úseku zůstává kótou (prompt i kontrola to rozlišují, kontrola `vec_dim_opening_height` běží jen u `drawing.type = pudorys` a jen jako „info“).
5. Znalostní báze (10 souborů) – viz níže. Psáno vlastními slovy, zdroje v `zdroje.md`, žádné cizí obrázky ani tabulky.
6. Prompt: nejdřív oddíl VĚCNÁ KONTROLA + otvory/kóty (+1 932 znaků). Mezitím session `knowhow-druhy` dokončila `docs/knowhow/druhy-vykresu/pro-cteni.md` (v její větvi, necommitnuto) → převzaty body řešitelné jen promptem (B1, B2, D3, E1, část C1), další +557 znaků. Body vyžadující změnu schématu nepřevzaty (viz `09_druhy-vykresu.md`).
7. Kontroly věrohodnosti v `kontrola.py` + test `tests/test_vecnost.py`. Ladění: tloušťka 273 mm vyšla jako „typická“ (270 v řadě ±6 mm) → test přepnut na 213 mm.

## Výsledné řešení
### Znalostní báze `docs/knowhow/cteni/`
| Soubor | Obsah |
|---|---|
| `README.md` | přehled, napojení na appku, údržba |
| `01_struktura-dokumentace.md` | části A–E a D.1.1–D.1.4 (499/2006 → 131/2024 Sb.), čísla výkresů, razítko, tabulka změn, číslování místností, podlaží („1. patro“ = 2NP) |
| `02_slovnik-zkratek-a-znacek.md` | zkratky (podlaží, výšky, materiály CP/CDm/MVC/B 250/10 216…), značky prvků v kroužcích, grafické značky |
| `03_koty-a-jednotky.md` | určení jednotky z více vodítek, horní index, zápis otvorů, dvojí kóty, řetězce, výšky |
| `04_srafy-a-materialy.md` | prázdná šrafa převládajícího materiálu, rozlišení podobných vzorů, stavební úpravy |
| `05_projekcni-minimum.md` | tloušťky zdí podle materiálu a doby, otvory, parapety, nadpraží, KV, schodiště (2h+b), moduly, plochy místností |
| `06_kontrolni-pravidla.md` | tabulka kontrol a jejich kódů v `kontrola.py` |
| `07_typicke-chyby-cteni.md` | 18 typických chyb, jak se projeví a jak je poznat |
| `08_postup-cteni.md` | 14 kroků čtení |
| `09_druhy-vykresu.md` | druhy výkresů + stav převzetí `pro-cteni.md` |
| `zdroje.md` | zdroje a co zbývá ověřit |

Navíc jedna věta v `docs/pravidla-vykresu.md` (řádek Otvory) o zápisu `výška(parapet)` pod čarou.

### System prompt (`js/ai.js`, `SYSTEM` a `PASSES.dims.focus`)
- JEDNOTKY: více vodítek (tloušťky zdí v mm i cm, horní index), staré míry před 1950.
- ZDI: bourané konstrukce do `walls` nedávat; šrafa pásem u líce = celá zeď.
- OTVORY: nad čarou šířka (kóta), pod čarou `výška(parapet)` → `height_mm` + `note`, ne do `dimensions`.
- KÓTY: dvojí hodnota na úseku = kóta, pod čarou u otvoru ne; čísla, která nejsou kótou (průřezy, profily, výztuž, DN…); u opravy platí nová hodnota.
- Nový oddíl **VĚCNÁ KONTROLA**: typické zdi, otvory, parapety, výšky, schodiště, plochy, číslování místností, řetězce, modul 125; co dělat při nesmyslu (přečíst znovu, typické záměny číslic, jinak doslova + confidence low + warnings).
- Průchod kót (`PASSES.dims.focus`): stejné rozlišení dvojí kóty × údaje otvoru.

### Kontroly věrohodnosti (`py/vykresy/kontrola.py`)
`check()` nově volá `plausibility(model, ai)`; výsledky jdou do `model["warnings"]` → seznam upozornění v appce, protokol a hladina `KONTROLA` v DXF. Nic se neopravuje. Kódy: `vec_dim_convert`, `vec_dim_unit`, `vec_dim_sheet`, `vec_dim_opening_height` (info), `vec_wall_thickness`, `vec_wall_atypical` (info, souhrnně), `vec_wall_scale`, `vec_open_size`, `vec_open_swap`, `vec_open_sill`, `vec_stair`, `vec_level_value`, `vec_room`, `vec_room_floor` (info). Víc než 8 upozornění téhož druhu se shrne. Pomocná funkce `dim_text_mm(text, unit)` převádí zápis kóty na mm (mm / cm s horním indexem / m s čárkou). Poloha značky: px listu × `mm_per_px` (přibližná, stačí pro značku).

### Verze
`sw.js` VERSION `v13-2026-12-09-knowhow-cteni`; `js/worker.js` PY_VERSION `2026-12-09-knowhow-cteni`; `index.html` `ai.js?v=7`, `pyrt.js?v=7`; `js/pyrt.js` `worker.js?v=12`.

## Naměřené výsledky
### Tokeny system promptu (vzorec z `js/ai.js`: tokeny ≈ znaky / 3)
| | znaky bez šablony | šablona JSON | celkem znaků | tokeny (vzorec) |
|---|---|---|---|---|
| před (main 038f9aa) | 13 051 | 3 580 | 16 631 | 5 544 |
| po | 15 540 | 3 580 | 19 120 | 6 373 |
| rozdíl | +2 489 | 0 | +2 489 (+15 %) | **+829** |

Dopad na cenu (Opus 5.5, A3 „důkladné“ = 25 požadavků: 1 zápis do cache 1,25 × $4/M, 24 čtení × $0,2/M): +829 × (5 + 4,8) / 1e6 ≈ **+$0,008 na výkres** (≈ 0,2 Kč). Odhad v appce: vstup 263 → 268 tis. tokenů, cena beze změny ≈ $5,4. Skutečný počet tokenů (čeština se tokenizuje hůř než 3 znaky/token) jde ověřit přes `messages.count_tokens` s klíčem uživatele – klíč v této session nebyl, ostré API se nevolalo, nic se neplatilo.

### Testy
| Test | Výsledek |
|---|---|
| `tests/run_all.py` (PYTHONUTF8=1, venv) | **PASS 6/6** (před tím nutné `tests/make_scan_data.py` – v čistém worktree chyběla data) |
| `tests/test_vecnost.py` (nový) | **36/36** – každé pravidlo: případ s upozorněním + běžný případ bez falešného poplachu; výstup `fake_ai.py` (kóty v cm) bez jediného „warn“ |
| `nastroje/test_cteni.html` | **42/42** |
| `nastroje/test_uspora.html` | **28/28** |
| `nastroje/test_odolnost.html` | **29/29** (ukládání částí, navázání, oprava JSON beze změny) |

Odolnost a úspory ze zápisu 16 nedotčeny: měnil se jen text promptu (statický, jeden zápis do cache) a `PASSES.dims.focus`; tok čtení, slučování, cache ani dávky ne. `test_vecnost.py` zatím není v `run_all.py` (aby se nemíchal se souběžnými změnami) – zařadit při slučování.

## Příprava pro budoucí práci
- **Sloučení s `knowhow-druhy`**: po sloučení jejich `pro-cteni.md` do main upravit `09_druhy-vykresu.md` na odkaz. Nepřevzaté body (nové `drawing.type`, `views[]` s vlastním měřítkem, `not_to_scale`, nové `lines.kind` / `HATCH_PATTERNS`, barvy šraf, `corrected_from`, údaje oken) = změna schématu v `js/ai.js` + `reconstruct.py` + `dxfout.py` – samostatná etapa, koordinovat se session `historie-cteni` (sahá do `js/ai.js`).
- **Ověření na reálném výkresu** s klíčem uživatele: změřit skutečné tokeny promptu (`count_tokens`), zkontrolovat, zda model u otvorů v půdorysu přestal vkládat spodní údaj do řetězce, a kolik upozornění `vec_*` vznikne (cíl: žádné falešné „warn“).
- **Další kontroly** (vyžadují víc listů nebo přiřazení výšek k podlažím): počet výšek × h = KV, stejné nadpraží ve fasádě, tloušťka zdi půdorys = řez.
- `zdroje.md` – „co zbývá ověřit“ (cm s horním indexem podle desetiletí, rozměry CDm/CDK, typové projekty).
