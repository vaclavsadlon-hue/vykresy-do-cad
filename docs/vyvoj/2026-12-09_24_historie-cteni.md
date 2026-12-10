# 2026-12-09 · 24 · Historie čtení a dvojité čtení

Větev `claude/historie-cteni-aed05e`. Vedlejší session: sdílené soubory v `docs/vyvoj/` (README, ROZHODNUTI, DALSI_PRACE) jsem neupravoval. Návrhy k nim jsou na konci zápisu.

## Cíl
1. Každé čtení i sken, ze kterého vzniklo, se uloží k účtu jako verze. K verzi patří i pozdější ruční opravy a exporty.
2. V appce jde verze projektu prohlížet, porovnat dvě z nich a starší obnovit.
3. Zjistit, jestli dvojité nebo opakované čtení zpřesní výsledek a lépe označí nejistá místa. Kolik to stojí?

## 1. Co se ukládalo před touto změnou

| co | zařízení (IndexedDB `vykresy`) | cloud (Supabase, migrace 01) |
|---|---|---|
| sken | `project.sheetPng` (srovnaný list) | `skeny`: list `list.png` jednou na projekt, originály (fotky, PDF, části) |
| čtení | jen **poslední**: `project.read` (části, cfg, usage) a `project.ai` | **každé čtení** = řádek `cteni` (id, model, režim, cfg, části, usage, tokeny, cena, `vysledek`, stav) |
| ruční opravy | přepisují `project.ai` | `projekty.ai` (jen aktuální stav) + každá oprava jako řádek `operace` |
| rekonstrukce | `project.result` | `vysledky` druh `rekonstrukce` |
| exporty | – | `vysledky` (DXF, PNG, protokol) + soubory ve Storage |

Co chybělo k plné historii:
- V zařízení se starší čtení přepsalo. V cloudu sice zůstalo, ale appka ho neuměla zobrazit ani obnovit.
- Opravy a exporty nebyly svázané s tím, ze kterého čtení vzešly.
- Chyběla vazba čtení → sken (otisk listu), pořadí verzí, porovnání a obnova.

## 2. Historie – řešení

### Datový model
Verze = záznam v IndexedDB `vykresy-historie` (store `verze`, index `projekt`). V cloudu je to řádek `cteni` se stejným id. Má tato pole:

`cislo` (#1, #2…), `kdy`, `zdroj` (`cteni` | `test` | `docteni` | `slouceni` | `import` | `obnova`), `model`, `rezim`, `cfg`, `usage` (tokeny, `usd`), `vysledek` (přesně to, co přečetl Claude), `opravy` (data po ručních opravách), `opravy_pocet`, `upozorneni` {cteni, nejista, rekonstrukce}, `sken` {cesta, sha256, w, h, dpi, zdroj, velikost}, `slouceno_z`, `pokryti` (dočtené oblasti), `shoda` (souhrn sloučení a nejistá místa), `exporty` [{kdy, soubory, entit, chyb}].

- **Sken:** verze odkazuje na srovnaný list projektu (`list.png`, nahraný jednou) a nese jeho SHA-256. Nový sken dnes vždy založí nový projekt. Kdyby se list projektu někdy změnil (jiný otisk než u dřívější verze), nahraje se kopie listu k verzi do `…/verze/<id>_list.png` (`skeny`, druh `list`).
- **Aktivní verze** = `project.verze`, zároveň `project.cteniId` → `projekty.cteni_id`. Cloud ji tak zná bez úpravy `cloud.js`.

### Migrace `supabase/migrace/20261210_03_historie_cteni.sql`
Přidává do `public.cteni` sloupce `cislo, zdroj, opravy, opravy_pocet, upozorneni, sken, slouceno_z, pokryti, shoda, exporty`. Dál přidává kontrolu hodnot `zdroj` a index `(user_id, projekt_id, cislo)`. Nic nemaže a je idempotentní. RLS platí stávající politika `vlastni` (každý jen svoje řádky).
**Na ostrý projekt jsem migraci neaplikoval.** Session neměla přístup k Supabase v Chromu. Až do aplikace appka zjistí, že sloupce chybí (`checkCols`), a posílá jen to, co unese původní schéma: sloučené verze jako řádky `cteni` s modelem `shoda`. Opravy, exporty a otisk verze pak zůstávají v zařízení.

### Soubory
- `js/historie.js` (nový): úložiště verzí, synchronizace přes **stávající frontu** `Cloud._debug.enqueue` (idempotentní upsert podle id, offline fronta, opakování), panel „Verze“ a háčky. `cloud.js` je beze změny (kvůli souběžným sessions).
  - `afterRead(project, r, {test, cfg})`: uloží verzi. Při `cfg.focus` (dočtení, druhé čtení) ji rovnou sloučí s výchozími verzemi a nastaví `project.ai`.
  - `afterReconstruct`: uloží ruční opravy a počet upozornění k aktivní verzi.
  - `afterExport`: zapíše export k aktivní verzi.
  - `ensure`: projekt přečtený před zavedením historie dostane verzi „Původní čtení“ (nebo verzi z `project.read`). Projekt nahraný později do účtu dosynchronizuje verze.
  - `list` / `full`: verze místní i z cloudu. Z cloudu se nejdřív načtou lehké sloupce, plný výsledek se stáhne až při použití. Cache 2 min.
  - `restore(p, id, 'opravy'|'puvodni')`, `mergeIds`, `focusRead`, `secondRead`, `uncertainPlan`.
  - Panel „Verze“ se vloží do záložek Kontroly z JS (`index.html` má jen `<script>`). Zobrazuje přehled verzí (datum, model, režim, cena, tokeny, nejistá místa, upozornění, shoda/spor, opravy, exporty, stav v účtu). Tlačítka: „Použít“, „Bez oprav“, „Porovnat vybrané“ (2), „Sloučit vybrané“ (≥ 2), „Dočíst nejistá místa (n výřezů, ≈ $)“, „Přečíst podruhé a sloučit (≈ $)“. V porovnání kliknutí na položku přiblíží místo na výkrese.
- `js/shoda.js` (nový): sloučení a porovnání (popis níže).
- `js/app.js` (háčky): `hist.ensure` v `openProject`; `readDrawing(mode, opts)` přijme `opts.cfg` (skip, depth, overview, focus) a `opts.label`; `READ_KEYS` doplněno o `overview`, `focus` (navázání přerušeného dočtení); po čtení `hist.afterRead`; v `reconstruct(save)` `hist.afterReconstruct`; v `buildExport` `hist.afterExport`; v `renderReview` `hist.render`. Nové `applyAi(ai, msg)` (obnova, sloučení → přepočet a uložení) a export `App.applyAi`, `App.readDrawing`, `App.readCfg`. Potvrzení „Přečíst znovu“ říká, že dosavadní čtení zůstane ve Verzích.
- `js/ai.js` (2 řádky): `cfg.overview === false` → plán bez přehledu celého listu. Do `planSig` se přidá `bez-prehledu`. Prompt beze změny.
- `css/style.css`: styly panelu Verze. `index.html`: skripty `shoda.js`, `historie.js`, `?v=` zvýšeno (po sloučení s main: ai 8, app 10, style 5). `sw.js`: `VERSION` zvýšena (nakonec `v15-2026-12-10-historie-cteni`), nové soubory v cache.

## 3. Dvojité čtení – sloučení (`Shoda.merge`)
- Vstup: čtení `{data, cover}`. `cover = null` znamená celý list, jinak jádra dočtených výřezů.
- **Prvky s hodnotou** (kóty, texty, místnosti, výškové kóty, označení, otvory) se mezi čteními párují podle polohy. Nejdřív se páruje se shodnou hodnotou (do tol = 1,2 % úhlopříčky; u kót obě koncové body), pak podle polohy s mezí 0,6 tol (téže kótě přečtené jinak).
  - Hlasují jen čtení, která místo pokryla:
    - **shoda všech** → jistota high, souřadnice zprůměrované;
    - **většina** (≥ 3 čtení, 2:1) → medium a poznámka s alternativou;
    - **spor** (nerozhodnuto) → low, poznámka „čtení se liší: „315“ / „345““, nečitelné místo a upozornění, která se v Kontrole dají rozkliknout;
    - **jen v části čtení** → prvek se ponechá (nic se neztratí), ale označí low.
- **Kresba** (zdi, šrafy, izolace, čáry, osy, poznámky, razítko) se sjednotí přes stávající `AI.merge`.
- `stats.uncertain` = místa ke kontrole. Podle nich vybere `Shoda.tilesFor` výřezy k **dočtení**: rychlé čtení jen těchto výřezů, bez přehledu a bez kontroly úplnosti. Jeho výsledek se sloučí s dřívějšími čteními (pokrytí jen dočtených výřezů).
- Režim „nejdetailnější“ (3 průchody geom/kóty/texty) **není** opakované čtení. Každý průchod hledá jiné prvky, takže hlasovat nelze. Sloučení výsledků se řeší tady zvlášť.

## 4. Odolnost
- Dočtení i druhé čtení jdou přes stávající `readDrawing`. Každá zaplacená část se hned uloží a přerušené čtení jde dokončit; `focus`/`overview` jsou v `project.read.cfg`, takže se po dokončení sloučí správně.
- Sloučení je lokální a zdarma. Opakované dočtení stejných výřezů nad stejnými verzemi appka pozná a nabídne „jen znovu sloučit (nic se neplatí)“.
- Verze se ukládá až po dokončeném čtení. Řádek `cteni` s výsledkem ale zapisuje už `Cloud.saveRead`, a když verze chybí, `ensure` ji doplní z `project.read`.

## 5. Měření (offline simulace, `nastroje/test_historie.html`)
Pravda: `nastroje/test_cteni_pravda.json` (46 prvků s hodnotou). Každé simulované čtení je nezávislé a obsahuje tyto chyby:
- 6 % hodnot přečteno špatně (číslice nebo písmeno), AI to přizná nízkou jistotou jen ve 40 %;
- 6 % prvků vynecháno;
- 5 % správných hodnot má falešně nízkou jistotu;
- výmysly: kóta navíc s pravděpodobností 0,5 na čtení, text navíc 0,3;
- šum souřadnic σ 5 px;
- 10 % „těžkých míst“ (skvrna) s chybovostí 35 %, z toho v 60 % stejná chybná hodnota ve všech čteních (korelovaná chyba).

300 simulací na řádek. Cena podle `AI.estimate` pro A3 „důkladné“ (Opus 5.5, high): 1 celé čtení ≈ **$5,35** (zápis 16 naměřil $5,40). Dočtení výřezu (rychlé) ≈ $0,30.

**Výchozí model chyb (průměr na list):**

| strategie | chyb celkem¹ | tiché chyby² | chybí | míst ke kontrole | z toho planých | souřadnice kót | cena |
|---|---|---|---|---|---|---|---|
| 1 čtení | 7,60 | 3,72 | 2,66 | 3,7 | 1,1 | 0,600 mm | $5,35 |
| 1 + dočtení nejistých (2,7 výřezu) | 5,70 | 1,89 | 1,48 | 9,2 | 4,9 | 0,546 mm | $6,15 |
| 2 sloučená | 4,22 | **0,35** | 0,21 | 14,9 | 8,7 | 0,482 mm | $10,70 |
| 2 + dočtení sporných (5,4 výřezu) | **2,12** | 1,04 | 0,01 | **6,0** | 1,6 | 0,411 mm | $12,29 |
| 3 sloučená | 2,03 | 0,89 | 0,02 | 6,5 | 1,9 | 0,395 mm | $16,04 |

¹ Špatná hodnota + chybějící prvek + výmysl, který není označený.
² Špatná hodnota nebo výmysl s jistotou vyšší než low, tedy chyba, kterou uživatel při kontrole nepozná.

**Nezávislé chyby (bez těžkých míst):**
- 1 čtení: 5,69 chyb, 2,56 tichých;
- 2 sloučená: 2,60 chyb, 0,03 tichých, 12,6 kontrol;
- 2 + dočtení: 0,62 chyb, 0,10 tichých, 4,9 kontrol, $12,17;
- 3 sloučená: 0,70 chyb, 0,09 tichých.

**Horší sken (12 % špatně, 10 % vynecháno, 20 % těžkých):**
- 1 čtení: 11,55 chyb, 5,13 tichých;
- 2 sloučená: 6,67 chyb, 0,51 tichých;
- 2 + dočtení: 3,79 chyb, 1,25 tichých, 9,3 kontrol;
- 3 sloučená: 3,91 chyb.

Závěry:
- **Dvě sloučená čtení sníží tiché chyby o 90–99 %** (3,72 → 0,35). Skoro každou chybu jednoho čtení prozradí neshoda. Cenou je víc míst ke kontrole (14,9 na list, z toho 8,7 planých: správné hodnoty, které jedno čtení vynechalo).
- **Dočtení sporných výřezů** (+15 % ceny 2 čtení) sníží chyby celkem na polovinu a místa ke kontrole na 6. Malou část tichých chyb ale vrátí: 2:1 většina občas potvrdí korelovanou chybu, která se na skvrně opakuje. To samé dělají i 3 celá čtení.
- **3 celá čtení se nevyplatí.** Mají stejnou přesnost jako 2 + dočtení a stojí o 30 % víc.
- **1 + dočtení nejistých** (+15 %) sníží tiché chyby na polovinu. Je to levný mezikrok, ale pozná jen chyby, které AI sama přizná nízkou jistotou.
- Souřadnice kót se průměrováním zpřesní (0,60 → 0,48 → 0,41 mm papíru). Jádro je ale stejně přichytává na kóty a čáry, takže hlavní přínos jsou hodnoty.
- Korelovaným chybám (skvrna, nečitelná číslice) žádné opakování nepomůže. Zbývají jako tiché chyby 0,35–1,0 na list a řeší je jen ruční kontrola nebo lepší sken.

## Doporučení (cena × přesnost)
- **Výchozí nechat 1 čtení „důkladné“** (≈ $5,4 / A3). Po něm v panelu Verze nabízet **„Dočíst nejistá místa“** (≈ +$0,8, tiché chyby −49 %).
- **Důležité výkresy:** „Přečíst podruhé a sloučit“ (+$5,4) a pak „Dočíst nejistá místa“ (+$0,8–1,6). Celkem ≈ 2,3× ceny: chyb −72 %, tichých −72 % až −96 %, 6 míst ke kontrole.
- Kdo chce minimum tichých chyb a nevadí mu kontrolovat ~15 míst, zůstane u 2 sloučených bez dočtení.
- Druhé čtení lze poslat **dávkou** (−50 %, výsledek do 24 h). Pak stojí jen ≈ +$2,7.
- Měření je ze simulace. Skutečné chybovosti Claude (kolik % špatně, jak často to přizná) je potřeba změřit na 2–3 skutečných výkresech se dvěma čteními, až bude klíč (viz níže).

## Testy
- `nastroje/test_historie.html`: **32/32 OK**. Obsahuje:
  - sloučení: spor, shoda a průměr, většina 2:1, prvek jen v jednom čtení, dočtení části listu, výběr výřezů, plán dočtení bez přehledu, porovnání verzí, sloučení dvou stejných čtení = beze změny;
  - 12 kontrol měření;
  - historii: verze #1 s otiskem SHA-256, oprava a export k verzi, druhé čtení → #2 + sloučená #3, dočtení → #4 + #5 (nejistých 12 → 4), opakované dočtení → jen sloučit, obnova s opravami i bez nich, porovnání, starý projekt dostane verzi, panel v DOM.
- Regrese po úpravě `ai.js`: `test_cteni.html` 42/42, `test_uspora.html` 28/28.
- Prohlížeč, `?cloud=fake`, testovací režim. Tok registrace → sken → čtení → „Přečíst podruhé a sloučit“ → oprava kóty → přepočet → export proběhl celý. Fronta se vyprázdnila a falešný cloud má 3 řádky `cteni` (`cislo` 1–3, zdroj test/test/slouceni, `sken.sha256`, `opravy_pocet` 1 a `exporty` 1 u sloučené verze). `projekty.cteni_id` = sloučená verze. Porovnání #1 → #3 v UI: „změněné 1: „1245“ → „999““. „Použít“ u #1 vrátil kótu 1245 a #1 je aktivní. Konzole bez chyb.
- `tests/run_all.py`: **PASS 6/6** před sloučením s main i po něm (zdi ≤ 14 mm, otvory ≤ 32 mm, plochy ≤ 0,32 %, pokrytí vektory ≥ 98,9 %).
- Po sloučení s main (povinné přihlášení, knowhow čtení): migrace přejmenována na `20261210_03_historie_cteni.sql` (číslo 02 obsadila `zadosti_o_pristup`), `sw.js` `VERSION = 'v15-2026-12-10-historie-cteni'`, `?v=`: ai 8, app 10, style 5. Test historie 32/32 a tok v appce (`?cloud=fake`) znovu ověřeny.
- Ostré API: nevoláno (bez klíče uživatele se nic neplatilo).

## Příprava pro budoucí práci / návrhy pro hlavní session
- **Aplikovat migraci 02** na projekt `bryqofaojvqywhsctyjz` (SQL editor). Do té doby se opravy, exporty a otisk verzí ukládají jen v zařízení.
- **Změřit skutečnou chybovost:** jeden skutečný výkres přečíst 2× (nejlépe dávkou) a vyhodnotit `shoda` (počty sporů a částečných shod) proti ruční kontrole. Podle toho upravit parametry simulace a doporučení.
- **ROZHODNUTI.md:**
  - historie = řádky `cteni` + lokální `vykresy-historie`, aktivní verze přes `projekty.cteni_id`;
  - sloučení hlasováním s pokrytím;
  - výchozí 1 čtení, dočtení a druhé čtení jen na vyžádání.
- **DALSI_PRACE.md:**
  - migrace 02;
  - měření na skutečném výkrese;
  - volitelně nastavení „vždy číst 2× dávkou“;
  - ruční opravy se do sloučení nepřenášejí (zůstávají ve své verzi);
  - `Cloud` by mohl dostat veřejné `enqueue`/`select` místo `_debug` (historie je zatím používá přes `_debug`, aby nebylo nutné měnit `cloud.js` v souběhu).
- **Lokální:** `.claude/launch.json` dostal v pracovní kopii konfiguraci `app-historie` (port 8771), protože 8765 držel server jiné session. Necommitováno.

## Doplněk 2026-12-10: migrace 03 na ostrém Supabase
Migraci `20261210_03_historie_cteni.sql` jsem aplikoval na projekt `bryqofaojvqywhsctyjz` přes SQL Editor v Chromu, se souhlasem uživatele. Výsledek: „Success. No rows returned“. Nic se nemazalo.

Ověření čtecími dotazy:
- nové sloupce v `cteni`: 10/10;
- RLS zapnuté, 1 politika `vlastni` (ALL, authenticated, `user_id = auth.uid()` v USING i CHECK);
- kontrola `cteni_zdroj_check` i index `cteni_projekt_cislo` existují;
- `anon` nemá na `cteni` právo select, insert, update ani delete;
- `cteni` má zatím 0 řádků.

Simulace rolí (blok končí výjimkou, vše se vrátilo, nic se neuložilo):
- `anon` čtení odepřeno;
- `anon` zápis odepřen (42501);
- přihlášený s jiným uid vidí 0 řádků;
- zápis cizího řádku odepřen (42501: new row violates row-level security policy).

Appka po nasazení zjistí sloupce sama (`checkCols`) a začne posílat celé verze (opravy, exporty, sken, shoda).
