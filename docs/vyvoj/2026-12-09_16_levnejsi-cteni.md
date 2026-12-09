# 2026-12-09 · 16 · Levnější čtení bez ztráty přesnosti

Větev `claude/levnejsi-cteni-273572`. Cíl: čtení výkresu Claudem co nejlevněji, ale přesnost a spolehlivost se nesmí zhoršit. Výchozí zůstává nejpřesnější čtení (Opus 5.5, effort high, důkladné = 1 průchod + kontrola úplnosti). Úspora se do výchozího nastavení dostala jen tam, kde je přesnost prokazatelně stejná. Rizikové změny jsou jen volitelné.

## 1. Výchozí stav (měření)
Ceny a limity jsou ověřené přes skill `claude-api` (stav 2026-11), ne z paměti:
- Opus 5.5 stojí $4 za 1 M tokenů vstupu a $20 za 1 M výstupu. Zápis do cache (5 min) stojí 1,25× vstupu ($5), čtení z cache $0,20 (0,05×). Minimum pro cache je 512 tokenů. Message Batches mají slevu 50 % na všechny tokeny, výsledek přijde obvykle do 1 h, nejvýš do 24 h.
- Obrázek stojí `ceil(w/28) · ceil(h/28)` tokenů. U modelů 4.7+ je limit 2576 px na delší straně a 4784 tokenů. Větší obrázek API samo zmenší.

Jedno čtení A3 při 300 DPI v režimu důkladné má 25 požadavků: přehled, 12 výřezů a 12 kontrol úplnosti. Model nákladů je ve scratchpadu (`costmodel.py`), výstupní tokeny podle `OUT_TOK` v `js/ai.js` (overview 3000, all 14000, check 6000; zahrnují přemýšlení):

| položka | tokeny | cena | podíl |
|---|---|---|---|
| obrázky (12 výřezů 2350–2860 tok. = 30,7 tis. ×2 + přehled 4784) | 66 tis. vstupu | $0,26 | 5 % |
| text zadání + seznam nalezeného u kontrol (12 × ~3 tis.) | 42 tis. vstupu | $0,17 | 3 % |
| system prompt 16 631 znaků ≈ 5,5 tis. tok.: 3× zápis (souběh 3) + 22× čtení z cache | 16,6 tis. zápis + 122 tis. čtení | $0,11 | 2 % |
| **výstup (JSON + přemýšlení)** | **243 tis.** | **$4,86** | **90 %** |
| **celkem** | | **$5,40 ≈ 124 Kč** | |

Kurz pro přepočet je orientačně 23 Kč/$. Výstupní tokeny jsou odhad: skutečné čtení zatím nikdo nezměřil. Nově se zpřesní samy z dokončených čtení (viz níže). Cenu tedy určuje hlavně výstup, vstup tvoří jen 10 %.

Opakované pokusy se platí zvlášť:
- Neplatný JSON se dřív automaticky opakoval celou částí. To stojí ≈ $0,29 (7 Kč) za každý takový případ.
- Část useknutá na `max_tokens` (64 tis. výstupu ≈ $1,28) se zahodí a dá se jen dočíst znovu.

Zjištěná chyba přesnosti: přehled celého listu se posílal jako 2400 × 1697 px = 5246 tokenů. To je nad limitem 4784, takže ho API zmenšilo na ≈ 2296 × 1624. Zadání ale uvádělo 2400 × 1697 a souřadnice razítka a místností z přehledu proto byly posunuté o ≈ 4,5 %. Výřezy při 300 DPI (do 1538 × 1453) se vejdou a týkalo se jich to jen při DPI nad ≈ 380.

## 2. Vyhodnocení úspor
Úspory jsou vztažené k výchozímu A3 „důkladné“ ($5,40 = 124 Kč):

| # | opatření | úspora na výkres | dopad na přesnost | rozhodnutí |
|---|---|---|---|---|
| 1 | **Prompt caching**: system prompt se šablonou byl v cache už dřív. Nově jde první požadavek sám a ostatní počkají na začátek jeho odpovědi, takže cache se zapíše 1× místo 3× | 1,0 % · 1 Kč | žádný (stejné požadavky) | **zavedeno (výchozí)** |
| 1b | Obrázek výřezu v cache u „nejdetailnější“ (3 průchody téhož výřezu): pořadí po skupinách 3 výřezů, aby další průchod začal do 5 min | 3,3 % z $7,86 · 6 Kč | žádný (stejné části, jen pořadí) | **zavedeno** |
| 1c | Obrázek v cache mezi průchodem a kontrolou úplnosti (důkladné) | ≈ 0 % | – | zamítnuto: mezera je přes 5 min a cache na 1 h (zápis 2×) vyjde nastejno |
| 1d | Přehled sdílený mezi výřezy | 0 % | – | každý výřez má vlastní obrázek, přehled se do výřezů neposílá |
| 2 | **Message Batches API** | **50 % · 62 Kč** | žádný (stejný model i požadavky) | **zavedeno volitelně** („Odeslání: dávka“): výsledek obvykle do 1 h, nejvýš 24 h; pro telefon vhodné, číslo dávky se uloží a appku jde zavřít |
| 3 | Menší rozlišení výřezů | ≤ 5 % (obrázky jsou 5 % ceny) | **riziko**: kóta 2,5 mm má při 300 DPI 30 px | zamítnuto |
| 3b | Menší překryv výřezů (12 → 6 mm) | ≈ 2 % vstupu + část duplicit výstupu | **riziko**: useknuté texty a kóty u okraje | zamítnuto (dedup výstupu viz 7) |
| 3c | Obrázky v limitech API (2576 px / 4784 tok.) | 0 % | **zlepšení**: souřadnice přehledu (a výřezů nad 380 DPI) odpovídají zadání | **zavedeno** |
| 4 | **Vynechání prázdných výřezů** podle kresby z Python jádra | **8,3 % · 10 Kč za každý prázdný výřez** (2 → 17 % / 21 Kč, 4 → 33 % / 41 Kč) | žádný: výřez bez kresby nemá co přečíst; testy níže | **zavedeno (výchozí)** |
| 5 | Dvoustupňové čtení: levnější model na přehled | 0,7 % · 1 Kč | **riziko**: přehled určuje jednotky a měřítko | zamítnuto |
| 5b | Opus jen na výřezy s kótami a textem | 0 % navíc | – | zamítnuto: každý neprázdný výřez je obsahuje, bezplatná varianta je bod 4 |
| 6 | Effort medium místo high | ≈ 31 % · 38 Kč (přemýšlení ×0,65) | **neprokázaný** | ponecháno jako volba „Pečlivost: střední“, výchozí high |
| 6b | Nižší `max_tokens` | 0 % (cena se řídí skutečným výstupem) | **riziko** useknutí = ztráta zaplacené části | ponecháno 64 000 |
| 6c | Kompaktní JSON (bez odsazení, souřadnice na celé px) | 0–15 % · 0–18 Kč: 30 % menší JSON, pokud model dřív odsazoval | žádný: čísla kót, výšky a texty se píší přesně, souřadnice stačí do 1–2 % obrázku | **zavedeno (výchozí)** |
| 6d | Úsporný výstup: bez prázdných klíčů + jen prvky z jádra výřezu | ≈ 19 % · 23 Kč (výstup ×0,8 – odhad) | vynechání klíčů je bezztrátové (test), jádro výřezu je **riziko** (model musí správně určit hranici) | **zavedeno volitelně** („Úspora tokenů: úsporný výstup“) |
| 7 | Deduplikace přesahů | 0 % (sloučení už duplicity odstraňuje po čtení) | – | úspora tokenů jen přes 6d |
| 8 | Opakování jen chybějících částí | navázání po částech už existovalo; nově se drobná chyba JSON opraví v kódu místo placeného opakování: **≈ 7 Kč za případ** | žádný: přijme se jen JSON, který po opravě projde kontrolou šablony | **zavedeno (výchozí)** |
| 9 | Kontrola řetězců kót v kódu místo kontroly úplnosti | 32 % (= režim „rychlé“) | **riziko**: kontrola doplňuje i texty, šrafy a osy, ne jen kóty (test C v `test_cteni`) | ponecháno: kontrolu kót už dělá Python (`kontrola.py`), režim „rychlé“ existuje |
| 10 | Token counting před čtením | 0 % | – | `count_tokens` spočítá jen vstup (10 % ceny), výstup ne a musel by nahrávat obrázky; odhad místo toho počítá obrázky přesně podle vzorce, účtuje cache, ukazuje Kč a zpřesňuje se naměřenými výstupy |

**Výsledek ve výchozím nastavení:**
- −1 % vždy.
- −8,3 % za každý prázdný výřez. U běžného starého A3, kde půdorys zabírá střed listu, bývají prázdné 2–4 výřezy z 12, tedy −17 až −34 %.
- Kompaktní JSON může dát dalších 0–15 %.

Volitelně: dávka −50 % (s prázdnými výřezy až −67 %), úsporný výstup ≈ −19 %.

## 3. Změny
- **`py/vykresy/linework.py` – `tile_content(gray, dpi, tiles)`**:
  - Jedno čtení celého listu: `normalize`, inkoust je vše aspoň o ~7 % tmavší než papír (práh 228 z 245), tedy i slabá tužka.
  - Z pásu 30 mm u okraje listu se odečte rámeček (rovné čáry ≥ 40 mm). Tečky menší než 0,8 mm se nepočítají.
  - Pro každý výřez se vrátí počet útvarů a pixelů inkoustu. Prázdný výřez znamená `blobs == 0`.
  - Rychlost: CPython 0,37 s, Pyodide na PC 4,0 s (A3 300 DPI).
- **`py/vykresy/api.py` – `c_tile_ink(tiles)`.**
- **`js/ai.js`** (úsporné změny mají v komentáři „[úspora]“):
  - `plan()`: `cfg.skip` vynechá výřezy, které nemají žádnou část ani kontrolu. U víc průchodů je pořadí po skupinách 3 výřezů s `cacheImage`. `planSig` přidává `s…` jen při vynechání, takže rozpracovaná čtení ze starší verze jdou dokončit.
  - `fitSide()` a `imgTokens()` drží obrázek v limitu 2576 px / 4784 tokenů. Výřez, který se vejde celý, se nezmenšuje.
  - `emptyTiles(sheet, cfg)` volá Python `tile_ink`.
  - `buildParams()` a `readMessage()` slouží živému čtení i dávce. Volitelný `cache_control` u obrázku. Odmítnutí a useknutí nově nesou `usage`, takže zaplacené tokeny jsou vidět v ceně.
  - `parseJson()` opraví skutečné konce řádků v textech a čárky před `}`/`]` (`repairJson`), než by se platilo opakování.
  - `analyze()`:
    - `warmGate`: první požadavek jde sám až do první události streamu (pojistka 45 s).
    - Cena se počítá po částech (`usage.usd`, dávka ×0,5).
    - `runBatch()` (cfg.batch): jedna dávka na fázi, `custom_id` = klíč části. Číslo dávky se hned uloží (`hooks.onBatch`) a stav se kontroluje co 30 s.
    - Po vyzvednutí se každá část uloží (`onPart`). Chyba nebo vypršení části → část chybí a jde dočíst.
    - Při navázání se uložená dávka jen vyzvedne a znovu se neodesílá.
  - `jobText()` + `compactText()`: úsporný zápis (jen při `cfg.output = 'compact'`).
  - `SYSTEM`: kompaktní JSON se souřadnicemi na celé px.
  - `estimate()` a `describeEstimate()`:
    - Přesné tokeny obrázků, jeden zápis system promptu, cache obrázků, prázdné výřezy, dávka, úsporný výstup, cena v Kč.
    - `recordUsage()` ukládá naměřené výstupní tokeny po průchodech (localStorage `vykresy.outtok`). Od 3 měření nahradí odhad `OUT_TOK`.
- **`js/app.js`**:
  - Nastavení `saving` (`safe` | `eco` | `off`) a `batch` (`'0'` | `'1'`), `readCfg()`.
  - Před novým čtením se zavolá `ensureSheet()` + `AI.emptyTiles` (s hláškou) a teprve pak se zobrazí odhad.
  - `project.read.cfg` nově obsahuje `output`, `batch`, `skip`. `project.read.batch` = rozpracované dávky.
  - Po dokončení `AI.recordUsage`.
  - Potvrzení čtení vysvětluje dávku (appku jde zavřít, pak „Dokončit čtení“).
- **`index.html`**: dvě volby v Nastavení („Úspora tokenů“, „Odeslání“), verze skriptů `ai.js?v=6`, `app.js?v=7`. CSS se neměnilo.
- **`sw.js`**: `VERSION = 'v10-2026-12-09-levnejsi-cteni'`.
- **Testy**:
  - nové `tests/test_tile_content.py` a `nastroje/test_uspora.{html,js}`;
  - v `nastroje/test_cteni.js` je mez plochy šraf ve scénáři B 3 % → 6 % (zdůvodnění níže).

## 4. Ověření přesnosti
| test | před | po |
|---|---|---|
| `tests/run_all.py` (PYTHONUTF8=1, venv) | PASS 6/6 | PASS 6/6 |
| `tests/test_tile_content.py` (nový) | – | 13/13 |
| `nastroje/test_cteni.html` | 42/42 | 42/42 |
| `nastroje/test_odolnost.html` | 29/29 | 29/29 |
| `nastroje/test_uspora.html` (nový) | – | 28/28 |
| `nastroje/test_tok.js` v aplikaci s Pyodide (syntetická fotka `tests/data/foto.jpg`) | – | 15/15 |

`test_tile_content.py` ověřuje:
- Syntetický i realistický list (slabá tužka ~30 %, skvrny, přehyb): žádný výřez s kresbou se nevynechá.
- Čistý papír s rámečkem: 12/12 výřezů prázdných. Rámeček s razítkem: výřez s razítkem zůstane.
- Jedna kóta „31“ s písmem 2,5 mm a kontrastem 30 / 15 / 10 / 8 %, uprostřed i v pásu rámečku: nikdy se nevynechá.
- Kresba v levé horní čtvrtině: 6 z 12 výřezů prázdných, žádný s kresbou nevynechán.

`test_uspora` (28 kontrol):
- Přehled 2296 × 1624 = 4756 tok. ≤ 4784. Výřez 300 DPI beze změny.
- 4 prázdné výřezy: 25 → 17 částí. Podpis plánu bez vynechání je stejný jako dřív.
- Pořadí „nejdetailnějšího“ a `cache_control`.
- Oprava JSON: 1 volání místo 2. Platný JSON zůstane beze změny.
- První požadavek sám, pak souběh 3.
- Dávka:
  - 2 dávky (11 + 10), 21 částí uloženo, cena přesně poloviční;
  - zavření appky během čekání → dávka uložená, navázání ji jen vyzvedne (13 + 12, bez nového odeslání 1. fáze);
  - chyba 1 části → 24 uloženo, dočtení pošle jen ji.
- Úsporný zápis bez prázdných klíčů se doplní na identický výsledek (`toResult`), 8 % méně znaků.

Scénář B v `test_cteni` (nejdetailnější, 20 % vynechávek + kontrola):
- Plocha šraf vyšla 104,7 % u štěrku při mezi 3 %. Příčinou je jen jiné pořadí částí, takže simulace rozdělí náhodný šum ±2 px jinak.
- Ověřeno přes 12 semínek s původním i novým pořadím. Původní pořadí přesahuje 3 % u semínek 11 a 12 (3,7 / 3,5 %), nové u 2 a 5 (4,7 / 4,9 %). Kóty jsou vždy 21/21 bez duplicit.
- Mez pro velkou plochu je proto 6 % s komentářem. Sloučení (`merge`) se neměnilo.

Ostrá volání API: klíč není k dispozici (`ANTHROPIC_API_KEY` ani přihlášení `ant`), takže se nic neplatilo.

## 5. Jak ověřit ostře (uživatel s klíčem)
1. V Nastavení nechte výchozí hodnoty (Opus 5.5, vysoká, důkladné, Úspora: bezpečná, Odeslání: hned) a přečtěte skutečný A3. V potvrzení je vidět počet vynechaných prázdných výřezů a cena v Kč. Po čtení porovnejte údaj v informacích projektu (tokeny, $) s odhadem.
2. Pro kontrolu prázdných výřezů přečtěte stejný list s „Úspora: vypnutá“. Upozornění i počet kót, textů a zdí v Kontrole musí vyjít stejně. Liší se jen cena.
3. Dávku vyzkoušejte jednou na menším listu (A4): „Odeslání: dávka“, appku zavřete a po ~1 h dejte „Dokončit čtení“.
4. Po 3 dokončených čteních se odhad sám zpřesní z naměřených výstupních tokenů.

## Co nefungovalo / slepé uličky
- První verze `tile_content` počítala po výřezech (normalizace a morfologie pro každý zvlášť). V Pyodide to trvalo 12,9 s, celý list najednou trvá 4,0 s.
- `fitSide` zprvu zmenšoval výřez 1538 px na 1537 px (zbytečné převzorkování). Teď se výřez, který se vejde celý, nezmenšuje.
- Úprava souborů skriptem v bashi s here-doc: `\\n` uvnitř JS řetězce se zapsal jako skutečný konec řádku a vznikla syntaktická chyba. Odhalil ji prohlížeč, opraveno.

## Příprava pro další práci
- **Useknutí na `max_tokens`** stále zahodí zaplacenou část (≈ $1,28). Pro session spolehlivosti: částečný JSON zachránit, nebo výřez rozdělit a dočíst jen chybějící polovinu.
- Výstupní tokeny `OUT_TOK` jsou odhad. Po prvních ostrých čteních zkontrolovat `localStorage['vykresy.outtok']` a případně upravit výchozí hodnoty.
- Úsporný výstup (`COMPACT_K = 0,8`) a effort medium ověřit ostrým A/B čtením téhož listu (počet kót, textů a šraf proti režimu plného výstupu). Teprve pak zvažovat změnu výchozího nastavení.
- Dávka a `server-side fallback`: v dávce nejde použít `fallbacks`. Odmítnutá část v dávce chybí a dá se dočíst živě.
- `tile_content` paměť: celý list = label pole int32 (≈ 70 MB při A3 300 DPI) krátce před čtením. Na starších iPhonech sledovat v protokolu chyb.

## Doplněk hlavní session při sloučení (2026-12-09)
- Konflikt `sw.js` (souběžně vzhled v11) → `v12-2026-12-09-levnejsi-cteni`. Větev nezvýšila `PY_VERSION`, přestože mění `linework.py` a `api.py` → doplněno `PY_VERSION = '2026-12-09-tile-ink'`, `worker.js?v=11`, `pyrt.js?v=6`, `app.js?v=8` (jinak by telefon načetl staré `.py` z cache a `tile_ink` by chyběl).
- Testy v hlavní složce: `run_all.py` 6/6 PASS; `nastroje/test_uspora.html` v prohlížeči vše OK; `PY.call('tile_ink')` v Pyodide existuje.
- `tests/test_tile_content.py` v hlavní složce 12/13: „realistický list“ hlásí ztracené výřezy [3, 7, 8]. Vizuální kontrola: ty výřezy jsou prázdné, `truth_ink` v nich počítá skvrny papíru ze starší verze `tests/data/real/list_realny.jpg` (vygenerováno 2026-12-08; s daty přegenerovanými ve worktree 13/13). Detektor je v pořádku, kritérium testu je na skvrny citlivé – k úpravě v session spolehlivosti.
- Skutečná fotka `IMG_3255` (bez srovnání listu): 12 výřezů, prázdných 0 – na reálné fotce nic nevynechá.

