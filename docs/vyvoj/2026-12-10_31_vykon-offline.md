# 31 – Výkon a offline (balík J ze zápisu 27)

Vedlejší session `vykon-offline`, větev `claude/vykon-offline-4cbdad`. Sdílené soubory (`ROZHODNUTI.md`, `DALSI_PRACE.md`, `README.md`) jsem neměnil. Návrhy pro ně jsou na konci zápisu.

## Cíl
1. Přibalit wheel ezdxf, aby appka za běhu nepotřebovala PyPI.
2. Čistit staré CDN cache podle verze Pyodide.
3. U vícestránkového PDF nabídnout výběr strany.
4. Měřit studený a teplý start jádra, zobrazit ho v Diagnostice a zapsat do protokolu chyb.
5. Napsat skript `nastroje/zvys_verze.py`.
6. Najít a odstranit zbytečné prodlevy při startu a otevření projektu a změřit je.

## Výsledek v číslech

Měřeno v prohlížeči na tomto PC (lokální server `nastroje/server.ps1`, `?cloud=fake`). Souběžně běžely další sessions, takže samostatná měření kolísala o ±40 %. Rozhodující je proto **A/B test**: starý worker (`git show HEAD:js/worker.js`) a nový se střídaly na jedné stránce, 5 běhů každý, teplý start (vše v cache).

| | starý worker (medián) | nový worker (medián) | rozdíl |
|---|---|---|---|
| jádro připravené (vytvoření workeru → odpověď `__init`) | 3080 ms | 2807 ms | **−273 ms (−9 %)** |
| ezdxf připravený (vytvoření workeru → export může začít) | 3548 ms | 2998 ms | **−550 ms (−16 %)** |
| ezdxf po připraveném jádru | ≈ 470 ms | ≈ 190 ms | −60 % |

Surová data A/B v ms (ready / ezdxf):
- starý: 2972/3438, 3226/3700, 3080/3548, 3068/3486, 3166/3642
- nový: 2696/2875, 2616/2804, 3152/3370, 2807/2998, 3312/3520

Rozpad teplého startu ve výchozím stavu (měření v appce, 5 běhů, medián): Pyodide 1722 ms, numpy+OpenCV 1015 ms, soubory .py 70 ms (čekaly až po balíčcích), import jádra 588 ms, ezdxf přes micropip 729 ms po startu.

Po změnách se soubory .py stáhnou souběžně se startem Pyodide. Ve fázi „soubory“ zbývá 20–30 ms, jen zápis do FS. Odpadlo stahování a import micropipu (115 kB) i dotaz na `pypi.org/simple/ezdxf/`. Nejvíc času dál spotřebuje Pyodide (překlad WebAssembly) a import OpenCV/numpy. Tyto dvě fáze z JS ovlivnit nejde.

**Otevření projektu** (projekt z `test_spolehlivost`, A3 3791×2681 px, teplé jádro): celkem 4048 ms, z toho:

| krok | čas |
|---|---|
| `set_sheet` | 156 ms |
| `sheet_preview` | 146 ms |
| `reconstruct` (s vektorizací) | **3536 ms** |
| `linework` | 99 ms |

Zbytek je pod 10 ms (Store.get, historie). Když se projekt otevře hned po načtení stránky, čeká se navíc na jádro (3,3 s). Při jen 4 ms ostatní práce tam souběh nic nezíská. Jediná velká prodleva je přepočet modelu při každém otevření. Řeší ho návrh v části „Pro budoucí práci“, protože jde o `js/app.js`, který teď mění jiná session.

## Postup a řešení

### 1. Přibalený wheel ezdxf
- Stažení schválil uživatel přes hlavní session („Ano povoluji“). Soubor `py/wheels/ezdxf-1.4.5-py3-none-any.whl` má 1 333 303 B a SHA-256 `70a79ec7d40990f60453e3c87ffe9f668907ee061cf6f4c0a3794d032ec2b40e`, což sedí s hodnotou, kterou jsem předem změřil z cache prohlížeče. Zdroj a licence (MIT) jsou v `py/wheels/README.md`.
- Ze `sw.js` cache prohlížeče jsem zjistil, co micropip dřív stahoval. Závislosti `pyparsing`, `typing_extensions` a `fonttools` jsou v distribuci Pyodide a micropip je bral z jsdelivr. Z PyPI šel jen samotný ezdxf (index + metadata + wheel).
- `js/worker.js`, funkce `loadEzdxf(base)`: `pyodide.loadPackage(['pyparsing','typing-extensions','fonttools', base + EZDXF_WHEEL])` (URL wheelu umí `loadPackage` přímo, micropip netřeba). Pak se přes `importlib.util.find_spec('ezdxf')` ověří, že se ezdxf opravdu načetl. `loadPackage` totiž při 404 nemusí vyhodit chybu.
- **Záloha:** když wheel chybí nebo se nenačte, worker přes HEAD zjistí status (`T.wheel_status`), načte micropip a nainstaluje `ezdxf==1.4.5` z PyPI jako dřív. Tuto cestu jsem ověřil, než byl wheel stažený (`mode: "pypi"`, test_spolehlivost 33/33).
- Ezdxf se dál načítá na pozadí po startu jádra, aby jádro bylo použitelné co nejdřív.

### 2. CDN cache podle verze (`sw.js`)
- `CDN_CACHE = 'vykresy-cdn-pyodide-' + PYODIDE_VERSION` (dřív pevné `vykresy-cdn-v1`, které se nikdy nemazalo).
- `CDN_VERZE` obsahuje dvojice [rodina, aktuální verze] pro Pyodide, supabase-js, Anthropic SDK, pdf.js, přibalený wheel ezdxf a záložní PyPI. Při aktivaci SW projde `cleanCdn()` staré `vykresy-cdn-*` cache. Platné položky převezme do nové cache bez nového stahování, zastaralé verze známých knihoven smaže a starou cache odstraní. Stejné pravidlo pak uplatní i na aktuální cache.
- **Slepá ulička:** první verze mazala všechno, co nebylo na seznamu povolených. Jenže `+esm` Anthropic SDK může načítat další adresy jsdelivr a ty by se zbytečně mazaly. Proto se teď mažou jen *jiné verze známých rodin* a cizí adresy zůstávají.
- Přibalené wheely (`py/wheels/…`) mají verzi ve jméně a jdou cache-first jako CDN.
- Ověřeno: po aktivaci v22 zmizela `vykresy-cdn-v1` a všech 13 položek se převzalo do `vykresy-cdn-pyodide-0.28.3`, nic se znovu nestahovalo.
- Při úpravách jsem omylem smazal deklaraci `APP_FILES`. Odhalil to až nový skript (hlásil „chybí v APP_FILES“ u všech souborů) a opravil jsem to dřív, než se cokoli nasadilo.

### 3. Výběr strany PDF (`js/img.js`, 1 blok v `js/app.js`)
- `Img.pdfChoosePage(file, { beforeShow })` u jednostránkového PDF vrátí 1 bez dialogu. U vícestránkového ukáže dialog „PDF má N strany/stran“ s postupně vykreslovanými náhledy (220 px) a tlačítky „Strana k“. Esc nebo Zrušit vrátí `null`.
- `Img.pdfToGray(file, dpi, { page })` vykreslí zvolenou stranu a vrátí i `page`. Dokument se otevře jen jednou (sdílí se pro výběr i vykreslení) a po vykreslení se uvolní kvůli paměti.
- Dialog používá třídy `.dlg`/`.dlgbox` z `css/style.css`. Vlastní drobné styly (skrytí výstražné ikony, mřížka náhledů) vkládá `img.js` jako `<style id="pdfPagesCss">`, takže `css/style.css` zůstal beze změny.
- **`js/app.js` – `fromPdf`:** jádro se začne načítat souběžně s výběrem strany. Pak se zavolá `Img.pdfChoosePage`, po zrušení se nic nestane, a nakonec `pdfToGray(file, 300, { page })`. Toast „zpracovává se první“ jsem odstranil.
- Ověřeno na vyrobeném třístránkovém PDF A3: dialog má 3 náhledy, zvolená strana 2 jde do `set_sheet` (420×297 mm, 294 DPI) a strany 1–3 dávají rozdílné obrazy.

### 4. Měření startu jádra (`js/worker.js`, `js/pyrt.js`, `js/diag.js`)
- Worker zapisuje časy fází do `T`: `init`, `pyodide`, `packages`, `files`, `ready`, `info`, `ezdxf`, dále `warm` (byl `pyodide.asm.wasm` v cache?), `mode` (wheel/pypi) a `ezdxf_error`. Pošle je v odpovědi `__init` a po ezdxf ještě zprávou `{type:'timing'}`.
- `pyrt.js` z nich sestaví záznam (`ready_ms` z hlavního vlákna, `since_load_ms`, délky fází, `online`) a uloží posledních 10 do `localStorage['vykresy.jadro.starty']`. API: `PY.startHistory()`, `PY.startText(r)`, `PY.lastStart`.
- **Diagnostika** (Nastavení): `diagInfo` ukazuje poslední start, například „Poslední teplý start 4.5 s (Pyodide 2.4 s, numpy+OpenCV 1.3 s, soubory 0.0 s, import 0.8 s), ezdxf +0.3 s.“ Souhrn TXT má sekci „Start výpočetního jádra“ (posledních 10) a JSON pole `core_starts`. Tlačítka Poslat/Stáhnout jsou aktivní, i když záznam skenování neběží, ale existuje měření startu. Do `diag.js` jsem tedy zasáhl jen minimálně a `js/app.js` při zobrazení Nastavení obnoví `Diag.updateInfo()` (1 řádek). Při zapnuté diagnostice se zaznamená i událost `core_start`.
- **Protokol chyb** (`ErrLog.note('výpočetní jádro', …)`) dostane záznam jen u studeného startu (první spuštění nebo po vyčištění cache), u teplého startu nad 20 s a u chyby ezdxf. Záznam při každém startu by z padesátipoložkového protokolu vytlačil skutečné chyby a přes `Cloud.op` by zahltil časovou osu účtu. Ověřeno: studený start se zapsal („start jádra: studený start 4.2 s …, ezdxf +0.3 s“).

### 5. `nastroje/zvys_verze.py`
Porovná pracovní strom se základem (výchozí `main`, přes merge-base, včetně nesledovaných souborů) a zvýší jen to, co je potřeba. Postupuje kaskádou:
- `py/vykresy/*.py` → `PY_VERSION` v `js/worker.js` (`RRRR-MM-DD-<nazev>`),
- `js/worker.js` → `worker.js?v=N` v `js/pyrt.js`,
- `js/*.js`, `css/*.css` → `?v=N` v `index.html` (chybějící `?v=` doplní jako `?v=1`, dnes u `img.js`),
- cokoli z `APP_FILES` nebo `sw.js` → `VERSION` v `sw.js` (`vNN-RRRR-MM-DD-<nazev>`).

Skript je **idempotentní**: hodnotu, která se proti základu už liší, znovu nezvýší. Druhé spuštění proto nic nezmění. Napoprvé to nefungovalo u nově doplněného `?v=`, což jsem opravil. Zachovává konce řádků CRLF a výstup píše v UTF-8 (konzole cp1250 dřív padala na „→“).

Kontroly (jen varování):
- APP_FILES obsahuje všechny `js/*.js`, `css/*.css` a `py/vykresy/*.py` a nic neexistujícího,
- `PYODIDE_VERSION` v sw.js odpovídá `PYODIDE_URL` ve workeru,
- každá CDN adresa z `index.html`, `js/ai.js`, `js/img.js` a `js/worker.js` má v `CDN_VERZE` rodinu se stejnou verzí. Jinak by ji SW při aktivaci smazal. Ověřeno záměrnou změnou supabase na 2.121.0, skript to nahlásil.

```
python nastroje/zvys_verze.py --nazev vykon     # zapíše
python nastroje/zvys_verze.py --zkouska         # jen vypíše
python nastroje/zvys_verze.py --zaklad HEAD     # jen neuložené změny
```
V této větvi ho použil i já: `pyrt.js?v=14`, `img.js?v=1`, `diag.js?v=4`, `app.js?v=16`, `sw.js` `v22-2026-12-10-vykon`, `worker.js?v=19`.

### 6. Další prodlevy
- **Soubory jádra souběžně se startem Pyodide** (worker): dřív se stahovaly až po numpy/OpenCV, teď hned na začátku `init`. Ušetří 50–100 ms, na mobilní síti víc (12 požadavků × latence).
- **Micropip se při startu vůbec nenačítá:** ušetří 115 kB a jeho import, část zisku ve fázi balíčků.
- **Ezdxf bez PyPI:** odpadl dotaz na index a metadata, ezdxf je hotový o ≈ 280 ms dřív a o ≈ 550 ms dřív od vytvoření workeru.
- **Přednačtení jádra už při načtení `pyrt.js`** (konec souboru, vypínatelné `window.__bezPrestartuJadra`). Worker se vytvoří dřív, než se stáhne a spustí zbylých 12 skriptů appky. `App.init`/`startCore` jen převezme běžící start. Mezera mezi načtením stránky a vytvořením workeru klesla ze 150–200 ms (`since_load_ms − ready_ms`) na 60–140 ms. Jádro se tak spouští i během přihlašování, protože nic na přihlášení nečeká.
- **PDF:** jádro se načítá souběžně s výběrem strany, uživatel nečeká dvakrát.
- **Nezměněno:**
  - registrace SW a jeho instalace (`APP_FILES` s `cache:'reload'`) při aktualizaci soupeří o síť se startem. Je v `app.js` init a na teplý start (Pyodide z cache) má malý vliv.
  - Přednačtení wheelů numpy/OpenCV souběžně se stahováním Pyodide při studeném startu by mohlo zrychlit první spuštění, ale hrozí dvojí stažení téhož souboru (SW ukládá až po dokončení). Nechal jsem na později.

## Ověření
- **Prohlížeč** (`?cloud=fake`, vlastní port 8781, protože 8765 obsadil jiný worktree):
  - start s wheelem (`mode: wheel`), záloha přes PyPI bez wheelu (`mode: pypi`), migrace CDN cache, dialog PDF.
- **Offline:**
  - server zastaven (`curl` → spojení odmítnuto), appka se načetla ze SW cache.
  - Jádro: teplý start 4,5 s, ezdxf z wheelu +0,3 s.
  - Otevření projektu 3,8 s, export 6,0 s, DXF AC1027 a audit ezdxf 0 chyb, 0 oprav.
  - Internet byl při tom zapnutý, protože v tomto prohlížeči ho vypnout nejde. CDN položky ale jdou cache-first a k síti se dostanou, jen když v cache chybí. Pyodide, balíčky i wheel v cache byly (výpis cache výše).
- **`nastroje/test_spolehlivost.js`:**
  - **33/33**, s wheelem, včetně bodu 10 „DXF po všech pádech: audit ezdxf bez chyb“ (113 kB, 210 entit).
  - Před stažením wheelu také 33/33 (záloha přes PyPI).
- **`test_historie.html`** 32 kontrol OK, **`test_odolnost.html`** 63 OK, **`test_uspora.html`** 28 OK.
- Testovací data (`tests/data/foto.jpg`, `ground_truth.json`, `vykres_300dpi.png`) jsem do worktree zkopíroval z hlavní složky projektu. Jsou v `.gitignore`.
- **Problém:**
  - lokální `server.ps1` (jednovláknový HttpListener) se jednou zasekl po smazání CDN cache a dalším načtení: `curl` na `errlog.js` vypršel po 10 s, stránka zůstala viset. Po restartu serveru už se to neopakovalo.
  - Příčinu jsem nedohledal. Server nepatří do tohoto balíku, ale jednovláknový server s HEAD požadavky a souběžnými staženími je podezřelý, viz níže.

## Změněné soubory
- `js/worker.js` – `loadEzdxf`, souběžné soubory, měření `T`
- `js/pyrt.js` – záznam startu, `startHistory`/`startText`/`lastStart`, přednačtení, `worker.js?v=19`
- `sw.js` – `CDN_CACHE` podle verze, `CDN_VERZE`, `cleanCdn`, wheely cache-first, `VERSION` v22
- `js/img.js` – `pdfChoosePage`, `pdfToGray(…, { page })`, sdílený dokument PDF
- `js/diag.js` – start jádra v souhrnu, `diagInfo` a JSON (minimálně)
- `js/app.js` – `fromPdf` (výběr strany) a 1 řádek `Diag.updateInfo()` v `show('settings')`
- `index.html` – jen `?v=` skriptů (skriptem)
- `nastroje/zvys_verze.py` (nový), `py/wheels/ezdxf-1.4.5-py3-none-any.whl` + `README.md` (nové)

## Pro budoucí práci
- **Otevření projektu bez přepočtu** (největší zbývající prodleva, 3,5 s ze 4,0 s na PC, v telefonu násobně víc): ukázat Kontrolu z uloženého `project.result` a `reconstruct` spustit až při exportu nebo „Přepočítat“. Potřebuje příznak „model v jádře je aktuální“, protože `buildExport` dnes kontroluje jen `dirty` a `sheetGen`. Jde o `js/app.js` a navazuje na session pro úvodní tok.
- Změřit start v telefonu: Nastavení → Diagnostika → Poslat protokol (sekce „Start výpočetního jádra“).
- `nastroje/server.ps1`: zvážit vícevláknové obsluhování (nebo `python -m http.server`) kvůli občasnému zaseknutí při souběžných požadavcích.
- Session I (přibalení SDK a pdf.js do `js/vendor/`) musí upravit `CDN_VERZE`. `zvys_verze.py` na to upozorní.

### Návrhy pro sdílené soubory (sloučí hlavní session)
- **ROZHODNUTI.md:**
  - ezdxf se bere z přibaleného wheelu (`py/wheels/`) přes `loadPackage(URL)`, ne micropip, s PyPI jako zálohou.
  - CDN cache se jmenuje podle verze Pyodide a čistí se po rodinách knihoven (`CDN_VERZE`), cizí adresy nemaže.
  - Start jádra se zapisuje do protokolu chyb jen při studeném a pomalém startu a při chybě.
- **DALSI_PRACE.md:**
  - otevření projektu bez přepočtu,
  - měření startu v telefonu,
  - `server.ps1`.
  - Před nasazením spouštět `python nastroje/zvys_verze.py`.
- **README.md:** řádek 31 – výkon a offline.
