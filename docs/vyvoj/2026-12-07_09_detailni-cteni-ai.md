# 2026-12-07 / 09 – Detailní čtení výkresu Claudem

Větev `claude/detailni-cteni-ai-ce0010` (vedlejší session). Podnět: po testu se skutečným výkresem čtení vynechávalo čáry, označení izolací, různé šrafy a vnější kóty.

## Cíl
Vyčíst z listu všechno (kóty včetně vnějších a výškových, šrafy podle ČSN, izolace, popisy, skladby, osy, značky řezů, šipky, poznámky, legendu, razítko), hlídat náklady a čas, chyby jednotlivých částí nesmí shodit celé čtení.

## Změněné soubory

### `js/ai.js` (přepsáno, zachován přístup „šablona JSON v system promptu“ + `normalize()/parseJson()/toResult()`)
- **SCHEMA** – nová pole podle dohodnutého kontraktu (souřadnice v px listu):
  - `hatch_regions: [{polygon:[[x,y],…] (min. 3 body), pattern: brick|block|stone|concrete|reinforced_concrete|insulation_thermal|insulation_water|earth|gravel|sand|wood|steel|glass|other, angle_deg (number|null), spacing_px (number|null), note}]`
  - `insulation: [{kind: thermal|waterproofing|vapor|sound|other, polyline:[[x,y],…] (min. 2 body), thickness_px (number|null), label}]`
  - `levels: [{text, value_m (number|null), x, y}]`
  - nové hodnoty výčtů: `texts.category` + `composition|legend|section`, `symbols.kind` + `axis_mark|level_mark|arrow|detail_mark`, `lines.kind` + `section_line|leader|terrain|break_line|outline`. Python čte výčty přes `.get(…, výchozí)`, neznámé hodnoty mu nevadí.
  - typ bodu (`point`) a `minItems` v `normalize()`: bod `[x,y]` i `{x,y}`, čísla jako text („12,5“); prvek s nepoužitelným polygonem/polyline se zahodí.
  - `numD(def)`: u `texts.angle_deg`, `texts.height_px`, `walls.thickness_px` se při chybějící hodnotě doplní 0 (dřív se celý text/zeď zahodil). Python 0 bere jako „neznámo“ (`or výchozí`).
- **SYSTEM** – rozšířený prompt: systematický průchod po pásech, všechny řetězce kót (vnější 2–4 řetězce, vnitřní, svislé, šikmé, celkové), výškové kóty do `levels`, šrafy podle ČSN (popis vzorů pro všech 14 druhů, přednost legendy), izolace čarou/pásem s popisem, skladby a materiály, osy, značky řezů a detailů, šipky, legenda, razítko (vše ostatní do `other`), nečitelná místa vždy do `unreadable`. Kóta, jejíž číslo leží mimo výřez, se vrací s `value_text "?"` (slučování ji spojí se sousedním výřezem).
- **System prompt v cache** – `system: [{type:'text', text, cache_control:{type:'ephemeral'}}]`; prompt je stejný pro všechny části (≈ 11,7 tis. znaků ≈ 3,9 tis. tokenů), pokyny průchodu jsou v uživatelské zprávě.
- **PASSES / DEPTHS** – zaměřené průchody: `overview` (celý list: drawing, razítko, místnosti), `geom` (zdi, otvory, schodiště, symboly, čáry), `dims` (kóty, výškové kóty), `text` (texty, místnosti, šrafy, izolace, razítko), `all` (vše najednou), `check` (kontrola úplnosti). Režimy čtení `cfg.depth`: `max` = geom+dims+text + kontrola (výchozí), `check` = all + kontrola, `fast` = all.
- **planTiles(W,H,mode,dpi)** – automatické dělení podle velikosti papíru (≈ 105 mm na výřez: A3 → 4×3 = 12, A4 → 3×2 = 6), ruční 4/6/9/12/16, překryv ≥ 12 mm papíru (12 % výřezu) na každou stranu. Každý výřez má `core` = jeho podíl na rozdělení listu bez překryvu (jádra pokrývají list přesně jednou).
- **plan() / estimate() / describeEstimate()** – počet požadavků, tokeny (obrázek ≈ w·h/750, max. 4784; výstup podle průchodu × effort), čas (≈ 60 tok/s + 10 s režie, souběh 3), cena podle modelu (Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Fable 5.2 $8/$40 za 1 M; čtení cache 0,2/0,1 $).
- **analyze(sheet,cfg,onProgress,signal,hooks)** – fáze 1 (přehled + průchody), sloučení, fáze 2 (kontrola úplnosti každého výřezu se seznamem nalezeného), konečné sloučení. Souběh 3 požadavky. Obrázek výřezu se z Pythonu (`tile_jpeg`) bere jednou a používá pro všechny průchody. Průběh: název části, hotovo X z N, spotřebované tokeny, zbývající čas (po 2 částech z naměřené rychlosti). Chyba části → zbytek se použije, v `warnings` „N z M částí čtení se nepodařilo: …“, oblast jádra výřezu do `unreadable`. Neplatný klíč / 403 / 404 → další části se neposílají. `hooks.call/tileImage` slouží k testům bez API. Výsledné `usage` navíc obsahuje `failed, tiles, depth, seconds, usd, cache_read`.
- **merge(sources,W,H)** – pořadí přednosti: prvky z jádra výřezu → z překryvu → z kontroly úplnosti → z přehledu.
  - zdi: `mergeWalls` opakovaně, dokud ubývá (jednorázový průchod závisel na pořadí kusů);
  - kóty: `mergeDims` – kusy téže kóty z různých výřezů se sjednotí (useknuté konce prodlouží, `"?"` převezme číslo ze sousedního výřezu); spojení jen při překryvu aspoň `min(tol, ½ kratší)` – sousední úseky řetězce mají jen společný bod; táž kóta jednou vodorovná a jednou mírně šikmá se pozná podle koncových bodů; stejná kóta přečtená různě → ponechá jistější, upozornění „Kóta přečtena různě: …“ a místo do `unreadable`;
  - šrafy: polygon z výřezu oříznut na jádro (Sutherland–Hodgman) → kusy navazují bez překryvu; duplicita z kontroly (stejný vzor, IoU obdélníků > 0,5) se vypustí;
  - izolace: polyline oříznuta na jádro (Liang–Barsky) a navazující kusy stejného druhu spojeny;
  - čáry: oříznuty na jádro, kolineární navazující úsečky stejného druhu spojeny (`mergeSegs`);
  - texty: shoda textu a polohy; useknutý text u hranice výřezu nahradí celý (podřetězec);
  - otvory, výškové kóty, místnosti, schodiště, symboly, nečitelná místa: odstranění duplicit podle polohy;
  - drawing/razítko z přehledu, prázdná pole doplní výřezy; `title_block_bbox` přednostně z výřezu (přesnější).
- **foundList()** – zhuštěný seznam nalezeného ve výřezu v px obrázku výřezu (zdi a čáry `[x1,y1,x2,y2]`, kóty `[číslo,x1,y1,x2,y2]`, texty `[text,x,y]`, šrafy/izolace/symboly s obdélníkem) pro kontrolu úplnosti.
- `fake()` – testovací data procházejí `toResult()` (doplní nová pole).

### `js/app.js`, `index.html`
- Nastavení: „Dělení listu“ automaticky = A3 12 / A4 6 výřezů, nově volby 12 a 16; nová volba **Způsob čtení** (`setDepth`: nejdetailnější / důkladné / rychlé, výchozí nejdetailnější); pod volbami živý odhad (`#estInfo`) pro aktuální list, bez projektu pro A3 300 DPI.
- Před čtením potvrzení s odhadem (`confirm`), během čtení víceřádkový průběh a `navigator.wakeLock` (obrazovka nezhasne), po čtení v informacích počet částí, chybné části, tokeny, cena a čas.
- `maxImage` 2000 → 2400 px (výřez A3 při 300 DPI ≈ 1540 × 1450 px jde v plném rozlišení).
- Verze: `js/ai.js?v=3`, `js/app.js?v=3`, `sw.js` `VERSION = 'v4-2026-12-07d'`.

### Testy (nové)
- `nastroje/vyrob_test_ai.py` – `nova_pole()`: `test_ai_300dpi.json` dostane prázdná nová pole (syntetický výkres izolace ani výšky nemá); `test_cteni_pravda.json` = výstup `tests/fake_ai.py` + ukázkové šrafy (zemina a štěrk přes 3 výřezy, tenký pás tepelné izolace přes 2 řádky výřezů, ŽB sloup), izolace (uzavřená hydroizolace kolem budovy, tepelná izolace) a 5 výškových kót. `tests/` se neměnilo.
- `nastroje/test_cteni.html` + `test_cteni.js` – `AI.analyze` s podvrženým voláním Claude; odpovědi se vyrábějí z pravdy oříznutím na výřezy (kusy zdí/čar/šraf u okraje, kóta s číslem mimo výřez jako `"?"`, useknuté texty u okraje, šum ±2 px), volitelně vynechané prvky (vrátí je až kontrola úplnosti, která navíc zopakuje už nalezenou kótu) a chybné odpovědi. Otevřít `http://localhost:<port>/nastroje/test_cteni.html`.

## Výsledky testů (`nastroje/test_cteni.html`, 37 kontrol, vše prošlo)
| scénář | kóty nalezeno/pravda/navíc | texty | výšky | zdi | poznámka |
|---|---|---|---|---|---|
| A čisté, 3 průchody + kontrola, obrázky zmenšené (scale 0,78) | 20/20/0 | 5/5/0 | 5/5/0 | 7/7/0 | šrafy 99–103 % plochy, izolace 100 % délky v 1 kusu, osa přes 4 výřezy = 1 úsečka |
| B 20 % prvků vynecháno + kontrola | 20/20/0 | 5/5/0 | 5/5/0 | 7/7/0 | kontrola doplnila vše, opakovaná kóta odstraněna |
| C 20 % vynecháno, rychlé čtení bez kontroly | 19/20/0 | 4/5/0 | – | – | ukazuje přínos kontroly úplnosti |
| D chyby: výjimka API, odpověď bez JSON, JSON v textu s ```, čísla jako texty, neplatné prvky, rozporná čtení kót | 20/20/0 | 5/5/0 | – | – | doběhlo, „2 z 49 částí čtení se nepodařilo“, 2 oblasti v unreadable, rozpor kóty nahlášen |
| E celý list (1 výřez) | 20/20/0 | 5/5/0 | – | – | 4 požadavky |
| F neplatný klíč | – | – | – | – | chyba po ≤ 3 požadavcích, další se neposílají |
| G 30 semínek × 9/16 výřezů, 20 % vynecháno | vše úplné | bez duplicit | | | |

Jednotkové kontroly: `normalize` (čísla jako text, výchozí hodnoty, body `{x,y}`, zahození neplatných polygonů/izolací), `parseJson` s textem okolo, `planTiles` (A3 → 12, jádra pokrývají list), `clipPoly`, `transform` polygonů.

Appka v náhledu (server `nastroje/server.ps1`, port 8767 – port 8765 obsadila jiná session): testovací režim → testovací fotka → srovnání → přečtení: 7 zdí, 9 otvorů, 20 kót, nová pole přítomna; `reconstruct` v Pyodide s `test_cteni_pravda.json` (neprázdné šrafy, izolace, výšky) proběhl bez chyby. Konzole bez chyb.

### Odhad pro A3 (300 DPI, 12 výřezů, effort high)
| čtení | požadavků | vstup (tis. tokenů) | výstup | čas | Opus 5.5 | Sonnet 5.5 |
|---|---|---|---|---|---|---|
| nejdetailnější (3 průchody + kontrola) | 49 | ≈ 371 | ≈ 351 | 25–46 min | ≈ $7,8 | ≈ $3,9 |
| důkladné (1 průchod + kontrola) | 25 | ≈ 208 | ≈ 243 | 17–31 min | ≈ $5,3 | |
| rychlé (1 průchod) | 13 | ≈ 90 | ≈ 171 | 12–22 min | ≈ $3,6 | |
Effort medium u nejdetailnějšího: ≈ 228 tis. výstupních tokenů, 17–31 min, ≈ $5,3. Výstupní tokeny na průchod (vč. přemýšlení) a rychlost 60 tok/s jsou odhad – po prvním skutečném čtení porovnat s údajem v informacích projektu a upravit `OUT_TOK` v `js/ai.js`.

## Co nefungovalo
- Spojování useknutých kót „při dotyku“ (mezera < ½ tol) slučovalo sousední úseky řetězce (např. 150 + 120), protože kus s číslem mimo výřez se dotýká i sousedního úseku – nahrazeno podmínkou skutečného překryvu.
- Mez 7 % pro vodorovnou/svislou orientaci u kót řadila zašuměné kóty jako šikmé a nespojila je – pro kóty mez 15 % a shoda koncových bodů.
- Jednorázový `mergeWalls` nechal kus zdi samostatně, když soused dorostl až později – opakuje se do ustálení.

## Otevřené problémy
- Skutečné volání Claude nebylo spuštěno (na tomto PC není klíč) – formát odpovědí, dodržení „vrať jen klíče …“, velikost výstupu a čas ověří uživatel v telefonu.
- Šrafy zůstávají rozdělené na kusy podle jader výřezů (navazují bez překryvu); spojení sousedních kusů stejného vzoru do jednoho polygonu nechávám na Pythonu (vektorizace), případně doplnit sem.
- Text delší než překryv výřezů (≈ 13 mm) useknutý v obou výřezech zůstane jako dvě části (podřetězcové pravidlo pomůže jen, když je celý aspoň v jednom výřezu).
- Kóta šikmá (ne vodorovná/svislá) přes hranici výřezu se nespojí – zůstane useknutý kus s číslem.
- Čtení trvá desítky minut; při přechodu appky do pozadí (iOS) se požadavky přeruší – průběžné ukládání hotových částí a navázání po přerušení zatím není.
- `hatch_regions` záměrně neobsahují obyčejné zdi (ty mají `material`) – dohodnout s vektorizací (poznámka ve sdílené složce).

## Jak navázat
- Ladit prompt podle prvního skutečného výkresu (`testovaci-vykresy/`): uložit surové odpovědi (rozšířit `analyze` o volitelný záznam `r.text` do projektu) a porovnat s papírem.
- Upravit `OUT_TOK` / rychlost v odhadu podle naměřených hodnot.
- Případně průběžné ukládání výsledků částí do IndexedDB a pokračování po přerušení.
