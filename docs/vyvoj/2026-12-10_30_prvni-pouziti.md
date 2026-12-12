# 30 – První použití a zjednodušení toku (balík E)

Datum: 2026-12-10 až 12 · větev `claude/prvni-pouziti-00196a` · vedlejší session. Sdílené soubory (README, ROZHODNUTI, DALSI_PRACE) jsem neupravoval, podklady pro ně jsou na konci. `NAVOD.md` upravuje jiná session – změny ovládání pro návod jsou v sekci „Pro návod“.

## Cíl
Balík E ze zápisu 27: nový uživatel (projektant) má appku pochopit bez vysvětlování.
- průvodce prvním spuštěním (přihlášení, klíč, jak vyfotit A3, první fotka), jde přeskočit a otevřít znovu z Nastavení,
- na úvodu jeden doporučený vstup, ostatní pod „Další způsoby“,
- Nastavení rozdělené na Základní a Pokročilé, Testování a Diagnostika schované (zapne `?dev=1`),
- během čtení krok, hotové a zbývající části, zbývající čas a dosavadní cena v Kč,
- po dokončení upozornění (Notification API se svolením), jinak zvuk a vibrace,
- otevření uloženého projektu bez přepočtu, pokud se nic nezměnilo (drobnost d),
- texty česky a bez technických pojmů („tokeny“ → „cena“).

## Postup
1. Prostudoval jsem `index.html`, `js/app.js`, CSS (design systém ze zápisu 15) a testy v `nastroje/`. Testy nesahají na tlačítka Testování v UI – nastavují `App.settings` přímo, takže schování karet je nerozbije.
2. Port 8765 držel server jiné session, proto jsem si do `.claude/launch.json` dočasně přidal `app-prvni` (port 8785). **Necommitováno, vráceno.**
3. Snímky dělám vlastním CDP klientem v PowerShellu (headless Chrome, `Emulation.setDeviceMetricsOverride` + `setEmulatedMedia prefers-color-scheme`), stejně jako zápis 15. Skript zůstal ve scratchpadu, snímky jsou ve sdílené složce poznámek (`prvni-pouziti-snimky/`, 9 „před“ a 40 „po“).
4. Implementace, ověření v prohlížeči, testy, snímky „po“.

### Slepé uličky a drobnosti
- Cenu během čtení nejde vzít z `js/ai.js` – text průběhu obsahuje tokeny a tabulka `PRICES` se neexportuje, `ai.js` jsem měnit neměl. Cenu proto počítám v `app.js` z uložených odpovědí čtení (`project.read.parts` + zaplacené `raw`) se zkopírovanou tabulkou cen (`CENY`, musí sedět s `PRICES`).
- Průvodce se při každém kroku znovu animoval (`pop-in` od průhlednosti) – snímek uprostřed animace byl prázdný. Animace je teď jen při otevření (`.wiz.anim`).
- Dlouhý krok „Jak vyfotit A3“ na 375 px schoval tlačítka pod okraj → navigace průvodce je `position: sticky` dole.
- První verze otisku výsledku porovnávala projekt sám se sebou (`p === project`) – otisk se nikdy neukládal. Opraveno uložením otisku před přepočtem (`storedSig`).

## Výsledné řešení

| Soubor | Změna |
|---|---|
| `js/pruvodce.js` | **Nový.** Průvodce: Vítejte → Přihlášení → Klíč pro čtení → Jak vyfotit A3 → První fotka. Stav `localStorage['vykresy.pruvodce']` (`hotovo` / `preskoceno`). `Pruvodce.open()`, `open('klic')`, `open('foto')` (jen tipy k focení), `close()`, `reset()`. |
| `index.html` | Úvod: hlavní dlaždice „Vyfotit list“ se štítkem Doporučeno + odkaz „Jak správně vyfotit A3“; detailní sken, průjezd a galerie/PDF/záloha v `<details id="moreWays">` „Další způsoby“. Nastavení: Základní (klíč, Cena a čekání, Nápověda, Úložiště) a `<details id="setAdvanced">` Pokročilé (model, pečlivost, výřezy, způsob čtení, úspora, obtažení, protokol chyb); Testování (`#devTest`) a Diagnostika (`#devDiag`) jako `.dev-only`. Panel stavu čtení `#readProg` v okně práce, kontejner `#pruvodce`. Všechna dosavadní `id` zůstala. `style.css?v=10`, `pruvodce.js?v=1`, `app.js?v=16`. |
| `js/app.js` | Vývojářský režim (`loadDev`, `renderDev`, `setDev`), cena v Kč (`CENY`, `usdOf`, `kc`, `popisOdhadu`), panel čtení `readUi`, upozornění `signal` + `setNotify`, otisk výsledku `resultSig` / `modelReady`, čáry ze skenu na vyžádání, průvodce při chybějícím klíči. Označeno `[první použití]`. |
| `css/style.css` | Nová sekce na konci: `.hero-wrap`, `.rec`, `.linkbtn`, `details.more` / `details.adv`, `.set-group`, `.readprog` / `.rp-grid`, `.wiz*`. Tokeny barev ze zápisu 15, světlý i tmavý režim. |
| `sw.js` | `VERSION = 'v22-2026-12-10-prvni-pouziti'`, do `APP_FILES` přidán `js/pruvodce.js`. |

### Průvodce
- Spustí se sám, dokud ho uživatel nedokončí nebo nepřeskočí („Přeskočit průvodce“, Esc). Znovu: Nastavení → Nápověda → „Spustit průvodce prvním použitím“.
- **Přihlášení:** bez přihlášení tlačítko „Přihlásit se“ průvodce schová nad přihlašovací obrazovkou; po přihlášení se sám vrátí na krok klíče (odběr `Cloud.subscribe`). Ověřeno registrací testovacího účtu ve falešném cloudu.
- **Klíč:** srozumitelné vysvětlení (Claude, platí se přímo Anthropicu), odhad pro A3 v Kč, postup získání klíče (console.anthropic.com → Billing → API keys → Create Key), pole klíče a „Ověřit klíč“ (`AI.testKey`). Klíč se ukládá do stejného `settings.apiKey` jako v Nastavení. Bez klíče tlačítko „Doplním později“.
- **Jak vyfotit A3:** vlastní SVG ilustrace (telefon rovně nad listem, rohy, světlo z boku) a 5 tipů. Stejný krok otevře i „Jak správně vyfotit A3“ na úvodu a v Nastavení.
- **První fotka:** dlaždice „Vyfotit první list“ (otevře fotoaparát přes `inPhoto`) a zaškrtnutí upozornění po dočtení (klepnutí = svolení prohlížeče).
- Když uživatel klepne na „Přečíst výkres“ bez klíče, otevře se průvodce rovnou na kroku klíče.
- Přístupnost: `role="dialog"`, `aria-modal`, fokus drží uvnitř (Tab), vrací se na předchozí prvek, tečky kroků mají `aria-label`.

### Vývojářský režim
- `?dev=1` zapne (pamatuje se v `localStorage['vykresy.dev']`), `?dev=0` vypne. Testy mohou volat `App.setDev(true)`.
- Karta Testování se ukáže i bez `dev`, když je testovací režim zapnutý; Diagnostika, když je zapnutá – aby nezůstaly zapnuté potají.

### Stav čtení
Okno práce během skutečného čtení: nadpis „Claude čte výkres“, pruh průběhu, aktuální krok (první řádek hlášení z `ai.js`, např. „Geometrie – výřez 6/12“), dlaždice **Hotovo** (7 z 25), **Zbývá** (18 částí), **Ještě asi** (z tempa po 2 nových částech, předtím z hlášení / odhadu; u dávky „do hodiny“) a **Zatím stojí** (Kč z uložených odpovědí). Čekání (bez internetu, limit API) jako žlutý řádek. Testovací režim beze změny.

### Upozornění po dokončení
- `settings.notify` (výchozí zapnuto), přepínač v Nastavení → Cena a čekání a v posledním kroku průvodce.
- Appka na pozadí + svolení → `new Notification`, na Androidu přes `registration.showNotification`. Jinak dva tóny (WebAudio, odemčené při klepnutí na Přečíst) a vibrace. S appkou před očima se ozve jen u čtení delšího než 20 s. Při chybě jiný tón a dlouhá vibrace; zrušení uživatelem nic nehlásí.

### Otevření bez přepočtu (drobnost d)
- Po každém výpočtu modelu se k výsledku uloží otisk `project.resultSig` = 64bitový FNV-1a z dat čtení (bez `confirmed`), volby obtažení, úsporného režimu, rozměrů a DPI listu a `RESULT_VER`.
- Při otevření se shodným otiskem se ukáže uložený výsledek a přepočet se přeskočí. Model se v jádře spočítá až při exportu (`modelReady()`), vrstva „Čáry ze skenu“ až při zapnutí.
- Neshoda (upravená kóta bez přepočtu, starší projekt bez otisku, změna obtažení) → přepočet jako dřív; otisk se pak uloží jen do zařízení (bez změny času úprav a bez cloudu).

### Texty
„Úspora tokenů“ → „Úspora“ (prázdná místa listu), „Odeslání“ → „Kdy chcete výsledek“ (hned / do hodiny za poloviční cenu), odhad a potvrzení čtení bez tokenů („25 částí, potrvá 17–31 minut, cena asi 123 Kč“), v Kontrole „cena ≈ … Kč“ místo tokenů a dolarů.

## Naměřené výsledky
- **Testy v prohlížeči (`?cloud=fake`, port 8785):** `test_spolehlivost.js` **33/33** (`TEST_SPOL.pass = true`; během testu panel čtení ukazoval „21 z 21“, cena 26 Kč ze simulovaných odpovědí), `test_historie.html` **32/32**, `test_odolnost.html` **63/63**, `test_uspora.html` **28/28**. Konzole bez chyb.
- **Otevření projektu** (syntetický list z testu spolehlivosti):

| Situace | Volání jádra | Čas |
|---|---|---|
| shodný otisk (1. a 2. otevření) | `set_sheet, sheet_preview` | 244 ms, 176 ms |
| zastaralý otisk | `+ reconstruct, linework` | 1 426 ms |
| další otevření po opravě otisku | `set_sheet, sheet_preview` | 172 ms |
| upravená kóta uložená bez přepočtu | `+ reconstruct, linework` | 1 352 ms |
| export po otevření bez přepočtu | `reconstruct, linework, export_package` | DXF 210 entit, **0 chyb kontroly** |

  U skutečných A3 fotek je úspora větší (rekonstrukce trvá desítky sekund, se zapnutým obtažením minuty).
- **Snímky** (`prvni-pouziti-snimky/` ve sdílené složce poznámek): před – úvod, nastavení, čtení (mobil světlý/tmavý, desktop světlý); po – průvodce (4 kroky), úvod, úvod s Dalšími způsoby, nastavení, Pokročilé, `?dev=1`, čtení; mobil 375×812 a desktop 1280×860, světlý i tmavý.
- **Neověřeno:** skutečné čtení s placeným klíčem (cena a čas v panelu jsou z simulace), upozornění na skutečném telefonu (v prohlížeči pane bylo svolení zakázané → ověřena jen větev zvuk/vibrace v kódu), vrstva „Čáry ze skenu“ po otevření bez přepočtu jsem ručně nedotestoval (test přerušen).

## Pro návod (`NAVOD.md`, slučuje jiná session)
- Úvod: „Vyfotit list“ je doporučený způsob; detailní sken, průjezd a galerie/PDF/záloha jsou pod **Další způsoby**. Pod dlaždicí je „Jak správně vyfotit A3“.
- Při prvním spuštění se ukáže průvodce; znovu ho otevře Nastavení → Nápověda.
- Nastavení: Základní (klíč, Kdy chcete výsledek, upozornění, Nápověda, Úložiště) a **Pokročilé** (model, pečlivost, výřezy, způsob čtení, úspora, obtažení, protokol chyb). Testování a Diagnostika jen s `?dev=1`.
- Během čtení appka ukazuje, kolik částí je hotovo a zbývá, kolik času asi zbývá a kolik čtení zatím stojí.
- Po dočtení přijde upozornění (když ho prohlížeč dovolí), jinak zvuk a vibrace.

## Podklady pro hlavní session
- **ROZHODNUTI.md:** průvodce jako samostatný `js/pruvodce.js` se stavem v `localStorage`; Testování/Diagnostika jen s `?dev=1` (nebo když jsou zapnuté); cena se uživateli ukazuje v Kč, nikdy v tokenech; uložený výsledek se při otevření používá podle otisku dat čtení, model se pro export dopočítá.
- **DALSI_PRACE.md:**
  - Exportovat `PRICES` a kurz z `js/ai.js` a zrušit kopii `CENY` v `app.js`; text průběhu v `ai.js` by mohl posílat strukturovaná data místo textu s tokeny.
  - `js/historie.js` (záložka Verze) pořád ukazuje „tis. tokenů“ – převést na Kč.
  - Kliknutí na systémové upozornění na Androidu nic neotevře – chybí `notificationclick` v `sw.js` (mimo rozsah této session).
  - U dávkového čtení upozornění přijde jen, když appka běží; e-mail po dokončení dávky by potřeboval serverovou část.
  - `RESULT_VER` v `app.js` zvýšit při změně výpočtu modelu v `py/`, aby se staré uložené výsledky přepočítaly.
  - Ověřit na skutečném telefonu: svolení k upozorněním, vibrace, fotoaparát z posledního kroku průvodce.
- **Kolize při slučování:** `index.html` (Nastavení, úvod, skripty) a `js/app.js` (`readDrawingLocked`, `openProject`, `reconstruct`, `buildExport`, `bind`, `init`, `show`) – souběžně je mění balík H (tlačítko PDF v Exportu); `sw.js` verze a `APP_FILES`.
