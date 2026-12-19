# 47 – Projekt naskenovaný telefonem nejde otevřít na jiném zařízení

Datum: 2026-12-19 · větev `claude/projekt-jine-zarizeni-684c2e` · vedlejší session (sdílené soubory `ROZHODNUTI.md`,
`DALSI_PRACE.md` a tabulku v `README.md` slučuje hlavní session)

## Cíl
Uživatel hlásí, že projekt naskenovaný telefonem nejde otevřít na počítači (stejný účet). Cíl: projekt se do cloudu
nahraje hned po naskenování (bez čtení) a na jiném zařízení se objeví v seznamu a otevře se s plně použitelným skenem
(kontrola, čtení, export). Appka ukazuje stav nahrávání a při zavírání během nahrávání upozorní.

## Postup a příčina

### Prověřené podezřelé věci
| podezření | výsledek |
|---|---|
| sken se nahrává až po čtení | **ne** – `saveProject` při prvním uložení (v `onSheet`) dává list do fronty hned |
| originály zůstávají jen v IndexedDB | **ne** – `saveOriginals` je dává do fronty hned po listu; B je umí stáhnout (test 4) |
| `listProjects` vrací jen projekty z tohoto zařízení | **ne** – vybírá všechny řádky účtu (RLS `user_id = auth.uid()`) |
| chybná cesta v signed URL | **ne** – signed URL používá jen `shareLink` (odkazy exportu); list se stahuje `download(list_cesta)` |
| `ensureSheet` na B nemá zdroj | **ne** – `fetchProject` dá do projektu `sheetPng`, `openProject` i `ensureSheet` ho používají |
| RLS `ma_pristup` blokuje čtení na jiném zařízení | **ne** – politiky tabulek i Storage (migrace 04) jsou jen „vlastní složka/řádek + `ma_pristup()`“ bez vazby na zařízení; `ma_pristup()` s výchozím argumentem `auth.uid()` přeskočí kontrolu „cizího“ uživatele, takže funguje i ve Storage API. Falešný backend má stejná pravidla. |
| fronta se nevyprázdní, než se appka na telefonu zavře | **ANO – příčina** (spolu s pořadím zápisů, viz níže) |

### Příčina (reprodukováno)
`Cloud.saveProject` při prvním uložení poslal do fronty **nejdřív řádek projektu i s `list_cesta`** a teprve potom
nahrání listu (PNG, u fotky A3 ~3,6 MB, ze skutečného telefonu i víc). Fronta je přísně za sebou: malý řádek projektu
se odeslal za zlomek sekundy, velký list se nahrával desítky sekund. Když telefon appku uspal / uživatel ji zavřel
(iOS zastaví JS hned po přepnutí do jiné appky) nebo vypadl signál:

- v cloudu byl projekt s `list_cesta`, ale soubor ve Storage ne,
- počítač ho v seznamu ukázal jako „v cloudu“ (připravený), otevření skončilo chybovým dialogem `Object not found`
  („List se ještě nahrává z původního zařízení“),
- telefon nijak neříkal, že je potřeba appku nechat otevřenou; zbytek fronty se dopsal, až když se appka na telefonu
  znovu otevřela, a i pak se čekalo na opakování (exponenciální čekání až 5 min).

Reprodukce v Browser pane (`?cloud=fake`, zařízení B = rámeček s vlastním úložištěm, viz níže): A naskenuje, nahrání
listu „utrhnu“ (výjimka sítě v `be.upload`) → v cloudu řádek `projekty` s `list_cesta` = `…/list.png`, soubor žádný,
na B štítek „v cloudu“ a po kliknutí dialog „List se ještě nahrává z původního zařízení – zkuste to za chvíli /
Object not found“.

Druhotné chyby nalezené cestou:
- když fronta zápis listu nepřijala (plné úložiště telefonu, `enqueue` vrátí `false`), `p.cloudSheet` už byl nastavený
  → list se už nikdy znovu nezkusil nahrát;
- zápis, který fronta po 4 trvalých chybách zahodí, se taky nikdy neopakoval a projekt na druhém zařízení nešel otevřít;
- `skeny.sirka/vyska` jsou v databázi `int`, klient posílal `sh.w/h` bez zaokrouhlení (pojistka, teď `Math.round`).

## Řešení

### `js/cloud.js`
- **Pořadí zápisů** (`saveProject`): řádek projektu (bez `list_cesta`) → nahrání listu → řádek `skeny` `<id>_list`
  → teprve pak `projekty.list_cesta` (nové pole zápisu ve frontě `then`, provede `exec` po nahrání). `projectRow`
  `list_cesta` vůbec neposílá, takže pozdější uložení (čtení, opravy, jiné zařízení) ji nepřepíšou. Jiné zařízení tak
  dostane `list_cesta`, až když soubor v cloudu opravdu je.
- Fronta zápis listu nepřijala → `p.cloudSheet` se vrátí na `null` a další uložení to zkusí znovu.
- **Stav fronty**: `st.uploadsPending`, `st.pendingProjects` (projekty s neodeslanými zápisy kromě operací).
- **`wake()`**: po `online` a po návratu do appky (`visibilitychange`) se zruší čekání po síťové chybě a fronta se
  dopíše hned (test 3: 0,5 s místo čekání na další pokus).
- **Upozornění při zavírání**: `beforeunload`, když je online a něco se nahrává / čeká (`Cloud.unsentWarning()`).
  Offline se neupozorňuje (data počkají v telefonu, zavření nic nezhorší). iOS `beforeunload` neumí – tam pomáhá čip
  a hláška po naskenování.
- **`listProjects`** vrací u každého projektu `list_ok` = `list_cesta` je vyplněná A existuje řádek `skeny`
  `<id>_list` (vzniká až po nahrání souboru) – pozná i projekty poškozené starší verzí appky.
- **`resync(p, row)`**: vlastní projekt v tomto zařízení, jehož list v cloudu chybí (`list_ok = false`) a nic k němu
  nečeká ve frontě → list se nahraje znovu. Projekt, který v cloudu vůbec není, se sám nenahrává (mohl být smazán
  na jiném zařízení) – seznam u něj ukáže „není v cloudu“ s tlačítkem „Nahrát do účtu“.
- **`fetchProject`**: list ještě není (`list_cesta` prázdná nebo soubor „not found“) → chyba s `notUploaded` a
  srozumitelnou větou místo `Object not found`.
- `originals(pid)`, `downloadFile(cesta)` – originální fotky projektu v cloudu (ověření, že je B umí stáhnout).
- falešný backend: `_upravTabulky(fn)` (test „list v cloudu zmizel“); `device()` rozlišuje testovací zařízení.

### `js/store.js`
- `?cloud=fake&zarizeni=X` → místní IndexedDB `vykresy-zarizeni-X` (projekty i fronta zvlášť) = „jiné zařízení“ v jednom
  prohlížeči. Mimo testovací cloud se parametr ignoruje.

### `js/app.js` (malé změny, označené `[zápis 47]`, jen seznam/otevírání projektů a čip – karty Export se nedotýkají)
- `renderProjects`: štítky **nahrává se** / **čeká na připojení** / **nahráno**; u projektu z jiného zařízení
  **v cloudu** nebo **nahrává se z jiného zařízení**; „není v cloudu“ + tlačítko nahrání; po načtení seznamu z cloudu
  volá `Cloud.resync` u vlastních projektů s chybějícím listem.
- `openCloudProject`: `notUploaded` → jen hláška (toast), žádný chybový dialog.
- čip účtu: `nahrává se 45 %` / `nahrává se (3)` / `čeká na připojení (5)` / `nahráno`.
- seznam se při změně stavu fronty sám překreslí (jen na obrazovce Projekty, s odstupem 0,8 s).
- hláška po naskenování: „List se hned nahrává do účtu – nechte appku chvíli otevřenou“.

### `css/style.css`
- `.tag.warn`, `.tag.bad` pro nové štítky.

## Testy
Nový test `nastroje/test_dve_zarizeni.js` (v `nastroje/ci_appka.py` jako `dve_zarizeni`): A = stránka, B = rámeček
`index.html?cloud=fake&zarizeni=B…` (vlastní IndexedDB, společný falešný cloud i přihlášení).

Výsledek `dve_zarizeni` (headless Chromium přes `ci_appka.py`, 21 s) – **14/14**:

| # | kontrola | naměřeno |
|---|---|---|
| 1 | sken offline: fronta = řádek projektu → list (+ pak `list_cesta`) → originál; řádek projektu bez `list_cesta` | `upsert:operace, upsert:projekty, upload:skeny+projekty, upsert:operace, upload:skeny` |
| 1 | stav offline: čip i projekt „čeká na připojení“ | čip „čeká na připojení (5)“ |
| 2 | nahrání listu se utrhne: projekt v cloudu **bez** `list_cesta`, „nahrává se“, `beforeunload` upozorní | čip „nahrává se (3)“, `defaultPrevented` |
| 2 | B: jiné místní úložiště, stejný účet | IndexedDB `vykresy-zarizeni-B…` prázdná |
| 2 | B: štítek „nahrává se z jiného zařízení“, otevření = hláška, žádný chybový dialog | hláška „List výkresu se ještě nahrává ze zařízení, kde projekt vznikl…“ |
| 3 | návrat do appky (`visibilitychange`) → fronta hned dopsaná, `list_cesta` až po souboru | 1 zápis čekal na opakování, hotovo za 0,5 s |
| 3 | stav „nahráno“ (čip i projekt), bez upozornění při zavření | |
| 4 | B: „v cloudu“ → otevřeno na Kontrole, list stejně velký | 3 622 832 B = A, 3791×2681 px |
| 4 | B: originální fotka v cloudu, jde stáhnout | 1 originál, 1 424 012 B (= původní) |
| 4 | B: čtení (testovací režim) | 20 kót, 7 zdí, 3 upozornění |
| 4 | B: export DXF, audit ezdxf | 108 kB, 214 entit, 0 chyb |
| 4 | čtení i export z B v cloudu, `list_cesta` zůstala | 3 soubory exportu |
| 5 | list v cloudu chybí (starší verze / zahozený zápis) → `list_ok = false` → A nahraje znovu | soubor i řádek `skeny` zpět |

Ostatní testy (po změně):

| test | výsledek |
|---|---|
| `ci_appka.py`: spolehlivost, historie, odolnost, uspora, registrace, platba_qr, overeni_platby, mcp_soubor | OK (33, 32, 63, 28, 55, 27, 46, 18 řádků) |
| `ci_appka.py`: balik_cc | **22/23 – padá i na nezměněném základu** (`HEAD` 72b5e3b ve zvláštním worktree, stejná chyba „3 výřezy = AI.planTiles + AI.fitSide“, strana `2400/…//…`) → nesouvisí s touto opravou, viz Další práce |
| `nastroje/test_cteni.html` | 43/43 |
| `nastroje/test_fewshot.html` | 21/21 |
| `nastroje/test_tok.js` (Browser pane, `?cloud=fake`, syntetická `tests/data/foto.jpg`) | 15/15 |
| `tests/run_all.py` | PASS 6/6 (dokonalý / foto / průjezd × σ 0,3 / 0,6) |

Prostředí: systémový Python 3.12 na tomto PC nemá žádné balíčky → testy běžely ve virtuálním prostředí ve scratchpadu
(`requirements.txt` + `playwright==1.55.0`, Chromium). V čistém worktree je potřeba nejdřív `tests/make_synthetic.py`
a `tests/make_scan_data.py` (nebo zkopírovat syntetická data z hlavní složky).

## Supabase (ostré) – nic se neměnilo
Oprava je celá v klientu; politiky RLS a Storage z migrace 04 přístup z jiného zařízení dovolují. Pro kontrolu
(spustí hlavní session v SQL editoru, jen čtení):

```sql
-- 1) politiky bucketu vykresy (čekáno: 4 politiky, každá s foldername = auth.uid() a ma_pristup(); nic o zařízení)
select policyname, cmd, qual, with_check
from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname like 'vykresy_%';

-- 2) přístup účtů (trvalý / zaplacený) – v SQL editoru běží jako postgres, ma_pristup(cizí) tu vrací skutečnou hodnotu
select u.email, pr.jmeno, pr.trvaly_pristup, public.ma_pristup(u.id) as ma_pristup,
       has_function_privilege('authenticated', 'public.ma_pristup(uuid)', 'execute') as smi_authenticated
from auth.users u left join public.profily pr on pr.user_id = u.id
order by u.created_at desc limit 20;

-- 3) projekty, kterým v cloudu chybí list (= nejdou otevřít na jiném zařízení); soubor / řádek skeny
select pr.jmeno, p.id, p.nazev, p.vytvoreno, p.list_cesta,
       exists (select 1 from storage.objects o where o.bucket_id = 'vykresy' and o.name = p.list_cesta) as soubor_list,
       exists (select 1 from public.skeny s where s.user_id = p.user_id and s.id = p.id || '_list') as radek_skeny,
       (select count(*) from public.skeny s where s.user_id = p.user_id and s.projekt_id = p.id and s.druh <> 'list') as originalu
from public.projekty p left join public.profily pr on pr.user_id = p.user_id
order by p.vytvoreno desc limit 50;
```

Oprava dat **není potřeba**: nová verze appky pozná chybějící list podle řádku `skeny <id>_list` (vzniká jen po
úspěšném nahrání) a zařízení, které projekt má, ho samo nahraje znovu (otevřít appku na telefonu, seznam Projekty).
Kdyby hlavní session chtěla, aby i starší verze appky na jiném zařízení místo chyby ukázaly „nahrává se“, šlo by
(volitelně, po kontrole dotazem 3) vyprázdnit `list_cesta` u projektů bez souboru:

```sql
-- volitelné, jen po souhlasu: list_cesta bez souboru ve Storage → null (nová appka list znovu nahraje a cestu zapíše)
update public.projekty p set list_cesta = null
where p.list_cesta is not null
  and not exists (select 1 from storage.objects o where o.bucket_id = 'vykresy' and o.name = p.list_cesta);
```

## Rozhodnutí (návrh do ROZHODNUTI.md – sloučí hlavní session)
- `projekty.list_cesta` zapisuje jen nahrání listu (po souboru a řádku `skeny`), nikdy běžné uložení projektu.
  „List v cloudu je“ = `list_cesta` + řádek `skeny <id>_list`.
- Chybějící list nahrává znovu automaticky jen zařízení, které projekt má a jehož řádek v cloudu existuje. Projekt,
  který v cloudu vůbec není, se sám nenahrává (mohl být smazán jinde) – nabídne se tlačítkem.
- Upozornění při zavírání jen online (offline zavření nic nezhorší). iOS `beforeunload` neumí → čip + hláška.

## Další práce (návrh do DALSI_PRACE.md)
- `balik_cc` v `ci_appka.py` padá (22/23) už na `main` 72b5e3b: kontrola „3 výřezy = AI.planTiles + AI.fitSide“ –
  strana výřezů `2400/2400/2400//…` (prázdná hodnota u 4. výřezu?). Prověřit zvlášť.
- Na skutečném telefonu ověřit: sken → hned přepnout do jiné appky → vrátit se → čip „nahrává se“ → „nahráno“;
  pak otevřít na PC. (iOS uspí JS hned; Android Chrome nechá XHR chvíli doběhnout.)
- Možné vylepšení: nahrávat velký list po částech (TUS / resumable upload Supabase), aby přerušené nahrání
  pokračovalo, ne začínalo znovu; a list do fronty posílat jako JPEG/WebP menší velikosti pro náhled + PNG potom.
- Otevření projektu na zařízení, kde už je starší místní kopie, bere místní kopii (čtení z jiného zařízení se
  nestáhne). Netýká se této chyby, ale stojí za synchronizaci podle `upraveno`.
