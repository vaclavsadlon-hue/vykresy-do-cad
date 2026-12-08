# 2026-12-08 · 13 · Oprava čtení – nic zaplaceného se neztratí, chyby vidět

Větev `claude/oprava-cteni-1b1d38`. Hlášení z iPhonu: „Na něčem to padá to čtení, ale tokeny si to sebere“, chybová hláška hned zmizí.

## Pravděpodobná příčina
- `readDrawing()` ukládal výsledek čtení (`project.ai`) až po úspěšné rekonstrukci → pád čehokoli po čtení (rekonstrukce, paměť, uspání Safari) zahodil celé zaplacené čtení.
- Žádná průběžná ukládání: čtení A3 v režimu „nejdetailnější“ = 49 požadavků, odhad ≈ 35 min. Při zhasnutí obrazovky / přepnutí appky iOS přeruší síť; SDK zopakovalo nejvýš 3× krátce, potom část selhala; když selhaly všechny části 1. fáze, `analyze` vyhodil chybu a i hotové části se zahodily.
- Limit API (429 / 529 overloaded) u nového účtu: 3 souběžné požadavky s tisíci výstupních tokenů; SDK (maxRetries 3) čekalo krátce, souběh se nesnižoval.
- Hláška byla toast na 7 s; po návratu do appky už nebyla vidět. Pád Web Workeru (nedostatek paměti) neměl obsluhu – `worker.onerror` jen logoval a aplikace visela.
- Paměť jádra při rekonstrukci fotky 4620×3267 px: 501 MB WebAssembly (594 MB při otevření uloženého projektu) – na starších iPhonech riziko ukončení stránky.

## Změněné soubory
- **`js/errlog.js` (nový)** – trvalý protokol chyb (localStorage, posledních 50 záznamů: čas, krok, zpráva, stack, HTTP status, request id, typ chyby API, část čtení, paměť jádra; klíč `sk-ant-…` se maskuje). Chybový dialog (zavírá uživatel, „📋 Kopírovat / Sdílet“, akční tlačítka „⏯ Dokončit čtení“, „↻ Přepočítat“). `window.onerror`, `unhandledrejection`. „Běžící krok“ (`vykresy.running`): když se stránka ukončí během čtení / rekonstrukce, při dalším spuštění se to zapíše a nabídne pokračování.
- **`js/ai.js`** – `analyze`:
  - části mají klíč `pass:ti` (`AI.jobKey`), plán podpis `AI.planSig` (rozměr listu, DPI, výřezy, režim, maxImage);
  - `hooks.saved` = už přečtené části (neposílají se znovu), `hooks.onPart` = uložit hned po každé části (i po zrušení doběhlé zaplacené části), `hooks.onFail`, `hooks.onEvent`;
  - vlastní opakování (SDK `maxRetries: 0`, timeout 15 min): 429/529/overloaded → čekání podle `retry-after(-ms)`, jinak 15 s × 2ⁿ (strop 120 s), společná pauza všech pracovníků a snížení souběhu 3 → 2 → 1; 408/409/5xx, „Load failed“, „Failed to fetch“, síťové chyby → 4 s × 2ⁿ (strop 60 s); až 6 pokusů na část; neplatný JSON a 400 se automaticky neopakují (část chybí, jde dočíst);
  - na pozadí (`visibilityState = hidden`) se nic neposílá, po návratu pokračuje;
  - když selže celá 1. fáze: chyba s `partial = true` (uložené části zůstanou);
  - vrací `failedKeys`, `calls`, `resumed`; ETA počítá jen z nově čtených částí.
  - `friendlyError`: 429/529 a síťové chyby s návodem „Dokončit čtení“.
- **`js/app.js`**
  - `project.read = {sig, cfg, started, updated, parts:{klíč:{data, usage, model}}, failed, finished}` – každá část se hned uloží (`saveProject` řazený do fronty).
  - `readDrawing(mode)`: rozpracované čtení → „OK = dokončit (platí se jen chybějící) / Zrušit = další možnosti“; navázání používá uložené nastavení čtení (model, effort, výřezy, režim). `project.ai` se uloží **před** rekonstrukcí; pád rekonstrukce → dialog „Čtení je uložené, ale výpočet modelu selhal“ s „↻ Přepočítat“.
  - Tlačítko čtení: „⏯ Dokončit čtení (zbývá N z M)“ / „⏯ Dočíst chybějící části (N)“.
  - `visibilitychange` při čtení: zápis do protokolu, znovu Wake Lock, po návratu hláška „čtení pokračuje“; v okně průběhu trvalá poznámka „nechte appku otevřenou…“.
  - `ensureSheet()`: po restartu jádra (pád workeru) se list nahraje znovu z projektu; export po restartu nejdřív přepočítá model.
  - `reconstruct()`: MemoryError / pád jádra při vektorizaci → automaticky znovu bez vektorizace celé kresby (`project.lowMem`), upozornění „Úsporný režim…“ v Kontrole; po ukončení stránky během rekonstrukce se projekt přepne do úsporného režimu.
  - `error()` → dialog + protokol místo toastu. Nastavení: „Vektorizace celé kresby: zapnutá / vypnutá“, karta „Protokol chyb“ (Zobrazit, 📤 Poslat / kopírovat, Smazat).
  - Výchozí způsob čtení `check` (důkladné, A3 25 částí ≈ 24 min odhad) místo `max` (49 částí ≈ 35 min); jednorázová migrace uloženého výchozího `max` (`settingsVer: 2`) s hláškou.
- **`js/pyrt.js`** – pád workeru (`onerror`, `onmessageerror`, fatální chyba Pyodide) zamítne všechna čekající volání (`e.crashed`), worker se ukončí a při dalším volání spustí znovu (`PY.generation`); `PY.memory()`, `PY.restart()`, `PY.isMemoryError()`.
- **`js/worker.js`** – příkaz `__mem` (velikost paměti WebAssembly = špička), u chyb `fatal` a `wasm_mb`. Python beze změny → `PY_VERSION` nezměněn.
- **`js/store.js`** – seznam projektů zná nedokončené čtení.
- `index.html` (dialog, poznámka v průběhu, Nastavení, verze skriptů errlog v1, pyrt v5, store v2, ai v5, app v5), `css/style.css` (dialog), `sw.js` (`v8-2026-12-08-oprava-cteni`, + `js/errlog.js`), `NAVOD.md` (oddíl „Čtení výkresu a když se něco pokazí“, testy).
- Testy: **`nastroje/test_odolnost.{html,js}` (nový)**, **`nastroje/test_tok.js` (nový)**, `nastroje/test_cteni.js` (simulace bez skutečného čekání při opakování).

## Měření (Chrome na PC, Pyodide 0.28.3, `testovaci-vykresy/IMG_3255.jpeg`, srovnáno na A3 4620×3267 px, 279 DPI)
| krok | čas | paměť WASM (špička) |
|---|---|---|
| start jádra | – | 86 MB |
| `load_photo` + `rectify` | 0,4 + 0,5 s | 161 MB |
| `linework` | 2,7 s | 348 MB |
| `reconstruct` bez vektorizace | 0,3 s | 348 MB |
| `reconstruct` s vektorizací (fotka) | 11,4–13,9 s | 501 MB |
| `export` DXF | 2,6 s | 501 MB |
| otevření uloženého projektu + rekonstrukce + export (po restartu jádra) | 19,7 s | 594 MB |
| otevření projektu v úsporném režimu | 3,0 s | 345 MB |

DXF: 4907–4908 entit, 1,7 MB, audit ezdxf 0 chyb / 0 oprav. Vektorizace přidává ≈ 150 MB a ≈ 11 s; na iPhonu se dá čekat 2–4× delší čas. Ochrana: automatický úsporný režim po MemoryError / pádu jádra / ukončení stránky + ruční vypnutí v Nastavení.

## Testy
- `nastroje/test_odolnost.html` – **29/29**: rozpoznání chyb (429, 529, 5xx, „Load failed“, 400/401/JSON se neopakují), `retry-after`, strop čekání 120 s; scénáře (A3, důkladné, 25 částí):

| scénář | výsledek | volání API |
|---|---|---|
| úspěch | 25/25 | 25 |
| 4× 429 (retry-after 20 s), pak úspěch | 25/25, čekání 4× 20 s, souběh 3→2→1 | 29 |
| 2× 529 bez retry-after | 25/25, čekání 13 s → 31 s | 27 |
| 3 části selžou (400) → Dočíst | 22/25 → 25/25 | 25 → 3 |
| 2× Load failed + 503 uprostřed | 25/25 | 28 |
| trvalý výpadek 1 části | 24/25 (6 pokusů) | 30 |
| neplatný JSON | 24/25 | 25 |
| přerušení po 9 částech (11 uloženo vč. doběhlých) → dokončení | 25/25, hotové znovu 0× | 11 → 14 |
| přerušení v kontrole úplnosti → dokončení | 25/25 | 5 |
| 401 neplatný klíč | chyba, stop | 3 |
| vše v 1. fázi selže | chyba `partial` | 13 |
| appka na pozadí → návrat | na pozadí 0 volání, pak 25/25 | 25 |

- `nastroje/test_cteni.html` – **42/42** (beze změny výsledků).
- `nastroje/test_tok.js` v aplikaci se skutečným Pyodide na IMG_3255 – **15/15**: 2× 429 s request id v protokolu; přerušení po 8 částech → v IndexedDB 8 částí, `project.ai` není, tlačítko „Dokončit čtení (zbývá 17 z 25)“; znovuotevření projektu a dokončení → voláno 17 = 25 − 8, znovu 0; simulovaný pád rekonstrukce → `project.ai` uložené, dialog viditelný i po 8 s; „↻ Přepočítat“ z dialogu → model za 12,6 s, 0 volání Claude; MemoryError → úsporný režim s upozorněním; restart jádra → list znovu nahrán, DXF audit 0 chyb; protokol obsahuje HTTP 429 a request id, neobsahuje klíč. Konzole bez chyb.
- Simulace ukončení stránky během rekonstrukce (běžící krok + znovunačtení): dialog „Výpočet modelu minule spadl“, projekt přepnut do úsporného režimu, „Otevřít projekt“ → model za 3,0 s.
- `tests/run_all.py` – **PASS 6/6** (dokonalý sken, fotka, průjezd × σ 0,3 / 0,6; DXF audit bez chyb).

## Co nefungovalo
- První verze společné pauzy po 429 s testovacím `sleep` bez čekání točila smyčku mikroúloh a zablokovala stránku → pauza má nejvýš 400 kroků čekání.
- Rozptyl čekání se přičítal až po stropu (126 s > 120 s) – opraveno.

## Otevřené problémy / pro další práci
- Skutečné chování na iPhonu (limit paměti, čas rekonstrukce, Safari na pozadí) změřené není – měřeno jen v Chrome na PC; protokol chyb z telefonu to ukáže.
- Úsporný režim zatím vektorizaci vypíná úplně; lepší by byla vektorizace po pásech nebo v nižším rozlišení (přepočet souřadnic tahů, `comp`, `comp_stats` zpět na plné px).
- `linework` sám zabírá ≈ 190 MB – prostor pro úsporu paměti (uint8 místo větších typů, uvolňování mezivýsledků).
- Z prohlížeče nejde přečíst limit API předem (hlavičky `anthropic-ratelimit-*` se dají číst jen z odpovědi); souběh se po 429 nesnižuje zpět nahoru.
- `.claude/launch.json`: pro souběh s jinou session byl lokálně použit port 8773 (necommitováno).
