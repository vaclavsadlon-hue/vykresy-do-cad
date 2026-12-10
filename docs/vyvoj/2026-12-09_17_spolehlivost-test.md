# 2026-12-09 · 17 · Spolehlivost čtení a hluboký test appky

Větev `claude/spolehlivost-test-a07452` (vedlejší session, sdílené soubory v `docs/vyvoj/` neupravuje). Dva cíle:
- **A:** žádná chyba při čtení nesmí propálit zaplacené tokeny.
- **B:** projít celou appku jako uživatel, najít chyby a opravit je, dokud nebude čistá.

Ostrý API klíč nebyl k dispozici. Všechno běželo s falešným API (podstrčené `call`, falešný streamovací klient, falešné dávky) nebo v testMode. **Nic se nezaplatilo.** Účty jen ve falešném cloudu (`?cloud=fake`), ostrý Supabase zůstal nedotčený. Data jen syntetická z `tests/` (`tests/data` je v `.gitignore`), nic z `testovaci-vykresy/`.

## 1. Zásada: zaplacené se uloží dřív, než se s tím cokoli dělá
Každá placená odpověď projde touto cestou:

1. Odpověď dorazí a jako první se zavolá hook `onRaw`, který uloží surový text do `project.read.raw[klíč]`. Ukládá se i rozepsaný text přerušeného proudu (`partial`).
2. Teprve potom přijde parsování. Useknutý nebo vadný JSON se zachrání funkcí `salvageJson`: nechá se obsah do posledního celého prvku a závorky se dovřou.
3. `onPart` uloží hotovou část a smaže její surový záznam.
4. Až když jsou všechny části bezpečně uložené, sloučí se výsledek (`project.ai`), uloží se striktně a pak běží rekonstrukce a export. Každý z těch kroků má vlastní izolaci chyb.

Když se nepodaří uložení, čtení se zastaví (`stopErr`, `{storage:true}`): žádný další placený požadavek se nespustí. Data v paměti se zapíšou do záchrany v localStorage (`vykresy.zachrana`) a uživatel dostane dialog s akcemi „Zkusit uložit znovu“ a „Stáhnout zálohu“.

Navázání čtení se zaplatí jen za chybějící části. Rozepsaný surový text se použije jen jako záloha, pokud část nakonec selže.

## 2. Místa selhání – tabulka

| místo selhání | ošetření | test |
|---|---|---|
| síť spadne uprostřed proudu | rozepsaný text uložen (`onRaw` partial), opakování, záloha z rozepsaného | odolnost 16 |
| offline před odesláním / uprostřed | `waitOnline` – čeká se na připojení, nepálí pokusy; událost `offline` v protokolu | odolnost 17, 17b (během offline 0 volání) |
| HTTP 429 / 500 / 529 / overloaded | opakování s čekáním, snížení souběhu (už dřív), zachováno | odolnost 1–10, 17 (500+529) |
| proud se zasekne (žádná data) | hlídač nečinnosti `IDLE_MS` 180 s → `StreamStalled` → opakování | odolnost 12 |
| useknutí na `max_tokens` | `salvageJson` – použijí se celé prvky, část označena `truncated`, dialog po čtení | odolnost 13, 13b (nezachranitelné) |
| odmítnutí (refusal) | neopakuje se (zbytečně by se platilo), chyba části s textem | odolnost 14 |
| vadný / neúplný JSON | oprava a záchrana bez placení; jen nezachranitelný se 1× opakuje | odolnost 15 |
| plné úložiště (IndexedDB quota) | zastavení čtení, záchrana v localStorage, dialog, navázání po uvolnění | odolnost 19, 19b; spolehlivost 3 |
| selhání `onRaw` (uložení surové odpovědi) | čtení se zastaví, nic dalšího se neplatí | odolnost 19c |
| pád jádra / workeru uprostřed čtení | všechny výřezy se vyrobí PŘED prvním placeným voláním; pád při přípravě = `preflight` chyba (0 volání) | odolnost 20, 20b; spolehlivost 7 |
| málo paměti před čtením | předběžná kontrola restartuje jádro (> 900 MB, nebo ≤ 2 GB RAM a > 450 MB) | spolehlivost 7 |
| aplikace uspaná (iOS) / zavřená | stav čtení v IndexedDB po každé části; `afterCrash` nabídne dokončení; `beforeunload` varování | spolehlivost 7, 9 |
| pád při skládání výsledku | režim „složit“ – vše přečtené, `project.ai` chybí → složení zdarma | spolehlivost 5 |
| pád rekonstrukce | `project.ai` uložen dřív, „Přepočítat“ bez nového čtení | spolehlivost 5; tok 4 |
| dvě karty najednou | Web Lock `vykresy-cteni-<id>` (`ifAvailable`), dialog „Výkres se už čte jinde“; uložení slučuje části z jiné karty (`mergeStored`) | spolehlivost 4 |
| výpadek cloudu | fronta zápisů zůstává v telefonu, po připojení se odešle | spolehlivost 6 |
| vypršelé přihlášení (401) | zápisy se nezahazují, čip „přihlásit znovu“, po přihlášení se fronta odešle | spolehlivost 6 |
| dávka: přerušení appky | id dávky uloženo, navázání jen vyzvedne | spolehlivost 8; úspora (dávka) |
| dávka: vypršení / chyba části | uložené se použije, dočtou se jen chybějící | odolnost 21 |
| dávka: síť spadne po odeslání | před novým vytvořením se dávka hledá v `list` a převezme (žádná dvojí platba) | odolnost 21b |
| dávka: selhání uložení id / části | jen zápis do protokolu, vyzvedávání pokračuje / stop bez dalšího placení | odolnost 21c, 21d |
| zrušení uživatelem během čtení | části rozjeté před zrušením doběhnou, uloží se a UI ukáže skutečný počet | spolehlivost 11 |
| špatný / chybějící klíč, bez listu, plné úložiště, offline | předběžná kontrola zdarma před prvním placeným voláním; dialog „Nic se nezaplatilo“ | spolehlivost 2 (6 případů, 0 volání); odolnost 22 |
| klíč odmítnut serverem (401/403/404) | `preflightKey` přes `models.retrieve` (zdarma) | odolnost 22 |

Každé selhání se zapisuje do `ErrLog`. Protokol nikdy neobsahuje API klíč (spolehlivost 10).

## 3. Nalezené a opravené chyby

| # | chyba | dopad | oprava | test |
|---|---|---|---|---|
| 1 | `saveProject` polykal chyby IndexedDB | při plném úložišti čtení dál platilo a nic se neukládalo | `strict` uložení, `stopErr`, záchrana v localStorage | odolnost 19, spolehlivost 3 |
| 2 | odpověď při `max_tokens` / refusal / vadném JSON se zahodila před uložením | zaplacené tokeny ztracené, opakování za další peníze | `onRaw` před parsováním, `salvageJson` | odolnost 13–16 |
| 3 | zaseknutý proud neměl časový limit | čtení „viselo“ navždy | hlídač nečinnosti 180 s | odolnost 12 |
| 4 | dvě karty si přepisovaly části | dvojí platba, ztráta částí | Web Lock + `mergeStored` | spolehlivost 4 |
| 5 | pád při skládání po přečtení všech částí | jediná možnost bylo zaplatit znovu | režim „složit (zdarma)“ | spolehlivost 5 |
| 6 | cloud při 401 zahodil zápisy po 4 pokusech | ztráta změn | `authExpired`, zápisy čekají, po přihlášení se odešlou | spolehlivost 6 |
| 7 | síť spadla po vytvoření dávky | dávka se mohla vytvořit dvakrát | převzetí přes `list` | odolnost 21b |
| 8 | pád Pyodide uprostřed čtení | zbylé části selhaly (zaplacené požadavky bez výsledku) | výřezy se vyrobí před prvním voláním | odolnost 20 |
| 9 | offline uprostřed čtení | propálené pokusy | `waitOnline` | odolnost 17b |
| 10 | `truth_ink` v `tests/test_tile_content.py` počítal skvrny papíru jako kresbu | test hlásil falešné „ztracené“ výřezy | porovnání s místním papírem (MORPH_CLOSE 3 mm), komponenty < 0,5 mm se ignorují; nové kontroly 3b (skvrna, přehyb, stín, slabá tužka přes skvrnu) | tile_content 16/16 |
| 11 | upozornění „kvůli paměti telefonu NEpřevedla…“ i při ručně vypnuté vektorizaci | zavádějící text | zvláštní informace `VECTOR_OFF_NOTE` pro vypnutí v Nastavení | prohlížeč (mobil) |
| 12 | záložky kontroly na 375 px přetékaly (395/343 px), „Místnosti“ uříznuté a posuvník skrytý | záložku nikdo nenajde | menší mezery a odsazení pod 420 px a 350 px | prohlížeč: 343/343 px |
| 13 | po zrušení čtení ukazoval toast „9 z 25“, tlačítko „zbývá 16“, ale uloženo bylo 10 | rozjetá část doběhla po zrušení (správně uložena), UI se nepřekreslilo | `onPart` po skončení čtení překreslí kontrolu a ukáže toast se skutečným počtem | spolehlivost 11 |
| 14 | „Ověřit klíč“ posílal na server i klíč ve špatném tvaru („abc“ → 401) | zbytečný požadavek, chyba v konzoli, nejasná hláška | kontrola tvaru a připojení před dotazem | odolnost 22 (nová kontrola) |
| 15 | simulované a testovací odpovědi (model `sim`, `simulace`) se ukládaly do naučených výstupních tokenů `vykresy.outtok` | po spuštění testů v appce odhad ceny lhal (úsporný výstup vypadal 5× dražší než plný) | `recordUsage` počítá jen modely `claude-*` | odolnost 23 |
| 16 | testy: `ErrLog` drží jen 50 záznamů (filtrování podle indexu selhávalo), `test_tok` potřeboval háček pro předběžnou kontrolu | falešné chyby testů | filtrování podle času, `window.__testPreflight` | tok 15/15 |

## 4. Hluboký test v prohlížeči (část B)
Appka běžela přes `.claude/launch.json`. Port 8765 držel server jiné session s jiným kódem, proto přibyla jen lokální konfigurace `app-spol` (port 8775). `launch.json` se necommituje.

Prošlo se na mobilu (375×812) i na desktopu, ve světlém i tmavém režimu:
- **Účet:** registrace a přihlášení přes formulář; špatné heslo → „Špatné jméno nebo heslo.“; odhlášení a přihlášení vrátí projekty z cloudu.
- **Vstupy:**
  - galerie (`tests/data/foto.jpg`), rohy, srovnání;
  - PDF: syntetické 2stránkové z `vykres_300dpi.png` → list 420×297 mm, 294 DPI, zdroj `pdf`;
  - záloha: 5,2 MB JSON vytvořený tlačítkem → obnovena včetně čtení a výsledku.
- **Bez kamery:**
  - simulovaný průjezd: přehled, navádění („Zpomalte!“, šipka), 22 snímků, složení → 300 DPI;
  - detailní sken z 6 fotek: části 1–3, 5 a 6 napasovány (553 DPI, korelace 0,93–0,98), část 4 „nízká shoda obsahu“ s jasnou hláškou a možností „Přeskočit část“ → složeno 400 DPI.
- **Čtení** s falešným API přes skutečné tlačítko „Zrušit“ a navázání:
  - po zrušení uloženo 10 z 25, navázání zaplatilo jen 15 chybějících;
  - 4 rozjeté části po zrušení uložené a ohlášené (oprava 13).
- **Kontrola a opravy:** oprava kóty 345 → 315, „Přepočítat“ → rozpor zmizel, upozornění 5 → 4.
- **Export:**
  - DXF 565 entit, audit ezdxf 0 chyb, 0 oprav;
  - „Sdílet“ posílá DXF, PNG a protokol (`navigator.share` podstrčen).
- **Nastavení:** úspora tokenů (bezpečná / úsporný výstup / vypnutá) a odeslání (hned / dávka) mění odhad ceny správně (po opravě 15); „Ověřit klíč“ s chybným tvarem odpoví bez sítě (oprava 14).
- **Historie operací:** obsahuje čtení, části, zrušení a restart jádra z předběžné kontroly (987 MB).
- **Synchronizace:** „Synchronizovat teď“ → „Vše je uložené v cloudu“.
- **Smazání projektu:** potvrzení „…z tohoto zařízení i z cloudu (účtu)? Nejde vrátit.“
- **Offline:** server zastaven, appka se načetla ze service workeru (61 souborů v cache). Jádro naběhlo z CDN cache, projekt se otevřel, DXF 1,3 MB, 4577 entit, audit 0 chyb.
- **Konzole:** jediné chyby byly dvě 401 z „Ověřit klíč“ s klíčem „abc“ před opravou 14. Rozvržení na desktopu bez přetečení dokumentu.

## 5. Výsledky testů (po všech opravách)

| test | výsledek |
|---|---|
| `nastroje/test_odolnost.html` | **63/63** (bylo 29; nový blok „spolehlivost“ 11–23) |
| `nastroje/test_uspora.html` | **28/28** |
| `nastroje/test_cteni.html` | **43/43** (nová kontrola: 13 obrázků výřezů připraveno předem) |
| `nastroje/test_spolehlivost.js` (nový, v appce, `?cloud=fake`) | **33/33**, DXF po všech pádech audit 0 chyb |
| `nastroje/test_tok.js` (`TEST_TOK_FOTO='tests/data/foto.jpg'`) | **15/15**, DXF 1,1 MB, 3365 entit, audit 0 chyb, paměť jádra 403 MB |
| `tests/test_tile_content.py` | **16/16** |
| `tests/run_all.py` (`PYTHONUTF8=1`) | **PASS 6/6** (dokonalý / foto / průjezd × σ 0,3 a 0,6; audit DXF bez chyb, DXF 1127 kB) |

## 6. Soubory
- `js/ai.js`:
  - nové funkce `salvageJson`, `textToData`, `countItems`, `msgText`, `isOffline` / `waitOnline`, `preflightKey`;
  - `callClaude`: vlastní AbortController, hlídač nečinnosti, `onRaw`;
  - `analyze`: háčky `onRaw` / `savedRaw` / `prerender` / `idleMs`, `stopErr`, převzetí dávky, `truncatedKeys` / `salvaged`;
  - `testKey` kontroluje tvar klíče, `recordUsage` počítá jen `claude-*`.
- `js/app.js`:
  - `saveProject({strict})`, záchrana (`vykresy.zachrana`), `mergeStored`, `preflight`;
  - `readDrawing` s Web Lockem, režim „složit“, dialogy úložiště a kontroly;
  - pozdní části po zrušení, `VECTOR_OFF_NOTE`.
- `js/cloud.js`: `authExpired` (401 nezahazuje zápisy), `login()` obnoví frontu.
- `css/style.css`: záložky kontroly na úzkém displeji.
- `js/errlog.js` BUILD, `sw.js` VERSION `v13-2026-12-09-spolehlivost`, `index.html` `?v=` (errlog 4, cloud 2, ai 8, app 11, style 4). Žádný `.py` v jádru se nezměnil, takže `PY_VERSION` zůstal.
- Testy: `nastroje/test_odolnost.js` / `.html`, `test_cteni.js`, `test_tok.js`, nový `test_spolehlivost.js`, `tests/test_tile_content.py`.

## 7. Otevřené / pro další práci
- Detailní sken: simulační fotka `detail_3.jpg` (část 4) se nenapasuje ani na opakování („nízká shoda obsahu“). Hláška je jasná a jde přeskočit. Stojí za prověření, jestli je problém v datech z `make_scan_data.py`, nebo v lícování.
- Ve skrytém panelu „Vrstvy“ přetékají tři popisky (82/65 px). Mimo obrazovku to nevadí, ale vyplatí se zkontrolovat při otevřeném panelu.
- Skutečné chování proti ostrému API (streaming, `max_tokens` u Opus 5.5, dávky) ověřené není. Všechny testy používají falešné API. První ostré čtení doporučuji sledovat v protokolu (`ErrLog`).
- Sloučení: `js/app.js` mění souběžně i jiné sessions (povinné přihlášení, export e-mailem, historie čtení). Změny této větve jsou označené `[spolehlivost]`.

## 8. Sloučení main (2026-12-10)
Do větve se sloučil `main` (60d0bbf), tedy `jeden-ucet` (povinné přihlášení, žádost o přístup místo registrace) a export velkých projektů. Konflikty a jak se vyřešily:
- **`js/cloud.js`:** main už sám řeší 401 tak, že zápisy nezahazuje (`it.auth`, čeká 30 s). Můj samostatný blok pro 401 by byl nedosažitelný, proto jsem ho odstranil. Do větve z main jsem přesunul jen to, co v ní chybělo:
  - `st.authExpired` (čip „přihlásit znovu“);
  - jeden záznam v `ErrLog`;
  - srozumitelný text `lastError`.
  `login()` po přihlášení nuluje i `auth` čekajících zápisů.
- **`js/app.js` (čip účtu):** zůstala struktura z main (bez uživatele je čip skrytý), přibyl jen stav `authExpired`.
- **Verze:**
  - `sw.js` VERSION `v16-2026-12-10-spolehlivost`;
  - `index.html`: style 6, errlog 5, pyrt 8 (z main), cloud 4, ai 9, app 12.

Testy po sloučení: odolnost 63/63, úspora 28/28, čtení 43/43, spolehlivost (v appce, se sloučeným přihlašováním) 33/33, tok 15/15 (DXF 1,1 MB, audit 0 chyb), tile_content 16/16, export_velke 8/8, vecnost v pořádku, run_all PASS 6/6.
